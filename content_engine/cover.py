"""The cover of a reel (Ricetta: "cover": {"at", "title", "y"}): a clean frame of the Clip, as framed but without
subtitles, hook or logo, with the title in the Profilo's hook box. Two sizes: 1080×1920 for the reel and 1080×1440
for the Instagram grid, which shows the middle 3:4 of a reel. The title stays inside that band; by default it also
stays off the face and off what Instagram lays over a full-screen reel (the caption at the bottom, the buttons on
the right)."""
from PIL import Image

from content_engine import overlays
from content_engine.errors import RenderError
from content_engine.layouts import seam
from content_engine.overlays import Brand

W, H = 1080, 1920
GRID_H = 1440                   # the Instagram grid: the middle 3:4 of the reel
GRID_TOP = (H - GRID_H) // 2
MARGIN = 60                     # the title keeps this far from the band's edges
TITLE_Y = 1060                  # its centre in the talk layouts: under the face (upper third), over the caption
TITLE_W = 860                   # the box at most this wide: clear of the buttons on the right of a full-screen reel
TITLE_H = 380                   # and this tall: between the face and the caption
BOX_PAD = 34                    # overlays.hook_box's side padding
TITLE_SIZE, MIN_SIZE, STEP = 120, 52, 6     # big: a cover is read small, in a grid
QUALITY = 92
COVER, GRID_COVER = ".cover.jpg", ".cover-3x4.jpg"     # out/<id>/<id>.cover.jpg, out/<id>/<id>.cover-3x4.jpg


def covers(clip_dir, clip_id):
    """Where the render writes the two covers of a Clip."""
    return clip_dir / f"{clip_id}{COVER}", clip_dir / f"{clip_id}{GRID_COVER}"


def default_y(recipe):
    """Where the title of a Ricetta's cover goes by default: in a game layout over the game, never over the
    webcam."""
    if recipe.layout == "split":                    # the game above, the webcam from the seam down
        return (GRID_TOP + seam(recipe)) // 2
    if recipe.layout == "facefirst":                # the webcam above, the game from the seam down
        return (seam(recipe) + GRID_TOP + GRID_H) // 2
    return TITLE_Y


def make_covers(frame, title, out, out_grid, brand=Brand(), upper=True, y=TITLE_Y, work=None):
    """Write the reel cover `out` (1080×1920) and the grid cover `out_grid` (1080×1440) from the clean frame
    `frame` (a 1080×1920 image) and the `title` ("\\n" breaks the line, *word* is the accent), centred on `y` and
    kept inside the grid's band."""
    picture = Image.open(frame).convert("RGB").resize((W, H))
    box_path = (work or out.parent) / f"{out.stem}.title.png"
    size = TITLE_SIZE
    while True:
        w, h = overlays.hook_box(box_path, title, upper=upper, brand=brand, size=size, max_w=TITLE_W - 2 * BOX_PAD)
        if (w <= TITLE_W and h <= TITLE_H) or size - STEP < MIN_SIZE:
            break
        size -= STEP
    if w > W - 2 * MARGIN or h > GRID_H - 2 * MARGIN:
        box_path.unlink(missing_ok=True)
        raise RenderError(f"il titolo della copertina non ci sta nemmeno piccolo ({w}×{h} px): accorcialo o "
                          "spezzalo con \\n (una parola lunghissima non va a capo da sola)")
    top = min(max(round(y - h / 2), GRID_TOP + MARGIN), GRID_TOP + GRID_H - MARGIN - h)
    box = Image.open(box_path)
    picture.paste(box, ((W - w) // 2, top), box)
    box_path.unlink(missing_ok=True)
    picture.save(out, quality=QUALITY)
    picture.crop((0, GRID_TOP, W, GRID_TOP + GRID_H)).save(out_grid, quality=QUALITY)
    return out, out_grid
