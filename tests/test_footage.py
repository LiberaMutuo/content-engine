"""The girato from outside: one or more of Bogdan's files (or a folder) become the one file the engine works on,
in order, at one size, 30 fps, SDR, with their sound. The originals are only read."""
import json
import subprocess

import pytest

from content_engine.errors import FootageError
from content_engine.footage import default_id, footage_files, make_copy, working_size
from tests.media import fps_of, frame, make_video, probe


def colour_at(path, t):
    return frame(path, t)[960, 540].astype(int)


def test_several_files_in_order_become_one_girato(tmp_path):
    red = make_video(tmp_path / "01.mp4", secs=2.0, size=(1080, 1920), color="0xd02020", text="")
    blue = make_video(tmp_path / "02.mp4", secs=3.0, size=(720, 1280), color="0x2040d0", text="", fps=25)
    before = red.stat().st_mtime_ns, blue.stat().st_mtime_ns
    out = tmp_path / "work" / "girato.mp4"
    notices = make_copy([red, blue], out)
    info = probe(out)
    assert (info["width"], info["height"]) == (1080, 1920) and info["has_audio"]
    assert info["duration"] == pytest.approx(5.0, abs=0.15)
    assert fps_of(out) == 30
    assert colour_at(out, 0.5)[0] > 150 and colour_at(out, 3.5)[2] > 150        # red first, then blue
    assert (red.stat().st_mtime_ns, blue.stat().st_mtime_ns) == before          # the originals untouched
    assert notices == []


def test_a_file_of_another_shape_goes_into_the_frame_with_bars_and_it_is_said(tmp_path):
    tall = make_video(tmp_path / "a.mp4", secs=1.0, size=(1080, 1920), text="")
    wide = make_video(tmp_path / "b.mp4", secs=1.0, size=(1920, 1080), text="")
    notices = make_copy([tall, wide], tmp_path / "girato.mp4")
    assert (probe(tmp_path / "girato.mp4")["width"], probe(tmp_path / "girato.mp4")["height"]) == (1080, 1920)
    assert any("b.mp4" in n and "1920×1080" in n for n in notices)


def test_takes_of_the_same_odd_size_are_not_another_shape(tmp_path):
    a = make_video(tmp_path / "a.mp4", secs=0.5, size=(1170, 2532), text="")       # an iPhone screen recording
    b = make_video(tmp_path / "b.mp4", secs=0.5, size=(1170, 2532), text="")
    assert make_copy([a, b], tmp_path / "girato.mp4") == []


def test_hdr_from_the_phone_is_brought_to_sdr(tmp_path):
    hdr = tmp_path / "hdr.mov"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=720x1280:r=30:d=1",
                    "-f", "lavfi", "-i", "sine=d=1", "-c:v", "libx264", "-pix_fmt", "yuv420p10le",
                    "-color_primaries", "bt2020", "-color_trc", "arib-std-b67", "-colorspace", "bt2020nc",
                    "-c:a", "aac", str(hdr)], check=True)
    out = tmp_path / "girato.mp4"
    notices = make_copy([hdr], out)
    stream = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                        "stream=pix_fmt,color_transfer", "-of", "json", str(out)],
                                       capture_output=True, text=True, check=True).stdout)["streams"][0]
    assert stream["pix_fmt"] == "yuv420p" and stream.get("color_transfer") != "arib-std-b67"
    assert any("HDR" in n for n in notices)


def test_the_working_size_is_never_bigger_than_a_vertical_clip_needs():
    assert working_size(1080, 1920) == (1080, 1920)
    assert working_size(2160, 3840) == (1080, 1920)
    assert working_size(720, 1280) == (720, 1280)
    assert working_size(3840, 2160) == (3414, 1920)         # wide: the height, so a 9:16 crop stays sharp
    assert working_size(1920, 1080) == (1920, 1080)


def test_a_folder_is_read_in_natural_order_and_only_its_videos(tmp_path):
    folder = tmp_path / "girato"
    folder.mkdir()
    for name in ("10.mp4", "2.MOV", "1.mp4"):
        (folder / name).write_bytes(b"")
    (folder / "note.txt").write_text("appunti")
    assert [p.name for p in footage_files(["girato"], tmp_path)] == ["1.mp4", "2.MOV", "10.mp4"]
    assert default_id(["girato"], tmp_path) == "girato"
    assert default_id(["girato/2.MOV", "girato/10.mp4"], tmp_path) == "2"


@pytest.mark.parametrize("refs, message", [
    (["manca.mp4"], "non trovato"),
    (["vuota"], "nessun video"),
    (["a.mp4", "a.mp4"], "due volte"),
    (["note.txt"], "non è un video"),
])
def test_a_wrong_girato_is_said_plainly(tmp_path, refs, message):
    (tmp_path / "vuota").mkdir()
    (tmp_path / "a.mp4").write_bytes(b"")
    (tmp_path / "note.txt").write_text("appunti")
    with pytest.raises(FootageError, match=message):
        footage_files(refs, tmp_path)


def test_a_file_with_no_sound_cannot_be_a_girato(tmp_path):
    mute = make_video(tmp_path / "muto.mp4", secs=1.0, silent=True)
    with pytest.raises(FootageError, match="muto.mp4.*audio"):
        make_copy([mute], tmp_path / "girato.mp4")
    assert not (tmp_path / "girato.mp4").exists()
