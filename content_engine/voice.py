"""The clean voice (docs/adr/0010): high-pass, DeepFilterNet3 noise removal, light compression. The render then
levels the Clip to -14 LUFS. For Bogdan's own recordings (USB mic, DJI, phone), switched on by the Profilo or the
Ricetta ("voice": "clean").

DeepFilterNet3 (Hendrik Schröter, MIT or Apache-2.0) runs on the CPU with onnxruntime: the neural graph of its
official v0.5.6 checkpoint, exported to ONNX by soniqo/DeepFilterNet3-ONNX (pinned below by commit and sha256).
The signal processing around the graph (STFT, features, deep filter, synthesis) is here, after the export's
contract, which follows libDF."""
import hashlib
import os
import subprocess
from pathlib import Path

import numpy as np

from content_engine.errors import RenderError

VOICES = ("focus", "clean")   # the voice in front of the rest (the Studio's chain), or the clean voice
SR = 48000
MODEL_REPO = "soniqo/DeepFilterNet3-ONNX"
MODEL_REVISION = "63d8ba442ba900143c468b798e94a04009b2f0c9"
MODEL_FILES = {
    "deepfilter.onnx": "e1157049059434ae0d5857e32c812abea227b975e946b2eb64d001abbce156d3",
    "deepfilter-auxiliary.bin": "47e84480f823ab95bee69d9f8a2344074e3d8e7dbb4370d44785b91698a4dca1",
}
NOISE_FLOOR_DB = 30         # the room is lowered by this much, not cut to dead silence between the words
BEFORE = "highpass=f=80"    # rumble, desk knocks, the mains fundamental
HUM_BASES = (50.0, 60.0)    # mains hum (Europe, America) and its harmonics: a USB mic on a PC often has it
HUM_HARMONICS = 12
HUM_PROMINENCE_DB = 10      # a peak this far above the spectrum around it is hum, not voice
HUM_WIDTH_HZ = 4            # each notch: narrow, so the voice's own harmonics (they move) pass
VOICE_PEAK_DB = -18         # the loud syllables are brought here first, whatever the mic's level: the model hears
MAX_GAIN_DB = 30            # quiet speech as noise, and the compressor works on one level

AFTER = "acompressor=threshold=0.125:ratio=2.5:attack=10:release=150"   # light: about 3 dB on the loud syllables
FFT, HOP, BANDS, DF_BINS, ORDER, LOOKAHEAD = 960, 480, 32, 96, 5, 2
BINS = FFT // 2 + 1
ALPHA = 0.99                # feature normalization: exp(-hop / (sr * 1 s)), rounded as libDF does
ERB_START_DB = (-60, -90)   # libDF's starting state of the band-energy mean, from the first band to the last
ERB_SCALE_DB = 40
UNIT_START = (0.001, 0.0001)    # and of the low bins' magnitude
EPSILON = 1e-10


def model_paths(download=False, cache_dir=None):
    """The two pinned files of the model, from the Hugging Face cache. Only ./setup.sh downloads them
    (`download`): the render never goes to the network."""
    from huggingface_hub import hf_hub_download
    paths = []
    for name, sha in MODEL_FILES.items():
        try:
            path = hf_hub_download(MODEL_REPO, name, revision=MODEL_REVISION, local_files_only=not download,
                                   cache_dir=cache_dir)
        except Exception:           # noqa: BLE001 - offline with an empty cache, network refused, repo gone
            if download:
                raise RenderError(f"non riesco a scaricare il modello della voce pulita ({MODEL_REPO}/{name}) da "
                                  "Hugging Face: controlla la connessione e rilancia ./setup.sh")
            raise RenderError(f"manca il modello della voce pulita ({MODEL_REPO}/{name}): lancia ./setup.sh")
        with open(path, "rb") as f:
            if hashlib.sha256(f.read()).hexdigest() != sha:
                raise RenderError(f"il modello della voce pulita {name} non è quello atteso (sha256 diverso): "
                                  "cancellalo dalla cache di Hugging Face e lancia ./setup.sh")
        paths.append(Path(path))
    return paths


class DeepFilter:
    """DeepFilterNet3 on a whole mono 48 kHz signal."""

    def __init__(self):
        import onnxruntime
        graph, constants = model_paths()
        c = np.fromfile(constants, dtype="<f4")
        self.erb = c[:BINS * BANDS].reshape(BINS, BANDS)                    # band means
        self.erb_inverse = c[BINS * BANDS:2 * BINS * BANDS].reshape(BANDS, BINS)
        self.window = c[2 * BINS * BANDS:2 * BINS * BANDS + FFT]           # Vorbis
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = os.cpu_count() or 2
        self.session = onnxruntime.InferenceSession(str(graph), options, providers=["CPUExecutionProvider"])

    def _stft(self, x):
        """Spectra of 960 samples every 480, Vorbis window, scaled as libDF does."""
        frames = np.lib.stride_tricks.sliding_window_view(np.concatenate([np.zeros(FFT - HOP, np.float32), x]),
                                                          FFT)[::HOP]
        return (np.fft.rfft(frames * self.window, axis=1) / FFT).astype(np.complex64)   # libDF's wnorm: 1 / FFT

    def _istft(self, spec):
        """Overlap-add back to samples: the window squared sums to one, so this undoes _stft."""
        frames = np.fft.irfft(spec, FFT, axis=1) * FFT * self.window
        out = np.zeros((len(spec) + 1) * HOP, np.float32)
        out[:len(spec) * HOP] += frames[:, :HOP].reshape(-1)
        out[HOP:] += frames[:, HOP:].reshape(-1)
        return out[:len(spec) * HOP]

    def _features(self, spec):
        """What the graph hears: band energies in dB minus their running mean, and the low bins divided by the
        square root of their running magnitude."""
        energy = 10 * np.log10(np.abs(spec) ** 2 @ self.erb + EPSILON)
        mean, erb = np.linspace(*ERB_START_DB, BANDS, dtype=np.float32), np.empty_like(energy)
        unit, low = np.linspace(*UNIT_START, DF_BINS, dtype=np.float32), np.empty((len(spec), DF_BINS), np.complex64)
        for t in range(len(spec)):
            mean = energy[t] * (1 - ALPHA) + mean * ALPHA
            erb[t] = (energy[t] - mean) / ERB_SCALE_DB
            unit = np.abs(spec[t, :DF_BINS]) * (1 - ALPHA) + unit * ALPHA
            low[t] = spec[t, :DF_BINS] / np.sqrt(unit)
        return erb.astype(np.float32), np.stack([low.real, low.imag]).astype(np.float32)

    def __call__(self, x):
        """The denoised signal, as long as `x` and aligned to it (the STFT delay taken out)."""
        n = len(x)
        x = np.concatenate([x, np.zeros(FFT + (-(n + FFT)) % HOP, np.float32)]).astype(np.float32)
        spec = self._stft(x)
        erb, low = self._features(spec)
        mask, coefs = self.session.run(None, {"feat_erb": erb[None, None], "feat_spec": low[None]})
        out = spec * (mask[0, 0] @ self.erb_inverse)                         # the ERB gains, all the spectrum
        coefs = coefs[0, ..., 0] + 1j * coefs[0, ..., 1]                     # [order, frames, bins]
        past = np.concatenate([np.zeros((ORDER - 1 - LOOKAHEAD, DF_BINS), np.complex64), spec[:, :DF_BINS],
                               np.zeros((LOOKAHEAD, DF_BINS), np.complex64)])
        out[:, :DF_BINS] = sum(past[k:k + len(spec)] * coefs[k] for k in range(ORDER))   # the deep filter, low bins
        delay = FFT - HOP
        return self._istft(out)[delay:delay + n]


_filter = None


def hum(x):
    """The frequencies of mains hum in a mono 48 kHz signal: sharp, steady peaks at the harmonics of 50 or 60 Hz,
    found in its average spectrum (1 Hz resolution: the voice moves and smears, the hum stays). [] when none."""
    if len(x) < 2 * SR:
        return []
    frames = np.lib.stride_tricks.sliding_window_view(x, SR)[::SR // 2]
    power = np.mean(np.abs(np.fft.rfft(frames * np.hanning(SR), axis=1)) ** 2, axis=0) + 1e-20   # bin k = k Hz
    found = {}
    for base in HUM_BASES:
        peaks = []
        for k in range(1, HUM_HARMONICS + 1):
            f = int(round(base * k))
            around = np.r_[power[f - 25:f - 4], power[f + 5:f + 26]]
            if 10 * np.log10(power[f - 1:f + 2].max() / np.median(around)) >= HUM_PROMINENCE_DB:
                peaks.append(f)
        found[base] = peaks
    best = max(found.values(), key=len)
    return best if len(best) >= 2 else []


def _level(x):
    """x with its loud syllables (the 95th percentile of 50 ms stretches) at VOICE_PEAK_DB, raised at most
    MAX_GAIN_DB."""
    step = SR // 20
    frames = x[:len(x) // step * step].reshape(-1, step)
    if not len(frames):
        return x
    loud = np.percentile(np.sqrt(np.mean(frames.astype(np.float64) ** 2, axis=1)), 95)
    if loud <= 0:
        return x
    return x * np.float32(min(10 ** (VOICE_PEAK_DB / 20) / loud, 10 ** (MAX_GAIN_DB / 20)))


def _ffmpeg(x, af):
    """A mono 48 kHz float signal through the ffmpeg filters `af`, as long as it was."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-", "-af", af,
                        "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"], input=x.astype(np.float32).tobytes(),
                       capture_output=True)
    if r.returncode != 0:
        raise RenderError(f"ffmpeg non è riuscito a pulire la voce:\n{r.stderr.decode(errors='replace')[-400:]}")
    y = np.frombuffer(r.stdout, np.float32)
    return np.pad(y, (0, max(0, len(x) - len(y))))[:len(x)]


def clean(x):
    """The clean voice of a mono 48 kHz float signal, as long as it and not moved in time: high-pass and notches on
    the mains hum, the loud syllables brought to one level, DeepFilterNet3 with a floor of room, light compression.
    render.level() makes it -14 LUFS."""
    global _filter
    x = np.asarray(x, np.float32)
    if not len(x):
        return x
    if _filter is None:
        _filter = DeepFilter()
    notches = "".join(f",bandreject=f={f}:width_type=h:width={HUM_WIDTH_HZ}" for f in hum(x))
    x = _level(_ffmpeg(x, BEFORE + notches))
    keep = 10 ** (-NOISE_FLOOR_DB / 20)
    y = _filter(x)
    return _ffmpeg(y + keep * (x - y), AFTER)
