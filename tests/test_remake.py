"""The remake command from outside: a Fonte in, the Shortlist out and a stop; then, with the Ricette and the
scelta.json Claude writes, the Clips montate, passed through the Cancello and delivered (Consegna: Clips renamed
with the time to post, TESTI, RAPPORTO). The Fonte is a synthetic talk: a moving test picture and a synthetic
voice (tests/fixtures/speech_en.opus)."""
import json
import os
import socket
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEECH = ROOT / "tests" / "fixtures" / "speech_en.opus"
PROFILE = {"name": "Cliente Prova", "language": "en", "hashtags": ["#prova", "@cliente.prova"], "paid": True,
           "min_secs": 5, "max_secs": 20, "slots": ["12:30", "18:30"], "cta": "FOLLOW CLIENTE PROVA"}


def make_talk(path, secs=8.0):
    """A moving picture (so the Cancello sees changes) with the synthetic voice, padded to `secs`."""
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    f"testsrc2=s=1920x1080:r=30:d={secs},scroll=h=0.003", "-i", str(SPEECH), "-map", "0:v",
                    "-map", "1:a", "-af", "apad", "-t", str(secs), "-c:v", "libx264", "-preset", "ultrafast",
                    "-c:a", "aac", str(path)], check=True)
    return path


def run_remake(*args, cwd):
    return subprocess.run([sys.executable, "-m", "content_engine", "remake", *map(str, args)], cwd=cwd,
                          capture_output=True, text=True, env=dict(os.environ, PYTHONPATH=str(ROOT)))


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    """A project with the client's Profilo, a Fonte and its Shortlist (stage one of remake, from the command)."""
    folder = tmp_path_factory.mktemp("remake")
    (folder / "profiles").mkdir()
    (folder / "profiles" / "cli.json").write_text(json.dumps(PROFILE), encoding="utf-8")
    make_talk(folder / "talk.mp4")
    first = run_remake("talk.mp4", "--diritti", "campagna", "--profilo", "cli", cwd=folder)
    return folder, first


def write_choice(folder, clips, discarded=()):
    work = folder / "work" / "talk"
    recipes = {
        "talk_01_ok": {"id": "talk_01_ok", "segments": [[0.2, 6.6]], "hook": "THE *TEST* CLIP"},
        "talk_02_corta": {"id": "talk_02_corta", "segments": [[0.2, 4.4]], "hook": "TOO *SHORT*"},
        "talk_03_rotta": {"id": "talk_03_rotta", "segments": [[0.2, 30.0]], "hook": "PAST THE *END*"},
        "talk_04_vista": {"id": "talk_04_vista", "segments": [[0.5, 6.5]], "hook": "SEEN BY *EYE*"},
    }
    for name, recipe in recipes.items():
        (work / f"{name}.json").write_text(json.dumps(recipe), encoding="utf-8")
    choice = {"clips": clips, "discarded": list(discarded)}
    (work / "scelta.json").write_text(json.dumps(choice, ensure_ascii=False), encoding="utf-8")


def test_first_the_shortlist_then_a_stop(project):
    folder, first = project
    assert first.returncode == 0, first.stderr
    assert (folder / "work" / "talk" / "SHORTLIST.md").is_file()
    assert "scelta.json" in first.stdout and "CLAUDE.md" in first.stdout
    assert not (folder / "out" / "consegna").exists()


@pytest.fixture(scope="module")
def delivered(project):
    """Stage two, in the process with the network switched off: nothing may go out (never publish)."""
    from content_engine.remake import remake
    folder, _ = project
    write_choice(folder, [
        {"recipe": "talk_01_ok.json", "category": "educativo", "description": "una prova del motore",
         "comment": "e tu come l'avresti detto?"},
        {"recipe": "talk_02_corta.json", "description": "troppo corta", "comment": "?"},
        {"recipe": "talk_03_rotta.json", "description": "rotta", "comment": "?"},
        {"recipe": "talk_04_vista.json", "description": "vista", "comment": "?", "rejected": "volto tagliato"},
    ], discarded=[{"candidate": 1, "reason": "lettura della chat"}])

    def no_network(*args, **kwargs):
        raise AssertionError("remake ha provato ad andare in rete")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(socket.socket, "connect", no_network)
        mp.setenv("HF_HUB_OFFLINE", "1")
        mp.chdir(folder)
        result = remake("talk.mp4", rights="campagna", profile="cli")
    return folder, result


def test_the_consegna_has_only_the_clips_that_passed(delivered):
    folder, result = delivered
    out = folder / "out" / "consegna" / "talk"
    assert result.folder == out.resolve()
    assert sorted(p.name for p in out.glob("*.mp4")) == ["ore1230_talk_01_ok.mp4"]
    assert sorted(p.name for p in (out / "revisione").glob("*.png")) == ["talk_01_ok.review.png",
                                                                          "talk_02_corta.review.png"]


def test_the_texts_are_ready_to_post(delivered):
    folder, _ = delivered
    (texts,) = (folder / "out" / "consegna" / "talk").glob("TESTI_*.txt")
    assert texts.name == f"TESTI_{date.today().isoformat()}.txt"
    t = texts.read_text(encoding="utf-8")
    assert "ore1230_talk_01_ok.mp4" in t and "12:30" in t and "educativo" in t
    assert "una prova del motore #ad #prova @cliente.prova" in t                      # paid campaign: #ad
    assert "e tu come l'avresti detto?" in t
    assert "Contenuto brandizzato" in t and "prima ora" in t
    assert "troppo corta" not in t


def test_the_report_says_what_was_discarded_and_why(delivered):
    folder, result = delivered
    report = (folder / "out" / "consegna" / "talk" / "RAPPORTO.md").read_text(encoding="utf-8")
    assert "talk_01_ok" in report and "1 clip" in report
    assert "talk_02_corta" in report and "durata" in report                           # the Cancello
    assert "talk_03_rotta" in report and "fine" in report                             # the render
    assert "talk_04_vista" in report and "volto tagliato" in report                   # by eye
    assert "lettura della chat" in report                                             # a candidate not chosen
    assert {c.recipe_id for c in result.discarded} == {"talk_02_corta", "talk_03_rotta", "talk_04_vista"}


def test_a_second_run_rebuilds_the_consegna_without_montare_again(delivered):
    folder, _ = delivered
    clip = folder / "out" / "talk_01_ok" / "talk_01_ok.mp4"
    before = clip.stat().st_mtime_ns
    again = run_remake("talk.mp4", "--diritti", "campagna", "--profilo", "cli", cwd=folder)
    assert again.returncode == 0, again.stderr
    assert clip.stat().st_mtime_ns == before
    assert "ore1230_talk_01_ok.mp4" in again.stdout


def test_zero_clips_is_an_empty_consegna_with_its_report(delivered):
    folder, _ = delivered
    write_choice(folder, [{"recipe": "talk_01_ok.json", "description": "x", "comment": "?",
                           "rejected": "payoff non si vede"}])
    done = run_remake("talk.mp4", "--diritti", "campagna", "--profilo", "cli", cwd=folder)
    assert done.returncode == 0, done.stderr
    out = folder / "out" / "consegna" / "talk"
    assert sorted(p.name for p in out.iterdir() if p.is_file()) == ["RAPPORTO.md"]        # the old clip is gone
    assert "0 clip" in done.stdout and "payoff non si vede" in (out / "RAPPORTO.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("change, message", [
    ({"rights": "proprio"}, "diritti"),
    ({"profile": "esempio"}, "profilo"),
])
def test_a_recipe_must_agree_with_the_command(delivered, change, message):
    from content_engine.remake import remake
    folder, _ = delivered
    work = folder / "work" / "talk"
    (work / "talk_09.json").write_text(json.dumps({"id": "talk_09", "segments": [[0.2, 6.6]], **change}))
    (work / "scelta.json").write_text(json.dumps({"clips": [{"recipe": "talk_09.json", "description": "x",
                                                             "comment": "?"}]}))
    with pytest.MonkeyPatch.context() as mp:
        mp.chdir(folder)
        result = remake("talk.mp4", rights="campagna", profile="cli")
    (gone,) = result.discarded
    assert message in gone.reason


@pytest.mark.parametrize("choice, message", [
    ({"clips": [{"recipe": "manca.json", "description": "x", "comment": "?"}]}, "manca.json"),
    ({"clips": [{"recipe": "talk_01_ok.json"}]}, "description"),
    ({"clips": [], "discarded": [{"candidate": "uno"}]}, "discarded"),
    ({"clip": []}, "clips"),
])
def test_a_wrong_choice_stops_with_a_clear_message(delivered, choice, message):
    folder, _ = delivered
    (folder / "work" / "talk" / "scelta.json").write_text(json.dumps(choice))
    done = run_remake("talk.mp4", "--diritti", "campagna", "--profilo", "cli", cwd=folder)
    assert done.returncode == 1 and message in done.stderr and "Traceback" not in done.stderr


def test_rights_are_required_and_the_profile_must_exist(tmp_path):
    make_talk(tmp_path / "talk.mp4", secs=3.0)
    assert run_remake("talk.mp4", "--profilo", "esempio", cwd=tmp_path).returncode == 2       # argparse: required
    missing = run_remake("talk.mp4", "--diritti", "campagna", "--profilo", "nessuno", cwd=tmp_path)
    assert missing.returncode == 1 and "nessuno" in missing.stderr
    assert not (tmp_path / "work").exists()                                                  # stopped before work


def test_claude_md_has_the_remake_procedure():
    text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    assert "python3 -m content_engine remake" in text and "scelta.json" in text and "rejected" in text
