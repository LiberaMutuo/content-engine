"""Profili: one JSON per client or channel (profiles/<nome>.json), checked with clear messages and applied by the
render: accent and highlight colours, font, logo, CTA, channel, language, the AD line only for paid campaigns and
the durations for the Cancello. Tested from outside: a Ricetta that names a Profilo in, a Clip out."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

from content_engine.errors import EngineError
from content_engine.recipe import load_recipe
from content_engine.render import render
from tests.media import frame, make_game_video, make_video
from tests.test_styles import count, dialogue, magenta, yellow

ROOT = Path(__file__).resolve().parents[1]
WORDS = [[0.3, 0.6, "what"], [0.7, 1.0, "a"], [1.05, 1.5, "crazy"], [1.55, 1.9, "shot"], [2.3, 2.8, "wow"]]
ONE = {"name": "Bottega Uno", "language": "en",
       "colors": {"accent": "#1E50E6", "highlight": "#FFB400", "box": "#78DCFF"},
       "logo": {"file": "uno/logo.png", "w": 480}, "channel": {"name": "Bottega Uno", "handle": "@bottega.uno"},
       "cta": "FOLLOW BOTTEGA UNO", "hashtags": ["#bottega", "#padova"], "paid": True, "min_secs": 2,
       "max_secs": 30}
TWO = {"name": "Bottega Due", "colors": {"accent": "#E07000"}, "font": "Anton", "logo": {"file": "due/logo.png"},
       "cta": "SEGUI BOTTEGA DUE", "paid": False}


def green(r, g, b):
    return (g > 180) & (r < 80) & (b < 80)


def blue(r, g, b):
    return (b > 180) & (r < 80) & (g > 50) & (g < 120)


def orange(r, g, b):
    return (r > 190) & (g > 80) & (g < 150) & (b < 60)


def light_blue(r, g, b):
    return (b > 230) & (g > 190) & (r > 90) & (r < 150)


def make_project(folder, profiles=None):
    """A project: profiles/ with the two Profili and their logos (green and magenta), a talk video, words."""
    (folder / "profiles" / "uno").mkdir(parents=True)
    (folder / "profiles" / "due").mkdir(parents=True)
    Image.new("RGB", (480, 160), (0, 220, 0)).save(folder / "profiles" / "uno" / "logo.png")
    Image.new("RGB", (480, 160), (230, 0, 230)).save(folder / "profiles" / "due" / "logo.png")
    for name, data in (profiles or {"uno": ONE, "due": TWO}).items():
        (folder / "profiles" / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    (folder / "work" / "c").mkdir(parents=True)
    (folder / "work" / "c" / "parole.json").write_text(json.dumps({"language": "en", "words": WORDS}))
    return folder / "work" / "c"


def write_recipe(recipe_dir, name="r", **fields):
    recipe = {"id": name, "source": "talk.mp4", "rights": "cliente", "transcript": "parole.json",
              "segments": [[0.0, 5.0]], "hook": "WHAT A *SHOT*", **fields}
    path = recipe_dir / f"{name}.json"
    path.write_text(json.dumps(recipe, ensure_ascii=False), encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def two_clips(tmp_path_factory):
    """The same Ricetta with two Profili."""
    folder = tmp_path_factory.mktemp("profili")
    recipe_dir = make_project(folder)
    make_video(recipe_dir / "talk.mp4", secs=5.0, color="0x303030")
    out = {}
    with pytest.MonkeyPatch.context() as mp:
        mp.chdir(folder)
        for name in ("uno", "due"):
            out[name] = render(load_recipe(write_recipe(recipe_dir, f"clip_{name}", profile=name,
                                                        cards=[{"at": 4.2, "dur": 0.5, "text": "2 MINUTES LATER"}])))
    return folder, out


def test_the_same_recipe_with_two_profiles_gives_two_looks(two_clips):
    _, clips = two_clips
    one, two = frame(clips["uno"].clip, 0.8), frame(clips["due"].clip, 0.8)
    hook = (0, 120, 1080, 380)
    assert count(one, hook, blue) > 50 and count(one, hook, orange) == 0        # *SHOT* in each accent
    assert count(two, hook, orange) > 50 and count(two, hook, blue) == 0
    logo = (300, 1470, 780, 1600)
    assert count(one, logo, green) > 20000 and count(two, logo, magenta) > 20000


def test_the_cta_box_has_the_profile_colour(two_clips):
    _, clips = two_clips
    box = (100, 900, 980, 1020)
    one, two = frame(clips["uno"].clip, 3.5), frame(clips["due"].clip, 3.5)
    assert count(one, box, light_blue) > 5000 and count(one, box, yellow) == 0
    assert count(two, box, yellow) > 5000 and count(two, box, light_blue) == 0


def test_the_time_cards_take_the_box_colour(two_clips):
    _, clips = two_clips
    card = (0, 1250, 1080, 1450)
    one, two = frame(clips["uno"].clip, 4.45), frame(clips["due"].clip, 4.45)
    assert count(one, card, light_blue) > 3000 and count(two, card, yellow) > 3000


def test_cta_highlight_and_font_come_from_the_profile(two_clips):
    _, clips = two_clips
    (cta_one,), (cta_two,) = dialogue(clips["uno"], "CTA"), dialogue(clips["due"], "CTA")
    assert "FOLLOW BOTTEGA UNO" in cta_one and "SEGUI BOTTEGA DUE" in cta_two
    ass_one = clips["uno"].clip.with_suffix(".ass").read_text(encoding="utf-8")
    ass_two = clips["due"].clip.with_suffix(".ass").read_text(encoding="utf-8")
    assert "&H00B4FF&" in ass_one                                       # #FFB400 on the emphasized word
    assert "Style: Pop,Inter Black," in ass_one and "Style: Pop,Anton," in ass_two


def test_the_ad_line_only_for_a_paid_campaign(two_clips):
    _, clips = two_clips
    (ad,) = dialogue(clips["uno"], "Ad")
    assert "AD · PAID PARTNERSHIP" in ad
    assert dialogue(clips["due"], "Ad") == []


def test_the_cancello_gets_the_profile_durations(two_clips):
    folder, _ = two_clips
    info = json.loads((folder / "work" / "clip_uno" / "clip.json").read_text())
    assert info["durations"] == [2.0, 30.0]
    assert "durations" not in json.loads((folder / "work" / "clip_due" / "clip.json").read_text())


def test_the_recipe_wins_over_the_profile_except_for_the_ad_line(tmp_path):
    recipe_dir = make_project(tmp_path)
    r = load_recipe(write_recipe(recipe_dir, profile="uno", cta="ALTRO", language="it",
                                 channel={"name": "Altro", "handle": "@altro"}))
    assert (r.cta, r.language, r.channel["name"], r.ad) == ("ALTRO", "it", "Altro", True)
    plain = load_recipe(write_recipe(recipe_dir, profile="uno"))
    assert (plain.cta, plain.language, plain.channel["handle"]) == ("FOLLOW BOTTEGA UNO", "en", "@bottega.uno")
    assert plain.logo["file"] == (tmp_path / "profiles" / "uno" / "logo.png").resolve()
    with pytest.raises(EngineError, match="ad.*profilo uno"):
        load_recipe(write_recipe(recipe_dir, profile="uno", ad=False))
    with pytest.raises(EngineError, match="\"ad\" non valido"):
        load_recipe(write_recipe(recipe_dir, profile="uno", ad=1))
    assert load_recipe(write_recipe(recipe_dir, profile="uno", cta="")).cta == ""          # empty is the Ricetta's
    off = load_recipe(write_recipe(recipe_dir, profile="uno", cta=None, logo=None, channel=None, ad=None))
    assert (off.cta, off.logo, off.channel["handle"], off.ad) == ("", None, "", True)       # null: none
    with pytest.raises(EngineError, match="\"logo\" non valido"):
        load_recipe(write_recipe(recipe_dir, logo={"file": "../../profiles/uno/logo.png", "widht": 300}))


def render_command(recipe, cwd):
    return subprocess.run([sys.executable, "-m", "content_engine", "render", str(recipe)], cwd=cwd,
                          capture_output=True, text=True, env=dict(os.environ, PYTHONPATH=str(ROOT)))


def test_a_game_clip_with_a_card_hook_and_boxed_subtitles_takes_the_profile(tmp_path):
    recipe_dir = make_project(tmp_path)
    make_game_video(recipe_dir / "talk.mp4", secs=5.0)
    recipe = write_recipe(recipe_dir, "gioco", profile="uno", layout="split", face=[0.0, 0.056, 0.15, 0.224],
                          hook_style="card", captions="boxed")
    done = render_command(recipe, tmp_path)
    assert done.returncode == 0, done.stderr
    clip = tmp_path / "out" / "gioco" / "gioco.mp4"
    assert count(frame(clip, 0.8), (40, 860, 1040, 1160), blue) > 50          # the card's accent word and ring
    ass = clip.with_suffix(".ass").read_text(encoding="utf-8")
    assert "{\\c&HE6501E&}CRAZY" in ass                                    # the boxed word in the accent
    assert "AD · PAID PARTNERSHIP" in ass


def test_the_kinetic_hook_takes_the_highlight(tmp_path):
    recipe_dir = make_project(tmp_path)
    make_video(recipe_dir / "talk.mp4", secs=5.0)
    done = render_command(write_recipe(recipe_dir, "kin", profile="uno", hook_style="kinetic"), tmp_path)
    assert done.returncode == 0, done.stderr
    kinetic = [l for l in (tmp_path / "out" / "kin" / "kin.ass").read_text(encoding="utf-8").splitlines()
               if ",Kin," in l]
    assert any("\\c&H00B4FF&" in l and l.endswith("SHOT") for l in kinetic)


def test_a_profile_can_write_names_its_own_way(tmp_path):
    recipe_dir = make_project(tmp_path, {"uno": {**ONE, "font": "inter",
                                                 "hashtags": ["#boeshi", "@BrettLiftsXP", "twitch.tv/darealboeshi"]}})
    r = load_recipe(write_recipe(recipe_dir, profile="uno"))
    assert r.brand.font == "Inter" and r.profile.hashtags[2] == "twitch.tv/darealboeshi"


@pytest.mark.parametrize("change, message", [
    ({"colours": {}}, "campo sconosciuto \"colours\""),
    ({"colors": {"accent": "rosso"}}, "\"colors\""),
    ({"colors": {"accent": "#FFF080"}}, "troppo chiaro"),
    ({"colors": {"shadow": "#000000"}}, "\"colors\""),
    ({"font": "Font Che Non Esiste"}, "font"),
    ({"logo": {"file": "manca.png"}}, "file non trovato"),
    ({"hashtags": ["padova"]}, "\"hashtags\""),
    ({"hashtags": ["#due parole"]}, "\"hashtags\""),
    ({"paid": "sì"}, "\"paid\""),
    ({"min_secs": 40, "max_secs": 20}, "min_secs"),
    ({"language": "xx"}, "lingua"),
    ({"colors": {"highlight": "#FFFFFF"}}, "evidenza"),
    ({"colors": {"highlight": "#101010"}}, "evidenza"),
    ({"colors": {"box": "#202020"}}, "riquadro"),
    ({"font": "Inter:black"}, "font"),
    ({"logo": {"file": "uno/logo.png", "width": 120}}, "\"logo\""),
    ({"channel": {"handel": "@x"}}, "\"channel\""),
    ({"hashtags": ["#ad"]}, "#ad"),
    ({"hashtags": ["@"]}, "\"hashtags\""),
    ({"hashtags": ["@due parole"]}, "\"hashtags\""),
    ({"colors": {"highlight": "#000080"}}, "evidenza"),
    ({"min_secs": 61, "max_secs": None}, "durate"),
    ({"max_secs": 5, "min_secs": None}, "durate"),
    ({"slots": ["25:00"]}, "\"slots\""),
    ({"slots": []}, "\"slots\""),
])
def test_a_wrong_profile_stops_with_a_clear_message(tmp_path, change, message):
    recipe_dir = make_project(tmp_path, {"uno": {**ONE, **change}})
    with pytest.raises(EngineError, match=message) as e:
        load_recipe(write_recipe(recipe_dir, profile="uno"))
    assert "profilo uno" in str(e.value)


def test_a_variable_font_is_refused(tmp_path):
    from content_engine.overlays import font_family, is_variable
    variable = next((f for f in ("Montserrat", "Roboto", "Open Sans") if font_family(f) and is_variable(f)), None)
    if variable is None:
        pytest.skip("nessun font variabile installato")
    recipe_dir = make_project(tmp_path, {"uno": {**ONE, "font": variable}})
    with pytest.raises(EngineError, match="variabile"):
        load_recipe(write_recipe(recipe_dir, profile="uno"))


def test_the_subtitles_say_so_when_they_cannot_reach_assets_fonts(tmp_path, monkeypatch):
    from content_engine import overlays
    recipe_dir = make_project(tmp_path)
    make_video(recipe_dir / "talk.mp4", secs=5.0)
    recipe = load_recipe(write_recipe(recipe_dir, "anton", profile="due"))
    monkeypatch.setattr(overlays, "FONTS", Path("/percorso:con,virgole"))
    monkeypatch.chdir(tmp_path)
    assert any("Anton" in n for n in render(recipe).notices)


def test_profiles_are_looked_for_near_the_recipe_only(tmp_path):
    recipe_dir = make_project(tmp_path) / "a" / "b" / "c"
    recipe_dir.mkdir(parents=True)
    with pytest.raises(EngineError, match="profilo uno non trovato"):
        load_recipe(write_recipe(recipe_dir, profile="uno"))


def test_a_missing_profile_says_where_it_looked_and_which_exist(tmp_path):
    recipe_dir = make_project(tmp_path)
    with pytest.raises(EngineError, match="nessuno") as e:
        load_recipe(write_recipe(recipe_dir, profile="nessuno"))
    assert "uno" in str(e.value) and "due" in str(e.value) and "profiles" in str(e.value)
    (tmp_path / "profiles" / "rotto.json").write_text("{non è json")
    with pytest.raises(EngineError, match="rotto.*JSON"):
        load_recipe(write_recipe(recipe_dir, profile="rotto"))


def test_the_example_profile_is_a_made_up_client(tmp_path):
    recipe_dir = make_project(tmp_path)
    r = load_recipe(write_recipe(recipe_dir, profile="esempio"))        # not in this project: the engine's own
    assert r.profile.id == "esempio" and r.ad is False and r.logo["file"].parent == ROOT / "profiles" / "esempio"
    readme = (ROOT / "profiles" / "README.md").read_text(encoding="utf-8")
    assert "fittizio" in readme


def run_profile(*args, cwd):
    return subprocess.run([sys.executable, "-m", "content_engine", "profile", *args], cwd=cwd, capture_output=True,
                          text=True, env=dict(os.environ, PYTHONPATH=str(ROOT)))


def test_the_command_checks_a_profile(tmp_path):
    ok = run_profile("esempio", cwd=tmp_path)
    assert ok.returncode == 0 and "esempio" in ok.stdout and "a pagamento: no" in ok.stdout
    assert "orari: 17:30 · 20:00 · 01:00" in ok.stdout
    missing = run_profile("nessuno", cwd=tmp_path)
    assert missing.returncode == 1 and "nessuno" in missing.stderr and "Traceback" not in missing.stderr


def test_the_brand_font_archivo_black_ships_with_the_engine():
    """The font of Bogdan Iancu and Buzzcut (content-engine-dati): static, in assets/fonts with its licence, the
    subtitles ask for the same face the hook draws."""
    from content_engine.overlays import FONTS, face_name, font_family, is_variable, shipped
    assert font_family("archivo black") == "Archivo Black"
    assert shipped("Archivo Black") and not is_variable("Archivo Black")
    assert face_name("Archivo Black", "Black") == "Archivo Black"
    assert (FONTS / "OFL-ArchivoBlack.txt").is_file()


def test_a_profile_in_the_brand_colours_is_accepted(tmp_path):
    """Antracite, white and lime: the lime is the highlight and the box, the accent on the white hook box is the dark
    lime (the light one does not read on white)."""
    from content_engine.profiles import find_profile
    (tmp_path / "profiles").mkdir()
    (tmp_path / "profiles" / "brand.json").write_text(json.dumps(
        {"name": "Brand", "font": "Archivo Black",
         "colors": {"accent": "#5A8C00", "highlight": "#C6FF00", "box": "#C6FF00"}}), encoding="utf-8")
    p = find_profile("brand", tmp_path)
    assert p.brand.font == "Archivo Black" and p.brand.highlight == (0xC6, 0xFF, 0x00)
    (tmp_path / "profiles" / "lime.json").write_text(json.dumps({"colors": {"accent": "#C6FF00"}}), encoding="utf-8")
    with pytest.raises(EngineError, match="troppo chiaro"):
        find_profile("lime", tmp_path)
