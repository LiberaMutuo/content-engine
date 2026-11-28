"""The Studio's styles, tested from outside on synthetic stream videos: a Ricetta in, a Clip out, its pixels and
its sound checked where each element must be. The game is blue, the webcam orange, a white square in the middle
of the game; the logo is magenta."""
import json
import re
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from content_engine.errors import RecipeError
from content_engine.recipe import load_recipe
from content_engine.render import render
from tests.media import fps_of, frame, make_game_video, probe

FACE = [0.0, 0.056, 0.15, 0.224]
WORDS = [[0.3, 0.6, "what"], [0.7, 1.0, "a"], [1.1, 1.5, "shot"], [2.0, 2.4, "no"], [2.5, 2.9, "fucking"],
         [3.0, 3.4, "way"], [3.5, 3.8, "bro"]]


def count(img, box, test):
    x0, y0, x1, y1 = box
    sub = img[y0:y1, x0:x1].astype(int)
    return int(test(sub[..., 0], sub[..., 1], sub[..., 2]).sum())


def white(r, g, b):
    return (r > 232) & (g > 232) & (b > 232)


def red(r, g, b):
    return (r > 185) & (g < 95) & (b < 105)


def green(r, g, b):
    return (g > 140) & (r < 140) & (b < 150) & (g - r > 40)


def yellow(r, g, b):
    return (r > 200) & (g > 160) & (b < 90)


def lime(r, g, b):
    return (g > 215) & (r > 140) & (r < 235) & (b < 130)


def magenta(r, g, b):
    return (r > 200) & (g < 80) & (b > 200)


def is_blue(c):
    return c[2] > 120 and c[0] < 80 and c[1] < 120


def is_orange(c):
    return c[0] > 200 and 90 < c[1] < 180 and c[2] < 70


def is_dark(c):
    return max(c) < 35


def at(img, x, y):
    return tuple(int(v) for v in img[y, x])


def run(folder, source="game.mp4", **fields):
    recipe = {"id": "s", "source": source, "rights": "campagna", "transcript": "parole.json",
              "segments": [[0.0, 4.0]], "hook": "WHAT A *SHOT* 💚", **fields}
    (folder / "parole.json").write_text(json.dumps({"language": "en", "words": WORDS}))
    (folder / "r.json").write_text(json.dumps(recipe, ensure_ascii=False))
    with pytest.MonkeyPatch.context() as mp:
        mp.chdir(folder)
        return render(load_recipe(folder / "r.json"))


def dialogue(result, style):
    ass = result.clip.with_suffix(".ass").read_text(encoding="utf-8")
    return [l for l in ass.splitlines() if l.startswith("Dialogue") and f",{style}," in l]


def seconds(ass_time):
    h, m, s = ass_time.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def magenta_logo(path):
    Image.new("RGB", (300, 100), (255, 0, 255)).save(path)
    return path.name


# --- split: game on top, webcam below, with everything on --------------------------------------------------------
@pytest.fixture(scope="module")
def split(tmp_path_factory):
    folder = tmp_path_factory.mktemp("split")
    make_game_video(folder / "game.mp4", secs=4.0, fps=60)
    result = run(folder, layout="split", face=FACE, captions="boxed", sfx="meme", fx=["punch"],
                 beats={"punch": [[1.0, 1.6]], "payoff": [1.2]},
                 notes=[{"from": 0.5, "to": 2.5, "text": "he's on the excavator,\nshe's giving the orders",
                         "y": 760}],
                 ask={"text": "WOULD YOU\nTAKE THE SHOT?", "secs": 1.0}, ad=True,
                 logo={"file": magenta_logo(folder / "logo.png"), "w": 380, "y": 176})
    return folder, result


def test_split_is_a_vertical_clip_at_60_fps_from_a_60_fps_stream(split):
    _, result = split
    p = probe(result.clip)
    assert (p["width"], p["height"]) == (1080, 1920) and p["duration"] == pytest.approx(4.0, abs=0.08)
    assert fps_of(result.clip) == pytest.approx(60)


def test_split_puts_the_game_on_top_and_the_webcam_below(split):
    img = frame(split[1].clip, 2.5)
    assert is_blue(at(img, 100, 700)) and is_orange(at(img, 100, 1700))
    assert is_dark(at(img, 100, 1010))                                      # the black seam between them


def test_the_box_hook_sits_on_the_seam_with_its_accent_and_emoji(split):
    img = frame(split[1].clip, 0.5)
    band = (0, 950, 1080, 1070)
    assert count(img, band, white) > 5000
    assert count(img, band, red) > 50                                     # *SHOT*
    assert count(img, band, green) > 30                                   # 💚


def test_the_final_question_replaces_the_hook_at_the_end(split):
    clip = split[1].clip
    band = (0, 880, 1080, 1140)
    assert count(frame(clip, 3.5), band, yellow) > 2000
    assert count(frame(clip, 2.5), band, yellow) == 0
    assert count(frame(clip, 3.5), band, red) < 20                        # no hook any more


def test_captions_notes_and_the_ad_line_are_in_the_subtitles(split):
    result = split[1]
    caps = dialogue(result, "Boxed")
    assert caps and all(seconds(c.split(",")[1]) < 3.0 for c in caps)    # none under the final question
    assert any("F*CKING" in c for c in caps) and not any("FUCKING" in c for c in caps)
    (note,) = dialogue(result, "Note")
    assert "he's on the excavator,\\Nshe's giving the orders" in note
    assert seconds(note.split(",")[1]) == pytest.approx(0.5) and seconds(note.split(",")[2]) == pytest.approx(2.5)
    (ad,) = dialogue(result, "Ad")
    assert "AD · PAID PARTNERSHIP" in ad and seconds(ad.split(",")[2]) == pytest.approx(3.0)


def test_the_logo_is_on_top_of_the_game(split):
    assert count(frame(split[1].clip, 2.0), (300, 176, 780, 260), magenta) > 10000


def square_width(img, y):
    row = white(img[y, :, 0].astype(int), img[y, :, 1].astype(int), img[y, :, 2].astype(int))
    xs = np.where(row)[0]
    return xs.max() - xs.min() + 1 if len(xs) else 0


def test_a_punch_zooms_into_the_game_during_its_beat(split):
    clip = split[1].clip
    normal, punched = square_width(frame(clip, 2.4), 505), square_width(frame(clip, 1.3), 505)
    assert normal > 60 and punched / normal == pytest.approx(1.12, abs=0.04)


# --- letter, card hook, webcam inset --------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def letter(tmp_path_factory):
    folder = tmp_path_factory.mktemp("letter")
    make_game_video(folder / "game.mp4", secs=4.0, fps=60)
    return run(folder, layout="letter", face=FACE, pip={"size": 330, "x": 36, "y": 674}, hook_style="card",
               channel={"name": "WastedClips", "handle": "@wastedclips79"}, captions="pop", fps=30)


def test_letter_puts_the_game_on_a_dark_page_with_the_webcam_in_a_corner(letter):
    img = frame(letter.clip, 2.0)
    assert is_dark(at(img, 1040, 620)) and is_dark(at(img, 1040, 1650))
    assert is_blue(at(img, 700, 1100))
    assert is_orange(at(img, 201, 839))
    assert fps_of(letter.clip) == pytest.approx(30)


def test_the_card_hook_is_a_white_card_with_the_channel(letter):
    img = frame(letter.clip, 0.5)
    assert count(img, (48, 250, 1032, 520), white) > 40000
    assert count(img, (48, 250, 1032, 520), red) > 50 and count(img, (48, 250, 1032, 520), green) > 30


def test_pop_captions_are_used_when_asked(letter):
    assert dialogue(letter, "Pop") and not dialogue(letter, "Boxed")


# --- full screen, kinetic hook ------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def full(tmp_path_factory):
    folder = tmp_path_factory.mktemp("full")
    make_game_video(folder / "game.mp4", secs=4.0, fps=30)
    return run(folder, layout="full", face=FACE, hook_style="kinetic", captions="karaoke")


def test_full_fills_the_frame_with_the_game_and_keeps_the_webcam_in_a_corner(full):
    img = frame(full.clip, 2.0)
    assert is_blue(at(img, 900, 1700)) and is_blue(at(img, 60, 200))
    assert is_orange(at(img, 209, 1345))


def test_the_kinetic_hook_lands_big_then_shrinks_to_the_top_left_corner(full):
    big, small = frame(full.clip, 0.9), frame(full.clip, 3.6)
    assert count(big, (40, 300, 1040, 1000), white) > 8000 and count(big, (40, 300, 1040, 1000), lime) > 300
    assert count(small, (40, 150, 700, 560), white) > 800
    assert count(small, (40, 620, 1040, 820), white) < 500


def test_karaoke_captions_light_up_one_word_at_a_time(full):
    lines = dialogue(full, "Kara")
    assert len(lines) >= len(WORDS) - 1 and all(l.count("\\c&H2EFFC8&") == 1 for l in lines)


# --- time and the rest ----------------------------------------------------------------------------------------------
def test_sped_up_segments_change_the_clip_length_and_move_the_words(tmp_path):
    make_game_video(tmp_path / "game.mp4", secs=4.0)
    result = run(tmp_path, segments=[[0.0, 2.0], [2.0, 4.0, 1.6]])
    assert probe(result.clip)["duration"] == pytest.approx(2.0 + 2.0 / 1.6, abs=0.06)
    bro = next(l for l in dialogue(result, "Pop") if "BRO" in l)           # "bro" opens its caption line
    assert seconds(bro.split(",")[1]) == pytest.approx(2.0 + 1.5 / 1.6, abs=0.02)


def test_a_time_skip_card_blacks_out_the_picture_and_lowers_the_stream(tmp_path):
    import subprocess
    make_game_video(tmp_path / "game.mp4", secs=4.0, tone_hz=300)
    result = run(tmp_path, layout="split", face=FACE, hook="",
                 cards=[{"at": 1.0, "dur": 1.2, "text": "2 MINUTES LATER..."}])
    img = frame(result.clip, 1.7)
    assert count(img, (0, 1250, 1080, 1450), yellow) > 3000
    assert count(img, (0, 0, 1080, 900), lambda r, g, b: (r < 30) & (g < 30) & (b < 30)) > 0.9 * 1080 * 900
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(result.clip), "-ac", "1", "-ar", "48000",
                          "-f", "f32le", "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(raw, np.float32)

    def level(a, b):
        return 20 * np.log10(np.sqrt(np.mean(np.square(x[int(a * 48000):int(b * 48000)]))) + 1e-9)
    assert level(0.2, 0.7) - level(1.5, 2.1) >= 12


def test_the_webcam_is_found_when_the_recipe_does_not_say_where_it_is(tmp_path, monkeypatch):
    from content_engine import reframe as rf
    make_game_video(tmp_path / "game.mp4", secs=3.0)
    face = rf.Face(20.0, 60.0, 80.0, 80.0)                    # inside the orange box of the 1280x720 stream
    monkeypatch.setattr(rf, "detect_faces", lambda inputs, step=0.2: [(t * 0.2, [face]) for t in range(15)])
    result = run(tmp_path, layout="split", segments=[[0.0, 3.0]])
    assert is_orange(at(frame(result.clip, 1.5), 540, 1700))
    assert any(re.search(r"webcam.*face", n) for n in result.notices)


def test_without_a_face_in_the_stream_a_webcam_layout_asks_for_the_box(tmp_path):
    make_game_video(tmp_path / "game.mp4", secs=3.0)
    with pytest.raises(RecipeError, match="face"):
        run(tmp_path, layout="split", segments=[[0.0, 3.0]])


def test_letter_without_a_webcam_needs_no_face(tmp_path):
    make_game_video(tmp_path / "game.mp4", secs=2.0)
    result = run(tmp_path, layout="letter", segments=[[0.0, 2.0]])
    img = frame(result.clip, 1.0)
    assert is_dark(at(img, 1040, 620)) and is_blue(at(img, 700, 1100))


def test_an_empty_inset_in_letter_is_the_default_inset(tmp_path):
    make_game_video(tmp_path / "game.mp4", secs=2.0)
    result = run(tmp_path, layout="letter", face=FACE, pip={}, segments=[[0.0, 2.0]])
    assert is_orange(at(frame(result.clip, 1.0), 201, 839))


def test_facefirst_places_follow_a_custom_seam():
    from content_engine.layouts import places
    from content_engine.recipe import Recipe
    p = places(Recipe(id="x", source="x", base_dir=Path("."), rights="proprio", segments=[[0, 1]], layout="facefirst",
                      seam=1100))
    assert p.hook_y == 1100 and p.cue_y == 1100 and p.cap_y > 1100 + 300 and p.cap_y <= 1800


def test_facefirst_puts_the_webcam_on_top_and_the_game_below(tmp_path):
    make_game_video(tmp_path / "game.mp4", secs=2.0)
    result = run(tmp_path, layout="facefirst", face=FACE, segments=[[0.0, 2.0]])
    img = frame(result.clip, 1.5)
    assert is_orange(at(img, 100, 400)) and is_blue(at(img, 100, 1500)) and is_dark(at(img, 100, 820))
    assert count(frame(result.clip, 0.5), (0, 760, 1080, 880), white) > 5000          # the hook on the seam


def test_a_talk_clip_takes_the_card_hook_clean_captions_and_every_effect(tmp_path):
    make_game_video(tmp_path / "game.mp4", secs=3.0)
    result = run(tmp_path, segments=[[0.0, 3.0]], hook_style="card", captions="clean",
                 channel={"name": "Bogdan", "handle": "@bogdan"}, fx=["punch", "shake", "flash", "drift"],
                 beats={"punch": [[0.5, 1.0]], "payoff": [1.5]}, sfx="cinematic")
    assert dialogue(result, "Clean") and all(l.split(",", 9)[9].split("}")[-1].islower() for l in dialogue(result, "Clean"))
    assert count(frame(result.clip, 0.5), (48, 120, 1032, 380), white) > 40000         # the card at the top
    before, flash = frame(result.clip, 1.3).mean(), frame(result.clip, 1.52).mean()
    assert flash > before + 20                                                        # the payoff flash


@pytest.mark.parametrize("fields, words", [
    ({"hook": "ONE TWO THREE FOUR FIVE SIX SEVEN EIGHT NINE"}, "8 parole"),
    ({"hook": "ONE *TWO* *THREE*"}, "accento"),
    ({"segments": [[0.0, 2.0], [2.0, 4.0, 1.5]]}, "accelerat"),
    ({"beats": {"payoff": [2.6]}, "fx": ["flash"]}, "payoff"),
    ({"beats": {"payoff": [9.0]}}, "fuori"),
    ({"beats": {"payoff": [4.0]}}, "fuori"),
    ({"hook": "WHAT THE F*CK *HAPPENED* \\N TODAY ONE TWO THREE FOUR FIVE SIX"}, "11 parole"),
    ({"ad": True, "rights": "proprio"}, "AD"),
])
def test_doubtful_choices_are_reported_to_bogdan(tmp_path, fields, words):
    make_game_video(tmp_path / "game.mp4", secs=4.0)
    result = run(tmp_path, **fields)
    assert any(words in n for n in result.notices), result.notices


# --- the Ricetta is checked when it is opened ------------------------------------------------------------------------
@pytest.mark.parametrize("fields, words", [
    ({"layout": "sopra"}, "layout"),
    ({"reframe": "sopra"}, "layout"),
    ({"hook_style": "neon"}, "hook_style"),
    ({"captions": "giganti"}, "captions"),
    ({"face": [0.9, 0.1, 0.3, 0.2]}, "face"),
    ({"face": "in alto"}, "face"),
    ({"segments": [[0.0, 2.0, 2.5]]}, "velocità"),
    ({"notes": [{"from": 1.0, "to": 0.5, "text": "x"}]}, "note"),
    ({"notes": [{"from": 0.0, "to": 1.0}]}, "note"),
    ({"ask": {"secs": 1.0}}, "ask"),
    ({"cards": [{"at": 1.0, "text": ""}]}, "cards"),
    ({"sfx": "rumorosi"}, "sfx"),
    ({"fx": ["esplosione"]}, "fx"),
    ({"fps": 50}, "fps"),
    ({"logo": {"file": "manca.png"}}, "logo"),
    ({"logo": {"file": "r.json", "w": 0}}, "logo"),
    ({"beats": {"punch": [[2.0, 1.0]]}}, "beats"),
    ({"game_bed": 3}, "game_bed"),
    ({"zoom": 0.5}, "zoom"),
    ({"letter_h": None}, "letter_h"),
    ({"cta_secs": None, "cta": "FOLLOW"}, "cta_secs"),
    ({"game_bed": None}, "game_bed"),
    ({"hook_style": None}, "hook_style"),
    ({"cards": [{"at": 1.0, "text": "LATER", "y": "abc"}]}, "cards"),
    ({"cards": [{"at": 1.0, "text": "LATER", "sub": 5}]}, "cards"),
    ({"cards": [{"at": 1.0, "dur": 0.05, "text": "LATER"}]}, "cards"),
    ({"layout": "letter", "letter_y": 1000, "letter_h": 1500}, "letter"),
    ({"pip": {"size": 0}}, "pip"),
    ({"game_eq": "eq=gamma=1.2;movie=/etc/passwd"}, "game_eq"),
    ({"layout": "split", "seam": 1600}, "seam"),
])
def test_a_wrong_style_field_is_a_plain_error(tmp_path, fields, words):
    recipe = {"id": "s", "source": "game.mp4", "rights": "campagna", "segments": [[0.0, 2.0]], **fields}
    (tmp_path / "r.json").write_text(json.dumps(recipe))
    with pytest.raises(RecipeError, match=words):
        load_recipe(tmp_path / "r.json")


def test_the_letter_panel_size_is_checked_only_for_letter(tmp_path):
    recipe = {"id": "s", "source": "game.mp4", "rights": "campagna", "segments": [[0.0, 2.0]], "layout": "split",
              "letter_h": 1300}
    (tmp_path / "r.json").write_text(json.dumps(recipe))
    assert load_recipe(tmp_path / "r.json").layout == "split"


def test_a_single_accent_with_a_censored_word_is_not_reported(tmp_path):
    make_game_video(tmp_path / "game.mp4", secs=2.0)
    result = run(tmp_path, segments=[[0.0, 2.0]], hook="WHAT THE F*CK *HAPPENED*")
    assert not any("accento" in n for n in result.notices)


def test_studio_only_fields_are_reported_not_silently_used(tmp_path):
    make_game_video(tmp_path / "game.mp4", secs=2.0)
    result = run(tmp_path, segments=[[0.0, 2.0]], variants=[], overlay="assets/x.png")
    assert any("variants" in n for n in result.notices) and any("overlay" in n for n in result.notices)
