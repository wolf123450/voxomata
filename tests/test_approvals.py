"""The gate: an agent starts only after a clear yes to the proposal that was just read out, or a click."""
import pytest

from voice import engine
from voice.config import Config


class FakeAgents:
    def __init__(self):
        self.proposal = None
        self.launched = []
        self.fail = None

    def propose(self, pid="p1", can_edit=False):
        self.proposal = {"id": pid, "project": "demo", "can_edit": can_edit, "state": "pending", "error": None}

    def pending(self):
        return self.proposal if self.proposal and self.proposal["state"] == "pending" else None

    def set_state(self, pid, state, error=None, agent_id=None):
        self.proposal.update(state=state, error=error)
        return self.proposal

    def launch(self, config, pid):
        if self.fail:
            return self.set_state(pid, "failed", self.fail)
        self.launched.append(pid)
        return {**self.set_state(pid, "started"), "agent_id": "abc12345"}


@pytest.fixture
def agents(monkeypatch):
    fake = FakeAgents()
    monkeypatch.setattr(engine, "agents", fake)
    return fake


@pytest.fixture
def gate(agents):
    return engine.Approvals(Config(), lambda kind, **fields: None)


def propose(agents, gate, **kw):
    agents.propose(**kw)
    gate.proposed()
    return gate.question()


def test_yes_to_the_question_starts_it_once(agents, gate):
    assert propose(agents, gate) == "That's in demo, read-only. Go ahead?"
    assert "started the agent in demo" in gate.answer("Yes, go ahead.", True)
    assert gate.answer("Yes.", True) is None
    assert agents.launched == ["p1"]


def test_the_question_names_edit_rights(agents, gate):
    assert "can make changes" in propose(agents, gate, can_edit=True)


def test_a_later_yes_to_something_else_does_not_start_it(agents, gate):
    propose(agents, gate)
    assert "not started" in gate.answer("What would it look at?", True)
    assert gate.answer("Yes.", True) is None
    assert agents.launched == [] and agents.pending()


def test_yes_before_the_question_was_heard_does_not_start_it(agents, gate):
    propose(agents, gate)
    gate.answer("Yes.", False)
    assert agents.launched == []


def test_yes_while_claude_is_still_talking_does_not_start_it(agents, gate):
    agents.propose()
    gate.proposed()  # interrupted before the app asked
    gate.answer("Yes.", True)
    assert agents.launched == []


def test_yes_does_not_start_a_proposal_that_replaced_the_one_heard(agents, gate):
    propose(agents, gate)
    agents.propose(pid="p2")
    gate.answer("Yes.", True)
    assert agents.launched == []


def test_no_rejects_it(agents, gate):
    propose(agents, gate)
    assert "turned down" in gate.answer("No, cancel.", True)
    assert agents.proposal["state"] == "rejected"


def test_voice_approval_can_be_turned_off(agents, gate):
    gate._config.approve_by_voice = False
    assert "Press Approve" in propose(agents, gate)
    gate.answer("Yes.", True)
    assert agents.launched == []
    gate.approve("p1")
    assert agents.launched == ["p1"]


def test_a_failed_start_is_reported(agents, gate):
    propose(agents, gate)
    agents.fail = "the folder is not trusted"
    assert "could not be started: the folder is not trusted" in gate.answer("Yes.", True)


def test_an_old_approve_button_does_nothing(agents, gate):
    agents.propose(pid="p2")
    with pytest.raises(ValueError):
        gate.approve("p1")
    assert agents.launched == []


def test_a_failed_proposal_does_not_bring_back_an_older_one(agents, gate):
    propose(agents, gate)
    gate.answer("Tell me more first.", True)
    gate.proposed()  # the tool ran again but made no new proposal
    assert gate.question() is None
    gate.answer("Yes.", True)
    assert agents.launched == []


def message(agents, gate, pid="p1"):
    agents.propose(pid=pid)
    agents.proposal.update(kind="message", target="Dispatcher", task="Finish the fire card first.")
    gate.proposed()
    return gate.question()


def test_a_message_is_read_out_in_full_before_it_is_sent(agents, gate):
    said = []
    gate._say = said.append
    question = message(agents, gate)
    assert "Dispatcher" in question and "Finish the fire card first." in question and question.endswith("Send it?")
    assert agents.launched == []
    assert "inbox of Dispatcher" in gate.answer("Yes, send it.", True)
    assert agents.launched == ["p1"] and said == ["Sending it."]


def test_a_message_is_not_sent_without_a_clear_yes(agents, gate):
    message(agents, gate)
    assert "not sent" in gate.answer("Change it to say tomorrow.", True)
    message(agents, gate, "p2")
    assert "not sent" in gate.answer("Yes.", False)
    message(agents, gate, "p3")
    assert "turned down" in gate.answer("No.", True)
    assert agents.launched == []


def test_nothing_else_is_said_while_an_answer_is_expected(agents, gate):
    agents.propose()
    gate.proposed()
    assert gate.asking
    gate.question()
    assert gate.asking
    gate.approve("p1")  # by button, so no spoken answer will come
    assert not gate.asking


def test_what_was_done_is_reported(agents):
    done = []
    gate = engine.Approvals(Config(), lambda kind, **fields: None, carried_out=done.append)
    message(agents, gate)
    gate.answer("Yes.", True)
    assert [p["state"] for p in done] == ["started"]
