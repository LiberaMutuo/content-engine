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
        {"recipe": "talk_02_corta.json", "description": "troppo corta", "comment": "quanto è corta?"},
        {"recipe": "talk_03_rotta.json", "description": "rotta", "comment": "dove finisce il video?"},
        {"recipe": "talk_04_vista.json", "description": "vista", "comment": "si vede il volto?",
         "rejected": "volto tagliato"},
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
    write_choice(folder, [{"recipe": "talk_01_ok.json", "description": "x", "comment": "si vede il payoff?",
                           "rejected": "payoff non si vede"}])
    done = run_remake("talk.mp4", "--diritti", "campagna", "--profilo", "cli", cwd=folder)
    assert done.returncode == 0, done.stderr
    out = folder / "out" / "consegna" / "talk"
    assert sorted(p.name for p in out.iterdir() if p.is_file()) == ["RAPPORTO.md"]        # the old clip is gone
    assert "0 clip" in done.stdout and "payoff non si vede" in (out / "RAPPORTO.md").read_text(encoding="utf-8")


def test_texts_that_fail_the_copy_gate_stop_the_clip_before_the_montaggio(delivered):
    folder, _ = delivered
    write_choice(folder, [])
    work = folder / "work" / "talk"
    (work / "talk_05_testi.json").write_text(json.dumps({"id": "talk_05_testi", "segments": [[0.2, 6.6]],
                                                         "hook": "THE *TEXTS*"}), encoding="utf-8")
    (work / "scelta.json").write_text(json.dumps({"clips": [
        {"recipe": "talk_05_testi.json", "description": "Fai 3.000€ al mese con le clip.",
         "comment": "Nel mondo di oggi, ci credi?"}]}, ensure_ascii=False), encoding="utf-8")
    done = run_remake("talk.mp4", "--diritti", "campagna", "--profilo", "cli", cwd=folder)
    assert done.returncode == 0, done.stderr
    assert "scartata · talk_05_testi · testi: descrizione: promessa di guadagno" in done.stdout
    report = (folder / "out" / "consegna" / "talk" / "RAPPORTO.md").read_text(encoding="utf-8")
    assert "talk_05_testi · testi" in report and "primo commento: frase da AI" in report
    assert not (folder / "out" / "talk_05_testi").exists()             # not montata: the texts come first


def remake_here(folder, **kwargs):
    from content_engine.remake import remake
    with pytest.MonkeyPatch.context() as mp:
        mp.chdir(folder)
        return remake("talk.mp4", rights="campagna", profile="cli", **kwargs)


@pytest.mark.parametrize("change, message", [
    ({"rights": "proprio"}, "diritti"),
    ({"profile": "esempio"}, "profilo"),
    ({"source": "../../altro.mp4"}, "fonte"),
])
def test_a_recipe_must_agree_with_the_command(delivered, change, message):
    folder, _ = delivered
    work = folder / "work" / "talk"
    (folder / "altro.mp4").write_bytes((folder / "talk.mp4").read_bytes())
    (work / "talk_09.json").write_text(json.dumps({"id": "talk_09", "segments": [[0.2, 6.6]],
                                                   "source": "../../talk.mp4", **change}))
    (work / "scelta.json").write_text(json.dumps({"clips": [{"recipe": "talk_09.json", "description": "x",
                                                             "comment": "che ne dici?"}]}))
    (gone,) = remake_here(folder).discarded
    assert gone.stage == "ricetta" and message in gone.reason


def test_the_same_profile_or_fonte_written_another_way_is_fine_and_ids_are_unique(delivered):
    folder, _ = delivered
    work = folder / "work" / "talk"
    same = {"id": "talk_08", "profile": "../../profiles/cli.json", "source": str(folder / "talk.mp4")}
    (work / "a.json").write_text(json.dumps(same))                                     # no segments: a recipe error
    (work / "b.json").write_text(json.dumps(same))
    (work / "scelta.json").write_text(json.dumps({"clips": [
        {"recipe": "a.json", "description": "x", "comment": "che ne dici?"},
        {"recipe": "b.json", "description": "y", "comment": "e di questa?"}]}))
    first, second = remake_here(folder).discarded
    assert "segment" in first.reason and "profilo" not in first.reason and "fonte" not in first.reason
    assert "già" in second.reason


@pytest.mark.parametrize("choice, message", [
    ({"clips": [{"recipe": "manca.json", "description": "x", "comment": "che ne dici?"}]}, "manca.json"),
    ({"clips": [{"recipe": "../talk/talk_01_ok.json", "description": "x", "comment": "che ne dici?"}]}, "nome"),
    ({"clips": [{"recipe": "talk_01_ok.json", "description": "x", "comment": "che ne dici?"},
                {"recipe": "talk_01_ok.json", "description": "y", "comment": "e di questa?"}]}, "già"),
    ({"clips": [{"recipe": "talk_01_ok.json", "description": "x", "comment": "like e segui"}]}, "domanda"),
    ({"clips": [{"recipe": "talk_01_ok.json", "description": "x", "comment": "che ne dici?", "checked": True}]},
     "checked"),
    ({"clips": [{"recipe": "talk_01_ok.json"}]}, "description"),
    ({"clips": [], "discarded": [{"candidate": "uno"}]}, "discarded"),
    ({"clip": []}, "clips"),
])
def test_a_wrong_choice_stops_with_a_clear_message(delivered, choice, message):
    folder, _ = delivered
    (folder / "work" / "talk" / "scelta.json").write_text(json.dumps(choice))
    done = run_remake("talk.mp4", "--diritti", "campagna", "--profilo", "cli", cwd=folder)
    assert done.returncode == 1 and message in done.stderr and "Traceback" not in done.stderr


def test_rights_and_profile_are_required_and_checked_before_any_work(tmp_path):
    make_talk(tmp_path / "talk.mp4", secs=3.0)
    assert run_remake("talk.mp4", "--profilo", "esempio", cwd=tmp_path).returncode == 2       # argparse: required
    assert run_remake("talk.mp4", "--diritti", "cliente", cwd=tmp_path).returncode == 2
    missing = run_remake("talk.mp4", "--diritti", "cliente", "--profilo", "nessuno", cwd=tmp_path)
    assert missing.returncode == 1 and "nessuno" in missing.stderr
    bad_id = run_remake("talk.mp4", "--diritti", "cliente", "--profilo", "esempio", "--id", "../x", cwd=tmp_path)
    assert bad_id.returncode == 1 and "--id" in bad_id.stderr
    assert not (tmp_path / "work").exists()                                                  # stopped before work


def test_a_folder_of_work_belongs_to_one_fonte(delivered):
    folder, _ = delivered
    make_talk(folder / "altra.mp4", secs=3.0)
    other = run_remake("altra.mp4", "--diritti", "campagna", "--profilo", "cli", "--id", "talk", cwd=folder)
    assert other.returncode == 1 and "altra fonte" in other.stderr


def test_the_visual_check_is_tracked_until_it_is_done_on_this_version(delivered):
    import re
    folder, _ = delivered
    write_choice(folder, [{"recipe": "talk_01_ok.json", "description": "una prova", "comment": "che ne dici?"}])
    todo = run_remake("talk.mp4", "--diritti", "campagna", "--profilo", "cli", cwd=folder)
    report = folder / "out" / "consegna" / "talk" / "RAPPORTO.md"
    assert "da controllare a vista (1 clip)" in todo.stdout and "**da fare**" in report.read_text(encoding="utf-8")
    (code,) = re.findall(r'"checked": "(\w+)"', todo.stdout)
    write_choice(folder, [{"recipe": "talk_01_ok.json", "description": "una prova", "comment": "che ne dici?",
                           "checked": code}])
    done = run_remake("talk.mp4", "--diritti", "campagna", "--profilo", "cli", cwd=folder)
    assert "da controllare" not in done.stdout and "controllo a vista: fatto" in report.read_text(encoding="utf-8")
    recipe = folder / "work" / "talk" / "talk_01_ok.json"
    recipe.write_text(recipe.read_text().replace("THE *TEST* CLIP", "A *NEW* HOOK"))       # montata again
    again = run_remake("talk.mp4", "--diritti", "campagna", "--profilo", "cli", cwd=folder)
    assert "da controllare a vista (1 clip)" in again.stdout and code not in again.stdout


def test_a_broken_stamp_only_means_montare_again(delivered):
    folder, _ = delivered
    write_choice(folder, [{"recipe": "talk_01_ok.json", "description": "una prova", "comment": "che ne dici?"}])
    (folder / "work" / "talk_01_ok" / "remake.json").write_text("{rotto")
    done = run_remake("talk.mp4", "--diritti", "campagna", "--profilo", "cli", cwd=folder)
    assert done.returncode == 0 and "ok · talk_01_ok" in done.stdout


def test_a_moved_project_keeps_its_work_and_a_broken_shortlist_is_said(delivered, tmp_path):
    import shutil
    folder, _ = delivered
    moved = tmp_path / "spostato"
    for part in ("profiles", "talk.mp4", "work/talk/shortlist.json"):
        (moved / part).parent.mkdir(parents=True, exist_ok=True)
        (shutil.copytree if (folder / part).is_dir() else shutil.copy2)(folder / part, moved / part)
    first = run_remake("talk.mp4", "--diritti", "campagna", "--profilo", "cli", cwd=moved)
    assert first.returncode == 0 and "riuso" in first.stdout
    (moved / "work" / "talk" / "shortlist.json").write_text("[]")
    broken = run_remake("talk.mp4", "--diritti", "campagna", "--profilo", "cli", cwd=moved)
    assert broken.returncode == 1 and "shortlist" in broken.stderr and "Traceback" not in broken.stderr


def test_rimonta_makes_the_clip_again(delivered):
    folder, _ = delivered
    write_choice(folder, [{"recipe": "talk_01_ok.json", "description": "una prova", "comment": "che ne dici?"}])
    clip = folder / "out" / "talk_01_ok" / "talk_01_ok.mp4"
    before = clip.stat().st_mtime_ns
    remake_here(folder, rerender=True)
    assert clip.stat().st_mtime_ns > before


def test_a_new_language_makes_the_shortlist_again(tmp_path):
    (tmp_path / "profiles").mkdir()
    (tmp_path / "profiles" / "cli.json").write_text(json.dumps(PROFILE))
    make_talk(tmp_path / "talk.mp4")
    assert run_remake("talk.mp4", "--diritti", "campagna", "--profilo", "cli", cwd=tmp_path).returncode == 0
    again = run_remake("talk.mp4", "--diritti", "campagna", "--profilo", "cli", "--lingua", "it", cwd=tmp_path)
    assert again.returncode == 0 and "riuso" not in again.stdout
    assert json.loads((tmp_path / "work" / "talk" / "shortlist.json").read_text())["language"] == "it"


def test_times_texts_and_spans_of_a_consegna():
    from types import SimpleNamespace
    from content_engine.delivery import ChosenClip, Delivered, Outcome, schedule, source_span, texts
    from content_engine.profiles import SLOTS
    assert schedule(SLOTS, 4) == [("17:30", 0), ("20:00", 0), ("01:00", 1), ("17:30", 1)]
    assert schedule(["12:30", "18:30"], 3) == [("12:30", 0), ("18:30", 0), ("12:30", 1)]
    assert source_span([[300, 301], [100, 110], [112, 120], [400, 410]]) == "1:40–2:00, 6:40–6:50"
    clip = Outcome("x", ChosenClip("x.json", "una frase", "una domanda?"), stage="consegnata", span="0:10–0:20")
    unpaid = SimpleNamespace(id="u", name="", paid=False, hashtags=["#tag"], slots=SLOTS, default_slots=True)
    t = texts("2026-11-28", "job", unpaid, [Delivered("ore0100_x.mp4", "01:00", 1, clip)])
    assert "pubblica alle 01:00 di domani" in t and "una frase #tag" in t
    assert "#ad" not in t and "Contenuto brandizzato" not in t and "Orari dello Studio" in t


def test_claude_md_has_the_remake_procedure():
    text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    assert "python3 -m content_engine remake" in text and "scelta.json" in text and "rejected" in text
