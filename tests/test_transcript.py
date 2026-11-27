"""When the language detection is unsure, Bogdan is told how to force it."""
from content_engine.transcript import language_notice


def test_an_unsure_detection_tells_how_to_force_the_language():
    note = language_notice({"language": "la", "language_probability": 0.35}, forced=None)
    assert note and "la" in note and "language" in note


def test_a_sure_or_forced_language_needs_no_notice():
    assert language_notice({"language": "it", "language_probability": 0.97}, forced=None) is None
    assert language_notice({"language": "la", "language_probability": 0.35}, forced="it") is None
