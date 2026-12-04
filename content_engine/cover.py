"""The cover of a reel (Ricetta: "cover": {"at", "title"}): a clean frame of the Clip, as framed but without
subtitles, hook or logo, with the title in the Profilo's hook box. Two sizes: 1080×1920 for the reel and 1080×1440
for the Instagram grid, which shows the middle 3:4 of a reel. The title stays inside that band."""
from PIL import Image

from content_engine import overlays
from content_engine.overlays import Brand

W, H = 1080, 1920
GRID_H = 1440                   # the Instagram grid: the middle 3:4 of the reel
GRID_TOP = (H - GRID_H) // 2
MARGIN = 60                     # the title keeps this far from the band's edges
TITLE_Y = 1180                  # the title's centre: under the face, which sits in the upper third
TITLE_SIZE = 120                # big: a cover is read small, in a grid
MIN_SIZE = 52
QUALITY = 92


def _title(path, text, brand, size):
    w, h = overlays.hook_box(path, text, upper=True, brand=brand, size=size, max_w=W - 2 * MARGIN - 70)
    return w, h


def make_covers(frame, title, out, out_grid, brand=Brand(), work=None):
    """Write the reel cover `out` (1080×1920) and the grid cover `out_grid` (1080×1440) from the clean frame
    `frame` (a 1080×1920 image) and the `title` ("\\n" breaks the line, *word* is the accent)."""
    picture = Image.open(frame).convert("RGB").resize((W, H))
    box_path = (work or out.parent) / f"{out.stem}.title.png"
    size, band = TITLE_SIZE, GRID_H - 2 * MARGIN
    while True:
        w, h = _title(box_path, title, brand, size)
        if h <= band or size <= MIN_SIZE:
            break
        size -= 6
    top = min(max(TITLE_Y - h // 2, GRID_TOP + MARGIN), GRID_TOP + GRID_H - MARGIN - h)
    box = Image.open(box_path)
    picture.paste(box, ((W - w) // 2, top), box)
    box_path.unlink(missing_ok=True)
    picture.save(out, quality=QUALITY)
    picture.crop((0, GRID_TOP, W, GRID_TOP + GRID_H)).save(out_grid, quality=QUALITY)
    return out, out_grid
