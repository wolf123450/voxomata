"""Starting sessions, talking to them, and noticing what they say. A fake claude command stands in for the real one."""
import json
import os
import time

import pytest

from bridge import actions, agents, records
from bridge.common import BridgeError, load_config
from voice import memory

SID = "7c5dcf5d-1111-2222-3333-444444444444"
OTHER = "aaaaaaaa-1111-2222-3333-444444444444"


@pytest.fixture(autouse=True)
def fresh():
    actions._readers.clear()
    actions._held.clear()


def listed(box, status="done", session=SID, pid=1, name="Voice: look around", kind="background", folder="alpha"):
    row = {"cwd": str(box.roots / folder), "startedAt": time.time() * 1000, "name": name, "sessionId": session, "kind": kind}
    row |= {"id": session[:8], "state": status} if kind == "background" else {"status": status}
    return row | ({"pid": pid} if pid else {})


def set_agents(box, *rows):
    box.set_agents(list(rows))
    agents._cache.clear()


def start(box, task="look around", **kw):
    box.project("alpha", "a.txt")
    set_agents(box, listed(box, "busy"))
    return actions.start(load_config(), "alpha", task, **kw)


def final(text, reason="end_turn", **extra):
    return {"type": "assistant", "timestamp": "2026-12-12T10:00:00Z", **extra,
            "message": {"stop_reason": reason, "content": [{"type": "text", "text": text}]}}


def append(path, *rows):
    with open(path, "a", encoding="utf-8") as f:
        f.writelines(json.dumps(r) + "\n" for r in rows)


def watch(box):
    return actions.check_started(load_config(), agents.watch_list(load_config()))


# --- starting ---


def test_a_session_gets_the_users_words_and_their_own_settings(box):
    words = "--model x\nFix `a < b` & see https://a.b/c?d=[1] " + "word " * 1000 + "end"
    r = start(box, words)
    (call,) = box.calls()
    assert call["cwd"].lower() == str(box.roots / "alpha").lower()
    argv = call["argv"]
    assert argv[:2] == ["--bg", "--name"] and argv[3] == "--" and len(argv) == 5  # nothing that changes permissions
    assert argv[4] == f"[{actions.TAG}]\n\n{words}"
    assert (r["state"], r["agent_id"], r["session"], r["desktop"]) == ("started", "7c5dcf5d", SID, False)


def test_a_model_is_set_only_if_chosen(box, windows):
    box.set_config(session_model="claude-haiku-5-5", start_in="desktop")
    assert start(box)["desktop"]
    argv = box.calls()[0]["argv"]
    assert argv[argv.index("--model") + 1] == "claude-haiku-5-5"
    assert not actions.start(load_config(), "alpha", "x", "terminal")["desktop"]


def test_a_session_can_have_a_short_name_to_say(box):
    assert start(box, "well so um look at the tests", name="slow tests")["target"] == "Voice: slow tests"
    assert box.calls()[0]["argv"][-1].endswith("\n\nwell so um look at the tests")


def test_a_start_that_fails_is_explained_and_recorded(box, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_FAIL", "1")
    with pytest.raises(BridgeError, match="does not trust"):
        start(box)
    assert [(r["state"], "trust" in r["error"]) for r in records.every()] == [("failed", True)]


def test_what_cannot_start(box):
    for kw, why in (({"task": " "}, "What should"), ({"app": "phone"}, "terminal or desktop")):
        with pytest.raises(BridgeError, match=why):
            start(box, **kw)
    with pytest.raises(BridgeError, match="do not know"):
        actions.start(load_config(), "zebra", "x")
    folder = box.project("vault", "a.txt")
    box.set_config(hidden_folders=[str(folder)])
    with pytest.raises(BridgeError, match="do not know"):
        actions.start(load_config(), "vault", "x")
    box.set_config(allow_agents=False)
    with pytest.raises(BridgeError, match="turned off"):
        start(box)
    assert box.calls() == []


def test_name_is_safe():
    assert actions.session_name("--model x; rm -rf & do\nthis") == "Voice: model x rm -rf do this"


def test_finished_sessions_are_listed_only_if_this_app_started_them(box):
    start(box)
    set_agents(box, listed(box), listed(box, session=OTHER, name="other"))
    assert [(a["id"], a["status"]) for a in agents.list_agents(load_config())] == [("7c5dcf5d", "done")]
    set_agents(box, listed(box) | {"startedAt": (time.time() - 2 * 86400) * 1000})
    assert agents.list_agents(load_config()) == []


# --- answering ---


def test_an_answer_goes_back_to_the_same_session(box):
    start(box)
    set_agents(box, listed(box, "blocked"))
    r = actions.send(load_config(), "look around", "Blue, see <this>.")
    stop, resume = box.calls()[1:]
    assert stop["argv"] == ["stop", "7c5dcf5d"]
    assert resume["argv"] == ["--bg", "--resume", SID, "--", f"[{actions.TAG}]\n\nBlue, see <this>."]
    assert resume["cwd"].lower() == str(box.roots / "alpha").lower()
    assert (r["state"], r["via"], r["awaiting"]) == ("started", "resume", False)


def test_a_copy_of_the_session_is_stopped_and_reported(box, monkeypatch):
    start(box)
    set_agents(box, listed(box, "blocked"))
    monkeypatch.setenv("FAKE_ID", "bbbbbbbb")
    with pytest.raises(BridgeError, match="somewhere else"):
        actions.send(load_config(), "look around", "Blue")
    assert box.calls()[-1]["argv"] == ["stop", "bbbbbbbb"]


def test_a_session_that_does_not_stop_is_left_alone(box, monkeypatch):
    start(box)
    set_agents(box, listed(box, "blocked"))
    monkeypatch.setenv("FAKE_STUCK", "1")
    monkeypatch.setattr(actions, "STOP_TIMEOUT", 0)
    with pytest.raises(BridgeError, match="did not stop"):
        actions.send(load_config(), "look around", "Blue")
    assert not any("--resume" in c["argv"] for c in box.calls())


@pytest.mark.parametrize("helpers", [False, True])
def test_a_working_session_gets_a_message_and_is_never_stopped(box, helpers):
    start(box)
    set_agents(box, listed(box, "blocked" if helpers else "busy"))
    if helpers:  # it waits, but its own helpers still run
        job = box.home / "jobs" / "7c5dcf5d"
        job.mkdir(parents=True)
        (job / "state.json").write_text(json.dumps({"state": "blocked", "inFlight": {"tasks": 2}}), encoding="utf-8")
    r = actions.send(load_config(), "look around", "Also check the docs")
    assert r["via"] == "message" and not any(c["argv"][0] == "stop" for c in box.calls())
    assert box.calls()[-1]["sent"]["message"].endswith("Also check the docs")


# --- other sessions ---


def ready(box, **kw):
    box.project("alpha", "a.txt")
    set_agents(box, listed(box, "busy", OTHER, name="Dispatcher", kind="interactive", **kw))


def test_a_message_to_an_open_session_is_sent_as_spoken(box):
    ready(box)
    words = "Finish [this](http://a.b) first, * then `stop`.\n" + "x" * 2000
    assert actions.send(load_config(), "dispatcher", words)["state"] == "started"
    (call,) = box.calls()
    assert call["sent"]["to"] == "Dispatcher" and call["sent"]["message"] == f"[{actions.TAG}]\n\n{words}"
    argv = call["argv"]
    assert argv[argv.index("--tools") + 1] == "SendMessage" and not any("Finish" in a for a in argv)


def test_feedback_tells_the_session_to_wait(box):
    ready(box)
    for about in ("the title page", "other"):
        memory.keep_feedback(about, ["Small title."])
    r = actions.send(load_config(), "dispatcher", "The title looks small.", "The Title page")
    sent = box.calls()[0]["sent"]["message"]
    assert [f["about"] for f in memory.load()["feedback"]] == ["other"]  # what was sent is not kept
    assert r["feedback"] and r["text"] == "The title looks small."
    assert sent == f"[{actions.TAG} {actions.FEEDBACK_TAG}]\n\nThe title looks small."


def test_feedback_to_a_waiting_session_tells_it_to_wait(box):
    start(box)
    set_agents(box, listed(box, "blocked"))
    assert actions.send(load_config(), "look around", "Too dark.", "page")["via"] == "resume"
    assert box.calls()[-1]["argv"][-1] == f"[{actions.TAG} {actions.FEEDBACK_TAG}]\n\nToo dark."


def test_feedback_that_did_not_arrive_is_kept(box, monkeypatch):
    ready(box)
    memory.keep_feedback("page", ["Small title."])
    monkeypatch.setenv("FAKE_SEND", "refused")
    with pytest.raises(BridgeError):
        actions.send(load_config(), "dispatcher", "Small title.", "page")
    assert memory.find_feedback("page")


@pytest.mark.parametrize("mode, problem", [("changed", "not exactly"), ("refused", "not delivered"), ("silent", "not delivered"),
                                           ("twice", "not exactly")])
def test_message_problems_are_reported(box, monkeypatch, mode, problem):
    ready(box)
    monkeypatch.setenv("FAKE_SEND", mode)
    with pytest.raises(BridgeError, match=problem):
        actions.send(load_config(), "dispatcher", "Hello")
    assert records.every()[-1]["state"] == "failed"


def test_messages_use_the_chosen_model(box):
    ready(box)
    box.set_config(message_model="my-team/small")
    actions.send(load_config(), "dispatcher", "Hello")
    argv = box.calls()[-1]["argv"]
    assert argv[argv.index("--model") + 1] == "my-team/small"


def test_message_refusals(box):
    ready(box)
    with pytest.raises(BridgeError, match="What should"):
        actions.send(load_config(), "dispatcher", " ")
    twin = listed(box, "busy", "bbbbbbbb-1", name="dispatcher", kind="interactive")
    set_agents(box, listed(box, "busy", OTHER, name="Dispatcher", kind="interactive"), twin)
    with pytest.raises(BridgeError, match="Two sessions"):
        actions.send(load_config(), "aaaaaaaa", "Hello")
    ready(box, pid=None)
    with pytest.raises(BridgeError, match="not open"):
        actions.send(load_config(), "dispatcher", "Hello")
    ready(box)
    box.set_config(allow_messages=False)
    with pytest.raises(BridgeError, match="turned off"):
        actions.send(load_config(), "dispatcher", "Hello")
    box.set_config(allow_messages=True, hidden_folders=[str(box.roots / "alpha")])
    with pytest.raises(BridgeError, match="do not know"):
        actions.send(load_config(), "dispatcher", "Hello")
    assert box.calls() == []


# --- the desktop app ---


def test_a_finished_session_moves_to_the_desktop_app(box, windows):
    start(box)
    set_agents(box, listed(box))
    assert actions.open_in_desktop(load_config(), "look around")["state"] == "started"
    assert [c["argv"] for c in box.calls()[1:]] == [["stop", "7c5dcf5d"], ["--desktop", "--resume", SID]]
    assert records.in_desktop(SID) and records.followed() == {}
    with pytest.raises(BridgeError, match="typed something there"):
        actions.send(load_config(), "look around", "Hello")
    # Once the user has used it there, it is an open session like any other.
    set_agents(box, listed(box, pid=None), listed(box, "idle", kind="interactive", name="Voice: look around"))
    assert [a["kind"] for a in agents.watch_list(load_config())] == ["interactive"]
    assert actions.send(load_config(), "look around", "Hello")["via"] == "message"


def test_a_working_session_moves_when_it_is_done(box, windows):
    start(box)
    assert actions.open_in_desktop(load_config(), "look around") is None
    assert records.started()["7c5dcf5d"]["desktop"] and len(box.calls()) == 1


def test_a_failed_move_is_reported(box, monkeypatch, windows):
    start(box)
    set_agents(box, listed(box))
    monkeypatch.setenv("FAKE_DESKTOP_FAIL", "1")
    with pytest.raises(BridgeError, match="did not open"):
        actions.open_in_desktop(load_config(), "look around")
    assert not records.in_desktop(SID)


# --- listening ---


def test_everything_a_started_session_says_is_reported_once(box):
    start(box)
    path = box.transcript(box.roots / "alpha", SID, [final("Working on it.", "tool_use")])
    assert watch(box) == []
    append(path, final("From a helper.", isSidechain=True), final("Red or blue?"))
    set_agents(box, listed(box, "blocked"))
    (said,) = watch(box)
    assert (said["text"], said["status"]) == ("Red or blue?", "blocked")
    assert watch(box) == []
    append(path, final("Done, blue."))
    set_agents(box, listed(box, "done"))
    assert [s["text"] for s in watch(box)] == ["Done, blue."]
    actions._readers.clear()  # the app was restarted
    assert watch(box) == []


def test_a_session_that_just_spoke_gets_a_moment_to_show_its_status(box):
    start(box)
    path = box.transcript(box.roots / "alpha", SID, [final("First.")])
    assert watch(box) == []
    append(path, final("Second."))
    assert watch(box) == []
    assert [(s["text"], s["status"]) for s in watch(box)] == [("First.\n\nSecond.", "busy")]


def test_hidden_projects_are_not_followed(box):
    start(box)
    box.transcript(box.roots / "alpha", SID, [final("Secret.")])
    box.set_config(hidden_folders=[str(box.roots / "alpha")])
    assert watch(box) == []


def note(text, attached=False):
    text = f'Another Claude session sent a message:\n<cross-session-message from="x">\n{actions.tagged(text)}\n</cross-session-message>'
    if attached:
        return {"type": "attachment", "attachment": {"type": "queued_command", "prompt": text}}
    return {"type": "user", "isMeta": True, "message": {"role": "user", "content": text}}


@pytest.mark.parametrize("attached", [False, True])
def test_a_reply_is_the_end_of_the_turn_after_the_message(box, attached):
    path = box.transcript(box.project("alpha", "a.txt"), SID, [final("An old answer.")])
    reader = agents.transcripts.ReplyReader(SID, path.stat().st_size, "Fix A & B first")
    append(path, final("Finished something else."))
    assert reader.read() is None
    append(path, note("Fix A &amp; B  first", attached), final("On it.", "tool_use"), final("From a helper.", isSidechain=True))
    assert reader.read() is None
    append(path, final("Both are fixed."))
    assert reader.read() == "Both are fixed."


@pytest.mark.parametrize("reader, nothing, something", [
    (lambda: agents.transcripts.ReplyReader(SID, 0, "hi"), None, "Hello."),
    (lambda: agents.transcripts.TurnReader(SID, 0), [], ["Hello."])])
def test_a_half_written_line_is_read_later(box, reader, nothing, something):
    path = box.transcript(box.project("alpha", "a.txt"), SID, [note("hi")])
    reader = reader()
    line = json.dumps(final("Hello."))
    with open(path, "a", encoding="utf-8") as f:
        f.write(line[:20])
    assert reader.read() == nothing
    with open(path, "a", encoding="utf-8") as f:
        f.write(line[20:] + "\n")
    assert reader.read() == something


def test_replies_to_sent_messages_are_found_once(box):
    ready(box)
    path = box.transcript(box.roots / "alpha", OTHER, [final("Old.")])
    config = load_config()
    assert actions.send(config, "Dispatcher", "Fix the parser")["awaiting"]
    assert actions.check_replies(config) == [] and not actions.find_reply(config, "dispatcher").get("reply")
    append(path, note("Fix the parser"), final("Parser fixed."))
    assert [p["reply"] for p in actions.check_replies(config)] == ["Parser fixed."]
    assert actions.check_replies(config) == []
    assert actions.find_reply(config, "dispatcher")["reply"] == "Parser fixed."
    assert actions.find_reply(config, "zebra") is None
    box.set_config(hidden_folders=[str(box.roots / "alpha")])
    assert actions.sent_messages(load_config()) == []


def test_the_last_message_is_read_in_full(box):
    path = box.transcript(box.project("alpha", "a.txt"), SID, [final("Line one.\n\nLine " + "x" * 900), {"type": "user"}])
    assert agents.transcripts.last_message(path, 8000).startswith("Line one.\n\nLine")
    assert agents.transcripts.last_message(path, 100) == "…" + "x" * 100
    assert agents.transcripts.last_message(None, 100) is None


def test_old_records_are_dropped(box, monkeypatch):
    monkeypatch.setattr(records, "KEPT", 3)
    for n in range(5):
        records.new("message", text=str(n))
    assert [r["text"] for r in records.every()] == ["2", "3", "4"]


# --- pictures for sessions ---


@pytest.fixture
def shot(monkeypatch):
    """screen.take without the real screen. Returns what it was asked for."""
    asked = []

    def take(config, what="", part="", record=True):
        asked.append((what, record))
        return "main.py - Editor (Code)", b"\xff\xd8picture"

    monkeypatch.setattr(actions.screen, "take", take)
    return asked


def saved(folder):
    return sorted((folder / ".claude" / "voice-screenshots").glob("*.jpg"))


def test_a_picture_goes_with_a_message(box, shot, windows):
    ready(box)
    r = actions.send(load_config(), "dispatcher", "Look at this error.", screenshot="window")
    (picture,) = saved(box.roots / "alpha")
    assert picture.read_bytes() == b"\xff\xd8picture" and shot == [("", False)]
    assert (picture.parent / ".gitignore").read_text(encoding="utf-8").splitlines()[-1] == "*"
    sent = box.calls()[0]["sent"]["message"]
    assert sent.startswith(f"[{actions.TAG}]\n\nLook at this error.\n\n[The user sent a screenshot of main.py - Editor")
    assert str(picture) in sent and "Read" in sent
    assert r["screenshot"] == "main.py - Editor (Code)" and r["text"] == "Look at this error."
    assert [x["kind"] for x in records.every()] == ["message"]  # the message tells of the picture


def test_a_picture_goes_with_an_answer_and_a_new_session(box, shot, windows):
    r = start(box, screenshot="Fire Fox")
    assert shot == [("Fire Fox", False)] and r["screenshot"]
    assert str(saved(box.roots / "alpha")[0]) in box.calls()[-1]["argv"][-1]
    set_agents(box, listed(box, "blocked"))
    actions.send(load_config(), "look around", "Like this.", screenshot="screen")
    assert shot[-1] == ("screen", False) and "screenshot" in box.calls()[-1]["argv"][-1]


def test_no_picture_unless_asked_and_allowed(box, shot, windows):
    ready(box)
    actions.send(load_config(), "dispatcher", "Hello")
    assert not shot and "screenshot" not in box.calls()[0]["sent"]["message"]
    box.set_config(allow_screenshots=False)
    with pytest.raises(BridgeError, match="turned off"):
        actions.send(load_config(), "dispatcher", "Hello", screenshot="window")
    assert len(box.calls()) == 1 and records.every()[-1]["state"] == "failed"


def test_no_picture_is_taken_for_a_session_that_cannot_get_it(box, shot):
    ready(box, pid=None)
    with pytest.raises(BridgeError, match="not open"):
        actions.send(load_config(), "dispatcher", "Hello", screenshot="window")
    assert not shot and not saved(box.roots / "alpha")


def test_old_pictures_are_deleted(tmp_path):
    from bridge import screen
    first = screen.save_for_session(str(tmp_path), b"one")
    os.utime(first, (time.time() - 8 * 86400,) * 2)
    second = screen.save_for_session(str(tmp_path), b"two")
    assert not first.exists() and second.read_bytes() == b"two"


def test_updates_tell_of_the_picture(box, shot, windows):
    from voice.engine import describe_action
    ready(box)
    r = actions.send(load_config(), "dispatcher", "See.", screenshot="window")
    assert "With a picture of main.py - Editor (Code)" in describe_action(r)[2]
