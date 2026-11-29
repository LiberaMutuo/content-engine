"""Cancello del copy (docs/adr/0008): every text Bogdan posts or says passes deterministic checks before it reaches
him. Tested from outside: a text or a Script in, `esito` and the reasons out; the command line as Bogdan uses it."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from content_engine.copygate import AI_PHRASES, check_post, check_script, check_text, facts, read_phrases, words
from content_engine.script import load_script, teleprompter
from content_engine.errors import EngineError

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ("Una live di 7 ore diventa 2 clip mentre faccio altro.\n"
         "Ti spiego come lavora il motore che ho costruito per Buzzcut.")


def script(**over):
    data = {
        "id": "bi_01_motore", "profile": "bogdan-iancu", "format": "parlato", "target_secs": 18,
        "idea": "Montare a mano una live di 7 ore non ha più senso.",
        "hooks": ["Ho smesso di montare a mano.", "7 ore di live, zero tagli fatti da me.",
                  "Il mio editor non dorme mai."],
        "beats": [{"text": "Prendo una live di 7 ore di Brett e la do al motore."},
                  {"text": "Lui trova i momenti, io scelgo e controllo.", "improvise": True},
                  {"text": "In 40 minuti ho 2 clip pronte con i testi."}],
        "cta": "Scrivimi CLIP nei commenti.",
        "claims": [{"text": "live di 7 ore, 2 clip in 40 minuti", "source": "prova del 28/11/2026, ticket #11"}],
        "caption": "Una live di 7 ore, 2 clip pronte: così lavora il motore di Buzzcut.",
        "comment": "Quante ore passi a montare ogni settimana?"}
    data.update(over)
    return data


def write(tmp_path, data, name="bi_01_motore.json"):
    path = tmp_path / name
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def cli(*args, cwd=None):
    return subprocess.run([sys.executable, "-m", "content_engine", *args], capture_output=True, text=True,
                          cwd=cwd or ROOT)


# --- plain texts -------------------------------------------------------------------------------------------------

def test_a_clean_text_passes():
    result = check_text(CLEAN)
    assert result.ok, result.reasons


@pytest.mark.parametrize("text, word", [
    ("Nel mondo di oggi montare a mano è finito.\nLo dico da 7 anni.", "frase da AI"),
    ("In today's world editing by hand is over.\n7 hours of live.", "frase da AI"),
    ("Non è solo un video, è una macchina da clip.\nCiao.", "contrasto da AI"),
    ("It's not just a tool, it's a team.\nBye.", "contrasto da AI"),
    ("Prima — poi — infine — ancora.\nFine.", "trattini lunghi"),
    ("Prima – poi – infine – ancora.\nFine.", "trattini lunghi"),
    ("Clip 🔥 fatte 🚀 bene 💀 subito ✅", "emoji"),
    ("Con il clipping fai 3.000€ al mese.\nFidati.", "promessa di guadagno"),
    ("Reddito passivo con i faceless.\nProvalo.", "promessa di guadagno"),
    ("Guadagno garantito dal primo giorno.\nSul serio.", "promessa di guadagno"),
    ("Easy money with clipping.\nTry it.", "promessa di guadagno"),
    ("Una live diventa 2 clip.\nLink in bio e commenta CLIP.", "chiamate all'azione"),
    ("\nUna live diventa 2 clip.", "hook"),
    ("Una live di sette ore, scelta e tagliata in automatico dal motore che ho costruito da solo, diventa due "
     "clip pronte con i testi mentre io faccio altro e non tocco niente.\nSul serio.", "hook"),
])
def test_each_rule_has_a_text_it_stops(text, word):
    result = check_text(text)
    assert not result.ok
    assert any(r.startswith(word) for r in result.reasons), result.reasons


def test_the_spoken_length_is_measured_when_a_length_is_given():
    words = "Una prima riga corta.\n" + " ".join(["parola"] * 96)    # 100 words at 2.5 a second: 40 s
    assert check_text(words, secs=40).ok
    late = check_text(words, secs=20)
    assert any(r.startswith("durata") and "40 s" in r for r in late.reasons), late.reasons
    assert check_text(words, secs=20, wps=5).ok             # Bogdan speaks fast: 20 s


@pytest.mark.parametrize("text", [
    "Il motore salva la clip e clicca su render da solo.\nPoi segui questi 3 passi.",
    "Condividi lo schermo e scrivimi in privato.\nTi rispondo io.",
    "L'accademia costa 39 € al mese.\nDentro trovi tutto.",
    "Consegna garantita entro il 24.\nPer tutti.",
    "Non è lontano: è a 5 minuti.\nCi vediamo lì.",
    "Siamo partiti 🇮🇹🇷🇴 con la famiglia 👨‍👩‍👧.\nCiao.",
    "Dolci preparati a mano ogni mattina.\nVieni a trovarci.",
    "He tried to dive into the river and forgot to buckle up.\nWasted.",
    "Would you follow him and save this?\nLol.",
    "Una live di Brett, la clip più vista della settimana, il motore che la taglia da solo. Poi la Consegna "
    "con i testi, gli orari e il rapporto pronto per me.",
    "Fai 3 allenamenti a settimana.\nCosì regge.",
    "Facciamo 2 consegne al giorno.\nAnche il sabato.",
    "he makes 3 heists a day in gta 6\nwild",
    "bro made 2 million a day in gta online\nno way",
    "Affitto sala a 300 € al giorno.\nScrivici.",
    "Pacchetto completo: 250 € al mese.\nTutto incluso.",
    "Risparmi 200 € al mese sulla bolletta.\nCome?",
    "Qualità garantita dal 1985, clienti felici.\nVieni.",
    "Fai un abbonamento da 49 € al mese.\nDisdici quando vuoi.",
    "Menu del giorno a 13 €, coperti 200 al giorno, facciamo tutto in casa.\nPrenota.",
    "Ti garantiamo 20 euro di sconto sul primo ordine.\nSolo oggi.",
])
def test_ordinary_texts_are_not_stopped(text):
    result = check_text(text)
    assert result.ok, result.reasons


@pytest.mark.parametrize("text", [
    "Faccio 3000 al mese con le clip.", "Da zero a 10k al mese.", "3.000€ mensili con il clipping.",
    "3.000€ di guadagno al mese.", "Entrate passive con i faceless.", "Rendita passiva per tutti.",
    "Fare soldi con le clip è facile.", "Ti garantisco 1000 euro.", "Risultati garantiti in 30 giorni.",
    "Con il mio corso guadagni 3.000€ al mese.", "Entra nella community e fai 5.000€ al mese.",
    "Iscriviti all'accademia: 10k al mese garantiti.", "Con il mio corso fai 3.000€ al mese.",
    "Con il clipping su GTA fai 2.000€ al mese.", "Con il mio server Discord guadagni 2.000€ al mese.",
    "Il piano è semplice: 5.000€ mensili dal secondo mese.",
    "I miei studenti arrivano a 3.000€ al mese con l'abbonamento.",
    "Paghi 97 € una volta e porti a casa 2.000 € al mese.",
    "Con l'abbonamento fai 5.000€ al mese.", "Paga la quota e i miei studenti fanno 3.000€ al mese.",
    "Guadagni 36.000€ all'anno da casa.", "$120k a year from faceless channels.",
    "Ho guadagnato 12.000€ in 30 giorni con il clipping.", "I made $10k last month clipping streamers.",
    "Tremila euro al mese con i video faceless.", "Uno stipendio a 4 cifre ogni mese.",
    "Six figures from clipping, in 90 days.", "2.000€ ogni singolo mese con i faceless.",
    "10k in 30 giorni, ti garantisco.",
])

def test_money_promises_in_other_words_are_stopped(text):
    result = check_text(text + "\nOk.")
    assert any(r.startswith("promessa di guadagno") for r in result.reasons), result.reasons

def test_money_in_a_game_is_flagged_too_and_the_reason_says_how_to_fix():
    """Strict on purpose (ADR 0008): in-game money reads like a promise, the description is rewritten."""
    result = check_post("he earns 50k a week in the new gta economy", "would you do the taxi job?")
    assert any("promessa di guadagno" in r and "costa" in r for r in result.reasons), result.reasons


@pytest.mark.parametrize("comment", ["Quale streamer segui per GTA 6?", "which streamer do you follow for gta 6?"])
def test_a_question_about_who_you_follow_is_no_call_to_action(comment):
    assert check_post("Una clip.", comment).ok


def test_spoken_words_and_facts_read_like_italian():
    assert len(words("C'è l'idea dell'agenzia: un'altra")) == 4
    assert facts("Il 28/11 alle 17:30 ti mostro 3 errori, l'1 to 1, 7 ore di live, 3.000 views e il 40% in "
                 "più.") == ["7", "3000", "40"]
    assert check_text("Shorts da 45–70 secondi.\nOk.").ok           # a range is no dash


def test_ai_phrases_match_whole_words_only():
    assert check_text("Il nostro lavoro elevato.\nPunto.").ok       # "elevato" is not "elevare il tuo"
    assert not check_text("Immergiamoci nel clipping.\nPunto.").ok


# --- the list of AI phrases --------------------------------------------------------------------------------------

def test_the_list_of_ai_phrases_is_clean():
    lines = [ln for ln in AI_PHRASES.read_text(encoding="utf-8").splitlines() if ln and not ln.startswith("#")]
    assert len(lines) >= 30
    assert all(ln == ln.strip().lower() for ln in lines)
    assert len(lines) == len(set(lines))
    assert set(read_phrases()) == set(lines)


# --- Script ------------------------------------------------------------------------------------------------------

def test_a_good_script_passes(tmp_path):
    result = check_script(load_script(write(tmp_path, script())))
    assert result.ok, result.reasons


@pytest.mark.parametrize("over, word", [
    ({"hooks": ["Uno.", "Due."]}, "hook"),
    ({"hooks": ["Ho smesso di montare a mano.", "Ho smesso di montare a mano.", "Altro."]}, "hook"),
    ({"hooks": ["Ho smesso di montare a mano perché ogni settimana perdevo ore e ore davanti al computer.",
                "Due.", "Tre."]}, "hook"),
    ({"idea": "Il motore taglia. Io controllo.", }, "più di un'idea"),
    ({"beats": [{"text": f"Punto {n}."} for n in range(7)]}, "più di un'idea"),
    ({"hooks": ["Ho smesso di montare.", "Basta tagli fatti da me.", "Il mio editor non dorme."],
      "idea": "Montare a mano non ha più senso.",
      "beats": [{"text": "Prendo una live e la do al motore."}, {"text": "Lui trova i momenti."}],
      "claims": []}, "niente di concreto"),
    ({"claims": []}, "numero senza fonte"),
    ({"target_secs": 60}, "durata"),
    ({"beats": [{"text": "Nel mondo di oggi prendo una live di 7 ore."}]}, "parlato: frase da AI"),
    ({"cta": "Seguimi e commenta CLIP."}, "parlato: chiamate all'azione"),
    ({"comment": "Like e segui per la parte 2?"}, "primo commento: chiamata all'azione"),
    ({"caption": "Fai 2.000€ al mese con le clip."}, "caption: promessa di guadagno"),
])
def test_each_script_rule_has_a_script_it_stops(tmp_path, over, word):
    result = check_script(load_script(write(tmp_path, script(**over))))
    assert not result.ok
    assert any(r.startswith(word) for r in result.reasons), result.reasons


@pytest.mark.parametrize("over, word", [
    ({"format": "danza"}, "format"),
    ({"target_secs": "trenta"}, "target_secs"),
    ({"beats": []}, "beats"),
    ({"beats": [{"testo": "x"}]}, "beats"),
    ({"claims": [{"text": "7 ore"}]}, "source"),
    ({"comment": "commenta qui"}, "comment"),
    ({"id": "con spazi"}, "id"),
    ({"durata": 30}, "durata"),
])
def test_a_broken_script_says_what_is_wrong(tmp_path, over, word):
    with pytest.raises(EngineError, match=word):
        load_script(write(tmp_path, script(**over)))


def test_a_script_that_is_not_json_says_so(tmp_path):
    path = tmp_path / "rotto.json"
    path.write_text("{non json", encoding="utf-8")
    with pytest.raises(EngineError, match="JSON"):
        load_script(path)


def test_teleprompter_has_short_lines_and_marks_what_to_improvise(tmp_path):
    text = teleprompter(load_script(write(tmp_path, script())), hook=2)
    lines = [ln for ln in text.splitlines() if ln.strip()]
    assert lines[0] == "7 ore di live,"          # split where the voice breaks
    assert all(len(ln.replace("[A BRACCIO] ", "").split()) <= 7 for ln in lines)
    assert any(ln.startswith("[A BRACCIO]") and "momenti" in ln for ln in lines)
    assert lines[-1].endswith("nei commenti.")


def test_teleprompter_keeps_numbers_and_times_whole(tmp_path):
    over = {"beats": [{"text": "Ho fatto 3.000 views in 2,5 ore alle 17:30."}],
            "claims": [{"text": "3.000 views in 2,5 ore", "source": "statistiche IG"}]}
    text = teleprompter(load_script(write(tmp_path, script(**over))))
    assert {"3.000", "2,5", "17:30."} <= set(text.split())


def test_an_abbreviation_is_not_a_second_idea(tmp_path):
    result = check_script(load_script(write(tmp_path, script(idea="Una live di 7 ore, es. Bobby, diventa clip."))))
    assert not any(r.startswith("più di un'idea") for r in result.reasons), result.reasons


def test_teleprompter_hook_number_is_checked(tmp_path):
    with pytest.raises(EngineError, match="hook"):
        teleprompter(load_script(write(tmp_path, script())), hook=4)


# --- the texts of a Consegna -------------------------------------------------------------------------------------

def test_post_texts_pass_when_clean():
    assert check_post("she told him to put the car on the roof. so he did 💀 who's the real boss here?",
                      "would you have put the car on the roof too?").ok


def test_post_texts_stop_promises_and_ai_phrases():
    result = check_post("Fai 1000€ al mese con questo trucco.", "Nel mondo di oggi, tu che ne pensi?")
    assert not result.ok
    assert any(r.startswith("descrizione: promessa di guadagno") for r in result.reasons), result.reasons
    assert any(r.startswith("primo commento: frase da AI") for r in result.reasons), result.reasons


# --- command line ------------------------------------------------------------------------------------------------

def test_copy_gate_command_on_a_clean_text(tmp_path):
    path = tmp_path / "caption.txt"
    path.write_text(CLEAN, encoding="utf-8")
    run = cli("copy-gate", str(path))
    assert run.returncode == 0, run.stderr
    assert "esito: ok" in run.stdout


def test_copy_gate_command_on_a_failing_script(tmp_path):
    run = cli("copy-gate", str(write(tmp_path, script(target_secs=60))))
    assert run.returncode == 3
    assert "esito: scartato" in run.stdout
    assert "durata" in run.stdout


@pytest.mark.parametrize("extra, word", [(["--wps", "-1"], "--wps"), (["--wps", "1e-320"], "--wps"),
                                         (["--secs", "30"], "--secs")])
def test_copy_gate_command_refuses_options_that_make_no_sense(tmp_path, extra, word):
    run = cli("copy-gate", str(write(tmp_path, script())), *extra)
    assert run.returncode == 1 and word in run.stderr and "Traceback" not in run.stderr


@pytest.mark.parametrize("secs", ["-5", "nan", "inf"])
def test_copy_gate_command_refuses_lengths_that_are_no_length(tmp_path, secs):
    path = tmp_path / "caption.txt"
    path.write_text(CLEAN, encoding="utf-8")
    run = cli("copy-gate", str(path), "--secs", secs)
    assert run.returncode == 1 and "--secs" in run.stderr and "Traceback" not in run.stderr


@pytest.mark.parametrize("command", ["copy-gate", "teleprompter"])
def test_a_folder_named_like_a_script_is_an_error(tmp_path, command):
    (tmp_path / "d.json").mkdir()
    run = cli(command, str(tmp_path / "d.json"))
    assert run.returncode == 1 and "errore:" in run.stderr and "Traceback" not in run.stderr


def test_teleprompter_command_on_a_folder_that_is_not_there(tmp_path):
    run = cli("teleprompter", str(write(tmp_path, script())), "--out", str(tmp_path / "manca" / "p.txt"))
    assert run.returncode == 1 and "errore:" in run.stderr and "Traceback" not in run.stderr


def test_copy_gate_command_on_a_broken_script_is_an_error(tmp_path):
    run = cli("copy-gate", str(write(tmp_path, script(format="danza"))))
    assert run.returncode == 1
    assert "errore:" in run.stderr and "Traceback" not in run.stderr


def test_teleprompter_command_writes_the_file(tmp_path):
    out = tmp_path / "prompter.txt"
    run = cli("teleprompter", str(write(tmp_path, script())), "--hook", "3", "--out", str(out))
    assert run.returncode == 0, run.stderr
    assert out.read_text(encoding="utf-8").splitlines()[0] == "Il mio editor non dorme mai."
