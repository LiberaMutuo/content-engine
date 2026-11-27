"""What is inside a video file: stream durations, read with ffprobe."""
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

from content_engine.errors import RenderError


@dataclass
class Streams:
    video: float | None     # seconds of video, None when there is no video track
    audio: float | None     # seconds of audio, None when there is no audio track

    @property
    def usable(self):
        """Seconds where both tracks exist (just video when there is no audio)."""
        return min(t for t in (self.video, self.audio) if t is not None)


def streams(path):
    """Video and audio durations, stream by stream (the container keeps only the longest)."""
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,duration",
                        "-of", "json", str(path)], capture_output=True, text=True)
    try:
        data = json.loads(r.stdout)
        container = float(data["format"]["duration"])
    except (json.JSONDecodeError, KeyError, ValueError):
        raise RenderError(f"non riesco a leggere {Path(path).name}: è un file audio o video valido?")

    def length(kind):
        found = [s for s in data.get("streams", []) if s.get("codec_type") == kind]
        if not found:
            return None
        try:
            return float(found[0]["duration"])
        except (KeyError, ValueError):      # mkv/webm: no per-stream duration
            return container

    return Streams(video=length("video"), audio=length("audio"))


def frame_size(path):
    """Width and height of the picture as it is shown (phone videos store a rotation: 90 and 270 swap them)."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height:stream_side_data=rotation:stream_tags=rotate", "-of", "json", str(path)],
                       capture_output=True, text=True)
    try:
        s = json.loads(r.stdout)["streams"][0]
        w, h = int(s["width"]), int(s["height"])
    except (json.JSONDecodeError, KeyError, IndexError, ValueError):
        raise RenderError(f"non riesco a leggere le dimensioni di {Path(path).name}")
    rotation = next((d.get("rotation") for d in s.get("side_data_list", []) if "rotation" in d),
                    (s.get("tags") or {}).get("rotate", 0))
    try:
        rotation = int(float(rotation))
    except (TypeError, ValueError):
        rotation = 0
    return (h, w) if abs(rotation) % 180 == 90 else (w, h)
