"""The Clip's timeline: Segmenti cut, joined and sped up. Dense logic, tested at module level."""
import pytest

from content_engine.timeline import Timeline


def test_a_sped_up_segment_lasts_its_length_divided_by_the_speed():
    t = Timeline([[0.0, 4.0], [10.0, 12.0, 1.6]])
    assert t.duration == pytest.approx(4.0 + 2.0 / 1.6)
    assert t.cuts == [4.0]


def test_a_source_second_lands_where_its_segment_puts_it_in_the_clip():
    t = Timeline([[10.0, 12.0, 1.5], [0.0, 4.0]])
    assert t.to_clip(11.5) == [pytest.approx(1.0)]
    assert t.to_clip(1.0) == [pytest.approx(2.0 / 1.5 + 1.0)]
    assert t.to_clip(5.0) == []


def test_a_second_shown_twice_has_two_clip_times():
    t = Timeline([[2.9, 3.4], [0.0, 3.4]])           # the preview, then the story
    assert t.to_clip(3.0) == [pytest.approx(0.1), pytest.approx(0.5 + 3.0)]


def test_a_source_range_is_cut_to_what_the_clip_shows():
    t = Timeline([[0.0, 2.0], [5.0, 7.0, 2.0 / 1.25]])
    assert t.span_to_clip(1.5, 5.5) == [(pytest.approx(1.5), pytest.approx(2.0)),
                                        (pytest.approx(2.0), pytest.approx(2.0 + 0.5 / 1.6))]


def test_words_follow_the_speed_of_their_segment():
    t = Timeline([[0.0, 2.0], [2.0, 4.0, 1.6]])
    assert t.words([[1.0, 1.2, "a"], [3.0, 3.32, "b"]]) == [[1.0, 1.2, "a"], [2.625, 2.825, "b"]]


def test_a_word_cut_by_a_segment_edge_is_kept_only_if_most_of_it_is_inside():
    t = Timeline([[0.0, 2.0]])
    assert [w[2] for w in t.words([[1.8, 2.4, "poco"], [1.6, 2.1, "quasi-tutta"]])] == ["quasi-tutta"]


@pytest.mark.parametrize("segment", [[0.0, 1.0, 1.7], [0.0, 1.0, 0.9], [0.0, 1.0, "1.2"]])
def test_speeds_outside_1_to_1_6_are_refused(segment):
    from content_engine.errors import RecipeError
    with pytest.raises(RecipeError, match="velocità"):
        Timeline([segment])
