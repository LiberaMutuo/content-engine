"""Reframing plans from fake face boxes: the dense logic, tested at module level."""
import pytest

from content_engine.reframe import FPS, Face, MAX_STEP, plan_follow, plan_speaker, plan_stack

W, H = 1920, 1080


def face_at(cx, cy, size=180, activity=0.0):
    return Face(x=cx - size / 2, y=cy - size / 2, w=size, h=size, activity=activity)


def samples(duration, where, step=0.2):
    """`where(t)` -> list of faces (or [] when lost), sampled every `step` seconds."""
    out, t = [], 0.0
    while t < duration:
        out.append((round(t, 3), where(t)))
        t += step
    return out


def face_center_in_crop(plan, frame, cx, cy):
    x, y = plan.positions[frame]
    return (cx - x) / plan.crop_w, (cy - y) / plan.crop_h


def max_jump(plan, allowed=()):
    allowed_frames = {round(t * FPS) for t in allowed}
    jumps = [max(abs(b[0] - a[0]), abs(b[1] - a[1])) for k, (a, b) in
             enumerate(zip(plan.positions, plan.positions[1:]), 1) if k not in allowed_frames]
    return max(jumps, default=0)


def test_one_person_stays_centred_and_in_the_upper_third():
    cx = lambda t: 700 + 60 * t                          # walking slowly to the right
    plan = plan_follow(samples(10, lambda t: [face_at(cx(t), 380)]), W, H, duration=10)
    assert len(plan.positions) == 10 * FPS
    for frame in range(0, 10 * FPS, 15):
        rx, ry = face_center_in_crop(plan, frame, cx(frame / FPS), 380)
        assert 0.3 <= rx <= 0.7, (frame, rx)
        assert ry <= 1 / 3 + 0.01, (frame, ry)
    assert plan.crop_h * 9 == plan.crop_w * 16 or abs(plan.crop_w / plan.crop_h - 9 / 16) < 0.01


def test_a_face_lost_for_a_few_frames_keeps_the_crop_still():
    where = lambda t: [] if 3.0 <= t < 4.0 else [face_at(900, 380)]
    plan = plan_follow(samples(8, where), W, H, duration=8)
    xs = {plan.positions[f][0] for f in range(int(2.5 * FPS), int(4.5 * FPS))}
    assert len(xs) == 1


def test_small_detection_jitter_does_not_move_the_crop():
    import random
    rnd = random.Random(1)
    plan = plan_follow(samples(6, lambda t: [face_at(960 + rnd.uniform(-12, 12), 380 + rnd.uniform(-8, 8))]),
                       W, H, duration=6)
    xs = [p[0] for p in plan.positions]
    assert max(xs) - min(xs) <= 4


def test_a_sudden_move_is_followed_smoothly_never_jumping():
    where = lambda t: [face_at(500 if t < 3 else 1400, 380)]
    plan = plan_follow(samples(8, where), W, H, duration=8)
    assert max_jump(plan) <= MAX_STEP * W + 1
    rx, _ = face_center_in_crop(plan, 8 * FPS - 1, 1400, 380)
    assert 0.3 <= rx <= 0.7                              # it gets there in the end


def test_no_face_at_all_means_a_still_centre_crop():
    plan = plan_follow(samples(4, lambda t: []), W, H, duration=4)
    xs = {p[0] for p in plan.positions}
    assert xs == {round((W - plan.crop_w) / 2)}
    assert plan.found is False


def test_the_largest_face_is_followed_when_a_small_one_appears():
    where = lambda t: [face_at(800, 380, size=220)] + ([face_at(1700, 300, size=60)] if t > 2 else [])
    plan = plan_follow(samples(6, where), W, H, duration=6)
    rx, _ = face_center_in_crop(plan, 6 * FPS - 1, 800, 380)
    assert 0.35 <= rx <= 0.65


def two_people(switch_every=4.0, blip=None):
    """Left and right speakers: the one talking has a moving mouth; `blip` = (t0, t1) of a short reply."""
    def where(t):
        left_talks = int(t // switch_every) % 2 == 0
        if blip and blip[0] <= t < blip[1]:
            left_talks = not left_talks
        return [face_at(560, 400, activity=0.9 if left_talks else 0.05),
                face_at(1360, 400, activity=0.05 if left_talks else 0.9)]
    return where


def test_speaker_mode_cuts_to_whoever_is_talking():
    plan = plan_speaker(samples(12, two_people()), W, H, duration=12)
    for t, cx in [(2.0, 560), (6.0, 1360), (10.0, 560)]:
        rx, _ = face_center_in_crop(plan, int(t * FPS), cx, 400)
        assert 0.3 <= rx <= 0.7, (t, rx)
    assert 2 <= len(plan.cuts) <= 3
    assert max_jump(plan, allowed=plan.cuts) <= MAX_STEP * W + 1


def test_a_short_reply_does_not_make_the_crop_flicker():
    plan = plan_speaker(samples(8, two_people(switch_every=100, blip=(3.0, 3.4))), W, H, duration=8)
    assert plan.cuts == []


def test_speaker_mode_with_one_person_just_follows_them():
    plan = plan_speaker(samples(5, lambda t: [face_at(900, 380, activity=0.5)]), W, H, duration=5)
    assert plan.cuts == [] and plan.found


def test_stack_mode_gives_one_panel_per_person_left_on_top():
    panels = plan_stack(samples(5, two_people()), W, H)
    assert panels and len(panels) == 2
    (tx, ty, tw, th), (bx, by, bw, bh) = panels
    assert tx <= 560 <= tx + tw and ty <= 400 <= ty + th
    assert bx <= 1360 <= bx + bw and by <= 400 <= by + bh
    for x, y, w, h in panels:
        assert abs(w / h - 1080 / 960) < 0.02
        assert 0 <= x and x + w <= W and 0 <= y and y + h <= H


def test_stack_mode_needs_two_people():
    assert plan_stack(samples(5, lambda t: [face_at(900, 380)]), W, H) is None


# --- the render applies the plan (a fake detector finds the coloured squares) ------------------------------
import json
import subprocess

from content_engine import reframe as rf
from tests.media import make_video


def square_video(path, secs, boxes):
    """A dark 1920x1080 video with coloured squares: boxes = [(color, "x expression in t", y, size)]
    (overlay, because in drawbox "t" is the border thickness, not the time)."""
    cmd = ["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"color=c=0x101010:s=1920x1080:r=30:d={secs}"]
    for c, _, _, size in boxes:
        cmd += ["-f", "lavfi", "-i", f"color=c={c}:s={size}x{size}:r=30:d={secs}"]
    cmd += ["-f", "lavfi", "-i", f"sine=frequency=300:duration={secs}"]
    graph, last = [], "[0:v]"
    for k, (_, x, y, _) in enumerate(boxes, 1):
        graph.append(f"{last}[{k}:v]overlay=x='{x}':y={y}[o{k}]")
        last = f"[o{k}]"
    cmd += ["-filter_complex", ";".join(graph), "-map", last, "-map", f"{len(boxes) + 1}:a", "-c:v", "libx264",
            "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)]
    subprocess.run(cmd, check=True)


def fake_detector(faces_at):
    def detect(inputs, step=0.2):
        out, clip_t = [], 0.0
        for _, _, a, b in inputs:
            t = 0.0
            while t < b - a:
                out.append((round(clip_t + t, 3), faces_at(a + t)))
                t += step
            clip_t += b - a
        return out
    return detect


def column_of(frame_rgb, channel):
    """Horizontal centre (0..1) of the pixels bright in `channel` in a 1080-wide RGB frame."""
    import numpy as np
    img = np.frombuffer(frame_rgb, np.uint8).reshape(-1, 1080, 3)
    cols = np.where(img[:, :, channel].max(axis=0) > 180)[0]
    return (cols.mean() / 1080) if len(cols) else None


def frame_at(clip, t):
    return subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(t), "-i", str(clip), "-frames:v", "1",
                           "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout


def render_recipe(tmp_path, monkeypatch, reframe, detector, segments):
    from content_engine.recipe import load_recipe
    from content_engine.render import render
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(rf, "detect_faces", detector)
    (tmp_path / "parole.json").write_text(json.dumps({"language": "it", "words": []}))
    (tmp_path / "r.json").write_text(json.dumps({"id": "rf", "source": "v.mp4", "rights": "proprio",
                                                 "transcript": "parole.json", "segments": segments,
                                                 "reframe": reframe}))
    return render(load_recipe(tmp_path / "r.json"))


def test_render_follows_a_face_that_crosses_the_frame(tmp_path, monkeypatch):
    x = lambda t: 200 + 250 * t                                  # from the left edge to the right one
    square_video(tmp_path / "v.mp4", 6, [("white", "200+250*t", 300, 160)])
    result = render_recipe(tmp_path, monkeypatch, "auto",
                           fake_detector(lambda t: [rf.Face(x(t), 300, 160, 160)]), [[0.0, 6.0]])
    for t in (1.0, 3.0, 5.0):
        c = column_of(frame_at(result.clip, t), 0)
        assert c is not None and 0.25 <= c <= 0.75, (t, c)
    assert sorted(p.name for p in result.clip.parent.iterdir()) == ["rf.ass", "rf.mp4"]


def test_render_stacks_two_people_left_on_top(tmp_path, monkeypatch):
    square_video(tmp_path / "v.mp4", 3, [("red", "420", 360, 160), ("lime", "1340", 360, 160)])
    faces = lambda t: [rf.Face(420, 360, 160, 160), rf.Face(1340, 360, 160, 160)]
    result = render_recipe(tmp_path, monkeypatch, "stack", fake_detector(faces), [[0.0, 3.0]])
    import numpy as np
    img = np.frombuffer(frame_at(result.clip, 1.5), np.uint8).reshape(1920, 1080, 3)
    top, bottom = img[:960], img[960:]
    assert (top[:, :, 0] > 180).sum() > 1000 and (top[:, :, 1] > 180).sum() < 200
    assert (bottom[:, :, 1] > 180).sum() > 1000 and (bottom[:, :, 0] > 180).sum() < 200


def test_no_face_found_falls_back_to_the_centre_and_says_so(tmp_path, monkeypatch):
    square_video(tmp_path / "v.mp4", 2, [("white", "880", 300, 160)])
    result = render_recipe(tmp_path, monkeypatch, "auto", fake_detector(lambda t: []), [[0.0, 2.0]])
    assert any("volto" in n for n in result.notices)


def test_stack_with_one_person_follows_them_and_says_so(tmp_path, monkeypatch):
    square_video(tmp_path / "v.mp4", 2, [("white", "880", 300, 160)])
    result = render_recipe(tmp_path, monkeypatch, "stack",
                           fake_detector(lambda t: [rf.Face(880, 300, 160, 160)]), [[0.0, 2.0]])
    assert any("una sola persona" in n for n in result.notices)


def test_an_unknown_reframe_is_a_plain_error(tmp_path, monkeypatch):
    from content_engine.errors import RecipeError
    square_video(tmp_path / "v.mp4", 2, [("white", "880", 300, 160)])
    with pytest.raises(RecipeError, match="reframe"):
        render_recipe(tmp_path, monkeypatch, "zoom", fake_detector(lambda t: []), [[0.0, 2.0]])


def test_the_real_detector_runs_on_video_and_finds_no_face_in_an_empty_room(tmp_path):
    make_video(tmp_path / "v.mp4", secs=2.0, size=(1280, 720))
    samples = rf.detect_faces([(tmp_path / "v.mp4", 0.0, 0.0, 2.0)])
    assert 8 <= len(samples) <= 12
    assert all(faces == [] for _, faces in samples)


def test_one_person_walking_across_is_not_taken_for_two_people():
    cx = lambda t: 300 + 250 * t
    plan = plan_speaker(samples(6, lambda t: [face_at(cx(t), 380)]), W, H, duration=6)
    assert plan.cuts == []
    for frame in range(0, 6 * FPS, 15):
        rx, _ = face_center_in_crop(plan, frame, cx(frame / FPS), 380)
        assert 0.3 <= rx <= 0.7, (frame, rx)
    assert plan_stack(samples(6, lambda t: [face_at(cx(t), 380)]), W, H) is None
