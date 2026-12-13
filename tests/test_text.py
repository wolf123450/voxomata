import pytest

from voice.text import SentenceSplitter, is_backchannel, speakable


def test_sentences_come_out_as_soon_as_they_end():
    s = SentenceSplitter()
    assert s.feed("Got it. I'd start with ver") == ["Got it."]
    assert s.feed("sion 2.5 first. Okay?") == ["I'd start with version 2.5 first."]
    assert s.flush() == ["Okay?"]


def test_only_the_first_sentence_is_split_at_a_comma():
    s = SentenceSplitter()
    assert s.feed("Well, that depends on the project, so tell ") == ["Well, that depends on the project,"]
    assert s.feed("me more. After that we can look at it, and ") == ["so tell me more."]


def test_wait_marker_is_silent():
    s = SentenceSplitter()
    assert s.feed("[wa") + s.feed("it]") + s.flush() == []


def test_markdown_is_not_read_aloud():
    assert speakable("**Run** `my_tests` in [the repo](http://x)") == "Run my tests in the repo"


@pytest.mark.parametrize("text,expected", [("Mm-hmm.", True), ("Yeah.", True), ("Okay, but not that one", False),
                                           ("Stop.", False), ("No.", False), ("", False)])
def test_backchannel(text, expected):
    assert is_backchannel(text) is expected
