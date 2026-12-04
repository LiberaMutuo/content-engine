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

SR = 48000
MODEL_REPO = "soniqo/DeepFilterNet3-ONNX"
MODEL_REVISION = "63d8ba442ba900143c468b798e94a04009b2f0c9"
MODEL_FILES = {
    "deepfilter.onnx": "e1157049059434ae0d5857e32c812abea227b975e946b2eb64d001abbce156d3",
    "deepfilter-auxiliary.bin": "47e84480f823ab95bee69d9f8a2344074e3d8e7dbb4370d44785b91698a4dca1",
}
NOISE_FLOOR_DB = 30         # the room is lowered by this much, not cut to dead silence between the words
BEFORE = "highpass=f=80"    # rumble, desk knocks, mains hum under the voice
AFTER = "acompressor=threshold=0.1:ratio=2.5:attack=10:release=150"     # light: the voice stays alive; level() does the rest
FFT, HOP, BANDS, DF_BINS, ORDER, LOOKAHEAD = 960, 480, 32, 96, 5, 2
BINS = FFT // 2 + 1
ALPHA = 0.99                # feature normalization: exp(-hop / (sr * 1 s)), rounded as libDF does


def model_paths(download=True, cache_dir=None):
    """The two pinned files of the model, from the Hugging Face cache (downloaded once by ./setup.sh)."""
    from huggingface_hub import hf_hub_download
    paths = []
    for name, sha in MODEL_FILES.items():
        try:
            path = hf_hub_download(MODEL_REPO, name, revision=MODEL_REVISION, local_files_only=not download,
                                   cache_dir=cache_dir)
        except Exception as e:      # offline with an empty cache, network refused, repo gone
            raise RenderError(f"manca il modello della voce pulita ({MODEL_REPO}/{name}): lancia ./setup.sh "
                              f"({type(e).__name__})")
        with open(path, "rb") as f:
            if hashlib.sha256(f.read()).hexdigest() != sha:
                raise RenderError(f"il modello della voce pulita {name} non è quello atteso (sha256 diverso): "
                                  "cancellalo dalla cache di Hugging Face e lancia ./setup.sh")
        paths.append(Path(path))
    return paths


class DeepFilter:
    """DeepFilterNet3 on a whole mono 48 kHz signal."""

    def __init__(self, download=False):
        import onnxruntime
        graph, constants = model_paths(download)
        c = np.fromfile(constants, dtype="<f4")
        self.erb = c[:BINS * BANDS].reshape(BINS, BANDS)                    # band means
        self.erb_inverse = c[BINS * BANDS:2 * BINS * BANDS].reshape(BANDS, BINS)
        self.window = c[2 * BINS * BANDS:2 * BINS * BANDS + FFT]           # Vorbis
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = os.cpu_count() or 2
        self.session = onnxruntime.InferenceSession(str(graph), options, providers=["CPUExecutionProvider"])

    def _stft(self, x):
        frames = np.lib.stride_tricks.sliding_window_view(np.concatenate([np.zeros(FFT - HOP, np.float32), x]),
                                                          FFT)[::HOP]
        return (np.fft.rfft(frames * self.window, axis=1) / FFT).astype(np.complex64)   # libDF's wnorm: 1 / FFT

    def _istft(self, spec):
        frames = np.fft.irfft(spec, FFT, axis=1) * FFT * self.window
        out = np.zeros((len(spec) + 1) * HOP, np.float32)
        out[:len(spec) * HOP] += frames[:, :HOP].reshape(-1)
        out[HOP:] += frames[:, HOP:].reshape(-1)
        return out[:len(spec) * HOP]

    def _features(self, spec):
        energy = 10 * np.log10(np.abs(spec) ** 2 @ self.erb + 1e-10)
        mean, erb = np.linspace(-60, -90, BANDS, dtype=np.float32), np.empty_like(energy)
        unit, low = np.linspace(0.001, 0.0001, DF_BINS, dtype=np.float32), np.empty((len(spec), DF_BINS), np.complex64)
        for t in range(len(spec)):
            mean = energy[t] * (1 - ALPHA) + mean * ALPHA
            erb[t] = (energy[t] - mean) / 40
            unit = np.abs(spec[t, :DF_BINS]) * (1 - ALPHA) + unit * ALPHA
            low[t] = spec[t, :DF_BINS] / np.sqrt(unit)
        return erb.astype(np.float32), np.stack([low.real, low.imag]).astype(np.float32)

    def __call__(self, x):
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


def _ffmpeg(x, af):
    r = subprocess.run(["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-", "-af", af,
                        "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"], input=x.astype(np.float32).tobytes(),
                       capture_output=True)
    if r.returncode != 0:
        raise RenderError(f"ffmpeg non è riuscito a pulire la voce:\n{r.stderr.decode(errors='replace')[-400:]}")
    y = np.frombuffer(r.stdout, np.float32)
    return np.pad(y, (0, max(0, len(x) - len(y))))[:len(x)]


def clean(x):
    """The clean voice of a mono 48 kHz float signal, as long as it and not moved in time."""
    global _filter
    if _filter is None:
        _filter = DeepFilter()
    x = _ffmpeg(np.asarray(x, np.float32), BEFORE)
    if not len(x):
        return x
    keep = 10 ** (-NOISE_FLOOR_DB / 20)
    y = _filter(x)
    return _ffmpeg(y + keep * (x - y), AFTER)
