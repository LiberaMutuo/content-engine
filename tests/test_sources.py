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
    """Records every call; answers metadata (-J) with the duration; writes a light copy (blue, 320x180) or an
    HD section (red, 1920x1080) as long as the requested section, cut at `hd_end` if the HD stream is shorter.
    With `timecode`, HD sections are 640x360 and their red level shows the Sorgente second (25 x (s mod 10))."""

    def __init__(self, error=None, duration=60.0, hd_end=None, timecode=False, stdout="", delay=0.0,
                 playlist="https://cdn.test/video/index.m3u8", archives=()):
        self.calls, self.error, self.duration = [], error, duration
        self.hd_end, self.timecode, self.stdout, self.delay = hd_end, timecode, stdout, delay
        self.playlist, self.archives = playlist, archives

    def __call__(self, args, timeout=None):
        import time
        self.calls.append(args)
        if self.error:
            return subprocess.CompletedProcess(args, 1, "", f"ERROR: [youtube] abc: {self.error}")
        if "--flat-playlist" in args:          # a Twitch channel's whole lives
            return subprocess.CompletedProcess(args, 0, json.dumps(
                {"entries": [{"id": f"v{a}", "url": f"https://www.twitch.tv/videos/{a}"} for a in self.archives]}), "")
        if "-J" in args:
            return subprocess.CompletedProcess(args, 0, json.dumps(
                {"duration": self.duration, "uploader_id": "brettliftsxp"}), "")
        if "-g" in args:
            return subprocess.CompletedProcess(args, 0, self.playlist + "\n", "")
        if self.stdout:
            return subprocess.CompletedProcess(args, 0, self.stdout, "")
        out = Path(args[args.index("-o") + 1])
        if "--download-sections" in args:
            a, b = (float(x) for x in args[args.index("--download-sections") + 1].lstrip("*").split("-"))
            b = min(b, self.hd_end or b)
            if self.timecode:
                subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                                f"color=c=black:s=640x360:r=30:d={b - a}", "-f", "lavfi", "-i",
                                f"sine=frequency=440:duration={b - a}", "-vf",
                                f"geq=r='25*mod(floor(T+{a}),10)':g='0':b='0'", "-c:v", "libx264", "-preset",
                                "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out)], check=True)
            else:
                make_video(out, secs=b - a, size=HD_SIZE, color="red")
        else:
            make_video(out, secs=self.duration, size=LIGHT_SIZE, color="blue")
        time.sleep(self.delay)
        return subprocess.CompletedProcess(args, 0, "", "")


def light_calls(fake):
    return [c for c in fake.calls if "--download-sections" not in c and "-J" not in c and "-g" not in c]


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
    assert len(light_calls(fake)) == 1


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
    assert not light_calls(fake)           # with a Trascrizione in the recipe, no light copy is needed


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



@pytest.mark.parametrize("url", [
    "https://www.YouTube.com/watch?v=dQw4w9WgXcQ", "HTTPS://YOUTU.BE/dQw4w9WgXcQ",
    "https://music.youtube.com/watch?v=dQw4w9WgXcQ&feature=share", "youtu.be/dQw4w9WgXcQ",
    "www.youtube.com/watch?v=dQw4w9WgXcQ", "  https://youtu.be/dQw4w9WgXcQ  ",
])
def test_more_link_forms_are_understood(fake, url):
    assert sources.open_source(url, Path.cwd()).ref == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


def test_an_id_longer_than_eleven_characters_is_not_cut_to_another_video(fake):
    with pytest.raises(SourceError):
        sources.open_source("https://youtu.be/dQw4w9WgXcQ123", Path.cwd())


def test_a_playlist_link_says_to_pass_a_single_video(fake):
    with pytest.raises(SourceError, match="playlist"):
        sources.open_source("https://www.youtube.com/playlist?list=PL1234567890", Path.cwd())


@pytest.mark.parametrize("margin", [-3.0, float("nan"), 1e9])
def test_an_absurd_margin_is_refused(fake, margin):
    with pytest.raises(SourceError, match="margine"):
        sources.open_source("https://youtu.be/dQw4w9WgXcQ", Path.cwd(), margin=margin)


def test_a_small_trim_reuses_the_hd_seconds_already_downloaded(fake):
    s = sources.open_source("https://youtu.be/dQw4w9WgXcQ", Path.cwd())
    s.clip_input(20.0, 30.0)
    path, offset = s.clip_input(20.5, 29.0)
    assert sum("--download-sections" in c for c in fake.calls) == 1
    assert offset == 18.0


def test_nearby_segments_are_fetched_in_one_download(fake):
    s = sources.open_source("https://youtu.be/dQw4w9WgXcQ", Path.cwd())
    s.prepare([[20.0, 22.0], [23.0, 25.0], [26.5, 28.0], [50.0, 52.0]])
    assert sum("--download-sections" in c for c in fake.calls) == 2
    s.clip_input(23.0, 25.0)
    assert sum("--download-sections" in c for c in fake.calls) == 2


def test_two_downloads_of_the_same_video_at_once_both_succeed(monkeypatch, tmp_path):
    import threading
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sources, "run_ytdlp", FakeYtDlp(delay=0.5))
    errors = []

    def fetch():
        try:
            sources.open_source("https://youtu.be/dQw4w9WgXcQ", Path.cwd()).path
        except Exception as e:          # noqa: BLE001 - the test reports any failure
            errors.append(e)
    threads = [threading.Thread(target=fetch) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors


@pytest.mark.parametrize("kwargs, words", [
    ({"error": "Video unavailable. This content isn't available, try again later."}, "più tardi"),
    ({"stdout": "[download] Live stream does not pass filter (!is_live), skipping .."}, "live"),
])
def test_rate_limits_and_lives_still_on_air_are_explained(monkeypatch, tmp_path, kwargs, words):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sources, "run_ytdlp", FakeYtDlp(**kwargs))
    with pytest.raises(SourceError) as e:
        sources.open_source("https://youtu.be/dQw4w9WgXcQ", Path.cwd()).path
    assert words in str(e.value).lower()


def test_a_download_that_never_ends_is_stopped_with_a_message(monkeypatch, tmp_path):
    def hang(args, timeout=None):
        raise subprocess.TimeoutExpired(args, timeout)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sources, "run_ytdlp", hang)
    with pytest.raises(SourceError, match="troppo"):
        sources.open_source("https://youtu.be/dQw4w9WgXcQ", Path.cwd()).path


def test_render_refuses_a_segment_the_hd_video_does_not_reach(monkeypatch, tmp_path):
    from content_engine.errors import EngineError
    from content_engine.recipe import load_recipe
    from content_engine.render import render
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sources, "run_ytdlp", FakeYtDlp(hd_end=59.5))
    (tmp_path / "parole.json").write_text(json.dumps({"language": "it", "words": []}))
    (tmp_path / "r.json").write_text(json.dumps({
        "id": "yt", "source": "https://youtu.be/dQw4w9WgXcQ", "rights": "cliente", "transcript": "parole.json",
        "segments": [[57.0, 60.0], [20.0, 25.0]]}))
    with pytest.raises(EngineError, match="HD"):
        render(load_recipe(tmp_path / "r.json"))


def test_every_cut_of_a_link_recipe_lands_on_the_right_second(monkeypatch, tmp_path):
    from content_engine.recipe import load_recipe
    from content_engine.render import render
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sources, "run_ytdlp", FakeYtDlp(timecode=True))
    (tmp_path / "parole.json").write_text(json.dumps({"language": "it", "words": []}))
    (tmp_path / "r.json").write_text(json.dumps({
        "id": "tc", "source": "https://youtu.be/dQw4w9WgXcQ", "rights": "cliente", "transcript": "parole.json",
        "segments": [[44.0, 45.0], [21.0, 24.0], [32.0, 33.0]]}))
    clip = render(load_recipe(tmp_path / "r.json")).clip
    # clip second -> Sorgente second: 0.5->44.5, 1.5->21.5, 2.5->22.5, 3.5->23.5, 4.5->32.5
    for t, second in [(0.5, 44), (1.5, 21), (2.5, 22), (3.5, 23), (4.5, 32)]:
        red = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(t), "-i", str(clip), "-frames:v", "1",
                              "-vf", "crop=20:20:530:900,scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             capture_output=True).stdout[0]
        assert abs(red - 25 * (second % 10)) <= 14, (t, second, red)


def test_render_of_a_long_link_transcribes_from_the_hd_seconds_not_the_light_copy(monkeypatch, tmp_path):
    import content_engine.render as rn
    from content_engine.recipe import load_recipe
    monkeypatch.chdir(tmp_path)
    fake = FakeYtDlp(duration=3 * 3600)
    monkeypatch.setattr(sources, "run_ytdlp", fake)
    monkeypatch.setattr(rn, "LONG_SOURCE", 30 * 60)
    heard = []

    def fake_parts(parts, language=None):
        heard.extend(parts)
        return {"language": "it", "language_probability": 0.99, "model": "fake", "words": []}
    monkeypatch.setattr(rn, "transcribe_parts", fake_parts)
    (tmp_path / "r.json").write_text(json.dumps({
        "id": "lungo", "source": "https://youtu.be/dQw4w9WgXcQ", "rights": "campagna",
        "segments": [[5000.0, 5004.0]]}))
    rn.render(load_recipe(tmp_path / "r.json"))
    assert heard and all("hd_" in Path(media).name for media, *_ in heard)
    assert not light_calls(fake)
