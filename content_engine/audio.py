"""The Clip's sound before levelling: the Segmenti joined (sped up where asked), the voice in front, our own
effects on a bus that ducks under the voice, the stream lowered under time-skip cards. Written as a float WAV;
render.level() brings it to -14 LUFS. Adapted from wastedclips-studio (studio.py: audio chain)."""
import subprocess
from pathlib import Path

import numpy as np

from content_engine import sfx, voice as voice_chain
from content_engine.errors import RenderError

SPEECH_MODEL = Path(__file__).resolve().parents[1] / "assets" / "models" / "speech.rnnn"
CARD_LEVEL = 0.06        # the stream under a time-skip card
DUCK = "sidechaincompress=threshold=0.05:ratio=5:attack=8:release=250"
# what the effects listen to before ducking: the voice alone (the speech model with nothing of the rest), so a
# loud game does not bury a payoff, only someone talking does
VOICE_KEY = "highpass=f=90,arnndn=m='{model}':mix=1,speechnorm=e=6:r=0.0005:l=1"   # levelled: a quiet mic counts
VOICE = ("highpass=f=90,arnndn=m='{model}':mix=0.75,equalizer=f=3000:t=q:w=1.2:g=3,equalizer=f=250:t=q:w=1:g=-2,"
         "acompressor=threshold=0.05:ratio=4:attack=5:release=150:makeup=2,speechnorm=e=6:r=0.0005:l=1")
STEREO = "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"


def _join(inputs, timeline):
    """ffmpeg inputs and filter parts that join the Segmenti (sped up where asked) into [joined]."""
    cmd, parts = [], []
    for (part, offset, a, b), piece in zip(inputs, timeline.pieces):
        cmd += ["-ss", f"{a - offset:.3f}", "-to", f"{b - offset:.3f}", "-i", str(part)]
    for i, piece in enumerate(timeline.pieces):
        tempo = f",atempo={piece.speed:.4f}" if piece.speed != 1.0 else ""
        parts.append(f"[{i}:a]{STEREO},asetpts=PTS-STARTPTS{tempo}[p{i}]")
    n = len(timeline.pieces)
    parts.append("".join(f"[p{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1[joined]")
    return cmd, parts


def _tail(stderr, code):
    """The last lines of an ffmpeg error, for the message."""
    return "\n".join(stderr.strip().splitlines()[-6:]) or f"codice {code}"


def _clean_voice_file(inputs, timeline, path):
    """Write to `path` the joined Segmenti with the clean voice (content_engine.voice), as a float WAV."""
    cmd, parts = _join(inputs, timeline)
    r = subprocess.run(["ffmpeg", "-loglevel", "error", *cmd, "-filter_complex", ";".join(parts), "-map", "[joined]",
                        "-ac", "1", "-ar", str(voice_chain.SR), "-f", "f32le", "-"], capture_output=True)
    if r.returncode != 0:
        raise RenderError("ffmpeg non è riuscito a unire l'audio dei segmenti:\n"
                          + _tail(r.stderr.decode(errors="replace"), r.returncode))
    samples = voice_chain.clean(np.frombuffer(r.stdout, np.float32))
    w = subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "f32le", "-ar", str(voice_chain.SR), "-ac", "1",
                        "-i", "-", "-c:a", "pcm_f32le", str(path)], input=samples.tobytes(), capture_output=True)
    if w.returncode != 0:
        raise RenderError("non riesco a scrivere la voce pulita:\n" + _tail(w.stderr.decode(errors="replace"),
                                                                           w.returncode))
    return path


def mix(inputs, timeline, out, sounds=(), cards=(), voice_focus=True, game_bed=0.4, has_audio=True, voice="focus"):
    """Write the sound of the Clip to `out` (WAV, 32-bit float, 48 kHz stereo), exactly timeline.duration long.
    `inputs` are the render inputs `(file, offset, a, b)`, one per Segmento of `timeline`; `sounds` are
    sfx.Sound in Clip seconds; `cards` are time-skip cards {"at", "dur"} in Clip seconds. `voice`: "focus" (the
    voice in front of the rest, `voice_focus`) or "clean" (only the clean voice: docs/adr/0010)."""
    clean = voice == "clean" and has_audio
    voice_file = Path(out).with_name(Path(out).stem + ".voce.wav")
    try:
        return _graph(inputs, timeline, out, sounds, cards, voice_focus, game_bed, has_audio,
                      _clean_voice_file(inputs, timeline, voice_file) if clean else None)
    finally:
        voice_file.unlink(missing_ok=True)


def _graph(inputs, timeline, out, sounds, cards, voice_focus, game_bed, has_audio, voice_file):
    """mix(), once the clean voice (if asked) is in `voice_file`."""
    duration = timeline.duration
    cmd, parts = ["ffmpeg", "-y", "-loglevel", "error"], []
    clean = voice_file is not None
    if clean:
        cmd += ["-i", str(voice_file)]
        n = 1
        parts.append(f"[0:a]{STEREO}[joined]")
    elif has_audio:
        joined, parts = _join(inputs, timeline)
        cmd += joined
        n = len(timeline.pieces)
    else:
        cmd += ["-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={duration:.3f}"]
        n = 1
        parts.append(f"[0:a]{STEREO}[joined]")
    last = "[joined]"
    if cards:
        cond = "+".join(f"between(t,{c['at']:.3f},{c['at'] + c['dur']:.3f})" for c in cards)
        parts.append(f"{last}volume='if({cond},{CARD_LEVEL},1)':eval=frame[muted]")
        last = "[muted]"
    model = str(SPEECH_MODEL).replace("\\", "/").replace(":", "\\:")
    if sounds:
        parts.append(f"{last}asplit=2[stream][heard];[heard]{VOICE_KEY.format(model=model)}[key]")
        last = "[stream]"
    if voice_focus and has_audio and not clean:
        parts.append(f"{last}asplit=2[vx][bed];[vx]{VOICE.format(model=model)}[voice];[bed]volume={game_bed}[bedl];"
                     "[voice][bedl]amix=inputs=2:normalize=0:duration=first[front]")
        last = "[front]"
    if sounds:
        parts.append(f"{last}anull[main]")
        labels = []
        for k, s in enumerate(sounds):
            cmd += ["-i", str(sfx.sound_file(s.name))]
            ms = int(round(s.at * 1000))
            parts.append(f"[{n + k}:a]{STEREO},adelay={ms}|{ms},volume={s.volume:.3f}[s{k}]")
            labels.append(f"[s{k}]")
        bus = "".join(labels) + (f"amix=inputs={len(labels)}:normalize=0:duration=longest" if len(labels) > 1
                                 else "anull")
        parts.append(f"{bus}[bus];[bus][key]{DUCK}[ducked];[main][ducked]amix=inputs=2:normalize=0:duration=first[fx]")
        last = "[fx]"
    parts.append(f"{last}apad=whole_dur={duration:.4f},atrim=0:{duration:.4f}[aout]")
    cmd += ["-filter_complex", ";".join(parts), "-map", "[aout]", "-c:a", "pcm_f32le", "-ar", "48000", str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RenderError("ffmpeg non è riuscito a mixare l'audio:\n" + _tail(r.stderr, r.returncode))
    return out
