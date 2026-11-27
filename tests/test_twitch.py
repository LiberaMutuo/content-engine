"""Fonte Twitch: VOD link or ID -> Sorgente, with a fake yt-dlp and a fake CDN for the quality map (no internet)."""
import json
from pathlib import Path

import pytest

from content_engine import sources
from content_engine.errors import RecipeError, SourceError
from tests.media import make_video, probe
from tests.test_sources import FakeYtDlp, light_calls

VOD = "https://www.twitch.tv/videos/2937619687"
PLAYLIST = "https://cdn.test/d692_brettliftsxp_1/chunked/index-dvr.m3u8"


class FakeCdn:
    """A VOD's 1080p60 HLS playlist: one chunk per value of `mbps` (10 s each, the last one `last` s).
    Chunk 1 is a "-muted" one, as Twitch names chunks it silenced. `broken` chunks fail to answer."""

    def __init__(self, mbps, last=10.0, broken=()):
        self.mbps, self.broken = list(mbps), set(broken)
        self.durations = [10.0] * (len(self.mbps) - 1) + [last]
        self.gets, self.heads = [], []

    def name(self, k):
        return f"{k}-muted.ts" if k == 1 else f"{k}.ts"

    def text(self, url):
        self.gets.append(url)
        lines = ["#EXTM3U", "#EXT-X-VERSION:3", "#EXT-X-TARGETDURATION:12", "#EXT-X-PLAYLIST-TYPE:EVENT"]
        for k, d in enumerate(self.durations):
            lines += [f"#EXT-X-PROGRAM-DATE-TIME:2026-11-22T19:19:{k:02d}.000Z", f"#EXTINF:{d:.3f},", self.name(k)]
        return "\n".join(lines + ["#EXT-X-ENDLIST"]) + "\n"

    def size(self, url):
        self.heads.append(url)
        assert url.startswith(PLAYLIST.rsplit("/", 1)[0] + "/")
        k = int(url.rsplit("/", 1)[1].split(".")[0].split("-")[0])
        if k in self.broken:
            raise OSError("HTTP Error 403: Forbidden")
        return int(self.mbps[k] * 1e6 / 8 * self.durations[k])


GOOD, BAD = 6.4, 0.9
MAP = [GOOD, GOOD, 1.1, BAD, GOOD, 2.0, 1.5, GOOD]          # 80 s: blocks at 20-40 (min 0.9) and 60-70


@pytest.fixture
def twitch(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    yt, cdn = FakeYtDlp(duration=80.0, playlist=PLAYLIST), FakeCdn(MAP)
    monkeypatch.setattr(sources, "run_ytdlp", yt)
    monkeypatch.setattr(sources, "fetch_text", cdn.text)
    monkeypatch.setattr(sources, "fetch_size", cdn.size)
    return yt, cdn


# --- links ----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("ref", [
    "https://www.twitch.tv/videos/2937619687", "https://m.twitch.tv/videos/2937619687?t=1h2m3s",
    "twitch.tv/videos/2937619687", "https://www.twitch.tv/brettliftsxp/v/2937619687", "HTTPS://WWW.TWITCH.TV/VIDEOS/2937619687",
    "https://www.twitch.tv/brettliftsxp/video/2937619687", "  2937619687 ", "v2937619687",
])
def test_every_vod_link_form_and_the_bare_id_point_to_the_same_vod(twitch, ref):
    s = sources.open_source(ref, Path.cwd())
    assert s.ref == VOD
    assert s.default_id == "twitch-2937619687"


@pytest.mark.parametrize("ref", [
    "https://clips.twitch.tv/FaintLightGullWholeWheat", "https://www.twitch.tv/brettliftsxp/clip/FaintLightGull-abc_12",
    "https://www.twitch.tv/brettliftsxp/clips", "https://www.twitch.tv/brettliftsxp/videos?filter=clips&range=7d",
    "clips.twitch.tv/FaintLightGullWholeWheat",
])
def test_twitch_clips_are_refused_only_whole_lives(twitch, ref):
    yt, _ = twitch
    with pytest.raises(SourceError, match="live intere"):
        sources.open_source(ref, Path.cwd())
    assert yt.calls == []


@pytest.mark.parametrize("ref", [
    "https://www.twitch.tv/brettliftsxp", "https://www.twitch.tv/brettliftsxp/videos?filter=archives",
    "https://www.twitch.tv/collections/abc123",
])
def test_a_channel_link_asks_for_the_link_of_a_finished_live(twitch, ref):
    with pytest.raises(SourceError, match="videos/"):
        sources.open_source(ref, Path.cwd())


def test_a_file_named_like_a_number_stays_a_file(twitch, tmp_path):
    make_video(tmp_path / "v.mp4", secs=1.0)
    (tmp_path / "v.mp4").rename(tmp_path / "2937619687")
    assert isinstance(sources.open_source("2937619687", tmp_path), sources.FileSource)


# --- downloads --------------------------------------------------------------------------------------------------
def fmt(args):
    return args[args.index("-f") + 1]


def test_the_light_copy_is_the_160p_rendition_fetched_in_parallel(twitch):
    yt, _ = twitch
    s = sources.open_source(VOD, Path.cwd())
    assert probe(s.path)["height"] == 180          # the fake's light copy
    (call,) = light_calls(yt)
    assert fmt(call).startswith("160p") and "-N" in call


def test_the_hd_seconds_come_from_the_1080p_rendition(twitch):
    yt, _ = twitch
    sources.open_source(VOD, Path.cwd()).clip_input(45.0, 52.0)
    call = yt.calls[-1]
    assert "--download-sections" in call and fmt(call).startswith("1080p60") and "-N" in call


@pytest.mark.parametrize("error, words", [
    ("You must be logged into an account that has access to this subscriber-only content", "abbonati"),
    ("Video 2937619687 does not exist", "non esiste"),
    ("Something else went wrong", "twitch"),
])
def test_twitch_errors_are_explained_in_plain_italian(monkeypatch, tmp_path, error, words):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sources, "run_ytdlp", FakeYtDlp(error=error))
    with pytest.raises(SourceError) as e:
        sources.open_source(VOD, Path.cwd()).path
    assert words in str(e.value).lower() and "file" in str(e.value)


# --- quality map --------------------------------------------------------------------------------------------------
def test_stretches_under_1_6_mbps_are_found_from_the_chunk_sizes(twitch):
    spans = sources.open_source(VOD, Path.cwd()).blocky_spans()
    assert spans == [(20.0, 40.0, 0.9), (60.0, 70.0, 1.5)]


def test_the_map_is_measured_once_and_only_where_it_is_asked(twitch):
    yt, cdn = twitch
    s = sources.open_source(VOD, Path.cwd())
    assert s.blocky_spans(25.0, 35.0) == [(20.0, 40.0, 0.9)]
    assert sorted(u.rsplit("/", 1)[1] for u in cdn.heads) == ["2.ts", "3.ts"]
    assert sources.open_source(VOD, Path.cwd()).blocky_spans() == [(20.0, 40.0, 0.9), (60.0, 70.0, 1.5)]
    assert len(cdn.heads) == len(MAP)                       # the two already measured are not asked again
    sources.open_source(VOD, Path.cwd()).blocky_spans()
    assert len(cdn.heads) == len(MAP) and len(cdn.gets) == 1
    assert sum("-g" in c for c in yt.calls) == 1


def test_a_stretch_that_only_touches_the_asked_range_is_not_reported(twitch):
    assert sources.open_source(VOD, Path.cwd()).blocky_spans(40.0, 60.0) == []


def test_chunks_that_do_not_answer_are_an_error_not_blocks(twitch, monkeypatch):
    cdn = FakeCdn(MAP, broken={4})
    monkeypatch.setattr(sources, "fetch_size", cdn.size)
    with pytest.raises(SourceError, match="qualità"):
        sources.open_source(VOD, Path.cwd()).blocky_spans()


def test_a_file_and_a_youtube_link_have_no_quality_map(twitch, tmp_path):
    make_video(tmp_path / "v.mp4", secs=1.0)
    assert sources.open_source("v.mp4", tmp_path).blocky_spans() is None
    assert sources.open_source("https://youtu.be/dQw4w9WgXcQ", tmp_path).blocky_spans() is None


# --- shortlist and render -----------------------------------------------------------------------------------------
def fake_words(monkeypatch, module, until=78):
    monkeypatch.setattr(module, "transcript_for", lambda src, language=None: {
        "language": "en", "language_probability": 0.99, "model": "fake", "key": {"forced_language": None},
        "words": [[t, t + 0.3, "word"] for t in [x * 0.5 for x in range(until * 2)]]})


def test_the_shortlist_of_a_vod_marks_the_blocky_stretches(twitch, tmp_path, monkeypatch):
    from content_engine import shortlist as sl
    fake_words(monkeypatch, sl)
    sl.make_shortlist(sources.open_source(VOD, Path.cwd()), "brett", "campagna")
    data = json.loads((tmp_path / "work" / "brett" / "shortlist.json").read_text())
    assert data["source"] == VOD
    assert data["blocky"] == [[20.0, 40.0, 0.9], [60.0, 70.0, 1.5]]
    for c in data["candidates"]:
        assert c["blocky"] == [s for s in data["blocky"] if s[0] < c["end"] and s[1] > c["start"]]
    assert any(c["blocky"] for c in data["candidates"])
    md = (tmp_path / "work" / "brett" / "SHORTLIST.md").read_text()
    assert "a quadretti" in md and "0:20–0:40" in md and "0,9 Mbps" in md


def test_the_shortlist_of_a_file_says_nothing_about_blocks(twitch, tmp_path, monkeypatch):
    from content_engine import shortlist as sl
    fake_words(monkeypatch, sl, until=20)
    make_video(tmp_path / "v.mp4", secs=20.0)
    sl.make_shortlist(sources.open_source("v.mp4", tmp_path), "file", "proprio")
    assert json.loads((tmp_path / "work" / "file" / "shortlist.json").read_text())["blocky"] is None
    assert "quadretti" not in (tmp_path / "work" / "file" / "SHORTLIST.md").read_text()


def test_preview_frames_inside_a_blocky_stretch_are_labelled(tmp_path):
    from PIL import Image
    from content_engine.moments import Candidate
    from content_engine.shortlist import preview_sheet
    make_video(tmp_path / "v.mp4", secs=12.0, size=(320, 180), color="gray")
    cand = Candidate(start=0.0, end=12.0, text="", score=1.0, reason="", signals={}, dead=[], words=[])
    preview_sheet(tmp_path / "v.mp4", 1, cand, tmp_path / "plain.png")
    preview_sheet(tmp_path / "v.mp4", 1, cand, tmp_path / "blocky.png", blocky=[(6.0, 12.0, 1.1)])

    def red_cells(png):
        img = Image.open(png).convert("RGB")
        w, h = img.size
        cell_w, cell_h, head = w // 3, (h - 44) // 2, 44
        out = []
        for k in range(6):
            x, y = cell_w * (k % 3), head + cell_h * (k // 3)
            r, g, b = img.getpixel((x + cell_w // 2, y + cell_h - 6))
            out.append(r > 180 and g < 80 and b < 80)
        return out
    assert red_cells(tmp_path / "plain.png") == [False] * 6
    assert red_cells(tmp_path / "blocky.png") == [False, False, False, True, True, True]


def recipe(tmp_path, segments, **extra):
    from content_engine.recipe import load_recipe
    (tmp_path / "parole.json").write_text(json.dumps({"language": "en", "words": []}))
    (tmp_path / "r.json").write_text(json.dumps({"id": "brett_01", "source": VOD, "rights": "campagna",
                                                 "transcript": "parole.json", "segments": segments, **extra}))
    return load_recipe(tmp_path / "r.json")


def test_render_refuses_a_segment_on_a_blocky_stretch_before_downloading_any_hd(twitch, tmp_path):
    from content_engine.render import render
    yt, _ = twitch
    with pytest.raises(RecipeError, match="quadretti") as e:
        render(recipe(tmp_path, [[45.0, 46.0], [33.5, 38.0]]))
    assert "0:30–0:40 (0,9 Mbps)" in str(e.value)             # the blocky part of that segment
    assert not any("--download-sections" in c for c in yt.calls)


def test_render_of_a_vod_cuts_good_seconds_in_hd(twitch, tmp_path):
    from content_engine.render import render
    yt, _ = twitch
    result = render(recipe(tmp_path, [[45.0, 46.5], [41.0, 52.0]]))
    assert probe(result.clip)["height"] == 1920
    assert any("--download-sections" in c for c in yt.calls)
    assert not any("qualità" in n for n in result.notices)


def test_when_the_quality_cannot_be_measured_the_render_goes_on_and_says_so(twitch, tmp_path, monkeypatch):
    from content_engine.render import render
    monkeypatch.setattr(sources, "fetch_size", FakeCdn(MAP, broken={4}).size)
    result = render(recipe(tmp_path, [[41.0, 52.0]]))
    assert any("qualità" in n and "guarda" in n.lower() for n in result.notices)


def test_when_the_quality_cannot_be_measured_the_shortlist_says_so(twitch, tmp_path, monkeypatch):
    from content_engine import shortlist as sl
    fake_words(monkeypatch, sl)
    monkeypatch.setattr(sources, "fetch_size", FakeCdn(MAP, broken={4}).size)
    sl.make_shortlist(sources.open_source(VOD, Path.cwd()), "brett", "campagna")
    md = (tmp_path / "work" / "brett" / "SHORTLIST.md").read_text()
    assert "attenzione: qualità HD non misurata" in md
