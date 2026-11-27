"""Reframing talk (podcasts, interviews) from 16:9 to 9:16: the vertical crop follows the face, or cuts to
whoever is talking, or stacks two people one above the other.

Planning works on face samples in Clip time: [(t, [Face, ...]), ...] taken a few times a second. It is pure
and tested with fake faces; `detect_faces` (YuNet, OpenCV) fills the samples from the video."""
import statistics
from dataclasses import dataclass, field

FPS = 30
FACE_Y = 0.30            # where the face centre sits in the crop, from the top: upper third
MIN_ZOOM = 0.70          # the crop is never smaller than this share of the source height (upscaling blurs)
DEAD_ZONE = 0.06         # the crop does not move while the face stays within this share of the crop size
EASE = 0.15              # share of the remaining distance covered each frame
MAX_STEP = 0.008         # the crop never moves more than this share of the source width per frame
SMOOTH_ACTIVITY = 1.0    # seconds of mouth activity averaged to decide who is talking
SWITCH_HOLD = 1.0        # the other person must lead for this long before the crop cuts to them
MIN_SHOT = 1.5           # never two cuts closer than this
PANEL_ASPECT = 1080 / 960


@dataclass
class Face:
    x: float                 # source pixels, box top-left
    y: float
    w: float
    h: float
    score: float = 1.0
    activity: float = 0.0    # mouth movement since the previous sample (0..1)

    @property
    def cx(self):
        return self.x + self.w / 2

    @property
    def cy(self):
        return self.y + self.h / 2


@dataclass
class Plan:
    crop_w: int
    crop_h: int
    positions: list                              # [(x, y)] top-left of the crop, one per Clip frame
    cuts: list = field(default_factory=list)     # Clip times where the crop jumps on purpose (speaker change)
    found: bool = True                           # False: no face, centre crop


def _even(v):
    return int(round(v / 2)) * 2


def _crop_size(faces, src_w, src_h):
    """Crop height (9:16) that lets the usual face sit in the upper third, never below MIN_ZOOM."""
    if not faces:
        h = src_h
    else:
        cy = statistics.median(f.cy for f in faces)
        h = min(src_h, (src_h - cy) / (1 - FACE_Y), cy / FACE_Y)
        h = max(h, MIN_ZOOM * src_h)
    h = min(_even(h), src_h - src_h % 2)
    w = min(_even(h * 9 / 16), src_w - src_w % 2)
    return w, h


def _choose(faces, previous):
    """The face to follow in one sample: among the big ones (half the area of the largest or more), the one
    closest to the face followed before; the largest at the start."""
    if not faces:
        return None
    biggest = max(f.w * f.h for f in faces)
    big = [f for f in faces if f.w * f.h >= biggest / 2]
    if previous is None:
        return max(big, key=lambda f: f.w * f.h)
    return min(big, key=lambda f: (f.cx - previous[0]) ** 2 + (f.cy - previous[1]) ** 2)


def _targets(times, centres, duration):
    """Face centres per Clip frame: missing samples hold the last centre (the first known one at the start),
    between samples the centre is interpolated."""
    known = [(t, c) for t, c in zip(times, centres) if c is not None]
    frames = max(1, int(round(duration * FPS)))
    if not known:
        return [None] * frames
    out, k = [], 0
    filled = []
    last = known[0][1]
    for t, c in zip(times, centres):
        last = c if c is not None else last
        filled.append((t, last))
    for f in range(frames):
        t = f / FPS
        while k + 1 < len(filled) and filled[k + 1][0] <= t:
            k += 1
        (t0, c0) = filled[k]
        if k + 1 < len(filled) and t > t0:
            t1, c1 = filled[k + 1]
            a = (t - t0) / (t1 - t0)
            out.append((c0[0] + (c1[0] - c0[0]) * a, c0[1] + (c1[1] - c0[1]) * a))
        else:
            out.append(c0)
    return out


def _glide(targets, crop_w, crop_h, src_w, src_h):
    """Top-left positions that follow the targets: still inside the dead zone, then an eased move never
    faster than MAX_STEP per frame, always inside the frame."""
    max_x, max_y = src_w - crop_w, src_h - crop_h
    step = MAX_STEP * src_w
    dead_x, dead_y = DEAD_ZONE * crop_w, DEAD_ZONE * crop_h

    def to_xy(c):
        return (min(max_x, max(0.0, c[0] - crop_w / 2)), min(max_y, max(0.0, c[1] - FACE_Y * crop_h)))

    pos, out = None, []
    for c in targets:
        want = to_xy(c) if c is not None else (max_x / 2, max_y / 2)
        if pos is None:
            pos = want
        else:
            nx, ny = pos
            if abs(want[0] - nx) > dead_x:
                nx += max(-step, min(step, (want[0] - nx) * EASE))
            if abs(want[1] - ny) > dead_y:
                ny += max(-step, min(step, (want[1] - ny) * EASE))
            pos = (nx, ny)
        out.append((int(round(pos[0])), int(round(pos[1]))))
    return out


def plan_follow(samples, src_w, src_h, duration):
    """One person: the crop follows the main face, smoothly."""
    times, centres, chosen, prev = [], [], [], None
    for t, faces in samples:
        f = _choose(faces, prev)
        times.append(t)
        centres.append((f.cx, f.cy) if f else None)
        if f:
            chosen.append(f)
            prev = (f.cx, f.cy)
    crop_w, crop_h = _crop_size(chosen, src_w, src_h)
    if not chosen:
        frames = max(1, int(round(duration * FPS)))
        centre = (round((src_w - crop_w) / 2), round((src_h - crop_h) / 2))
        return Plan(crop_w, crop_h, [centre] * frames, found=False)
    return Plan(crop_w, crop_h, _glide(_targets(times, centres, duration), crop_w, crop_h, src_w, src_h))


def _two_tracks(samples, src_w):
    """The left and right person (their usual horizontal centres), or None if there is only one person.
    Two people means two faces seen at the same moment, often (a third of the samples with a face) and
    far enough apart: one person walking across the frame is not two people."""
    with_faces = [faces for _, faces in samples if faces]
    pairs = [sorted(f.cx for f in faces) for faces in with_faces if len(faces) >= 2]
    if not with_faces or len(pairs) < max(2, 0.33 * len(with_faces)):
        return None
    left = statistics.median(p[0] for p in pairs)
    right = statistics.median(p[-1] for p in pairs)
    if right - left < 0.15 * src_w:
        return None
    return left, right


def _per_track(samples, centres_x, src_w):
    """For each person: their face in every sample (or None)."""
    out = []
    for cx in centres_x:
        track = []
        for _, faces in samples:
            near = [f for f in faces if abs(f.cx - cx) < 0.15 * src_w]
            track.append(min(near, key=lambda f: abs(f.cx - cx)) if near else None)
        out.append(track)
    return out


def plan_speaker(samples, src_w, src_h, duration):
    """Two people: the crop shows whoever is talking (more mouth movement), cutting between them only
    when the other one leads for SWITCH_HOLD seconds and the last cut is MIN_SHOT seconds old.
    With one person it is plan_follow."""
    tracks_x = _two_tracks(samples, src_w)
    if not tracks_x:
        return plan_follow(samples, src_w, src_h, duration)
    tracks = _per_track(samples, tracks_x, src_w)
    times = [t for t, _ in samples]
    every = [f for track in tracks for f in track if f]
    crop_w, crop_h = _crop_size(every, src_w, src_h)
    paths = [_glide(_targets(times, [(f.cx, f.cy) if f else None for f in track], duration),
                    crop_w, crop_h, src_w, src_h) for track in tracks]

    # who leads, sample by sample, on mouth activity averaged over SMOOTH_ACTIVITY seconds
    half = SMOOTH_ACTIVITY / 2
    leader = []
    for t in times:
        means = []
        for track in tracks:
            vals = [f.activity for tt, f in zip(times, track) if f and abs(tt - t) <= half]
            means.append(statistics.fmean(vals) if vals else 0.0)
        leader.append(0 if means[0] >= means[1] else 1)

    active, last_cut, run_start, cuts, timeline = leader[0], -MIN_SHOT, None, [], []
    for t, lead in zip(times, leader):
        if lead != active:
            run_start = t if run_start is None else run_start
            if t - run_start >= SWITCH_HOLD and run_start - last_cut >= MIN_SHOT:
                active, last_cut = lead, run_start          # cut back to when they started talking
                cuts.append(round(run_start, 3))
                timeline.append((run_start, active))
                run_start = None
        else:
            run_start = None
    switches = [(0.0, leader[0])] + timeline
    positions = []
    for frame in range(len(paths[0])):
        t = frame / FPS
        who = [w for s, w in switches if s <= t][-1]
        positions.append(paths[who][frame])
    return Plan(crop_w, crop_h, positions, cuts=cuts)


def plan_stack(samples, src_w, src_h):
    """Two people one above the other: a fixed 9:8 panel per person (left on top), or None with one person."""
    tracks_x = _two_tracks(samples, src_w)
    if not tracks_x:
        return None
    panels = []
    for track in _per_track(samples, tracks_x, src_w):
        faces = [f for f in track if f]
        cx, cy = statistics.median(f.cx for f in faces), statistics.median(f.cy for f in faces)
        fh = statistics.median(f.h for f in faces)
        h = min(src_h, max(fh * 3.2, 0.45 * src_h))
        w = h * PANEL_ASPECT
        if w > src_w:
            w, h = src_w, src_w / PANEL_ASPECT
        w, h = _even(w), _even(h)
        x = min(src_w - w, max(0, cx - w / 2))
        y = min(src_h - h, max(0, cy - 0.40 * h))
        panels.append((int(round(x)), int(round(y)), w, h))
    return panels


# --- detection: YuNet on a few frames per second -------------------------------------------------------------
from pathlib import Path as _Path

MODEL = _Path(__file__).resolve().parents[1] / "assets" / "models" / "face_detection_yunet_2023mar.onnx"
ANALYSIS_W = 640            # YuNet finds faces of ~10-300 px: analyse frames this wide
MIN_SCORE = 0.7


def _frame_size(path):
    import json
    import subprocess
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                        "-of", "json", str(path)], capture_output=True, text=True)
    s = json.loads(r.stdout)["streams"][0]
    return int(s["width"]), int(s["height"])


def _mouth(gray, face_row, scale):
    """The mouth area of a YuNet face (from the two mouth corners), as a small normalised grey patch."""
    import cv2
    import numpy as np
    rx, ry, lx, ly = (face_row[10] / scale, face_row[11] / scale, face_row[12] / scale, face_row[13] / scale)
    width = max(4.0, abs(lx - rx))
    x0, x1 = int(min(rx, lx) - 0.25 * width), int(max(rx, lx) + 0.25 * width)
    y0, y1 = int((ry + ly) / 2 - 0.35 * width), int((ry + ly) / 2 + 0.55 * width)
    h, w = gray.shape
    patch = gray[max(0, y0):min(h, y1), max(0, x0):min(w, x1)]
    if patch.size == 0:
        return None
    return cv2.resize(patch, (32, 16)).astype(np.float32)


def detect_faces(inputs, step=0.2):
    """Faces every `step` seconds of the Clip. `inputs` are the render inputs `(file, offset, a, b)`: the
    Segmento a..b (Sorgente time) inside `file`, which starts at Sorgente time `offset`. Returns
    [(clip_time, [Face])], faces in the file's pixels, with `activity` = how much the mouth moved."""
    import subprocess
    import cv2
    import numpy as np
    out, clip_t = [], 0.0
    detector = None
    for part, offset, a, b in inputs:
        src_w, src_h = _frame_size(part)
        aw = ANALYSIS_W if src_w > ANALYSIS_W else src_w - src_w % 2
        ah = int(round(src_h * aw / src_w / 2)) * 2
        scale = aw / src_w
        if detector is None:
            detector = cv2.FaceDetectorYN.create(str(MODEL), "", (aw, ah), MIN_SCORE)
        detector.setInputSize((aw, ah))
        raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{a - offset:.3f}", "-to", f"{b - offset:.3f}",
                              "-i", str(part), "-vf", f"fps={1 / step},scale={aw}:{ah}", "-f", "rawvideo",
                              "-pix_fmt", "bgr24", "-"], capture_output=True).stdout
        frame_bytes = aw * ah * 3
        previous = []                              # [(cx, cy, mouth patch)] of the last sample
        for k in range(len(raw) // frame_bytes):
            frame = np.frombuffer(raw, np.uint8, frame_bytes, k * frame_bytes).reshape(ah, aw, 3)
            found = detector.detect(frame)[1]
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces, now = [], []
            for row in (found if found is not None else []):
                x, y, w, h = (float(v) / scale for v in row[:4])
                mouth = _mouth(gray, row, 1.0)
                cx, cy = x + w / 2, y + h / 2
                activity = 0.0
                near = [p for p in previous if abs(p[0] - cx) < 0.1 * src_w and abs(p[1] - cy) < 0.1 * src_h]
                if mouth is not None and near and near[0][2] is not None:
                    activity = float(min(1.0, np.abs(mouth - near[0][2]).mean() / 255 * 4))
                faces.append(Face(x, y, w, h, score=float(row[14]), activity=activity))
                now.append((cx, cy, mouth))
            previous = now
            out.append((round(clip_t + k * step, 3), faces))
        clip_t += b - a
    return out
