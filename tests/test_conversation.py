import time

import numpy as np
import pytest

from voice.config import Config
from voice.conversation import Conversation, Hooks
from voice.player import Player
from voice.turns import FRAME, TurnDetector

RATE = 24000


class FakeBrain:
    def __init__(self, listener):
        self.text, self.done, self.error = listener.on_text, listener.on_done, listener.on_error
        self.tool, self.tool_result = listener.on_tool, listener.on_tool_result
        self.asked = []
        self.cancelled = 0

    def cancel(self):
        self.cancelled += 1

    def ask(self, text, turn):
        self.asked.append((text, turn))

    def close(self):
        pass


class Rig(Hooks):
    """Drives a Conversation with scripted speech. One second of audio per spoken sentence."""

    def __init__(self, headphones=True):
        self.prob = 0.0
        self.transcripts = []
        self.log = {}
        self.activities = []
        self.note = self.extra = None
        self.heard_all = []
        config = Config(pause_seconds=0.3, headphones=headphones)
        self.player = Player(RATE, config)
        self.c = Conversation(
            config=config, vad=lambda frame: self.prob, detector=TurnDetector(lambda a: 1.0, config),
            transcribe=lambda a: self.transcripts.pop(0), synthesize=lambda s: np.ones(RATE, np.float32),
            player=self.player, make_brain=self._brain, hooks=self)

    def _brain(self, listener):
        self.brain = FakeBrain(listener)
        return self.brain

    @property
    def messages(self):
        return [(m["role"], m["text"]) for m in self.log.values()]

    def message(self, message):
        self.log[message["id"]] = message

    def activity(self, tool_id, name, state):
        self.activities.append((tool_id, name, state))

    def before_send(self, text, heard_all):
        self.heard_all.append(heard_all)
        return self.note

    def after_reply(self):
        return self.extra

    def feed(self, prob, count):
        self.prob = prob
        for _ in range(count):
            self.c.feed(np.zeros(FRAME, np.float32))

    def say(self, text):
        self.transcripts.append(text)
        self.feed(0.9, 12)
        self.feed(0.0, 12)
        wait(lambda: not self.transcripts and self.c._turns.empty())
        time.sleep(0.05)

    def play(self, seconds):
        out = np.empty(int(RATE * seconds), np.float32)
        self.player.fill(out)
        return out


def wait(condition, timeout=2):
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.005)


@pytest.fixture
def rig():
    r = Rig()
    yield r
    r.c.close()


def reply(rig, text, sentences):
    turn = rig.brain.asked[-1][1]
    rig.brain.text(turn, text)
    rig.brain.done(turn)
    wait(lambda: len(rig.player._queue) == sentences)


def test_a_turn_is_sent_and_the_reply_is_spoken(rig):
    rig.say("clean up the tests")
    assert rig.brain.asked == [("clean up the tests", 1)]
    assert rig.c.status == "thinking"
    reply(rig, "Got it. Which project?", 2)
    assert rig.c.status == "speaking"
    assert rig.play(0.5).all()
    assert rig.messages == [("user", "clean up the tests"), ("assistant", "Got it. Which project?")]


def test_status_is_thinking_while_transcribing(rig):
    seen = []
    rig.c._transcribe = lambda audio: (time.sleep(0.05), seen.append(rig.c.status), "hello")[-1]
    rig.feed(0.9, 12)
    rig.feed(0.0, 12)
    wait(lambda: seen)
    assert seen == ["thinking"]


def test_interrupting_drops_the_rest_and_tells_claude_what_was_heard(rig):
    rig.say("hello")
    reply(rig, "First part. Second part. Third part.", 3)
    rig.play(1.5)
    rig.say("no, the other project")
    text, turn = rig.brain.asked[-1]
    assert turn == 2 and text.endswith("no, the other project")
    assert 'heard only: "First part."' in text
    assert not rig.play(0.1).any()


@pytest.mark.parametrize("noise", ["", "Mm-hmm."])
def test_a_cough_or_mhm_only_pauses(rig, noise):
    rig.say("hello")
    reply(rig, "First part. Second part. Third part.", 3)
    rig.feed(0.9, 12)
    assert not rig.play(0.1).any()  # silent while we find out what it was
    rig.transcripts.append(noise)
    rig.feed(0.0, 12)
    wait(lambda: rig.player.speaking)
    assert rig.play(0.1).all()
    assert len(rig.brain.asked) == 1


def test_yeah_after_the_question_is_an_answer(rig):
    rig.say("hello")
    reply(rig, "Go ahead?", 1)
    rig.play(1.0)
    rig.say("Yeah.")
    assert rig.brain.asked[-1] == ("Yeah.", 2)


def test_late_output_of_a_replaced_reply_is_ignored(rig):
    rig.say("one")
    rig.say("actually two")
    rig.brain.text(1, "Stale answer. ")
    rig.brain.done(1)
    reply(rig, "Fresh answer. ", 1)
    assert rig.player._queue[0][0] == "Fresh answer."
    assert ("assistant", "Stale answer.") not in rig.messages


def test_wait_keeps_claude_silent(rig):
    rig.say("hold on a second")
    reply(rig, "[wait]", 0)
    assert rig.c.status == "listening"
    assert rig.messages == [("user", "hold on a second")]


def test_on_speakers_claude_does_not_hear_itself():
    rig = Rig(headphones=False)
    rig.say("hello")
    reply(rig, "First part. Second part.", 2)
    rig.feed(0.9, 30)
    assert rig.c.status == "speaking" and not rig.c.detector.in_speech
    rig.c.close()


def test_an_error_is_shown_and_spoken(rig):
    rig.say("hello")
    rig.brain.error(1, "usage limit reached")
    wait(lambda: rig.player.speaking)
    assert ("error", "usage limit reached") in rig.messages


def test_a_streamed_reply_is_one_message(rig):
    rig.say("hello")
    turn = rig.brain.asked[-1][1]
    rig.brain.text(turn, "First ")
    rig.brain.text(turn, "part.")
    assert rig.messages[-1] == ("assistant", "First part.")
    assert list(rig.log.values())[-1]["final"] is False
    rig.brain.done(turn)
    assert len(rig.log) == 2 and list(rig.log.values())[-1]["final"] is True


def test_an_interrupted_reply_is_marked(rig):
    rig.say("hello")
    reply(rig, "First part. Second part. Third part.", 3)
    rig.say("stop")
    assert [m["interrupted"] for m in rig.log.values()] == [False, True, False]


def test_let_me_check_is_spoken_before_the_tool_finishes(rig):
    rig.say("what is running")
    turn = rig.brain.asked[-1][1]
    rig.brain.text(turn, "Let me check.")
    rig.brain.text(turn, "\n")
    rig.brain.tool(turn, "t1", "mcp__bridge__get_status")
    wait(lambda: rig.player.speaking)
    rig.brain.tool_result(turn, "t1", False)
    rig.brain.text(turn, "Two are working.")
    rig.brain.done(turn)
    assert rig.messages[-1] == ("assistant", "Let me check. Two are working.")
    assert [a[2] for a in rig.activities] == ["running", "done"]


def test_typed_text_is_sent_even_if_it_is_only_yeah(rig):
    rig.say("hello")
    reply(rig, "First part. Second part. Third part.", 3)
    rig.c.send_text("yeah")
    wait(lambda: len(rig.brain.asked) == 2)
    assert rig.brain.asked[-1][0].endswith("yeah")


def test_stop_speaking_is_silent_and_keeps_listening(rig):
    rig.say("hello")
    reply(rig, "First part. Second part.", 2)
    rig.c.stop_speaking()
    assert rig.c.status == "listening" and rig.brain.cancelled == 1


def test_the_app_can_add_a_sentence_and_a_note(rig):
    rig.extra = "That's in demo, read-only. Go ahead?"
    rig.note = "The user approved."
    rig.say("hello")
    assert rig.brain.asked[-1][0] == "[The user approved.] hello"
    reply(rig, "It will look for slow tests.", 3)
    assert rig.messages[-1][1].endswith("Go ahead?")


def test_heard_all_is_false_when_the_question_was_not_reached(rig):
    rig.say("hello")
    reply(rig, "First part. Second part. Go ahead?", 3)
    rig.play(0.5)
    rig.say("yes")
    assert rig.heard_all == [True, False]


def test_the_app_fills_the_silence_when_claude_goes_straight_to_a_tool(rig):
    rig.say("what is running")
    turn = rig.brain.asked[-1][1]
    rig.brain.tool(turn, "t1", "mcp__bridge__get_status")
    wait(lambda: rig.player.speaking)
    rig.brain.tool(turn, "t2", "mcp__bridge__agent_details")
    rig.brain.text(turn, "Two are working.")
    rig.brain.done(turn)
    assert rig.messages[-1] == ("assistant", "One moment. Two are working.")


def test_a_long_lookup_is_not_silent(rig):
    rig.say("what is running")
    turn = rig.brain.asked[-1][1]
    rig.brain.tool(turn, "t1", "mcp__bridge__search_files")
    wait(lambda: rig.player.speaking)
    rig.feed(0.0, 1)
    rig.play(5)
    rig.brain.tool(turn, "t2", "mcp__bridge__read_file")
    assert rig.c._unspoken == 0  # only just spoke
    rig.c._last_spoke = time.monotonic() - 6
    rig.brain.tool(turn, "t3", "mcp__bridge__read_file")
    wait(lambda: rig.player.speaking)
    assert rig.player._queue[0][0] == "Still looking."


def quiet(rig):
    rig.c._last_spoke = rig.c._last_heard = time.monotonic() - 60


def test_an_alert_waits_until_nobody_is_talking(rig):
    assert rig.c.speak_up("Build has finished.", "note")  # nothing was said yet
    wait(lambda: rig.player.speaking)
    assert not rig.c.speak_up("Another.", "note")  # still speaking
    rig.play(1)
    rig.feed(0.9, 12)
    quiet(rig)
    assert not rig.c.speak_up("Another.", "note")  # the user is talking
    assert rig.messages == []


def test_claude_learns_about_an_alert_with_the_next_words(rig):
    rig.say("hello")
    reply(rig, "Hi.", 1)
    rig.play(1)
    quiet(rig)
    assert rig.c.speak_up("Build has finished.", "The app told the user: build is done.")
    wait(lambda: rig.player.speaking)
    rig.say("what did it do?")
    text = rig.brain.asked[-1][0]
    assert "build is done" in text and "last reply" not in text and text.endswith("what did it do?")
    assert [m["interrupted"] for m in rig.log.values()] == [False, False, False]
    rig.say("and now?")
    assert "build is done" not in rig.brain.asked[-1][0]


def test_claude_carries_on_from_a_reply_that_came_in(rig):
    assert rig.c.speak_up("Dispatcher replied.", "Call read_reply.", carry_on=True)
    wait(lambda: rig.brain.asked)
    text, turn = rig.brain.asked[-1]
    assert text == "[Call read_reply.]"
    rig.brain.tool(turn, "t1", "mcp__bridge__read_reply")
    rig.brain.text(turn, "It is done.")
    rig.brain.done(turn)
    assert rig.messages == [("assistant", "Dispatcher replied. It is done.")]
