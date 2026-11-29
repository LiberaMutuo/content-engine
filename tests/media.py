"""Synthetic media for tests: videos made by ffmpeg, never downloaded."""
import json
import re
import subprocess
from pathlib import Path


def _drawtext_escape(text):
    return text.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'").replace("%", "\\%")


def make_video(path, secs=3.0, size=(1920, 1080), color="0x2050a0", tone_hz=440, fps=30, silent=False,
               text=None, image=None, audio=None):
    """Write an mp4 of `secs` seconds: a solid colour (or `image`, fitted into `size`), a line of `text`
    (default: the frame number) and, unless `silent`, a sine tone of `tone_hz` (or the `audio` file)."""
    path = Path(path)
    w, h = size
    if image is not None:
        cmd = ["ffmpeg", "-loglevel", "error", "-y", "-loop", "1", "-framerate", str(fps), "-t", str(secs),
               "-i", str(image)]
        base = f"[0:v]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    else:
        cmd = ["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"color=c={color}:s={w}x{h}:r={fps}:d={secs}"]
        base = "[0:v]null"
    label = _drawtext_escape(text) if text is not None else "%{n}"
    vf = f"{base},drawtext=text='{label}':fontcolor=white:fontsize={h // 12}:x=(w-tw)/2:y=(h-th)/2[v]"
    if audio is not None:
        cmd += ["-i", str(audio)]
    elif not silent:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency={tone_hz}:sample_rate=48000:duration={secs}"]
    cmd += ["-filter_complex", vf, "-map", "[v]", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "ultrafast"]
    if audio is not None or not silent:
        cmd += ["-map", "1:a", "-c:a", "aac", "-af", "apad", "-t", str(secs)]
    cmd.append(str(path))
    subprocess.run(cmd, check=True)
    return path


def probe(path):
    """Duration, size and stream types of a media file."""
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                          "format=duration:stream=codec_type,width,height", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    data = json.loads(out)
    streams = data.get("streams", [])
    v = next((s for s in streams if s["codec_type"] == "video"), {})
    return {"duration": float(data["format"]["duration"]),
            "width": v.get("width"), "height": v.get("height"),
            "has_audio": any(s["codec_type"] == "audio" for s in streams)}


def loudness(path):
    """Integrated loudness (LUFS) and true peak (dBTP) of a file's audio, measured by ffmpeg ebur128."""
    err = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128=peak=true",
                          "-f", "null", "-"], capture_output=True, text=True).stderr
    summary = err[err.rfind("Summary:"):]
    integrated = float(re.search(r"I:\s+(-?[\d.]+) LUFS", summary).group(1))
    peak = float(re.search(r"Peak:\s+(-?[\d.]+) dBFS", summary).group(1))
    return integrated, peak


def make_game_video(path, secs=4.0, fps=30, size=(1280, 720), face=(0.0, 0.056, 0.15, 0.224), square=80,
                    square_x="(W-w)/2", audio=None, tone_hz=440, silent=False):
    """A stream-like video: blue game (0x2050a0) with a white `square` (x expression in t, centred by default),
    an orange webcam box (0xff8800) at `face` (fractions of the frame), and a tone or the `audio` file."""
    path = Path(path)
    w, h = size
    fx, fy, fw, fh = (round(v * s) for v, s in zip(face, (w, h, w, h)))
    cmd = ["ffmpeg", "-loglevel", "error", "-y",
           "-f", "lavfi", "-i", f"color=c=0x2050a0:s={w}x{h}:r={fps}:d={secs}",
           "-f", "lavfi", "-i", f"color=c=white:s={square}x{square}:r={fps}:d={secs}",
           "-f", "lavfi", "-i", f"color=c=0xff8800:s={fw}x{fh}:r={fps}:d={secs}"]
    if audio is not None:
        cmd += ["-i", str(audio)]
    elif not silent:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency={tone_hz}:sample_rate=48000:duration={secs}"]
    graph = (f"[0:v][1:v]overlay=x='{square_x}':y=(H-h)/2[g];[g][2:v]overlay={fx}:{fy},format=yuv420p[v]")
    cmd += ["-filter_complex", graph, "-map", "[v]", "-c:v", "libx264", "-preset", "ultrafast", "-r", str(fps)]
    if audio is not None or not silent:
        cmd += ["-map", "3:a", "-c:a", "aac", "-af", "apad", "-t", str(secs)]
    cmd.append(str(path))
    subprocess.run(cmd, check=True)
    return path


def frame(path, t):
    """The frame of `path` at `t` seconds as a numpy array (height x width x RGB)."""
    import numpy as np
    out = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{t:.3f}", "-i", str(path), "-frames:v", "1",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    info = probe(path)
    return np.frombuffer(out, np.uint8).reshape(info["height"], info["width"], 3)


def fps_of(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True).stdout.strip()
    num, den = out.split("/")
    return float(num) / float(den)


FIXTURES = Path(__file__).resolve().parent / "fixtures"


def make_speech(path, *parts):
    """A take made of pieces of the fixture voices and silences: a number is that many seconds of silence,
    (name, a, b) is the fixture `name` from a to b seconds (b None: to its end). Written at 48 kHz mono."""
    inputs, labels = [], []
    for k, part in enumerate(parts):
        if isinstance(part, (int, float)):
            inputs += ["-f", "lavfi", "-i", f"anullsrc=r=48000:cl=mono:d={part}"]
            labels.append(f"[{k}:a]aformat=sample_rates=48000:channel_layouts=mono[a{k}]")
        else:
            name, a, b = part
            inputs += ["-i", str(FIXTURES / name)]
            trim = f"atrim={a}" + (f":{b}" if b is not None else "")
            labels.append(f"[{k}:a]aresample=48000,aformat=channel_layouts=mono,{trim},asetpts=PTS-STARTPTS[a{k}]")
    graph = ";".join(labels) + ";" + "".join(f"[a{k}]" for k in range(len(parts))) + f"concat=n={len(parts)}:v=0:a=1"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *inputs, "-filter_complex", graph, str(path)], check=True)
    return Path(path)


def make_take(path, audio, size=(1080, 1920), color=None, fps=30):
    """A phone-like take: a moving test picture (or a solid `color`) as long as the `audio` file."""
    secs = float(json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                            "json", str(audio)], capture_output=True, text=True,
                                           check=True).stdout)["format"]["duration"])
    w, h = size
    picture = (f"color=c={color}:s={w}x{h}:r={fps}:d={secs}" if color
               else f"testsrc2=s={w}x{h}:r={fps}:d={secs},scroll=h=0.003")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", picture, "-i", str(audio),
                    "-map", "0:v", "-map", "1:a", "-t", f"{secs:.3f}", "-c:v", "libx264", "-preset", "ultrafast",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)], check=True)
    return Path(path)
