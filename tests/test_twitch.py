"""Fonte Twitch: VOD link or ID -> Sorgente, with a fake yt-dlp and a fake CDN for the quality map (no internet)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from content_engine import quality, sources
from content_engine.errors import RecipeError, SourceError
from tests.media import make_video, probe
from tests.test_sources import FakeYtDlp, light_calls

VOD = "https://www.twitch.tv/videos/2937619687"
PLAYLIST = "https://cdn.test/d692_brettliftsxp_1/chunked/index-dvr.m3u8"


def chunk_file(path, dip_at=None):
    """A 10 s MPEG-TS chunk: noise (about 4 Mbps every second) or, with `dip_at`, flat grey for 2 s from that
    second (nearly 0 Mbps)."""
    noise = "nullsrc=s=320x180:r=30:d={},geq=lum='random(1)*255':cb=128:cr=128"
    grey = "color=c=gray:s=320x180:r=30:d=2"
    if dip_at is None:
        parts = [noise.format(10)]
    else:
        parts = ([noise.format(dip_at)] if dip_at else []) + [grey] + [noise.format(8 - dip_at)]
    cmd = ["ffmpeg", "-loglevel", "error", "-y"]
    for part in parts:
        cmd += ["-f", "lavfi", "-i", part]
    cmd += ["-filter_complex", "".join(f"[{k}:v]" for k in range(len(parts))) + f"concat=n={len(parts)}:v=1:a=0,"
            "format=yuv420p[v]", "-map", "[v]", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "30", "-g", "30",
            "-f", "mpegts", str(path)]
    subprocess.run(cmd, check=True)
    return path


@pytest.fixture(scope="session")
def chunk_files(tmp_path_factory):
    folder = tmp_path_factory.mktemp("chunks")
    return {"good": chunk_file(folder / "good.ts"), "dip": chunk_file(folder / "dip.ts", dip_at=6),
            "dip0": chunk_file(folder / "dip0.ts", dip_at=0)}


class FakeCdn:
    """A VOD's 1080p60 HLS playlist: one chunk per value of `mbps` (10 s each, the last one `last` s).
    Chunk 1 is a "-muted" one, as Twitch names chunks it silenced. `broken` chunks fail to answer; downloaded,
    every chunk is the "good" file, except the `dips` ones (a 2 s collapse at 6-8 s inside the chunk)."""

    def __init__(self, mbps, last=10.0, broken=(), files=None, dips=(), dips_at_start=(), no_head=(), no_get=(),
                 truncated=()):
        self.mbps, self.broken, self.files, self.dips = list(mbps), set(broken), files, set(dips)
        self.dips_at_start, self.no_head, self.no_get = set(dips_at_start), set(no_head), set(no_get)
        self.truncated = set(truncated)
        self.durations = [10.0] * (len(self.mbps) - 1) + [last]
        self.gets, self.heads, self.downloads = [], [], []

    def index(self, url):
        assert url.startswith(PLAYLIST.rsplit("/", 1)[0] + "/")
        return int(url.rsplit("/", 1)[1].split(".")[0].split("-")[0])

    def file(self, url, path):
        self.downloads.append(url)
        k = self.index(url)
        if k in self.broken or k in self.no_get:
            raise OSError("HTTP Error 403: Forbidden")
        name = "dip" if k in self.dips else "dip0" if k in self.dips_at_start else "good"
        if k in self.truncated:                    # the real fetch_file refuses a short body: see its own test
            raise ValueError("download incompleto")
        shutil.copy(self.files[name], path)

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
        k = self.index(url)
        if k in self.broken or k in self.no_head:
            raise OSError("HTTP Error 403: Forbidden")
        return int(self.mbps[k] * 1e6 / 8 * self.durations[k])


GOOD, BAD = 6.4, 0.9
MAP = [GOOD, GOOD, 1.1, BAD, GOOD, 2.0, 1.5, GOOD]          # 80 s: blocks at 20-40 (min 0.9) and 60-70


def use_cdn(monkeypatch, cdn):
    monkeypatch.setattr(sources, "fetch_text", cdn.text)
    monkeypatch.setattr(sources, "fetch_size", cdn.size)
    monkeypatch.setattr(sources, "fetch_file", cdn.file)
    return cdn


@pytest.fixture
def twitch(monkeypatch, tmp_path, chunk_files):
    monkeypatch.chdir(tmp_path)
    yt = FakeYtDlp(duration=80.0, playlist=PLAYLIST, archives=("2941427899", "2937619687"))
    monkeypatch.setattr(sources, "run_ytdlp", yt)
    return yt, use_cdn(monkeypatch, FakeCdn(MAP, files=chunk_files))


# --- links ----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("ref", [
    "https://www.twitch.tv/videos/2937619687", "https://m.twitch.tv/videos/2937619687?t=1h2m3s",
    "twitch.tv/videos/2937619687", "https://www.twitch.tv/brettliftsxp/v/2937619687", "HTTPS://WWW.TWITCH.TV/VIDEOS/2937619687",
    "https://www.twitch.tv/brettliftsxp/video/2937619687", "  2937619687 ", "v2937619687",
    "https://player.twitch.tv/?video=v2937619687&parent=x.com", "https://www.twitch.tv/brettliftsxp/schedule?vodID=2937619687",
    "https://www.twitch.tv/videos/2937619687?filter=clips",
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


def test_a_highlight_or_an_upload_is_refused_before_any_download(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    yt = FakeYtDlp(archives=("2941427899",))                 # the channel's whole lives: not this one
    monkeypatch.setattr(sources, "run_ytdlp", yt)
    s = sources.open_source(VOD, Path.cwd())
    for fetch in (lambda: s.path, lambda: s.clip_input(10.0, 20.0)):
        with pytest.raises(SourceError, match="live intera"):
            fetch()
    assert not light_calls(yt) and not any("--download-sections" in c for c in yt.calls)
    listing = next(c for c in yt.calls if "--flat-playlist" in c)
    assert listing[-1] == "https://www.twitch.tv/brettliftsxp/videos?filter=archives&sort=time"


def test_the_whole_live_check_is_done_once(twitch):
    yt, _ = twitch
    s = sources.open_source(VOD, Path.cwd())
    s.path
    s.clip_input(45.0, 52.0)
    sources.open_source(VOD, Path.cwd()).clip_input(60.0, 62.0)
    assert sum("--flat-playlist" in c for c in yt.calls) == 1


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


def test_a_chunk_that_does_not_answer_is_unmeasured_and_the_other_marks_stay(twitch, monkeypatch, chunk_files):
    use_cdn(monkeypatch, FakeCdn(MAP, broken={4}, files=chunk_files))
    assert sources.open_source(VOD, Path.cwd()).blocky_spans() == [(20.0, 40.0, 0.9), (40.0, 50.0, None),
                                                                  (60.0, 70.0, 1.5)]
    use_cdn(monkeypatch, FakeCdn(MAP, files=chunk_files))           # answers later: measured then
    assert sources.open_source(VOD, Path.cwd()).blocky_spans() == [(20.0, 40.0, 0.9), (60.0, 70.0, 1.5)]


def test_a_chunk_without_a_size_is_unmeasured_not_a_crash(monkeypatch):
    class NoLength:
        headers = {}

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(sources.urllib.request, "urlopen", lambda *a, **k: NoLength())
    with pytest.raises(ValueError):
        sources.fetch_size("https://cdn.test/0.ts")


def test_the_playlist_is_read_whatever_its_chunk_addresses_look_like():
    text = "#EXTM3U\n#EXTINF:10.000,\n0.ts\n#EXTINF:0.000,\nempty.ts\n\n#EXTINF:4.5,title\n/other/1.ts\n" \
           "#EXTINF:10,\nhttps://cdn2.test/2.ts\n#EXT-X-ENDLIST\n"
    chunks = quality.parse_playlist(text, "https://cdn.test/vod/chunked/index-dvr.m3u8")
    assert [(c.start, c.length, c.url) for c in chunks] == [
        (0.0, 10.0, "https://cdn.test/vod/chunked/0.ts"), (10.0, 4.5, "https://cdn.test/other/1.ts"),
        (14.5, 10.0, "https://cdn2.test/2.ts")]
    with pytest.raises(ValueError):
        quality.parse_playlist("#EXTINF:,\n0.ts\n", "https://cdn.test/a.m3u8")


def test_a_playlist_that_cannot_be_read_is_an_error_in_plain_italian(twitch, monkeypatch):
    monkeypatch.setattr(sources, "fetch_text", lambda url: "#EXTM3U\n#EXTINF:abc,\n0.ts\n")
    with pytest.raises(SourceError, match="qualità HD non misurata: l'elenco dei pezzi della live non si legge "
                                          "\\(durata non valida") as e:
        sources.open_source(VOD, Path.cwd()).blocky_spans()
    assert "could not" not in str(e.value)


def test_a_short_download_is_refused_by_fetch_file(monkeypatch, tmp_path):
    import io

    class Short(io.BytesIO):
        headers = {"Content-Length": "100"}

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(sources.urllib.request, "urlopen", lambda *a, **k: Short(b"x" * 60))
    with pytest.raises(ValueError):
        sources.fetch_file("https://cdn.test/0.ts", tmp_path / "0.ts")


def test_seconds_with_no_picture_count_as_blocks(chunk_files):
    chunk = quality.Chunk(50.0, 10.0, "https://cdn.test/5.ts")
    packets = [(p, s) for p, s in quality.packets(chunk_files["good"]) if not 6 <= p - 1.4 < 8]   # 2 s missing
    spans = quality.low_seconds(chunk, packets)
    assert [(s.start, s.end) for s in spans] == [(55.0, 59.0)]
    cut = [(p, s) for p, s in quality.packets(chunk_files["good"]) if p - 1.4 < 5]              # file cut at 5 s
    assert quality.low_seconds(chunk, cut)[-1].end == 61.0


def test_a_dip_at_the_start_of_a_chunk_grows_back_into_the_one_before(chunk_files):
    chunk = quality.Chunk(50.0, 10.0, "https://cdn.test/5.ts")
    assert [(s.start, s.end) for s in quality.low_seconds(chunk, quality.packets(chunk_files["dip0"]))] == [(49.0, 53.0)]


def test_spans_of_both_kinds_on_the_same_seconds_do_not_crash():
    spans = quality.merge([quality.Span(60.0, 70.0, None), quality.Span(60.0, 70.0, 1.5)])
    assert spans == [quality.Span(60.0, 70.0, 1.5), quality.Span(60.0, 70.0, None)] or \
           spans == [quality.Span(60.0, 70.0, None), quality.Span(60.0, 70.0, 1.5)]


def test_second_by_second_a_short_dip_is_found_and_widened(chunk_files):
    chunk = quality.Chunk(50.0, 10.0, "https://cdn.test/5.ts")
    assert quality.low_seconds(chunk, quality.packets(chunk_files["good"])) == []
    (span,) = quality.low_seconds(chunk, quality.packets(chunk_files["dip"]))
    assert (span.start, span.end) == (55.0, 59.0) and span.mbps < 0.5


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


def test_the_shortlist_reports_the_stretches_it_could_not_measure(twitch, tmp_path, monkeypatch, chunk_files):
    from content_engine import shortlist as sl
    fake_words(monkeypatch, sl)
    use_cdn(monkeypatch, FakeCdn(MAP, broken={4}, files=chunk_files))
    sl.make_shortlist(sources.open_source(VOD, Path.cwd()), "brett", "campagna")
    data = json.loads((tmp_path / "work" / "brett" / "shortlist.json").read_text())
    assert data["blocky"] == [[20.0, 40.0, 0.9], [60.0, 70.0, 1.5]] and data["unmeasured"] == [[40.0, 50.0]]
    md = (tmp_path / "work" / "brett" / "SHORTLIST.md").read_text()
    assert "0:20–0:40" in md and "non misurat" in md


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


def test_the_render_does_not_cut_seconds_whose_quality_is_unknown(twitch, tmp_path, monkeypatch, chunk_files):
    from content_engine.render import render
    yt, _ = twitch
    use_cdn(monkeypatch, FakeCdn(MAP, broken={4}, files=chunk_files))
    with pytest.raises(SourceError, match="non misurat"):
        render(recipe(tmp_path, [[41.0, 52.0]]))
    assert not any("--download-sections" in c for c in yt.calls)


def test_blocks_are_reported_even_when_another_segment_is_unknown(twitch, tmp_path, monkeypatch, chunk_files):
    from content_engine.render import render
    use_cdn(monkeypatch, FakeCdn(MAP, broken={4}, files=chunk_files))
    with pytest.raises(RecipeError, match="quadretti"):
        render(recipe(tmp_path, [[41.0, 42.5], [31.0, 38.0]]))


def test_when_nothing_can_be_measured_the_render_stops(twitch, tmp_path, monkeypatch):
    from content_engine.render import render
    yt, _ = twitch
    yt.playlist = ""                                          # Twitch gives no address for the HD
    with pytest.raises(SourceError, match="qualità HD non misurata"):
        render(recipe(tmp_path, [[41.0, 52.0]]))
    assert not any("--download-sections" in c for c in yt.calls)


def test_when_the_map_cannot_be_made_the_shortlist_says_so(twitch, tmp_path, monkeypatch):
    from content_engine import shortlist as sl
    yt, _ = twitch
    fake_words(monkeypatch, sl)
    yt.playlist = ""
    sl.make_shortlist(sources.open_source(VOD, Path.cwd()), "brett", "campagna")
    md = (tmp_path / "work" / "brett" / "SHORTLIST.md").read_text()
    assert "attenzione: qualità HD non misurata" in md and ".." not in md


def test_a_highlight_recipe_is_refused_for_what_it_is_before_measuring(twitch, tmp_path):
    from content_engine.render import render
    yt, cdn = twitch
    yt.archives = ("2941427899",)
    with pytest.raises(SourceError, match="live intera"):
        render(recipe(tmp_path, [[22.0, 28.0]]))
    assert cdn.heads == [] and cdn.downloads == []


def test_a_chunk_whose_size_does_not_answer_is_measured_from_the_download(twitch, tmp_path, monkeypatch, chunk_files):
    from content_engine.render import render
    use_cdn(monkeypatch, FakeCdn(MAP, files=chunk_files, no_head={4}))
    assert render(recipe(tmp_path, [[42.0, 48.0]])).clip.is_file()


def test_a_chunk_that_cannot_be_downloaded_is_unmeasured_even_if_the_map_says_blocks(twitch, tmp_path, monkeypatch,
                                                                                     chunk_files):
    from content_engine.render import render
    use_cdn(monkeypatch, FakeCdn(MAP, files=chunk_files, no_get={6}))
    with pytest.raises(RecipeError, match="quadretti"):
        render(recipe(tmp_path, [[62.0, 65.0]]))
    use_cdn(monkeypatch, FakeCdn(MAP, files=chunk_files, truncated={4}))
    with pytest.raises(SourceError, match="non misurat"):
        render(recipe(tmp_path, [[42.0, 48.0]]))


def test_a_segment_ending_just_before_a_dip_in_the_next_chunk_is_refused(twitch, tmp_path, monkeypatch, chunk_files):
    from content_engine.render import render
    use_cdn(monkeypatch, FakeCdn(MAP, files=chunk_files, dips_at_start={5}))
    with pytest.raises(RecipeError, match="quadretti"):
        render(recipe(tmp_path, [[44.0, 48.8]]))


def test_counts_of_one_are_singular(twitch, tmp_path, monkeypatch, chunk_files):
    from content_engine import shortlist as sl
    fake_words(monkeypatch, sl)
    use_cdn(monkeypatch, FakeCdn([GOOD, GOOD, BAD, GOOD, GOOD, GOOD, GOOD, GOOD], broken={4}, files=chunk_files))
    sl.make_shortlist(sources.open_source(VOD, Path.cwd()), "brett", "campagna")
    md = (tmp_path / "work" / "brett" / "SHORTLIST.md").read_text()
    assert "1 tratto a quadretti" in md and "1 tratto non misurato" in md and "1 tratti" not in md


def test_a_short_collapse_inside_a_good_chunk_is_refused_to_the_second(twitch, tmp_path, monkeypatch, chunk_files):
    from content_engine.render import render
    use_cdn(monkeypatch, FakeCdn(MAP, files=chunk_files, dips={5}))      # the map says chunk 5 is fine (2.0 Mbps)
    with pytest.raises(RecipeError, match="quadretti") as e:
        render(recipe(tmp_path, [[52.0, 56.2]]))
    assert "0:55–0:59" in str(e.value)
    assert render(recipe(tmp_path, [[50.5, 54.0]])).clip.is_file()     # the same chunk, clear of the dip


def test_a_segment_that_ends_just_before_a_blocky_chunk_is_refused(twitch, tmp_path):
    from content_engine.render import render
    with pytest.raises(RecipeError, match="quadretti"):
        render(recipe(tmp_path, [[12.0, 19.8]]))
    assert render(recipe(tmp_path, [[12.0, 19.4]])).clip.is_file()
