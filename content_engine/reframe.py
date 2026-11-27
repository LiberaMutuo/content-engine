"""Reframing talk (podcasts, interviews) from 16:9 to 9:16.

Modes (the Ricetta's "reframe"): "auto" follows the face; with two people it cuts to whoever is talking, or
frames both when they sit close together; "stack" puts two people one above the other.

Planning is pure and works on face samples in Clip time, [(t, [Face, ...]), ...], a few per second; it is
tested with fake faces. `detect_faces` fills the samples from the video with YuNet (OpenCV, on CPU).
Hard cuts: at every Segmento start and at every camera change (the face jumps) the crop jumps with it;
everywhere else it glides, never faster than MAX_STEP per frame."""
import statistics
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from content_engine.errors import RenderError
from content_engine.geometry import CLIP_H, CLIP_W, FPS
from content_engine.media import frame_size

FACE_Y = 0.30            # face centre from the top of the crop: upper third, with room for the dead zone
DEAD_X, DEAD_Y = 0.06, 0.03   # the crop stays still while the face moves less than this share of the crop
EASE = 0.15              # share of the remaining distance covered each frame
MAX_STEP = 0.008         # the crop never moves more than this share of the source width per frame
MIN_ZOOM = 0.60          # the crop is never smaller than this share of the largest possible one (blur)
FACE_ROOM = 1.5          # the crop is at least this many face widths wide
CAMERA_JUMP = 0.25       # the face moving more than this share of the frame between samples is a camera change
SMOOTH_ACTIVITY = 1.0    # seconds of mouth activity averaged to decide who is talking
SWITCH_HOLD = 1.0        # the other person must lead for this long before the crop cuts to them
MIN_SHOT = 1.5           # never two cuts closer than this (the start of the Clip counts)
TOGETHER = 0.8           # two faces whose span fits in this share of the crop width are framed together
PANEL_ASPECT = CLIP_W / (CLIP_H // 2)
TOP_FACE_Y, BOTTOM_FACE_Y = 0.62, 0.40   # stack: the top face sits below the hook, the bottom one above centre
MODEL = Path(__file__).resolve().parents[1] / "assets" / "models" / "face_detection_yunet_2023mar.onnx"
ANALYSIS_W = 640         # YuNet finds faces of ~10-300 px: analyse frames this wide
MIN_SCORE = 0.7
LOW_FACE_NOTE = ("reframe: il volto non sta nel terzo superiore del ritaglio (è troppo in basso o troppo grande "
                 "nel video): guarda i fotogrammi")


@dataclass
class Face:
    x: float                 # source pixels, box top-left
    y: float
    w: float
    h: float
    activity: float = 0.0    # how much the mouth moved since the previous sample, beyond the head (0..1)

    @property
    def cx(self):
        return self.x + self.w / 2

    @property
    def cy(self):
        return self.y + self.h / 2


@dataclass
class Plan:
    """A moving 9:16 crop: its top-left corner for every Clip frame."""
    crop_w: int
    crop_h: int
    positions: list
    cuts: list = field(default_factory=list)      # Clip times where the crop jumps on purpose
    found: bool = True                            # False: no face, centre crop
    notes: list = field(default_factory=list)     # lines for Bogdan


def _even(v):
    return int(round(v / 2)) * 2


def _frames(duration):
    return max(1, int(round(duration * FPS)))


def _crop_size(people, src_w, src_h):
    """The 9:16 crop: as large as possible (less blur) while each person's usual face can sit in the upper
    third, but never smaller than MIN_ZOOM of the largest crop nor narrower than FACE_ROOM face widths.
    `people` is a list of face lists, one per person. Returns (w, h, note or None)."""
    max_h = min(src_h, src_w * 16 / 9)
    h, note = max_h, None
    people = [faces for faces in people if faces]
    if people:
        cy = max(statistics.median(f.cy for f in faces) for faces in people)       # the lowest face rules
        face_w = max(statistics.median(f.w for f in faces) for faces in people)
        below = (src_h - cy) / (1 - FACE_Y)            # tallest crop with the face at FACE_Y and room below
        smallest = min(max_h, max(MIN_ZOOM * max_h, face_w * FACE_ROOM * 16 / 9))
        h = max(smallest, min(max_h, below, cy / FACE_Y))
        if below < smallest:
            note = LOW_FACE_NOTE
    h = min(_even(h), src_h - src_h % 2)
    w = min(_even(h * 9 / 16), src_w - src_w % 2)
    return w, h, note


def _is_vertical(src_w, src_h):
    return abs(src_w / src_h - 9 / 16) <= 0.01


def _whole_frame(src_w, src_h, duration):
    return Plan(src_w - src_w % 2, src_h - src_h % 2, [(0, 0)] * _frames(duration))


def _choose(faces, previous):
    """The face to follow in one sample: among the big ones (half the area of the largest or more), the one
    closest to the face followed before; the largest at the start of a shot."""
    if not faces:
        return None
    biggest = max(f.w * f.h for f in faces)
    big = [f for f in faces if f.w * f.h >= biggest / 2]
    if previous is None:
        return max(big, key=lambda f: f.w * f.h)
    return min(big, key=lambda f: (f.cx - previous[0]) ** 2 + (f.cy - previous[1]) ** 2)


def _shot_of(t, cuts):
    return sum(1 for c in cuts if c <= t + 1e-9)


def _targets(times, centres, duration, cuts):
    """Face centre for every Clip frame. Inside a shot (between cuts) a lost face holds its last centre (the
    first one seen, at the start of the shot) and samples are blended; nothing is blended across a cut.
    A shot with no face at all keeps the centre of the shot before it."""
    filled, carry = [], None
    for shot in sorted({_shot_of(t, cuts) for t in times}):
        rows = [(t, c) for t, c in zip(times, centres) if _shot_of(t, cuts) == shot]
        last = next((c for _, c in rows if c is not None), carry)
        for t, c in rows:
            last = c if c is not None else last
            filled.append((t, shot, last))
        carry = last
    out, k = [], 0
    for frame in range(_frames(duration)):
        t = frame / FPS
        while k + 1 < len(filled) and filled[k + 1][0] <= t + 1e-9:
            k += 1
        t0, shot0, c0 = filled[k]
        nxt = filled[k + 1] if k + 1 < len(filled) else None
        if nxt and nxt[1] != shot0 and _shot_of(t, cuts) == nxt[1]:
            out.append(nxt[2])                    # after a cut, before the new shot's first sample
        elif c0 is not None and nxt and nxt[1] == shot0 and nxt[2] is not None and t > t0:
            a = (t - t0) / (nxt[0] - t0)
            out.append((c0[0] + (nxt[2][0] - c0[0]) * a, c0[1] + (nxt[2][1] - c0[1]) * a))
        else:
            out.append(c0)
    return out


def _glide(targets, crop_w, crop_h, src_w, src_h, cuts):
    """Top-left corners that follow the targets: still inside the dead zone, then an eased move never faster
    than MAX_STEP per frame; at a cut the crop jumps straight to the target."""
    max_x, max_y = src_w - crop_w, src_h - crop_h
    step = MAX_STEP * src_w
    cut_frames = {int(round(c * FPS)) for c in cuts}

    def corner(c):
        return min(max_x, max(0.0, c[0] - crop_w / 2)), min(max_y, max(0.0, c[1] - FACE_Y * crop_h))

    pos, out = None, []
    for frame, c in enumerate(targets):
        if c is None:
            want = pos if pos is not None else (max_x / 2, max_y / 2)
        else:
            want = corner(c)
        if pos is None or frame in cut_frames:
            pos = want
        else:
            x, y = pos
            if abs(want[0] - x) > DEAD_X * crop_w:
                x += max(-step, min(step, (want[0] - x) * EASE))
            if abs(want[1] - y) > DEAD_Y * crop_h:
                y += max(-step, min(step, (want[1] - y) * EASE))
            pos = (x, y)
        out.append((int(round(pos[0])), int(round(pos[1]))))
    return out


def _camera_cuts(times, centres, src_w, src_h):
    """Times where the followed face jumps further than a person moves between two samples."""
    cuts, prev = [], None
    for t, c in zip(times, centres):
        if c is None:
            continue
        if prev and (abs(c[0] - prev[0]) > CAMERA_JUMP * src_w or abs(c[1] - prev[1]) > CAMERA_JUMP * src_h):
            cuts.append(round(t, 3))
        prev = c
    return cuts


def plan_follow(samples, src_w, src_h, duration, cuts=()):
    """One person: the crop follows the main face, jumping at the given cuts (Segmento starts, Clip time)
    and at camera changes. A source already 9:16 is left whole."""
    if _is_vertical(src_w, src_h):
        return _whole_frame(src_w, src_h, duration)
    times, centres, chosen, prev = [], [], [], None
    for t, faces in samples:
        if any((times[-1] if times else -1.0) < c <= t for c in cuts):
            prev = None                                   # a new Segmento: pick the main face again
        f = _choose(faces, prev)
        times.append(t)
        centres.append((f.cx, f.cy) if f else None)
        if f:
            chosen.append(f)
            prev = (f.cx, f.cy)
    crop_w, crop_h, note = _crop_size([chosen], src_w, src_h)
    if not chosen:
        centre = (round((src_w - crop_w) / 2), round((src_h - crop_h) / 2))
        return Plan(crop_w, crop_h, [centre] * _frames(duration), found=False)
    every_cut = sorted({round(c, 3) for c in [*cuts, *_camera_cuts(times, centres, src_w, src_h)]
                        if 0 < c < duration})
    positions = _glide(_targets(times, centres, duration, every_cut), crop_w, crop_h, src_w, src_h, every_cut)
    return Plan(crop_w, crop_h, positions, cuts=every_cut, notes=[note] if note else [])


def _pairs(samples):
    """Samples where two or more faces are seen at once: (t, left-most face, right-most face)."""
    out = []
    for t, faces in samples:
        if len(faces) >= 2:
            ordered = sorted(faces, key=lambda f: f.cx)
            out.append((t, ordered[0], ordered[-1]))
    return out


def _two_people(samples):
    """Two faces seen together often: in a third of the samples with a face, at least. One person walking
    across the frame is not two people."""
    with_faces = sum(1 for _, faces in samples if faces)
    return with_faces > 0 and len(_pairs(samples)) >= max(2, with_faces / 3)


def _pair_box(samples):
    """For two people sitting close: one box around both faces per sample (lost when only one is seen)."""
    out = []
    for t, faces in samples:
        if len(faces) < 2:
            out.append((t, []))
            continue
        x0, y0 = min(f.x for f in faces), min(f.y for f in faces)
        x1, y1 = max(f.x + f.w for f in faces), max(f.y + f.h for f in faces)
        size = statistics.median(f.w for f in faces)
        out.append((t, [Face((x0 + x1 - size) / 2, (y0 + y1 - size) / 2, size, size)]))
    return out


def _leaders(times, tracks):
    """Per sample, who is talking (0 = left, 1 = right): the higher mouth activity over SMOOTH_ACTIVITY
    seconds. None when neither face is seen around that moment."""
    half, out = SMOOTH_ACTIVITY / 2, []
    for t in times:
        means = []
        for track in tracks:
            seen = [f.activity for tt, f in zip(times, track) if f and abs(tt - t) <= half]
            means.append(statistics.fmean(seen) if seen else None)
        if means[0] is None and means[1] is None:
            out.append(None)
        else:
            out.append(0 if (means[1] is None or (means[0] is not None and means[0] >= means[1])) else 1)
    return out


def plan_speaker(samples, src_w, src_h, duration, cuts=()):
    """Two people. Close together: one crop frames both. Apart: the crop shows whoever is talking and cuts
    to the other one when they lead for SWITCH_HOLD seconds, never two cuts closer than MIN_SHOT; the cut
    goes back to when they started talking. One person: plan_follow."""
    if _is_vertical(src_w, src_h) or not _two_people(samples):
        return plan_follow(samples, src_w, src_h, duration, cuts)
    pairs = _pairs(samples)
    left_x = statistics.median(left.cx for _, left, _ in pairs)
    right_x = statistics.median(right.cx for _, _, right in pairs)
    face_w = statistics.median(f.w for _, faces in samples for f in faces)
    if right_x - left_x + face_w <= TOGETHER * _crop_size([], src_w, src_h)[0]:
        together = plan_follow(_pair_box(samples), src_w, src_h, duration, cuts)
        if right_x - left_x + face_w <= TOGETHER * together.crop_w:
            return together

    times = [t for t, _ in samples]
    homes = (left_x, right_x)
    tracks = [[], []]
    for _, faces in samples:
        sides = [None, None]
        for f in faces:
            side = 0 if abs(f.cx - left_x) <= abs(f.cx - right_x) else 1
            if sides[side] is None or abs(f.cx - homes[side]) < abs(sides[side].cx - homes[side]):
                sides[side] = f
        tracks[0].append(sides[0])
        tracks[1].append(sides[1])
    crop_w, crop_h, note = _crop_size([[f for f in track if f] for track in tracks], src_w, src_h)
    shot_cuts = sorted({round(c, 3) for c in cuts if 0 < c < duration})
    paths = [_glide(_targets(times, [(f.cx, f.cy) if f else None for f in track], duration, shot_cuts),
                    crop_w, crop_h, src_w, src_h, shot_cuts) for track in tracks]

    leaders = _leaders(times, tracks)
    active = next((who for who in leaders if who is not None), 0)
    last_cut, run_start, prev_t = 0.0, None, -1.0
    timeline, speaker_cuts = [(0.0, active)], []
    for t, lead in zip(times, leaders):
        lead = active if lead is None else lead
        shot_start = next((c for c in shot_cuts if prev_t < c <= t), None)
        if shot_start is not None:                        # a new Segmento starts on whoever is talking
            active, last_cut, run_start = lead, shot_start, None
            timeline.append((shot_start, active))
        elif lead != active:
            run_start = t if run_start is None else run_start
            if t - run_start >= SWITCH_HOLD - 1e-9 and t >= last_cut + MIN_SHOT - 1e-9:
                cut = round(max(run_start, last_cut + MIN_SHOT), 3)
                active, last_cut, run_start = lead, cut, None
                speaker_cuts.append(cut)
                timeline.append((cut, active))
        else:
            run_start = None
        prev_t = t
    positions = []
    for frame in range(len(paths[0])):
        t = frame / FPS
        who = [w for start, w in timeline if start <= t + 1e-9][-1]
        positions.append(paths[who][frame])
    return Plan(crop_w, crop_h, positions, cuts=sorted(set(shot_cuts + speaker_cuts)), notes=[note] if note else [])


def _panel(cx, cy, face_h, face_y, src_w, src_h):
    h = min(src_h, max(face_h * 3.2, 0.45 * src_h))
    w = h * PANEL_ASPECT
    if w > src_w:
        w, h = src_w, src_w / PANEL_ASPECT
    w, h = min(_even(w), src_w - src_w % 2), min(_even(h), src_h - src_h % 2)
    x = min(src_w - w, max(0, cx - w / 2))
    y = min(src_h - h, max(0, cy - face_y * h))
    return int(round(x)), int(round(y)), w, h


def plan_stack(samples, src_w, src_h):
    """Two people one above the other: a fixed panel (x, y, w, h) each, the left person on top with the face
    below the hook, the right one under it. None when there is only one person. The panels do not move."""
    if not _two_people(samples):
        return None
    pairs = _pairs(samples)
    left = [f for _, f, _ in pairs]
    right = [f for _, _, f in pairs]
    med = statistics.median
    return (_panel(med(f.cx for f in left), med(f.cy for f in left), med(f.h for f in left), TOP_FACE_Y,
                   src_w, src_h),
            _panel(med(f.cx for f in right), med(f.cy for f in right), med(f.h for f in right), BOTTOM_FACE_Y,
                   src_w, src_h))


# --- detection: YuNet a few times per second ---------------------------------------------------------------
def _patch(gray, x0, y0, x1, y1, size):
    import cv2
    import numpy as np
    h, w = gray.shape
    p = gray[max(0, int(y0)):min(h, int(y1)), max(0, int(x0)):min(w, int(x1))]
    return cv2.resize(p, size).astype(np.float32) if p.size else None


def _mouth_and_face(gray, row):
    """Small grey patches of the mouth (from YuNet's two mouth corners) and of the whole face: comparing the
    two tells a talking mouth from a moving head or a noisy camera."""
    rx, ry, lx, ly = row[10], row[11], row[12], row[13]
    width = max(4.0, abs(lx - rx))
    mouth = _patch(gray, min(rx, lx) - 0.25 * width, (ry + ly) / 2 - 0.35 * width,
                   max(rx, lx) + 0.25 * width, (ry + ly) / 2 + 0.55 * width, (32, 16))
    face = _patch(gray, row[0], row[1], row[0] + row[2], row[1] + row[3], (32, 32))
    return mouth, face


def _activity(now, before):
    """How much the mouth changed beyond the change of the whole face, 0..1."""
    import numpy as np
    if before is None or any(p is None for p in (*now, *before)):
        return 0.0
    mouth = float(np.abs(now[0] - before[0]).mean())
    face = float(np.abs(now[1] - before[1]).mean())
    return max(0.0, min(1.0, (mouth - face) / 255 * 6))


def detect_faces(inputs, step=0.2):
    """Faces every `step` seconds of the Clip. `inputs` are the render inputs `(file, offset, a, b)`: the
    Segmento a..b (Sorgente time) inside `file`, which starts at Sorgente time `offset`. Returns
    [(clip_time, [Face])], boxes in the file's upright pixels. Frames are read one at a time; a file that
    cannot be read is an error, not "no faces"."""
    import cv2
    import numpy as np
    out, clip_t, detector = [], 0.0, None
    for part, offset, a, b in inputs:
        src_w, src_h = frame_size(part)
        aw = min(ANALYSIS_W, src_w - src_w % 2)
        ah = _even(src_h * aw / src_w)
        scale = aw / src_w
        if detector is None:
            cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)   # no backend chatter for Bogdan
            detector = cv2.FaceDetectorYN.create(str(MODEL), "", (aw, ah), MIN_SCORE)
        detector.setInputSize((aw, ah))
        proc = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-ss", f"{a - offset:.3f}", "-to",
                                 f"{b - offset:.3f}", "-i", str(part), "-vf", f"fps={1 / step},scale={aw}:{ah}",
                                 "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        size, count, previous = aw * ah * 3, 0, []
        while True:
            raw = proc.stdout.read(size)
            if len(raw) < size:
                break
            frame = np.frombuffer(raw, np.uint8).reshape(ah, aw, 3)
            found = detector.detect(frame)[1]
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces, seen = [], []
            for row in (found if found is not None else []):
                patches = _mouth_and_face(gray, row)
                x, y, w, h = (float(v) / scale for v in row[:4])
                cx, cy = x + w / 2, y + h / 2
                near = min(previous, key=lambda p: (p[0] - cx) ** 2 + (p[1] - cy) ** 2, default=None)
                same = near is not None and abs(near[0] - cx) < 0.1 * src_w and abs(near[1] - cy) < 0.1 * src_h
                faces.append(Face(x, y, w, h, activity=_activity(patches, near[2] if same else None)))
                seen.append((cx, cy, patches))
            previous = seen
            out.append((round(clip_t + count * step, 3), faces))
            count += 1
        err = proc.stderr.read().decode(errors="replace").strip()
        if proc.wait() != 0 or count == 0:
            raise RenderError(f"non riesco a leggere i fotogrammi di {Path(part).name} per cercare i volti: "
                              f"{err[-200:] or 'nessun fotogramma'}")
        clip_t += b - a
    return out
