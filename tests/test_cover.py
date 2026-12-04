"""The cover of a reel (ticket 15): a clean frame of the Clip (the picture as framed, without subtitles and hook)
with the title in the Profilo's style, at 1080×1920 for the reel and 1080×1440 for the Instagram grid, the title
inside the band the grid shows. Tested on a synthetic clip: red for the first second, then blue."""
import json
import subprocess
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from content_engine.cover import GRID_TOP, TITLE_Y, default_y, make_covers
from content_engine.errors import RecipeError, RenderError
from content_engine.recipe import load_recipe
from tests.test_render import render, write_recipe, write_transcript

TITLE = "IL TAGLIO\nLO FA *LUI*"


def white_rows(im):
    """Rows of the image that are mostly white (the title box)."""
    a = np.asarray(im.convert("RGB")).astype(int)
    white = (a > 235).all(axis=2).mean(axis=1) > 0.3
    return np.flatnonzero(white)


@pytest.fixture(scope="module")
def covered(tmp_path_factory):
    folder = tmp_path_factory.mktemp("copertina")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0xc02020:s=720x1280:r=30:d=1",
                    "-f", "lavfi", "-i", "color=c=0x2040c0:s=720x1280:r=30:d=3", "-f", "lavfi",
                    "-i", "sine=f=220:d=4", "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]", "-map", "[v]",
                    "-map", "2:a", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    str(folder / "sorgente.mp4")], check=True)
    write_transcript(folder, [[0.2, 0.6, "uno"], [1.4, 1.8, "due"], [2.6, 3.0, "tre"]])
    r = render(write_recipe(folder, segments=[[0.0, 3.5]], transcript="parole.json", layout="center",
                            cover={"at": 2.0, "title": TITLE}), cwd=folder)
    assert r.returncode == 0, r.stdout + r.stderr
    return folder / "out" / "prova"


def test_the_cover_comes_in_both_sizes(covered):
    assert Image.open(covered / "prova.cover.jpg").size == (1080, 1920)
    assert Image.open(covered / "prova.cover-3x4.jpg").size == (1080, 1440)


def test_the_title_sits_inside_the_band_the_grid_shows(covered):
    rows = white_rows(Image.open(covered / "prova.cover.jpg"))
    assert len(rows) > 100                                  # the title box is there
    assert rows.min() > GRID_TOP and rows.max() < GRID_TOP + 1440
    grid = white_rows(Image.open(covered / "prova.cover-3x4.jpg"))
    assert grid.min() > 0 and grid.max() < 1439


def test_the_grid_cover_is_the_middle_of_the_reel_cover(covered):
    tall = np.asarray(Image.open(covered / "prova.cover.jpg").convert("RGB")).astype(int)
    grid = np.asarray(Image.open(covered / "prova.cover-3x4.jpg").convert("RGB")).astype(int)
    assert np.abs(tall[GRID_TOP:GRID_TOP + 1440] - grid).mean() < 4


def test_the_frame_is_clean_and_from_the_asked_second(covered):
    tall = np.asarray(Image.open(covered / "prova.cover.jpg").convert("RGB")).astype(int)
    top = tall[100:400]                                     # where the clip's hook box is: not on the cover
    assert (top > 235).all(axis=2).mean() < 0.01
    r, g, b = tall[60, 540]
    assert b > 150 and r < 100                              # second 2.0 of the clip: blue, not the red start


def test_a_cover_must_be_inside_the_clip_and_have_a_title(tmp_path):
    base = {"id": "a", "source": "s.mp4", "rights": "proprio", "segments": [[0, 3]]}
    for cover, word in (({"at": 5, "title": "X"}, "2,9"), ({"at": 2.95, "title": "X"}, "2,9"),
                        ({"at": 1}, "title"), ({"at": 1, "title": "X", "z": 3}, "z"),
                        ({"at": 1, "title": "X", "y": 100}, "241")):
        (tmp_path / "r.json").write_text(json.dumps({**base, "cover": cover}))
        with pytest.raises(RecipeError, match=word):
            load_recipe(tmp_path / "r.json")


def test_a_long_title_gets_smaller_and_stays_in_the_band(tmp_path):
    frame = tmp_path / "f.png"
    Image.new("RGB", (1080, 1920), (20, 30, 40)).save(frame)
    make_covers(frame, "UNA FRASE\nMOLTO LUNGA CHE\nVA SU PIÙ RIGHE\nPER PROVARE\nIL *LIMITE*\nDELLA BANDA",
                tmp_path / "c.jpg", tmp_path / "c34.jpg")
    rows = white_rows(Image.open(tmp_path / "c.jpg"))
    assert rows.min() > GRID_TOP and rows.max() < GRID_TOP + 1440


def test_a_single_word_too_long_for_the_cover_is_a_plain_error(tmp_path):
    frame = tmp_path / "f.png"
    Image.new("RGB", (1080, 1920), (20, 30, 40)).save(frame)
    with pytest.raises(RenderError, match="accorcialo"):
        make_covers(frame, "*PRECIPITEVOLISSIMEVOLMENTE*BIS", tmp_path / "c.jpg", tmp_path / "c34.jpg")


def test_the_title_goes_where_asked_and_off_the_webcam_by_default(tmp_path):
    frame = tmp_path / "f.png"
    Image.new("RGB", (1080, 1920), (20, 30, 40)).save(frame)
    make_covers(frame, "IN *ALTO*", tmp_path / "c.jpg", tmp_path / "c34.jpg", y=500)
    rows = white_rows(Image.open(tmp_path / "c.jpg"))
    assert abs((rows.min() + rows.max()) / 2 - 500) < 10
    assert default_y(SimpleNamespace(layout="split", seam=None)) < 1010 - 200     # over the game, above the webcam
    assert default_y(SimpleNamespace(layout="facefirst", seam=None)) > 820 + 200  # over the game, below the webcam
    assert default_y(SimpleNamespace(layout="center", seam=None)) == TITLE_Y
