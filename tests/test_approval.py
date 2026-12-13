import pytest

from voice.approval import is_clear_no, is_clear_yes


@pytest.mark.parametrize("text", ["Yes.", "Yeah, go ahead.", "Yep", "Sure, do it.", "Go ahead, thanks.", "Okay, go for it!",
                                  "Yes please.", "That sounds good, go ahead.", "Yes. Yes, start the agent."])
def test_clear_yes(text):
    assert is_clear_yes(text)


@pytest.mark.parametrize("text", [
    "", "Okay.", "No.", "Yes, but the other project.", "Yeah, no.", "Don't do it.", "Yes?", "Should I say yes?",
    "Yeah I was wondering about the tests", "Maybe.", "Wait, go ahead and explain", "Not sure.", "Yes, later.",
    "Go ahead and delete everything", "Sure, after you check the logs", "I said yes to the dog", "Mm-hmm."])
def test_not_a_clear_yes(text):
    assert not is_clear_yes(text)


@pytest.mark.parametrize("text,expected", [("No.", True), ("No, cancel that.", True), ("Don't.", True), ("Yes", False),
                                           ("No idea, what would it change in the project?", False), ("", False)])
def test_clear_no(text, expected):
    assert is_clear_no(text) is expected
