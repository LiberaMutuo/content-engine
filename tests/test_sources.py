"""Fonti: the file and YouTube adapters, with a fake yt-dlp that writes synthetic videos (no internet)."""
import json
import subprocess
from pathlib import Path

import pytest

from content_engine import sources
from content_engine.errors import SourceError
from tests.media import make_video, probe

LIGHT_SIZE, HD_SIZE = (320, 180), (1920, 1080)


class FakeYtDlp:
    """Records every call; writes a 60 s light copy (blue, 320x180) or an HD section (red, 1920x1080)
    as long as the requested section."""

    def __init__(self, error=None, duration=60.0):
        self.calls, self.error, self.duration = [], error, duration

    def __call__(self, args):
        self.calls.append(args)
        if self.error:
            return subprocess.CompletedProcess(args, 1, "", f"ERROR: [youtube] abc: {self.error}")
        out = Path(args[args.index("-o") + 1])
        if "--download-sections" in args:
            a, b = (float(x) for x in args[args.index("--download-sections") + 1].lstrip("*").split("-"))
            make_video(out, secs=b - a, size=HD_SIZE, color="red")
        else:
            make_video(out, secs=self.duration, size=LIGHT_SIZE, color="blue")
        return subprocess.CompletedProcess(args, 0, "", "")


@pytest.fixture
def fake(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    f = FakeYtDlp()
    monkeypatch.setattr(sources, "run_ytdlp", f)
    return f


@pytest.mark.parametrize("url", [
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "https://youtu.be/dQw4w9WgXcQ?t=42",
    "https://www.youtube.com/shorts/dQw4w9WgXcQ", "https://youtube.com/live/dQw4w9WgXcQ",
    "https://m.youtube.com/watch?feature=share&v=dQw4w9WgXcQ",
])
def test_every_youtube_link_form_points_to_the_same_video(fake, url):
    s = sources.open_source(url, Path.cwd())
    assert s.ref == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


def test_a_link_that_is_not_youtube_is_refused(fake):
    with pytest.raises(SourceError, match="link"):
        sources.open_source("https://vimeo.com/12345", Path.cwd())


def test_the_light_copy_is_downloaded_once_and_reused(fake):
    s = sources.open_source("https://youtu.be/dQw4w9WgXcQ", Path.cwd())
    p = probe(s.path)
    assert (p["width"], p["height"]) == LIGHT_SIZE
    sources.open_source("https://youtu.be/dQw4w9WgXcQ", Path.cwd()).path
    assert len(fake.calls) == 1


def test_hd_takes_only_the_requested_seconds_with_a_margin(fake):
    s = sources.open_source("https://youtu.be/dQw4w9WgXcQ", Path.cwd(), margin=3.0)
    path, offset = s.clip_input(20.0, 30.0)
    args = fake.calls[-1]
    assert args[args.index("--download-sections") + 1] == "*17.00-33.00"
    assert "--force-keyframes-at-cuts" in args
    assert offset == 17.0
    p = probe(path)
    assert (p["width"], p["height"]) == HD_SIZE and abs(p["duration"] - 16.0) < 0.1


def test_the_margin_never_goes_before_the_start(fake):
    s = sources.open_source("https://youtu.be/dQw4w9WgXcQ", Path.cwd(), margin=3.0)
    _, offset = s.clip_input(1.0, 5.0)
    assert offset == 0.0
    assert fake.calls[-1][fake.calls[-1].index("--download-sections") + 1] == "*0.00-8.00"


def test_the_same_hd_seconds_are_not_downloaded_twice(fake):
    s = sources.open_source("https://youtu.be/dQw4w9WgXcQ", Path.cwd())
    s.clip_input(20.0, 30.0)
    s.clip_input(20.0, 30.0)
    assert sum("--download-sections" in c for c in fake.calls) == 1


@pytest.mark.parametrize("error, words", [
    ("Private video. Sign in if you've been granted access", "privato"),
    ("Video unavailable. This video has been removed by the uploader", "disponibile"),
    ("Sign in to confirm you’re not a bot. This helps protect our community.", "blocca"),
    ("Sign in to confirm your age. This video may be inappropriate for some users.", "età"),
    ("Something else went wrong", "youtube"),
])
def test_youtube_errors_are_explained_in_plain_italian(monkeypatch, tmp_path, error, words):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sources, "run_ytdlp", FakeYtDlp(error=error))
    with pytest.raises(SourceError) as e:
        sources.open_source("https://youtu.be/dQw4w9WgXcQ", Path.cwd()).path
    assert words in str(e.value).lower()
    assert "file" in str(e.value).lower()      # always says the way out: pass the video as a file


def test_a_file_source_is_its_own_hd(tmp_path):
    make_video(tmp_path / "v.mp4", secs=3.0)
    s = sources.open_source("v.mp4", tmp_path)
    assert s.ref == str((tmp_path / "v.mp4").resolve())
    assert s.clip_input(1.0, 2.0) == ((tmp_path / "v.mp4").resolve(), 0.0)


def test_a_youtube_recipe_renders_from_the_hd_seconds(fake, tmp_path):
    from content_engine.recipe import load_recipe
    from content_engine.render import render
    (tmp_path / "parole.json").write_text(json.dumps({"language": "it", "words": [[21.0, 21.5, "ciao"]]}))
    (tmp_path / "r.json").write_text(json.dumps({
        "id": "yt", "source": "https://youtu.be/dQw4w9WgXcQ", "rights": "cliente", "transcript": "parole.json",
        "segments": [[40.0, 41.0], [20.0, 25.0]]}))
    clip = render(load_recipe(tmp_path / "r.json")).clip
    assert abs(probe(clip)["duration"] - 6.0) < 0.1
    # the picture comes from the red HD sections, not from the blue light copy
    rgb = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", "3", "-i", str(clip), "-frames:v", "1",
                          "-vf", "crop=10:10:20:1800,scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True).stdout
    assert rgb[0] > 150 and rgb[2] < 100
    assert sum("--download-sections" in c for c in fake.calls) == 2


def test_the_shortlist_of_a_youtube_link_uses_the_light_copy_and_keeps_the_link(fake, tmp_path, monkeypatch):
    from content_engine import shortlist as sl
    monkeypatch.setattr(sl, "transcript_for", lambda src, language=None: {
        "language": "it", "language_probability": 0.99, "model": "fake", "key": {"forced_language": None},
        "words": [[t, t + 0.3, "parola"] for t in [x * 0.5 for x in range(100)]]})
    s = sources.open_source("https://youtu.be/dQw4w9WgXcQ", Path.cwd())
    result = sl.make_shortlist(s, "yt", "cliente")
    data = json.loads((tmp_path / "work" / "yt" / "shortlist.json").read_text())
    assert data["source"] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert result.candidates >= 1
    assert not any("--download-sections" in c for c in fake.calls)
