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
from tests.media import frame, make_video
from tests.test_styles import count, dialogue, magenta

ROOT = Path(__file__).resolve().parents[1]
WORDS = [[0.3, 0.6, "what"], [0.7, 1.0, "a"], [1.05, 1.5, "crazy"], [1.55, 1.9, "shot"], [2.3, 2.8, "wow"]]
ONE = {"name": "Bottega Uno", "language": "en", "colors": {"accent": "#1E50E6", "highlight": "#FFB400"},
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
            out[name] = render(load_recipe(write_recipe(recipe_dir, f"clip_{name}", profile=name)))
    return folder, out


def test_the_same_recipe_with_two_profiles_gives_two_looks(two_clips):
    _, clips = two_clips
    one, two = frame(clips["uno"].clip, 0.8), frame(clips["due"].clip, 0.8)
    hook = (0, 120, 1080, 380)
    assert count(one, hook, blue) > 50 and count(one, hook, orange) == 0        # *SHOT* in each accent
    assert count(two, hook, orange) > 50 and count(two, hook, blue) == 0
    logo = (300, 1470, 780, 1600)
    assert count(one, logo, green) > 20000 and count(two, logo, magenta) > 20000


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
])
def test_a_wrong_profile_stops_with_a_clear_message(tmp_path, change, message):
    recipe_dir = make_project(tmp_path, {"uno": {**ONE, **change}})
    with pytest.raises(EngineError, match=message) as e:
        load_recipe(write_recipe(recipe_dir, profile="uno"))
    assert "profilo uno" in str(e.value)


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
    assert r.profile.name == "esempio" and r.ad is False and r.logo["file"].parent == ROOT / "profiles" / "esempio"
    readme = (ROOT / "profiles" / "README.md").read_text(encoding="utf-8")
    assert "fittizio" in readme


def run_profile(*args, cwd):
    return subprocess.run([sys.executable, "-m", "content_engine", "profile", *args], cwd=cwd, capture_output=True,
                          text=True, env=dict(os.environ, PYTHONPATH=str(ROOT)))


def test_the_command_checks_a_profile(tmp_path):
    ok = run_profile("esempio", cwd=tmp_path)
    assert ok.returncode == 0 and "esempio" in ok.stdout and "a pagamento: no" in ok.stdout
    missing = run_profile("nessuno", cwd=tmp_path)
    assert missing.returncode == 1 and "nessuno" in missing.stderr and "Traceback" not in missing.stderr
