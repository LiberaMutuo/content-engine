"""Reframing plans from fake face boxes: the dense logic, tested at module level."""
import pytest

import json
import subprocess

from content_engine import reframe as rf
from content_engine.reframe import FPS, Face, MAX_STEP, plan_follow, plan_speaker, plan_stack
from tests.media import make_video

W, H = 1920, 1080


def face_at(cx, cy, size=180, activity=0.0):
    return Face(x=cx - size / 2, y=cy - size / 2, w=size, h=size, activity=activity)


def samples(duration, where, step=0.2):
    """`where(t)` -> list of faces (or [] when lost), sampled every `step` seconds."""
    out, k = [], 0
    while round(k * step, 3) < duration:
        t = round(k * step, 3)                   # no drift: the sample at 2.0 s is really at 2.0 s
        out.append((t, where(t)))
        k += 1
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


def test_a_quick_move_is_followed_smoothly_never_jumping():
    # 900 px in one second: fast for a person, but each sample moves less than a camera change does
    where = lambda t: [face_at(500 + 900 * min(1.0, max(0.0, t - 3)), 380)]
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


def test_speaker_mode_with_one_person_just_follows_them_and_there_is_no_separate_speaker_value():
    from content_engine.recipe import REFRAMES
    assert "speaker" not in REFRAMES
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



# --- cuts, framing limits and two people: findings of the review --------------------------------------------
def test_at_a_recipe_cut_the_crop_jumps_with_the_face():
    where = lambda t: [face_at(400 if t < 2.0 else 1500, 380)]
    plan = plan_follow(samples(5, where), W, H, duration=5, cuts=[2.0])
    rx, _ = face_center_in_crop(plan, int(2.0 * FPS), 1500, 380)
    assert 0.3 <= rx <= 0.7
    assert max_jump(plan, allowed=[2.0]) <= MAX_STEP * W + 1


def test_a_camera_change_inside_a_segment_is_a_cut_too():
    where = lambda t: [face_at(400 if t < 2.0 else 1500, 380)]
    plan = plan_follow(samples(5, where), W, H, duration=5)
    rx, _ = face_center_in_crop(plan, int(2.2 * FPS), 1500, 380)
    assert 0.3 <= rx <= 0.7
    assert plan.cuts and abs(plan.cuts[0] - 2.0) <= 0.21


@pytest.mark.parametrize("cy", [380, 594])
def test_a_face_down_to_55_percent_of_the_frame_still_sits_in_the_upper_third(cy):
    plan = plan_follow(samples(4, lambda t: [face_at(960, cy)]), W, H, duration=4)
    _, ry = face_center_in_crop(plan, 2 * FPS, 960, cy)
    assert ry <= 1 / 3 + 0.005
    assert not plan.notes


def test_a_face_too_low_for_the_upper_third_is_reported():
    plan = plan_follow(samples(4, lambda t: [face_at(960, 760)]), W, H, duration=4)
    assert any("terzo superiore" in n for n in plan.notes)


def test_leaning_down_a_little_does_not_leave_the_upper_third():
    where = lambda t: [face_at(960, 380 if t < 2 else 425)]
    plan = plan_follow(samples(6, where), W, H, duration=6)
    _, ry = face_center_in_crop(plan, 6 * FPS - 1, 960, 425)
    assert ry <= 1 / 3 + 0.005


def test_a_source_already_vertical_is_left_whole():
    plan = plan_follow(samples(3, lambda t: [face_at(540, 700)]), 1080, 1920, duration=3)
    assert (plan.crop_w, plan.crop_h) == (1080, 1920)
    assert set(plan.positions) == {(0, 0)}


def test_a_source_taller_than_9_16_is_cropped_at_9_16_not_squashed():
    plan = plan_follow(samples(3, lambda t: [face_at(540, 700)]), 1080, 2400, duration=3)
    assert plan.crop_w <= 1080 and abs(plan.crop_w / plan.crop_h - 9 / 16) < 0.01


def test_a_close_up_face_keeps_room_around_it():
    plan = plan_follow(samples(3, lambda t: [face_at(640, 300, size=400)]), 1280, 720, duration=3)
    assert plan.crop_w >= 1.4 * 400 or plan.crop_w >= 720 * 9 / 16 - 2


def talks(spans):
    """Left person talks inside `spans` [(t0, t1)], the right one otherwise."""
    def where(t):
        left = any(a <= t < b for a, b in spans)
        return [face_at(560, 400, activity=0.9 if left else 0.05), face_at(1360, 400, activity=0.05 if left else 0.9)]
    return where


def test_speaker_mode_does_not_get_stuck_when_the_next_turn_comes_soon():
    # right talks 0-2, left 2-3.4, right again from 3.4 to the end
    plan = plan_speaker(samples(15, talks([(2.0, 3.4)])), W, H, duration=15)
    for t in (6.0, 10.0, 14.0):
        rx, _ = face_center_in_crop(plan, int(t * FPS), 1360, 400)
        assert 0.3 <= rx <= 0.7, (t, rx)


def test_the_first_shot_is_never_shorter_than_the_minimum():
    plan = plan_speaker(samples(8, talks([(0.0, 0.4)])), W, H, duration=8)
    assert all(c >= rf.MIN_SHOT for c in plan.cuts)


def test_speaker_mode_holds_still_while_both_faces_are_lost():
    where = lambda t: [] if 3.0 <= t < 4.0 else two_people(switch_every=100)(t)
    plan = plan_speaker(samples(8, where), W, H, duration=8)
    assert plan.cuts == []
    xs = {plan.positions[f][0] for f in range(int(2.5 * FPS), int(4.5 * FPS))}
    assert len(xs) == 1


def test_with_two_people_the_lower_face_also_sits_in_the_upper_third():
    where = lambda t: [face_at(560, 380, activity=0.9 if t < 4 else 0.05),
                       face_at(1360, 560, activity=0.05 if t < 4 else 0.9)]
    plan = plan_speaker(samples(8, where), W, H, duration=8)
    for t, cx, cy in [(2.0, 560, 380), (7.0, 1360, 560)]:
        rx, ry = face_center_in_crop(plan, int(t * FPS), cx, cy)
        assert 0.3 <= rx <= 0.7 and ry <= 1 / 3 + 0.005, (t, rx, ry)


def test_two_people_side_by_side_are_framed_together():
    where = lambda t: [face_at(800, 400, size=120, activity=0.9 if t < 3 else 0.0),
                       face_at(1000, 400, size=120, activity=0.0 if t < 3 else 0.9)]
    plan = plan_speaker(samples(6, where), W, H, duration=6)
    assert plan.cuts == []
    for frame in (FPS, 5 * FPS):
        for cx in (800, 1000):
            rx, _ = face_center_in_crop(plan, frame, cx, 400)
            assert 0.05 <= rx <= 0.95


def test_stack_does_not_crash_when_people_change_places():
    where = lambda t: [face_at(100, 400), face_at(1100, 400)] if int(t / 0.2) % 2 else [face_at(800, 400), face_at(1800, 400)]
    assert len(plan_stack(samples(4, where), W, H)) == 2


def test_in_stack_mode_the_top_face_sits_below_the_hook():
    (x, y, w, h), _ = plan_stack(samples(4, two_people()), W, H)
    assert (400 - y) / h >= 0.55


# --- render: what reaches the video -----------------------------------------------------------------------
def grid_video(path, secs, fps, square_x):
    """A still background with no repeating pattern (a chirp: stripes closer and closer, so a shift can be
    measured without ambiguity) and a white square moving as `square_x` (in t)."""
    bg = path.with_name("chirp.png")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:s=1920x1080:d=1",
                    "-vf", "format=gray,geq=lum='128+90*sin(X*X/4000)'", "-frames:v", "1", str(bg)], check=True)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-loop", "1", "-framerate", str(fps), "-t", str(secs),
                    "-i", str(bg), "-f", "lavfi", "-i", f"color=c=white:s=160x160:r={fps}:d={secs}",
                    "-f", "lavfi", "-i", f"sine=frequency=300:duration={secs}",
                    "-filter_complex", f"[0:v][1:v]overlay=x='{square_x}':y=300[v]", "-map", "[v]", "-map", "2:a",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
                    str(path)], check=True)


def crop_shifts(clip):
    """Horizontal shift of the grid between consecutive frames of the Clip, in Clip pixels."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(clip), "-vf", "crop=1080:40:0:1500",
                          "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout
    rows = np.frombuffer(raw, np.uint8).reshape(-1, 40, 1080).mean(axis=1)
    out = []
    for a, b in zip(rows, rows[1:]):
        a, b = a - a.mean(), b - b.mean()
        best = max(range(-60, 61), key=lambda d: float((a[max(0, d):1080 + min(0, d)] * b[max(0, -d):1080 - max(0, d)]).sum()))
        out.append(abs(best))
    return out


@pytest.mark.parametrize("fps", [30, 25])
def test_in_the_rendered_clip_the_crop_moves_smoothly(tmp_path, monkeypatch, fps):
    x = lambda t: 200 + 200 * t
    grid_video(tmp_path / "v.mp4", 6, fps, "200+200*t")
    result = render_recipe(tmp_path, monkeypatch, "auto", fake_detector(lambda t: [rf.Face(x(t), 300, 160, 160)]),
                           [[0.0, 6.0]])
    shifts = crop_shifts(result.clip)
    scale = 1920 / 1000                       # Clip pixels per source pixel (crop height 1000 here)
    assert max(shifts) <= MAX_STEP * W * scale + 3, shifts
    moving = [k for k, v in enumerate(shifts) if v > 0]
    stalls = [k for k in range(moving[0], moving[-1]) if shifts[k] == 0]
    assert not stalls, shifts                  # no frame stands still in the middle of a move (stutter)


def test_a_rotated_phone_video_is_measured_upright(tmp_path):
    from content_engine.media import frame_size
    make_video(tmp_path / "flat.mp4", secs=1.0, size=(1280, 720))
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-display_rotation", "90", "-i", str(tmp_path / "flat.mp4"),
                    "-c", "copy", str(tmp_path / "rot.mp4")], check=True)
    assert frame_size(tmp_path / "rot.mp4") == (720, 1280)


def test_a_detection_that_cannot_read_the_video_is_an_error_not_no_faces(tmp_path):
    from content_engine.errors import RenderError
    (tmp_path / "broken.mp4").write_bytes(b"not a video")
    with pytest.raises(RenderError):
        rf.detect_faces([(tmp_path / "broken.mp4", 0.0, 0.0, 2.0)])
