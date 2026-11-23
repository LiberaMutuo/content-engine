"""Synthetic media for tests: videos made by ffmpeg, never downloaded."""
import json
import subprocess
from pathlib import Path


def make_video(path, secs=3.0, size=(1920, 1080), color="0x2050a0", tone_hz=440, fps=30, silent=False):
    """Write an mp4 of a solid colour with a moving counter and (unless silent) a sine tone."""
    path = Path(path)
    w, h = size
    video = (f"color=c={color}:s={w}x{h}:r={fps}:d={secs},"
             f"drawtext=text='%{{n}}':fontcolor=white:fontsize={h // 6}:x=(w-tw)/2:y=(h-th)/2")
    cmd = ["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", video]
    if not silent:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency={tone_hz}:sample_rate=48000:duration={secs}"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "ultrafast"]
    if not silent:
        cmd += ["-c:a", "aac", "-shortest"]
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
