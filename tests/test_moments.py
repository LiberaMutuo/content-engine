"""Shortlist from a fake Trascrizione and a fake volume track: the dense logic, tested at module level."""
import pytest

from content_engine.moments import build_shortlist

CALM = "allora oggi vi parlo di una cosa"


def speech(start, end, text=CALM, every=3.0):
    """Utterances of `text` from `start` to `end`, one every `every` seconds, 0.3 s per word."""
    words, t = [], start
    while t < end:
        for k, w in enumerate(text.split()):
            words.append([round(t + 0.3 * k, 2), round(t + 0.3 * k + 0.25, 2), w])
        t += every
    return words


def volume(duration, base=-25.0, peaks=(), mute=()):
    """A momentary loudness track every 0.1 s: `base` LUFS, louder inside `peaks`, -70 inside `mute`."""
    track, t = [], 0.0
    while t < duration:
        v = base
        for a, b, level in peaks:
            if a <= t < b:
                v = level
        for a, b in mute:
            if a <= t < b:
                v = -70.0
        track.append((round(t, 1), v))
        t += 0.1
    return track


@pytest.fixture
def podcast():
    """180 s of calm talk; at 100 s a shouted, repeated exclamation with a volume peak."""
    words = speech(0, 98) + [[100.0, 100.4, "no"], [100.5, 100.9, "no"], [101.0, 101.4, "no,"],
                             [101.6, 102.3, "incredibile!"], [102.5, 103.0, "assurdo!"]] + speech(106, 180)
    return words, volume(180, peaks=[(100.0, 103.0, -9.0)])


def test_candidates_never_overlap_and_last_15_to_60_seconds(podcast):
    words, loud = podcast
    cands = build_shortlist(words, loud, duration=180)
    assert len(cands) >= 3
    spans = sorted((c.start, c.end) for c in cands)
    assert all(a[1] <= b[0] for a, b in zip(spans, spans[1:]))
    assert all(15 <= c.end - c.start <= 60 for c in cands)
    assert all(0 <= c.start and c.end <= 180 for c in cands)


def test_the_shouted_moment_comes_first_and_the_reason_says_why(podcast):
    words, loud = podcast
    best = build_shortlist(words, loud, duration=180)[0]
    assert best.start <= 100.0 and best.end >= 103.0
    assert "volume" in best.reason and "esclamazion" in best.reason
    assert best.signals["volume_peak_db"] >= 10


def test_every_candidate_has_its_text_signals_and_reason(podcast):
    words, loud = podcast
    for c in build_shortlist(words, loud, duration=180):
        assert c.text.strip() and c.reason.strip()
        assert {"volume_peak_db", "words_per_second", "exclamations", "questions"} <= set(c.signals)


def test_long_pauses_and_mute_stretches_are_marked_as_dead():
    words = speech(0, 20) + speech(22.5, 60)          # 20.05 -> 22.5: no words, the sound goes on
    loud = volume(60, mute=[(45.0, 47.5)])            # 45 -> 47.5: silence
    words = [w for w in words if not 45.0 <= w[0] < 47.5]
    dead = [d for c in build_shortlist(words, loud, duration=60) for d in c.dead]
    assert any(kind == "no_speech" and a <= 20.5 and b >= 22.0 for a, b, kind in dead)
    assert any(kind == "mute" and a <= 45.2 and b >= 47.3 for a, b, kind in dead)
    assert all(b - a > 1.5 for a, b, _ in dead)


def test_promotion_is_not_a_moment():
    words = speech(0, 60) + [[62.0, 62.5, "iscriviti!"], [62.6, 63.0, "link"], [63.1, 63.3, "in"],
                             [63.4, 63.8, "bio!"]] + speech(66, 120)
    loud = volume(120, peaks=[(62.0, 64.0, -8.0)])
    cands = build_shortlist(words, loud, duration=120)
    assert all(not (c.start <= 62.5 <= c.end) or "promo" in c.reason for c in cands)
    assert not (cands[0].start <= 62.5 <= cands[0].end)


def test_a_short_source_gives_one_candidate_inside_its_bounds():
    words = speech(0.5, 10)
    cands = build_shortlist(words, volume(11), duration=11)
    assert len(cands) == 1
    assert cands[0].start >= 0 and cands[0].end <= 11


def test_no_words_no_candidates():
    assert build_shortlist([], volume(30), duration=30) == []


def test_one_endless_utterance_is_cut_at_60_seconds():
    words = [[round(0.3 * k, 2), round(0.3 * k + 0.25, 2), "parola"] for k in range(300)]   # 90 s, no punctuation
    cands = build_shortlist(words, volume(95), duration=95)
    assert cands and all(c.end - c.start <= 60 for c in cands)


def test_a_lone_moment_still_gets_15_seconds_when_the_source_allows():
    words = [[10.0, 10.3, "no"], [10.4, 10.7, "no"], [10.8, 11.2, "assurdo!"]]
    cands = build_shortlist(words, volume(60), duration=60)
    assert len(cands) == 1 and 15 <= cands[0].end - cands[0].start <= 60
    assert cands[0].start <= 10.0 and cands[0].end >= 11.2


def test_the_build_up_before_the_peak_stays_in_the_window():
    # the setup line 4 s before the shout must not be lost
    words = (speech(0, 40) + [[44.0, 44.4, "serve"], [44.5, 44.9, "un"], [45.0, 45.6, "giubbotto"]]
             + [[48.0, 48.4, "oddio"], [48.5, 49.2, "incredibile!"]] + speech(52, 120))
    cands = build_shortlist(words, volume(120, peaks=[(48.0, 49.5, -8.0)]), duration=120)
    best = cands[0]
    assert best.start <= 44.0 <= 48.0 <= best.end


def test_dead_stretches_never_overlap_and_say_if_there_is_sound():
    words = speech(0, 20) + speech(22.95, 60)               # 20.05 -> 22.95 without words...
    loud = volume(60, mute=[(20.6, 22.4)])                  # ...of which 20.6 -> 22.4 is silence
    dead = sorted(d for c in build_shortlist(words, loud, duration=60) for d in c.dead)
    assert all(a[1] <= b[0] for a, b in zip(dead, dead[1:]))
    kinds = {kind for _, _, kind in dead}
    assert kinds <= {"mute", "no_speech"} and "mute" in kinds


@pytest.mark.parametrize("call", ["hit that follow button", "go to twitch", "attiva la campanella",
                                  "seguimi su instagram", "entra nel discord"])
def test_stream_calls_to_action_count_as_promo(call):
    tokens = call.split()
    words = speech(0, 30) + [[32.0 + 0.4 * k, 32.3 + 0.4 * k, t] for k, t in enumerate(tokens)] + speech(36, 70)
    cands = build_shortlist(words, volume(70), duration=70)
    assert any(c.signals["promo"] and c.start <= 32.0 <= c.end for c in cands)


def test_three_hours_of_talk_are_ranked_in_a_few_seconds():
    import time
    words = speech(0, 3 * 3600)
    loud = volume(3 * 3600)
    t = time.time()
    build_shortlist(words, loud, duration=3 * 3600)
    assert time.time() - t < 5


def test_a_transcription_loop_of_one_word_does_not_win_on_its_own():
    # Whisper sometimes repeats a word in a loop ("look look look ..."): it must not beat a real shout
    loop = [[30.0 + 0.3 * k, 30.25 + 0.3 * k, "look"] for k in range(30)]
    shout = [[100.0, 100.4, "oh"], [100.5, 100.9, "my"], [101.0, 101.6, "god!"]]
    words = speech(0, 28) + loop + speech(40, 98) + shout + speech(104, 180)
    best = build_shortlist(words, volume(180, peaks=[(100.0, 102.0, -9.0)]), duration=180)[0]
    assert best.start <= 100.0 <= best.end


def test_a_short_silence_blip_does_not_hide_a_long_pause():
    words = speech(0, 10) + speech(13.5, 40)          # the last utterance ends at 11.05: 11.05 -> 13.5 without words
    loud = volume(40, mute=[(12.0, 12.3)])            # with a 0.3 s dip in the middle
    dead = [d for c in build_shortlist(words, loud, duration=40) for d in c.dead]
    assert any(kind == "no_speech" and a <= 11.1 and b >= 13.4 for a, b, kind in dead)


@pytest.mark.parametrize("text", [
    "la cosa più bella è che su instagram funziona", "ci sono pareri discordanti", "è suonata la campanella",
    "mi devo iscrivere in palestra", "seguimi andiamo di qua", "follow me the cops are coming",
    "la donazione di sangue", "we use code reviews every day",
])
def test_ordinary_sentences_are_not_promo(text):
    from content_engine.moments import is_promo
    assert not is_promo(text)


@pytest.mark.parametrize("text", [
    "iscriviti al canale", "attivate la campanella", "link in bio", "hit that follow button", "go to twitch",
    "join my discord", "seguimi su instagram", "use the discount code", "this video is sponsored by",
    "lasciate un like", "subscribe for more", "abonați-vă la canal", "suscríbete ahora",
])
def test_calls_to_action_are_promo(text):
    from content_engine.moments import is_promo
    assert is_promo(text)
