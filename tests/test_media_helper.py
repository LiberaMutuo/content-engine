import subprocess

from tests.media import make_video, probe


def test_make_video_has_requested_duration_size_and_audio(tmp_path):
    v = make_video(tmp_path / "a.mp4", secs=2.0, size=(1280, 720))
    p = probe(v)
    assert abs(p["duration"] - 2.0) < 0.1
    assert (p["width"], p["height"]) == (1280, 720)
    assert p["has_audio"]


def test_make_video_can_be_silent(tmp_path):
    p = probe(make_video(tmp_path / "s.mp4", secs=1.0, silent=True))
    assert not p["has_audio"]


def test_make_video_can_show_custom_text(tmp_path):
    p = probe(make_video(tmp_path / "t.mp4", secs=1.0, text="ciao a tutti"))
    assert abs(p["duration"] - 1.0) < 0.1


def test_make_video_can_start_from_an_image(tmp_path):
    img = tmp_path / "i.png"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:d=1",
                    "-frames:v", "1", str(img)], check=True)
    p = probe(make_video(tmp_path / "i.mp4", secs=1.5, size=(1080, 1920), image=img))
    assert (p["width"], p["height"]) == (1080, 1920)
    assert abs(p["duration"] - 1.5) < 0.1
