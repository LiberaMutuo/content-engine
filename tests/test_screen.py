"""The screen layout (ticket 16): a horizontal screen recording in a panel on a dark page, zooming on the points
the Ricetta gives (zooms: [{at, box}]), Bogdan's face in a round-cornered inset when the recording has a webcam.
Tested on a synthetic screen: four coloured quarters (red, green, blue, yellow) and a magenta webcam corner."""
import json
import subprocess

import numpy as np
import pytest

from content_engine import gate
from content_engine.errors import RecipeError
from content_engine.layouts import zoom_crop
from content_engine.recipe import SCREEN_H, SCREEN_Y, load_recipe
from tests.media import frame
from tests.test_render import render, write_recipe, write_transcript

QUARTERS = {"rosso": (0, 0, "0xd02020"), "verde": (960, 0, "0x20c040"), "blu": (0, 540, "0x2040d0"),
            "giallo": (960, 540, "0xe0c020")}


def colour(rgb):
    r, g, b = (int(v) for v in rgb)
    return max((("rosso", (208, 32, 32)), ("verde", (32, 192, 64)), ("blu", (32, 64, 208)), ("giallo", (224, 192, 32)),
                ("magenta", (220, 40, 220))), key=lambda c: -sum(abs(a - b2) for a, b2 in zip((r, g, b), c[1])))[0]


@pytest.fixture(scope="module")
def screen(tmp_path_factory):
    folder = tmp_path_factory.mktemp("schermo")
    draw = ",".join(f"drawbox=x={x}:y={y}:w=960:h=540:color={c}:t=fill" for x, y, c in QUARTERS.values())
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=1920x1080:r=30:d=5",
                    "-f", "lavfi", "-i", "sine=f=220:d=5", "-vf",
                    draw + ",drawbox=x=0:y=864:w=384:h=216:color=0xdc28dc:t=fill", "-c:v", "libx264", "-preset",
                    "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(folder / "sorgente.mp4")], check=True)
    write_transcript(folder, [[0.3, 0.7, "uno"], [2.0, 2.4, "due"], [3.6, 4.0, "tre"]])
    r = render(write_recipe(folder, segments=[[0.0, 5.0]], transcript="parole.json", layout="screen",
                            face=[0.0, 0.8, 0.2, 0.2], hook=None,
                            zooms=[{"at": 1.0, "box": [0.55, 0.05, 0.4, 0.3]}, {"at": 3.0, "box": None}]), cwd=folder)
    assert r.returncode == 0, r.stdout + r.stderr
    return folder / "out" / "prova" / "prova.mp4"


def panel_colour(clip, t, fx, fy):
    """The colour at (fx, fy) of the screen panel (fractions of the panel) at second t."""
    img = frame(clip, t)
    return colour(img[SCREEN_Y + int(fy * SCREEN_H), int(fx * 1080)])


def test_the_panel_shows_the_whole_screen_before_the_first_zoom(screen):
    assert panel_colour(screen, 0.5, 0.25, 0.25) == "rosso"
    assert panel_colour(screen, 0.5, 0.75, 0.25) == "verde"
    assert panel_colour(screen, 0.5, 0.4, 0.75) == "blu"          # (left of it, the face inset)


def test_the_zoom_follows_the_points_of_the_ricetta(screen):
    for fx, fy in ((0.1, 0.1), (0.5, 0.5), (0.9, 0.1), (0.9, 0.9)):      # (the face inset is bottom-left)
        assert panel_colour(screen, 2.0, fx, fy) == "verde"      # inside the green quarter, all of the panel
    assert panel_colour(screen, 4.5, 0.25, 0.25) == "rosso"      # back out to the whole screen


def test_the_face_goes_in_an_inset_and_the_cancello_watches_only_the_panel(screen):
    img = frame(screen, 0.5)
    inset = img[SCREEN_Y + SCREEN_H - 150:SCREEN_Y + SCREEN_H - 60, 100:200]      # the webcam's corner
    assert colour(np.median(inset.reshape(-1, 3), axis=0)) == "magenta"
    info = json.loads((screen.parents[2] / "work" / "prova" / "clip.json").read_text())
    assert info["layout"] == "screen" and info["panel"] == [0, SCREEN_Y, 1080, SCREEN_Y + SCREEN_H]
    assert gate.picture_of(gate.clip_info(screen)).box == (0, SCREEN_Y, 1080, SCREEN_Y + SCREEN_H)
    assert gate.durations({"layout": "screen"}) == (15.0, 45.0)     # a reel that talks: the talk durations


@pytest.mark.parametrize("zooms, word", [
    ([{"at": 1, "box": [0.8, 0.1, 0.4, 0.4]}], "box"),
    ([{"at": -1, "box": [0.1, 0.1, 0.4, 0.4]}], "at"),
    ([{"at": 1, "box": [0.1, 0.1, 0.4]}], "box"),
    ({"at": 1}, "zooms"),
])
def test_a_wrong_zoom_is_said_plainly(tmp_path, zooms, word):
    base = {"id": "a", "source": "s.mp4", "rights": "proprio", "segments": [[0, 5]], "layout": "screen",
            "zooms": zooms}
    (tmp_path / "r.json").write_text(json.dumps(base))
    with pytest.raises(RecipeError, match=word):
        load_recipe(tmp_path / "r.json")


def test_zooms_outside_the_screen_layout_are_not_used(tmp_path):
    base = {"id": "a", "source": "s.mp4", "rights": "proprio", "segments": [[0, 5]],
            "zooms": [{"at": 1, "box": [0.1, 0.1, 0.4, 0.4]}]}
    (tmp_path / "r.json").write_text(json.dumps(base))
    assert "zooms" in load_recipe(tmp_path / "r.json").ignored


def test_a_zoom_that_changes_the_size_frame_by_frame_stays_centred(tmp_path):
    """The punch-in of every layout: crop's own iw/ih would stay those of the first frame and pull it to the
    corner."""
    out = tmp_path / "p.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    "color=c=black:s=1080x1920:r=30:d=2,drawbox=x=440:y=860:w=200:h=200:color=green:t=fill",
                    "-vf", zoom_crop(1080, 1920, "1+0.3*gte(t,1)"), "-ss", "1.5", "-frames:v", "1", str(out)],
                   check=True)
    img = np.asarray(__import__("PIL.Image", fromlist=["Image"]).open(out).convert("RGB")).astype(int)
    assert img[960, 540][1] > 100 and img[960, 540][0] < 60          # the centre is still the green square
