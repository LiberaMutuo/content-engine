"""Il confronto dell'ADR 0010, da rifare quando cambia la catena della voce pulita:
    python3 tools/confronto_voce.py
La voce della fixture (espeak, italiano) con 1 s di stanza prima e dopo, tre rumori sintetici (gli stessi di
tests/test_voice.py) a 10 dB e a 3 dB di rapporto voce/rumore. Per ogni opzione:
- stanza giù: di quanto scende la stanza delle pause rispetto alla voce (dB; più è, meglio è);
- voce: somiglianza con la voce pulita nei tratti parlati (correlazione, da 0 a 1);
- cpu: secondi (tempo reale, ffmpeg compreso) per secondo di audio, su questa macchina.
afftdn riceve il suo risultato migliore su una griglia di impostazioni (nr, nf), per essere giusti con lui."""
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from content_engine import voice                       # noqa: E402
from content_engine.audio import SPEECH_MODEL           # noqa: E402
from tests.test_voice import NOISES, load, rms_db      # noqa: E402

SR = voice.SR
speech = load(ROOT / "tests" / "fixtures" / "speech_it.opus")
clean = np.concatenate([np.zeros(SR, np.float32), speech, np.zeros(SR, np.float32)])
clean *= 0.25 / np.abs(clean).max()
pauses = np.zeros(len(clean), bool)
pauses[:int(0.85 * SR)] = pauses[-int(0.85 * SR):] = True
talking = ~pauses & (np.abs(clean) > 0.01)
model = str(SPEECH_MODEL).replace(":", "\\:")
deepfilter = voice.DeepFilter()


def room(x):
    return rms_db(x[talking]) - rms_db(x[pauses])


def aligned(y, most=2400):
    """y moved back by the delay its filter added (afftdn 25 ms, arnndn 10 ms), to compare it with the voice."""
    seg = slice(SR, 4 * SR)
    ref = clean[seg]
    lag = max(range(0, most + 1, 4), key=lambda k: float(np.dot(ref, y[SR + k:4 * SR + k])))
    return np.concatenate([y[lag:], np.zeros(lag, np.float32)])


def only_deepfilter(x):
    return deepfilter(voice._level(voice._ffmpeg(x, voice.BEFORE)))


OPTIONS = {
    "RNNoise sh (arnndn)": lambda x: voice._ffmpeg(x, f"{voice.BEFORE},arnndn=m={model}"),
    "DeepFilterNet3 da solo": only_deepfilter,
    "catena voce pulita": voice.clean,
}
AFFTDN = [(nr, nf) for nr in (12, 20, 30, 40) for nf in (-20, -25, -30, -35, -40, -50)]

rows = []
for snr in (10, 3):
    for kind, make in NOISES.items():
        noise = make(len(clean))
        noise *= 10 ** ((rms_db(clean[talking]) - snr - rms_db(noise)) / 20)
        x = clean + noise
        results = {}
        best = None
        for nr, nf in AFFTDN:
            t0 = time.perf_counter()
            y = voice._ffmpeg(x, f"{voice.BEFORE},afftdn=nr={nr}:nf={nf}:tn=1")
            secs = time.perf_counter() - t0
            gain = room(y) - room(x)
            if best is None or gain > best[0]:
                best = (gain, y, secs, f"nr {nr}, nf {nf}")
        results[f"afftdn (migliore: {best[3]})"] = best[:3]
        for name, fn in OPTIONS.items():
            t0 = time.perf_counter()
            y = fn(x)
            results[name] = (room(y) - room(x), y, time.perf_counter() - t0)
        for name, (gain, y, secs) in results.items():
            corr = np.corrcoef(aligned(y)[talking], clean[talking])[0, 1]
            rows.append((snr, kind, name, gain, corr, secs / (len(x) / SR)))

print("| rapporto | rumore | opzione | stanza giù | voce | cpu |")
print("|---|---|---|---|---|---|")
for snr, kind, name, gain, corr, cpu in rows:
    print(f"| {snr} dB | {kind} | {name} | {gain:.0f} dB | {corr:.2f} | {cpu:.3f} |")
