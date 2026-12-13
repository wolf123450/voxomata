import numpy as np

from voice.config import Config
from voice.turns import FRAME, FRAME_SECONDS, STARTED, Turn
from voice.turns import TurnDetector as Detector

frame = np.zeros(FRAME, np.float32)


def TurnDetector(is_complete, **settings):
    return Detector(is_complete, Config(**settings))


def run(detector, probs, speaking=False):
    return [e for p in probs if (e := detector.feed(frame, p, speaking)) is not None]


def frames(seconds):
    return int(seconds / FRAME_SECONDS) + 1


def test_finished_thought_ends_after_the_short_pause():
    d = TurnDetector(lambda a: 1.0, pause_seconds=0.6)
    events = run(d, [0.9] * 30 + [0.0] * frames(0.6))
    assert events[0] is STARTED and isinstance(events[1], Turn)
    assert events[1].sounded_finished and 0.6 <= events[1].pause < 0.7


def test_unfinished_thought_keeps_listening_then_gives_up():
    d = TurnDetector(lambda a: 0.0, pause_seconds=0.6, max_pause_seconds=3.0)
    assert run(d, [0.9] * 30 + [0.0] * frames(2.0)) == [STARTED]
    assert len(run(d, [0.0] * frames(1.0))) == 1


def test_resuming_after_a_pause_keeps_one_turn():
    answers = iter([0.0, 0.0, 1.0])
    d = TurnDetector(lambda a: next(answers), pause_seconds=0.6)
    events = run(d, [0.9] * 30 + [0.0] * frames(1.0) + [0.9] * 30 + [0.0] * frames(0.6))
    assert len(events) == 2
    assert len(events[1].audio) > (60 + frames(1.0)) * FRAME


def wait_for(probability):
    d = TurnDetector(lambda a: probability, pause_seconds=0.6, max_pause_seconds=3.0, finished_threshold=0.5)
    return run(d, [0.9] * 30 + [0.0] * frames(3.0))[1].pause


def test_the_surer_it_is_the_sooner_it_replies():
    assert wait_for(0.9) < 0.7
    assert 0.8 < wait_for(0.4) < 1.5
    assert 2.3 < wait_for(0.05) <= 3.1


def test_a_click_does_not_interrupt_claude_but_speech_does():
    d = TurnDetector(lambda a: 1.0)
    assert run(d, [0.9] * 5 + [0.0] * 5, speaking=True) == []
    assert run(d, [0.9] * 9, speaking=True) == [STARTED]


def test_first_word_is_not_clipped():
    d = TurnDetector(lambda a: 1.0)
    loud = np.ones(FRAME, np.float32)
    d.feed(loud, 0.4)  # quiet onset, below the threshold
    events = run(d, [0.9] * 10 + [0.0] * frames(0.6))
    assert events[1].audio[0] == 1.0


def test_settings_apply_during_a_turn():
    d = TurnDetector(lambda a: 1.0, pause_seconds=2.0)
    assert run(d, [0.9] * 10 + [0.0] * frames(1.0)) == [STARTED]
    d.config.pause_seconds = 0.5
    assert len(run(d, [0.0])) == 1
