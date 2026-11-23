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
