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
