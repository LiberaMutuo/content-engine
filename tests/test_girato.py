"""remake --girato from outside (ticket 13): Bogdan's takes in, the Taglio out (TAGLIO.md and a proposed Ricetta)
and a stop; then, with the Ricetta corrected and scelta.json, the Clip montata as the Ricetta says. The girato is
synthetic: two files of the fixture voice, a restart from the top across them and long pauses."""
import json
import os
import re
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from tests.media import make_speech, make_take, probe

ROOT = Path(__file__).resolve().parents[1]
PROFILE = {"name": "Bogdan Prova", "language": "it", "hashtags": ["#prova"], "min_secs": 5, "max_secs": 20,
           "slots": ["13:00"], "cta": "SEGUI LA PROVA"}


def run_remake(*args, cwd):
    return subprocess.run([sys.executable, "-m", "content_engine", "remake", *map(str, args)], cwd=cwd,
                          capture_output=True, text=True, env=dict(os.environ, PYTHONPATH=str(ROOT)))


def words_of(text):
    return re.findall(r"\w+", text.lower())


@pytest.fixture(scope="module")
def first(tmp_path_factory):
    """Two takes in a folder: "Ciao a tutti! Oggi vi mostro come..." and a pause, then the restart from the top
    with a long pause inside; the first pass of remake on the folder."""
    folder = tmp_path_factory.mktemp("girato")
    (folder / "profiles").mkdir()
    (folder / "profiles" / "cli.json").write_text(json.dumps(PROFILE), encoding="utf-8")
    takes = folder / "girato"
    takes.mkdir()
    make_take(takes / "01.mp4", make_speech(folder / "a.wav", ("speech_it.opus", 0, 2.5), 1.6))
    make_take(takes / "02.mp4", make_speech(folder / "b.wav", ("speech_it.opus", 0, 0.9), 1.5,
                                            ("speech_it.opus", 1.1, None), 1.0), size=(720, 1280))
    result = run_remake("girato", "--girato", "--diritti", "proprio", "--profilo", "cli", cwd=folder)
    return folder, result


def test_the_first_pass_writes_the_taglio_and_stops(first):
    folder, result = first
    assert result.returncode == 0, result.stderr
    work = folder / "work" / "girato"
    for name in ("girato.mp4", "trascrizione.json", "taglio.json", "TAGLIO.md", "girato_01_reel.json"):
        assert (work / name).is_file(), name
    assert probe(work / "girato.mp4")["duration"] == pytest.approx(4.1 + 9.44, abs=0.3)  # both files, in order
    assert "TAGLIO.md" in result.stdout and "scelta.json" in result.stdout
    assert not (folder / "out" / "consegna").exists()


def test_the_taglio_keeps_the_last_take_and_drops_the_pauses(first):
    folder, _ = first
    work = folder / "work" / "girato"
    taglio = json.loads((work / "taglio.json").read_text(encoding="utf-8"))
    kept = words_of(taglio["kept_text"])
    assert kept[:7] == ["ciao", "a", "tutti", "oggi", "vi", "mostro", "come"] and kept[-1] == "minuto"
    assert kept.count("ciao") == 1
    restarts = [p for p in taglio["removed"] if p["reason"] == "ripartenza"]
    assert len(restarts) == 1 and words_of(restarts[0]["text"])[:3] == ["ciao", "a", "tutti"]
    recipe = json.loads((work / "girato_01_reel.json").read_text(encoding="utf-8"))
    assert recipe["segments"][0][0] > 3.5                   # after the first attempt and its pause
    assert 5.0 < sum(b - a for a, b in recipe["segments"]) < 8.0
    assert recipe["transcript"] == "trascrizione.json" and recipe["hook"] == ""


def test_the_taglio_sheet_is_readable(first):
    folder, _ = first
    md = (folder / "work" / "girato" / "TAGLIO.md").read_text(encoding="utf-8")
    assert "# Taglio · girato" in md and "01.mp4, 02.mp4" in md and "girato_01_reel.json" in md
    assert re.search(r"\d+\.\d\d–\d+\.\d\d · tolta, ripartenza: «Ciao a tutti", md)
    assert "· tenuta: «" in md and "pausa tolta" in md


def test_a_corrected_recipe_is_montata_as_it_is(first):
    folder, _ = first
    work = folder / "work" / "girato"
    recipe_path = work / "girato_01_reel.json"
    recipe = json.loads(recipe_path.read_text(encoding="utf-8"))
    recipe["hook"] = "IL TAGLIO\nDA *SOLO*"
    recipe["cover"] = {"at": 1.0, "title": "IL TAGLIO\nLO FA *LUI*"}
    recipe["segments"][-1][1] = round(recipe["segments"][-1][1] - 0.3, 3)
    recipe_path.write_text(json.dumps(recipe), encoding="utf-8")

    again = run_remake("girato", "--girato", "--diritti", "proprio", "--profilo", "cli", cwd=folder)
    assert again.returncode == 0, again.stderr
    assert "trascrizione già pronta" in again.stdout and "non la tocco" in again.stdout
    assert json.loads(recipe_path.read_text(encoding="utf-8")) == recipe

    (work / "scelta.json").write_text(json.dumps({"clips": [{
        "recipe": "girato_01_reel.json", "category": "educativo",
        "description": "il montaggio che toglie da solo pause e frasi ripetute",
        "comment": "quante volte ricominci prima della versione buona?"}]}), encoding="utf-8")
    from content_engine.remake import remake

    def no_network(*args, **kwargs):
        raise AssertionError("remake ha provato ad andare in rete")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(socket.socket, "connect", no_network)
        mp.setenv("HF_HUB_OFFLINE", "1")
        mp.chdir(folder)
        result = remake(["girato"], rights="proprio", profile="cli", footage=True)
    assert result.stage == "consegna" and not result.discarded, [(o.stage, o.reason) for o in result.discarded]
    clip = folder / "out" / "girato_01_reel" / "girato_01_reel.mp4"
    assert probe(clip)["duration"] == pytest.approx(sum(b - a for a, b in recipe["segments"]), abs=0.1)
    assert [p.name for p in result.folder.glob("*.mp4")] == ["ore1300_girato_01_reel.mp4"]
    assert sorted(p.name for p in result.folder.glob("*.jpg")) == ["ore1300_girato_01_reel.copertina-3x4.jpg",
                                                                  "ore1300_girato_01_reel.copertina.jpg"]
    texts = next(result.folder.glob("TESTI_*.txt")).read_text(encoding="utf-8")
    assert "Copertina: ore1300_girato_01_reel.copertina.jpg" in texts and "[ ] Copertina caricata" in texts


def test_other_files_under_the_same_folder_of_work_are_another_girato(first):
    folder, _ = first
    r = run_remake("girato/01.mp4", "--girato", "--id", "girato", "--diritti", "proprio", "--profilo", "cli",
                   cwd=folder)
    assert r.returncode == 1 and "un altro girato" in r.stderr


@pytest.mark.parametrize("args, message", [
    (["girato"], "--girato"),
    (["girato/01.mp4", "girato/02.mp4"], "--girato"),
    (["girato/01.mp4", "--intercalari"], "--intercalari"),
])
def test_a_girato_needs_its_flag(first, args, message):
    folder, _ = first
    r = run_remake(*args, "--diritti", "proprio", "--profilo", "cli", "--id", "altro", cwd=folder)
    assert r.returncode != 0 and message in r.stderr


def test_claude_md_and_the_glossary_have_the_girato():
    claude = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    assert "remake <file o cartella...> --girato" in claude and "TAGLIO.md" in claude and "--intercalari" in claude
    glossary = (ROOT / "GLOSSARY.md").read_text(encoding="utf-8")
    assert "**Girato**" in glossary and "**Taglio**" in glossary
