"""From a Ricetta to a Clip: cut the Segmenti, crop to 9:16, burn captions and hook, level the audio.
Audio levelling ported from wastedclips-studio (studio.py: level_fix)."""
import json
import re
import subprocess
from pathlib import Path

from content_engine.captions import H, W, clip_words, write_ass
from content_engine.recipe import RecipeError
from content_engine.transcript import load_transcript, transcript_for

TARGET_LUFS = -14.0
LUFS_TOLERANCE = 0.7
MAX_TRUE_PEAK = -1.0
FPS = 30


class RenderError(RuntimeError):
    """ffmpeg failed; the message is meant for Bogdan."""


def _run(cmd, cwd=None):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        tail = "\n".join(r.stderr.strip().splitlines()[-6:])
        raise RenderError(f"ffmpeg non è riuscito a montare la clip:\n{tail}")
    return r


def probe(path):
    out = _run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json",
                str(path)]).stdout
    data = json.loads(out)
    return float(data["format"]["duration"]), any(s["codec_type"] == "audio" for s in data.get("streams", []))


def measure(path):
    """Integrated loudness (LUFS) and true peak (dBTP) of `path`."""
    err = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128=peak=true",
                          "-f", "null", "-"], capture_output=True, text=True).stderr
    summary = err[err.rfind("Summary:"):]
    i = re.search(r"I:\s+(-?[\d.]+) LUFS", summary)
    p = re.search(r"Peak:\s+(-?[\d.]+) dBFS", summary)
    return (float(i.group(1)) if i else None), (float(p.group(1)) if p else None)


def _level_ok(lufs, peak):
    return abs(lufs - TARGET_LUFS) <= LUFS_TOLERANCE and peak is not None and peak < MAX_TRUE_PEAK - 0.1


def level(path, max_tries=6):
    """Bring the Clip to -14 LUFS with the true peak under -1 dBTP, video copied untouched.
    Every try starts again from the original audio: the gain grows by what the limiter took away, and the
    limiter ceiling drops when AAC overshoot pushes the true peak over the limit. Speech has high peaks,
    so a single gain + limiter pass loses loudness."""
    lufs, peak = measure(path)
    if lufs is None or _level_ok(lufs, peak):
        return lufs, peak
    original = path.with_suffix(".orig.mp4")
    path.replace(original)
    gain, ceiling_db = TARGET_LUFS - lufs, -1.5
    best = None
    try:
        for _ in range(max_tries):
            tmp = path.with_suffix(".lvl.mp4")
            # 4x oversampling lets the limiter see the peaks between samples (true peak)
            _run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(original), "-c:v", "copy", "-af",
                  f"volume={gain:.2f}dB,aresample=192000,"
                  f"alimiter=limit={10 ** (ceiling_db / 20):.4f}:attack=1:release=50:level=false,aresample=48000",
                  "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-movflags", "+faststart", str(tmp)])
            lufs, peak = measure(tmp)
            score = abs(lufs - TARGET_LUFS) + max(0.0, peak - MAX_TRUE_PEAK + 0.1) * 2
            if best is None or score < best[0]:
                tmp.replace(path)
                best = (score, lufs, peak)
            if _level_ok(lufs, peak):
                break
            if peak >= MAX_TRUE_PEAK - 0.1:
                ceiling_db -= 0.5
            gain += TARGET_LUFS - lufs
    finally:
        tmp = path.with_suffix(".lvl.mp4")
        tmp.unlink(missing_ok=True)
        if path.exists():
            original.unlink(missing_ok=True)
        else:
            original.replace(path)
    return best[1], best[2]


def _filtergraph(segments, has_audio):
    parts, labels = [], []
    for i, (a, b) in enumerate(segments):
        parts.append(f"[0:v]trim=start={a}:end={b},setpts=PTS-STARTPTS[v{i}]")
        labels.append(f"[v{i}]")
        if has_audio:
            parts.append(f"[0:a]atrim=start={a}:end={b},asetpts=PTS-STARTPTS[a{i}]")
            labels.append(f"[a{i}]")
    n = len(segments)
    parts.append("".join(labels) + f"concat=n={n}:v=1:a={1 if has_audio else 0}" + ("[vc][ac]" if has_audio else "[vc]"))
    parts.append(f"[vc]crop=w='min(iw,ih*9/16)':h='min(ih,iw*16/9)',scale={W}:{H},setsar=1,fps={FPS},"
                 "ass=clip.ass[vout]")
    if has_audio:
        parts.append(f"[ac]aresample=48000,loudnorm=I={TARGET_LUFS}:TP=-1.5:LRA=11,aresample=48000[aout]")
    return ";".join(parts)


def render(recipe, out_root="out", work_root="work"):
    """Render `recipe` to out/<id>/<id>.mp4 (plus the .ass used for captions and hook). Returns the Clip path."""
    duration, has_audio = probe(recipe.source)
    for a, b in recipe.segments:
        if b > duration + 0.05:
            raise RecipeError(f"segmento [{a}, {b}] oltre la fine del sorgente ({duration:.2f} s)")

    if recipe.words:
        transcript = load_transcript(recipe.words)
    elif has_audio:
        transcript = transcript_for(recipe.source, Path(work_root) / recipe.id / "transcript.json", recipe.language)
    else:
        transcript = {"language": None, "words": []}

    out_dir = Path(out_root) / recipe.id
    out_dir.mkdir(parents=True, exist_ok=True)
    clip = (out_dir / f"{recipe.id}.mp4").resolve()
    write_ass(out_dir / f"{recipe.id}.ass", clip_words(transcript["words"], recipe.segments), recipe.hook,
              recipe.duration)
    # libass reads the subtitle file relative to ffmpeg's working directory: a fixed name avoids escaping paths
    (out_dir / "clip.ass").write_text((out_dir / f"{recipe.id}.ass").read_text(encoding="utf-8"), encoding="utf-8")

    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(recipe.source)]
    if not has_audio:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
    cmd += ["-filter_complex", _filtergraph(recipe.segments, has_audio), "-map", "[vout]",
            "-map", "[aout]" if has_audio else "1:a", "-t", f"{recipe.duration:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-movflags", "+faststart", str(clip)]
    try:
        _run(cmd, cwd=out_dir)
    finally:
        (out_dir / "clip.ass").unlink(missing_ok=True)
    if has_audio:
        level(clip)
    return clip
