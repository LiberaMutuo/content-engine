"""Mapping Trascrizione words from Sorgente time to Clip time: dense logic, tested at module level."""
from content_engine.captions import clip_words


def test_words_are_shifted_into_clip_time_segment_after_segment():
    words = [[1.0, 1.2, "a"], [5.0, 5.2, "b"]]
    assert clip_words(words, [[0.5, 2.0], [4.5, 6.0]]) == [[0.5, 0.7, "a"], [2.0, 2.2, "b"]]


def test_a_word_cut_by_a_segment_edge_is_kept_only_if_most_of_it_is_inside():
    words = [[1.8, 2.4, "dentro-poco"], [1.6, 2.1, "dentro-quasi-tutta"]]
    assert [w[2] for w in clip_words(words, [[0.0, 2.0]])] == ["dentro-quasi-tutta"]


def test_kept_words_never_spill_past_their_segment():
    out = clip_words([[1.6, 2.1, "x"]], [[0.0, 2.0], [3.0, 4.0]])
    assert out == [[1.6, 2.0, "x"]]


def test_segments_may_go_back_in_time_and_repeat_words():
    # the preview trick: the strongest moment first, then the story from the start
    out = clip_words([[3.0, 3.3, "boom"]], [[2.9, 3.4], [0.0, 3.4]])
    assert [w[2] for w in out] == ["boom", "boom"]
    assert out[1][0] == 0.5 + 3.0


def test_a_caption_never_mixes_words_from_two_sides_of_a_cut():
    from content_engine.captions import chunks
    # "boom" closes the 1 s preview; "oggi" opens the story right after the cut at 1.0 s
    words = [[0.6, 0.95, "boom"], [1.0, 1.3, "oggi"], [1.3, 1.6, "vi"]]
    assert [c[2] for c in chunks(words, cuts=[1.0])] == ["BOOM", "OGGI VI"]


def test_swear_words_are_hidden_even_glued_to_an_apostrophe_or_punctuation():
    from content_engine.captions import clean_words
    words = [[0, 1, "fuck"], [1, 2, "'em"], [2, 3, "-fuck"], [3, 4, "¿shit?"], [4, 5, "damn,"]]
    assert [w[2] for w in clean_words(words, {})] == ["f*ck'em".upper(), "-F*CK", "¿SH*T?", "D*MN,"]


def test_fixes_match_words_whatever_punctuation_their_key_has():
    from content_engine.captions import clean_words
    words = [[0, 1, "gta6!"], [1, 2, "uhm,"], [2, 3, "damn"]]
    fixes = {"GTA6!": "GTA 6", "uhm": "_", "DAMN": "DAMN"}
    assert [w[2] for w in clean_words(words, fixes)] == ["GTA 6!", "DAMN"]


def test_contractions_are_never_the_word_in_colour():
    from content_engine.captions import emphasize
    assert emphasize("YOU'RE WRONG") == "YOU'RE {\\c&H2EFFC8&}WRONG{\\c&HFFFFFF&}"


def test_an_emoji_glued_to_the_accent_word_keeps_the_accent():
    from content_engine.overlays import parse_words
    assert parse_words("he *crashed*💀 twice", True) == [("HE", False), ("CRASHED💀", True), ("TWICE", False)]
    assert parse_words("a * b", False) == [("a", False), ("b", False)]


def test_the_kinetic_hook_keeps_a_word_that_carries_an_emoji():
    from content_engine.captions import kinetic_events
    texts = [e[4] for e in kinetic_events("he *crashed*💀 twice", until=3.0)]
    assert any(t.endswith("CRASHED") and "\\c&H2EFFC8&" in t for t in texts)


def test_a_censored_word_keeps_its_asterisk_and_is_not_an_accent():
    from content_engine.overlays import parse_words
    assert parse_words("WHAT THE F*CK *HAPPENED*", True) == [("WHAT", False), ("THE", False), ("F*CK", False),
                                                              ("HAPPENED", True)]
