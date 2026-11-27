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
    assert any(kind == "pausa" and a <= 20.5 and b >= 22.0 for a, b, kind in dead)
    assert any(kind == "muto" and a <= 45.2 and b >= 47.3 for a, b, kind in dead)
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
