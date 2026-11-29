"""Our own sound effects: synthesized here with numpy, never taken from others (no rights to clear).
Ported from wastedclips-studio (studio_assets.py: boom, riser, pop, ding, whoosh; library.py: trim, peak, hit).
Each sound is written once to assets/sfx/ (not in the repository: it is rebuilt the same, bit for bit)."""
import os
import uuid
import wave
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

SR = 48000
VERSION = 1                    # bump when a sound changes: the files are rebuilt
FOLDER = Path(__file__).resolve().parents[1] / "assets" / "sfx"
# slot -> (sound, volume). The Studio's packs, with the whoosh lower than every other sound of its pack in
# perceived loudness (its loudest 400 ms, K-weighted), not only in peak: noise sounds louder than a tone at the
# same peak, so the short pop goes up to full volume and the whoosh down from the Studio's 0.38 and 0.25.
PACKS = {
    "none": {},
    "light": {"punch": ("whoosh", 0.30)},
    "meme": {"hook": ("pop", 1.0), "punch": ("whoosh", 0.30), "payoff": ("boom", 0.85), "cta": ("ding", 0.45)},
    "cinematic": {"punch": ("whoosh", 0.22), "riser": ("riser", 0.50), "payoff": ("boom", 0.75)},
}
CARD_WHOOSH = 0.30
NAMES = ("whoosh", "pop", "boom", "ding", "riser")


@dataclass(frozen=True)
class Sound:
    name: str
    at: float          # Clip second where the file starts
    volume: float


# --- synthesis (studio_assets.py) ------------------------------------------------------------------------------------
def _lowpass(x, cutoff):
    spectrum = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    return np.fft.irfft(spectrum / (1 + (f / cutoff) ** 4), len(x))


def _highpass(x, cutoff):
    spectrum = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    return np.fft.irfft(spectrum * (1 - 1 / (1 + (f / max(cutoff, 1)) ** 4)), len(x))


def _t(sec):
    return np.arange(int(SR * sec)) / SR


def _boom(rng):
    t = _t(1.1)
    f = 38 + 62 * np.exp(-t * 7)                       # 100 Hz falling to 38 Hz
    sub = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 3.2)
    body = _lowpass(rng.standard_normal(len(t)), 260) * np.exp(-t * 9) * 0.9
    click = _highpass(rng.standard_normal(len(t)), 2500) * np.exp(-t * 180) * 0.6
    return np.tanh(1.1 * (sub + body + click)), 0.0


def _riser(rng, sec=1.4):
    t = _t(sec)
    noise = rng.standard_normal(len(t))
    out, segs = np.zeros(len(t)), 28
    for i in range(segs):                               # a band climbing from 400 Hz to 6 kHz
        a, b = len(t) * i // segs, len(t) * (i + 1) // segs
        fc = 400 * (15 ** (i / (segs - 1)))
        out[a:b] = _highpass(_lowpass(noise, fc * 1.6), fc * 0.6)[a:b]
    tone = np.sin(2 * np.pi * np.cumsum(220 * 2 ** (t / sec * 2.2)) / SR) * 0.25
    env = (t / sec) ** 2.2
    env[-int(SR * 0.02):] *= np.linspace(1, 0, int(SR * 0.02))
    return (out + tone) * env, 0.5


def _pop(rng):
    t = _t(0.12)
    f = 500 + 900 * np.exp(-t * 60)
    tone = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 45)
    click = _highpass(rng.standard_normal(len(t)), 3000) * np.exp(-t * 400) * 0.3
    return tone + click, 0.0


def _ding(rng):
    t = _t(1.3)
    f0 = 1318.5
    out = (np.sin(2 * np.pi * f0 * t) * np.exp(-t * 3.5) + 0.5 * np.sin(2 * np.pi * f0 * 2.76 * t) * np.exp(-t * 6)
           + 0.25 * np.sin(2 * np.pi * f0 * 5.4 * t) * np.exp(-t * 10))
    out[: int(SR * 0.003)] *= np.linspace(0, 1, int(SR * 0.003))
    return out, 0.3


def _whoosh(rng):
    t = _t(0.55)
    noise = rng.standard_normal(len(t))
    out, segs = np.zeros(len(t)), 20
    for i in range(segs):                               # a band sweeping up, then down
        a, b = len(t) * i // segs, len(t) * (i + 1) // segs
        fc = 500 + 3500 * np.sin(np.pi * i / (segs - 1))
        out[a:b] = _highpass(_lowpass(noise, fc * 1.5), fc * 0.5)[a:b]
    return out * np.sin(np.pi * t / t[-1]) ** 1.5, 0.6


SYNTH = {"boom": _boom, "riser": _riser, "pop": _pop, "ding": _ding, "whoosh": _whoosh}


def _render(name):
    """The sound as 48 kHz stereo int16: leading silence trimmed, peak at -1 dBFS (library.py)."""
    seed = sum(ord(c) for c in name) * 79 + VERSION
    mono, width = SYNTH[name](np.random.default_rng(seed))
    loud = np.nonzero(np.abs(mono) > np.abs(mono).max() * 10 ** (-50 / 20))[0]
    mono = mono[loud[0]:] if len(loud) else mono
    mono = mono / (np.abs(mono).max() + 1e-12) * 10 ** (-1 / 20)
    if width:                                           # a little stereo: the right side 12 ms late
        d = int(SR * 0.012)
        right = (1 - width) * mono + width * np.concatenate([np.zeros(d), mono[:-d]])
    else:
        right = mono
    return (np.stack([mono, right], 1) * 32767).astype(np.int16)


def sound_file(name, folder=None):
    """The WAV file of one of our sounds, made the first time it is asked for."""
    folder = Path(folder) if folder else FOLDER
    path = folder / f"{name}.v{VERSION}.wav"
    if not path.is_file():
        folder.mkdir(parents=True, exist_ok=True)
        part = path.with_name(f"{path.stem}.{os.getpid()}-{uuid.uuid4().hex[:8]}.part")
        with wave.open(str(part), "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(_render(name).tobytes())
        part.replace(path)
    return path


@lru_cache(maxsize=None)
def _shape(name):
    data = _render(name)[:, 0].astype(np.float64)
    win = SR // 100
    n = max(1, len(data) // win)
    rms = np.sqrt((data[: n * win].reshape(n, win) ** 2).mean(1))
    return len(data) / SR, float(np.argmax(rms) * win / SR)


def length(name):
    return _shape(name)[0]


def hit(name):
    """Seconds from the start of the file to its loudest 10 ms: the moment that lands on the beat."""
    return _shape(name)[1]


def _place(name, target, volume):
    return Sound(name, max(0.0, target - hit(name)), volume)


def pack_events(pack, punches, payoffs, end_cue):
    """The sounds of a pack, each hitting its moment (Clip seconds): the hook at the start, a punch-in when it
    begins, the payoff, the final question or CTA (`end_cue`). A riser that would start before 0 is left out."""
    targets = {"hook": [0.05], "punch": [a for a, _ in punches], "payoff": list(payoffs), "riser": list(payoffs),
               "cta": [end_cue] if end_cue is not None else []}
    out = []
    for slot, (name, volume) in PACKS[pack].items():
        for t in targets[slot]:
            if slot == "riser" and t - hit(name) < 0:
                continue
            out.append(_place(name, t, volume))
    return out


def card_sounds(cards):
    """A whoosh on every time-skip card, landing just after the card appears (as in the Studio, whatever the pack)."""
    return [_place("whoosh", c["at"] + 0.05, CARD_WHOOSH) for c in cards]
