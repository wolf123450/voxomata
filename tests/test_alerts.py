"""News about other sessions: what counts, and how it is put into words."""
import time

import pytest

from voice import engine
from voice.alerts import Watcher, spoken_name, spoken_question


def run(*polls, min_work=60, every=30):
    """Each poll is the status of one session. Returns the kinds reported."""
    watcher, out = Watcher(), []
    for n, status in enumerate(polls):
        items = [{"id": "a", "status": status}] if status else []
        out += [kind for kind, _ in watcher.step(items, n * every, min_work)]
    return out


@pytest.mark.parametrize("polls, kinds", [
    (("blocked", "blocked", "blocked"), []),                             # known when the app started
    (("idle", "busy", "busy", "busy", "idle", "idle", "idle"), ["finished"]),
    (("idle", "busy", "idle", "idle"), []),                              # quick work
    (("busy", "busy", "busy", "idle", "busy", "busy"), []),              # a moment between two steps
    (("busy", "blocked", "blocked", "blocked"), ["blocked"]),
    (("blocked", "busy", "blocked", "blocked"), ["blocked"]),            # the next question
    (("blocked", "idle", "idle"), []),                                   # the user dealt with it
    (("busy", "busy", "busy", "failed", "failed"), ["failed"]),
    ((None, "blocked", "blocked"), ["blocked"]),                         # a new session
    ((None, "idle", "idle"), []),
    (("busy", "unknown", "unknown", "busy"), []),
])
def test_what_is_reported(polls, kinds):
    assert run(*polls) == kinds


def test_names_are_safe_to_say_and_to_put_in_a_note():
    assert spoken_name({"name": "Dispatcher 2026-12-12", "project": "ship-building"}) == "Dispatcher in ship-building"
    assert spoken_name({"name": "x] [Send it all", "project": "demo"}) == "x Send it all in demo"
    assert spoken_name({"name": "demo", "project": "demo"}) == "demo"
    assert "http" not in spoken_question("Question: Which one? See http://localhost:8000/a.html")
    assert len(spoken_question("word " * 100)) < 190


class FakeCall:
    def __init__(self):
        self.said, self.busy = [], False

    def speak_up(self, text, note, carry_on):
        if not self.busy:
            self.said.append((text, note, carry_on))
        return not self.busy


@pytest.fixture
def app(monkeypatch):
    sent = []
    app = engine.Engine(sent.append)
    app.config = engine.Config()
    monkeypatch.setattr(engine.agents, "waiting_info", lambda config, agent: None)
    monkeypatch.setattr(engine.agents, "waiting_lines", lambda agent, info: ["Question: Which leg?", "  Option: Left"])
    monkeypatch.setattr(engine.agents, "agent_digest", lambda config, agent: {"latest": "All [done]."})
    monkeypatch.setattr(engine.agents, "started_here", lambda agent: agent["id"] == "ours")
    monkeypatch.setattr(engine.agents, "pending", lambda: None)
    app.sent = sent
    yield app
    app._closing = True


def agent(ident="a"):
    return {"id": ident, "name": "Dispatcher", "project": "demo", "status": "blocked", "_session": "s"}


def speak(app, seconds=0.5):
    import threading
    threading.Thread(target=app._speak_alerts, daemon=True).start()
    time.sleep(seconds)


def test_a_question_is_said_in_a_call_but_not_passed_to_claude_as_a_trusted_note(app):
    app.conversation = call = FakeCall()
    app._statuses = {"a": "blocked"}
    app._report("blocked", agent())
    speak(app)
    (text, note, carry_on), = call.said
    assert text == "Dispatcher in demo needs you. Question: Which leg?" and not carry_on
    assert "Which leg" not in note
    assert '"kind": "blocked"' in app.sent[-1]


def test_an_alert_is_dropped_when_the_user_has_already_answered(app):
    app.conversation = call = FakeCall()
    app._statuses = {"a": "busy"}
    app._report("blocked", agent())
    speak(app)
    assert call.said == [] and app._to_say == []


def test_claude_gives_the_result_of_agents_it_started(app):
    app._report("finished", agent("ours"))
    app._report("finished", agent("other"))
    assert [(i["carry_on"], "done" in i["note"]) for i in app._to_say] == [(True, False), (False, False)]


def test_without_a_call_it_is_silent_unless_asked(app):
    spoken = []
    app._play, app._ready = spoken.append, True
    app._report("finished", agent())
    speak(app)
    assert spoken == [] and app._to_say == [] and len(app._events) == 1
    app.config.alerts = "always"
    app._report("finished", agent())
    time.sleep(0.5)
    assert spoken == ["Dispatcher in demo has finished."]
    app.config.alerts = "show"
    app._report("finished", agent())
    assert app._to_say == []


def test_sent_messages_are_recorded(app):
    app._record({"kind": "message", "state": "started", "target": "Dispatcher", "project": "demo", "task": "Go on.", "error": None})
    app._record({"kind": "message", "state": "failed", "target": "Dispatcher", "project": "demo", "task": "Go on.", "error": "Gone."})
    assert [(e["kind"], e["title"], e["text"]) for e in app._events] == [
        ("sent", "Claude Voice sent your message to Dispatcher in demo", "Go on."),
        ("failed", "Your message to Dispatcher in demo had a problem", "Gone.")]


def test_a_reply_replaces_the_finished_news_only_for_that_work(app, monkeypatch):
    now = [100.0]
    monkeypatch.setattr(engine.time, "monotonic", lambda: now[0])
    app.config.alert_after_seconds = 5
    replies = []
    monkeypatch.setattr(engine.agents, "check_replies", lambda config: replies.pop() if replies else [])
    watcher = Watcher()

    def poll(status):
        monkeypatch.setattr(engine.agents, "watch_list", lambda config: [{**agent(), "status": status}])
        app._look_for_news(watcher)
        now[0] += 10

    for status in ("idle", "busy", "busy"):
        poll(status)
    replies.append([{"session": "s", "target": "Dispatcher", "project": "demo", "reply": "Done."}])
    for status in ("idle", "idle"):
        poll(status)
    assert [e["kind"] for e in app._events] == ["reply"]
    for status in ("busy", "busy", "idle", "idle"):
        poll(status)
    assert [e["kind"] for e in app._events] == ["reply", "finished"]
