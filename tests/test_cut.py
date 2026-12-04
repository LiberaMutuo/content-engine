"""The Taglio of a girato, on fake Trascrizioni: what is kept, what goes and why, and the sheet Claude reads.
Words are timed one after the other; a token like [1.5] is a pause of that many seconds."""
import pytest

from content_engine.cut import MAX_GAP, PAD_AFTER, PAD_BEFORE, PAUSE, cut_words, markdown
from content_engine.errors import FootageError


def talk(text, start=0.0, word=0.3, gap=0.05):
    words, t = [], start
    for token in text.split():
        if token.startswith("[") and token.endswith("]"):
            t += float(token[1:-1])
            continue
        words.append([round(t, 3), round(t + word, 3), token])
        t += word + gap
    return words


def end_of(words):
    return words[-1][1] + 1.0


def reasons(cut):
    return [(r.reason, r.text) for r in cut.removed if r.text]


def test_long_pauses_are_cut_and_the_words_around_them_stay():
    words = talk("Ciao a tutti! [1.5] Oggi si parte.")
    cut = cut_words(words, end_of(words))
    assert cut.kept_text == "Ciao a tutti! Oggi si parte."
    assert len(cut.segments) == 2
    pauses = [r for r in cut.removed if r.reason == "pausa"]
    assert pauses and pauses[0].end - pauses[0].start == pytest.approx(1.5 + 0.05 - PAD_BEFORE - PAD_AFTER, abs=0.01)
    assert sum(b - a for a, b in cut.segments) < cut.duration - 1.5


def test_short_gaps_between_words_are_not_pauses():
    words = talk("Oggi vi mostro come si monta una clip.", gap=PAUSE - 0.1)
    assert len(cut_words(words, end_of(words)).segments) == 1


def test_segments_keep_a_little_air_around_the_words_and_stay_inside_the_girato():
    words = talk("Ciao a tutti! [2] Oggi si parte.", start=0.04)
    cut = cut_words(words, words[-1][1] + 0.05)
    (a1, b1), (a2, b2) = cut.segments
    assert a1 == 0.0                                    # the girato starts there: no air before it
    assert b1 == pytest.approx(words[2][1] + PAD_AFTER)
    assert a2 == pytest.approx(words[3][0] - PAD_BEFORE)
    assert b2 == pytest.approx(cut.duration)            # the girato ends there


def test_a_restart_keeps_the_last_complete_version():
    words = talk("Oggi vi mostro come... [1.0] Oggi vi mostro come si monta una clip.")
    cut = cut_words(words, end_of(words))
    assert cut.kept_text == "Oggi vi mostro come si monta una clip."
    assert reasons(cut) == [("ripartenza", "Oggi vi mostro come...")]
    assert cut.segments[0][0] >= words[3][1]            # the air before the restart takes nothing of the attempt


def test_three_attempts_keep_only_the_last():
    words = talk("Oggi vi mostro... [0.6] Oggi vi mostro come, [0.5] Oggi vi mostro come si monta una clip.")
    cut = cut_words(words, end_of(words))
    assert cut.kept_text == "Oggi vi mostro come si monta una clip."
    assert [r for r, _ in reasons(cut)] == ["ripartenza", "ripartenza"]


def test_a_restart_inside_a_sentence():
    words = talk("Allora, oggi vi mostro, oggi vi mostro come si monta una clip.")
    assert cut_words(words, end_of(words)).kept_text == "Allora, oggi vi mostro come si monta una clip."


def test_a_slip_inside_the_attempt_is_still_a_restart():
    words = talk("Oggi vi mostra come si monta una clip. [0.8] Oggi vi mostro come si monta una clip verticale.")
    cut = cut_words(words, end_of(words))
    assert cut.kept_text == "Oggi vi mostro come si monta una clip verticale."


def test_a_whole_sentence_said_again_keeps_the_last_one():
    words = talk("Questa è la regola numero uno. [1.2] Questa è la regola numero uno.")
    cut = cut_words(words, end_of(words))
    assert cut.kept_text == "Questa è la regola numero uno."
    assert cut.segments[0][0] > words[5][1]             # the second one


def test_sentences_that_only_start_alike_both_stay():
    words = talk("E poi ho fatto la pizza. E poi ho fatto la pasta.")
    cut = cut_words(words, end_of(words))
    assert cut.kept_text == "E poi ho fatto la pizza. E poi ho fatto la pasta."
    assert reasons(cut) == []


@pytest.mark.parametrize("text", [
    "Ho fatto la pizza, ho fatto la pasta, ho fatto il dolce.",
    "Non serve un editor, non serve un software, non serve esperienza.",
    "Il problema non è il prezzo. Il problema è il prezzo sbagliato.",
    "Il cliente ha sempre ragione, ma il cliente ha sempre torto quando non paga.",
    "e poi ho fatto la pizza e poi ho fatto la pasta",
    "Questo lavoro è possibile. Questo lavoro è impossibile senza un metodo.",
])
def test_lists_and_contrasts_are_not_restarts(text):
    words = talk(text)
    cut = cut_words(words, end_of(words))
    assert cut.kept_text == text and reasons(cut) == []


def test_two_complete_sentences_that_start_alike_are_pointed_out():
    words = talk("Il problema non è il prezzo. Il problema è il prezzo sbagliato.")
    assert any("cominciano uguali" in n and "Il problema non è il prezzo." in n
               for n in cut_words(words, end_of(words)).notes)


def test_a_word_misheard_in_one_take_does_not_hide_the_restart():
    words = talk("Ciao a tutti! Oggi vi mostro come... [1.6] Ciao a tutti! Ogni vi mostro come si fa.")
    assert cut_words(words, end_of(words)).kept_text == "Ciao a tutti! Ogni vi mostro come si fa."


def test_a_word_cut_in_half_is_a_restart():
    words = talk("Oggi vi mostro come si mon oggi vi mostro come si monta una clip.")
    assert cut_words(words, end_of(words)).kept_text == "oggi vi mostro come si monta una clip."


def test_when_the_last_take_breaks_off_the_complete_one_stays():
    words = talk("Oggi vi mostro come si fa. [1.0] Oggi vi mostro come si fa con... [1.0] Allora, partiamo.")
    cut = cut_words(words, end_of(words))
    assert cut.kept_text == "Oggi vi mostro come si fa. Allora, partiamo."
    assert reasons(cut) == [("ripresa lasciata a metà", "Oggi vi mostro come si fa con...")]
    words = talk("Oggi vi mostro come si monta una clip. [1.0] Oggi vi mostro come si")
    assert cut_words(words, end_of(words)).kept_text == "Oggi vi mostro come si monta una clip."


def test_a_repeat_far_away_is_not_a_restart():
    words = talk(f"Ciao a tutti, oggi si parte. [{MAX_GAP + 5}] Ciao a tutti, oggi si parte.")
    cut = cut_words(words, end_of(words))
    assert cut.kept_text == "Ciao a tutti, oggi si parte. Ciao a tutti, oggi si parte."


def test_a_retake_left_halfway_after_a_good_one_goes():
    words = talk("Oggi vi mostro come si monta una clip. [1.0] Oggi vi mostro come si... [1.0] Allora, partiamo.")
    cut = cut_words(words, end_of(words))
    assert cut.kept_text == "Oggi vi mostro come si monta una clip. Allora, partiamo."
    assert reasons(cut) == [("ripresa lasciata a metà", "Oggi vi mostro come si...")]


def test_fillers_stay_unless_asked_and_never_hide_a_restart():
    words = talk("Allora ehm oggi parliamo di clip.")
    assert cut_words(words, end_of(words)).kept_text == "Allora ehm oggi parliamo di clip."
    cut = cut_words(words, end_of(words), fillers=True)
    assert cut.kept_text == "Allora oggi parliamo di clip."
    assert reasons(cut) == [("intercalare", "ehm")]
    words = talk("Oggi vi ehm mostro... [0.7] Oggi vi mostro come si fa.")
    assert cut_words(words, end_of(words)).kept_text == "Oggi vi mostro come si fa."


def test_doubtful_spots_are_pointed_out():
    words = talk("Allora, il punto è che... [1.0] Ecco come si fa.")
    words.insert(3, [words[2][1], words[2][1] + 3.0, "lungo"])
    for w in words[4:]:
        w[0], w[1] = w[0] + 3.0, w[1] + 3.0
    notes = " ".join(cut_words(words, end_of(words)).notes)
    assert "«lungo» dura 3.0 s" in notes
    assert "interrotta" in notes and "che..." in notes


def test_a_sound_with_no_words_goes_but_is_pointed_out():
    words = talk("Ciao a tutti! [2.0] Oggi si parte.")
    cut = cut_words(words, end_of(words), unheard=[[1.3, 2.4]])
    assert cut.kept_text == "Ciao a tutti! Oggi si parte." and len(cut.segments) == 2
    assert [(p.start, p.end, p.reason) for p in cut.removed if p.reason != "pausa"] == [(1.3, 2.4, "suono senza parole")]
    assert any("1.30 s" in n and "senza parole" in n for n in cut.notes)


def test_a_restart_from_the_top_takes_its_whole_first_attempt():
    words = talk("Ciao a tutti! Oggi vi mostro come... [1.6] Ciao a tutti! [1.5] Oggi vi mostro come si fa.")
    cut = cut_words(words, end_of(words))
    assert cut.kept_text == "Ciao a tutti! Oggi vi mostro come si fa."
    assert reasons(cut) == [("ripartenza", "Ciao a tutti! Oggi vi mostro come...")]


def test_no_speech_is_an_error():
    with pytest.raises(FootageError, match="parlato"):
        cut_words([], 5.0)


def test_the_sheet_lists_kept_and_removed_words_with_their_times():
    words = talk("Oggi vi mostro come... [1.0] Oggi vi mostro come si monta una clip. [2.0] Fine.")
    cut = cut_words(words, end_of(words))
    md = markdown(cut, {"id": "prova", "files": ["01.mp4", "02.mp4"], "copy": "work/prova/girato.mp4",
                        "language": "it", "fillers": False, "recipe": "prova_01_reel.json", "notices": ["una nota"]})
    assert "# Taglio · prova" in md and "01.mp4, 02.mp4" in md and "prova_01_reel.json" in md
    assert "tolta, ripartenza: «Oggi vi mostro come...»" in md
    assert "tenuta: «Oggi vi mostro come si monta una clip.»" in md
    assert "pausa tolta" in md and "> attenzione: una nota" in md
    first = cut.segments[0]
    assert f"{first[0]:.2f} → {first[1]:.2f}" in md
