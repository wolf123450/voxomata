import json
import queue

import pytest

from bridge import actions, session_view
from bridge.common import load_config
from bridge.session_view import SessionView
from voice import sessions


def user(text, ident="u", **extra):
    return {"type": "user", "uuid": ident, "timestamp": "2026-12-30T10:00:00Z", "message": {"content": text}, **extra}


def says(*blocks, ident="a", **extra):
    content = [{"type": "text", "text": b} if isinstance(b, str) else b for b in blocks]
    return {"type": "assistant", "uuid": ident, "message": {"content": content}, **extra}


def tool(ident, name="Bash", **args):
    return {"type": "tool_use", "id": ident, "name": name, "input": args}


def result(ident, text="ok", **extra):
    return user([{"type": "tool_result", "tool_use_id": ident, "content": text, **extra}], f"r-{ident}")


def add(path, *rows, end="\n"):
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(json.dumps(r) for r in rows) + end)


def seen(items):
    return [(i["role"], i["text"] or i["name"]) for i in items]


@pytest.fixture
def path(box):
    return lambda *rows: box.transcript(box.roots / "alpha", "aaaaaaaa-1111", list(rows))


def test_what_is_said_and_done_is_shown_and_the_rest_is_not(path):
    view = SessionView(path(
        {"type": "api-request-blob", "message": {"content": "user"}},
        user("please fix it"), user("internal", "m", isMeta=True), user("<task-notification>x</task-notification>", "n"),
        user("<command-name>/review</command-name><command-args>all</command-args>", "c"),
        user("Real.<system-reminder>hidden</system-reminder>", "s"),
        says("On it.", tool("t1", command="npm test", description="Run tests")), says("aside", ident="x", isSidechain=True),
        result("t1", [{"type": "text", "text": "bad"}, {"type": "image"}], is_error=True),
        {"type": "attachment", "uuid": "q", "attachment": {"type": "queued_command", "commandMode": "prompt", "prompt": "and hurry"}},
        {"type": "attachment", "uuid": "q2", "attachment": {"type": "queued_command", "commandMode": "task-notification", "prompt": "user"}},
        user("long summary", "z", isCompactSummary=True), user("[Request interrupted by user]", "i"),
        says("No network", ident="e", isApiErrorMessage=True)))
    items = view.older()
    assert seen(items) == [("user", "please fix it"), ("user", "/review all"), ("user", "Real."), ("assistant", "On it."),
                           ("tool", "Bash"), ("user", "and hurry"), ("note", "Earlier messages were summed up to make room"),
                           ("note", "Interrupted"), ("error", "No network")]
    step = items[4]
    assert (step["about"], step["input"], step["output"], step["state"]) == ("Run tests", "npm test", "bad\n[picture]", "failed")
    assert not view.more


def test_words_from_this_app_are_the_users_own_and_other_sessions_are_named(path):
    def crossed(body):
        return f'Another session wrote:\n<cross-session-message from="x" from-name="Docs &amp; co">{body}</cross-session-message>'
    items = SessionView(path(user(actions.tagged("start here"), "1"), user(crossed(actions.tagged("a &lt; b")), "2", isMeta=True),
                             user(actions.tagged("too red", "page"), "3"), user(crossed("hello"), "4", isMeta=True))).older()
    assert seen(items) == [("user", "start here"), ("user", "a < b"), ("user", "too red"),
                           ("note", "Message from Docs & co:\n\nhello")]


def test_new_lines_and_results_arrive_and_half_lines_wait(path):
    file = path(user("go"), says(tool("t1")))
    view = SessionView(file)
    assert view.older()[1]["state"] == "running"
    add(file, result("t1", "42"), says("Done", ident="b"), end="")
    assert [(i["id"], i.get("output")) for i in view.newer()] == [("t1", "42")]
    add(file, end="\n")
    assert seen(view.newer()) == [("assistant", "Done")] and view.newer() == []
    file.write_text("{}\n", encoding="utf-8")
    assert view.newer() is None


def test_a_step_without_result_is_stopped_once_the_user_goes_on(path):
    file = path(says(tool("t1")), user("never mind"), says(tool("t2"), ident="b"))
    view = SessionView(file)
    assert [i.get("state") for i in view.older()] == ["stopped", None, "running"]
    add(file, user("stop", "u2"))
    assert [(i["id"], i.get("state")) for i in view.newer()] == [("t2", "stopped"), ("u2", None)]


@pytest.mark.parametrize("block", [7, 100, 1000, 1 << 20])
def test_pages_lose_and_repeat_nothing_however_the_file_is_cut(path, monkeypatch, block):
    monkeypatch.setattr(session_view, "BLOCK", block)
    monkeypatch.setattr(session_view, "PAGE", 4)
    rows = []
    for n in range(12):
        rows += [user(f"é ask {n}", f"u{n}"), says(tool(f"t{n}")), {"type": "log", "x": "y" * 90}, result(f"t{n}", str(n))]
    view, items = SessionView(path(*rows)), []
    while view.more:
        items = view.older() + items
    assert [i["id"] for i in items] == [x for n in range(12) for x in (f"u{n}", f"t{n}")]
    assert [i["output"] for i in items if i["role"] == "tool"] == [str(n) for n in range(12)]


def test_a_page_stops_looking_after_a_lot_of_log_data_but_always_gets_further(path, monkeypatch):
    monkeypatch.setattr(session_view, "BLOCK", 50)
    monkeypatch.setattr(session_view, "BUDGET", 60)
    view = SessionView(path(user("first"), *[{"type": "log", "x": "y" * 200}] * 5))
    pages = []
    while view.more:
        pages.append(view.older())
    assert len(pages) > 3 and seen(pages[-1]) == [("user", "first")]


def test_questions_plans_changes_and_long_output(path):
    items = SessionView(path(says(
        tool("q", "AskUserQuestion", questions=[{"question": "Which?", "options": [{"label": "A", "description": "best"}]}]),
        tool("p", "ExitPlanMode", plan="1. Do it"), tool("e", "Edit", file_path="a.py", old_string="x", new_string="y\nz"),
        tool("b", "mcp__some_server__do_it", n=1)), result("b", "x" * 9000), "garbage")).older()
    assert items[0]["questions"] == [{"question": "Which?", "options": ["A: best"]}] and items[1]["plan"] == "1. Do it"
    assert items[2]["input"] == "a.py\n\n- x\n+ y\n+ z" and items[3]["name"] == "do_it"
    assert items[3]["output"].endswith("… 1,000 more characters")


# --- the engine's side ---


@pytest.fixture
def viewer(box, path):
    box.project("alpha", "a.txt")
    hidden = box.project("vault", "a.txt")
    box.set_config(hidden_folders=[str(hidden)])
    common = {"kind": "interactive", "startedAt": 1797106246481, "pid": 1, "status": "busy"}
    box.set_agents([{**common, "cwd": str(box.roots / "alpha"), "name": "A", "id": "a", "sessionId": "aaaaaaaa-1111"},
                    {**common, "cwd": str(hidden), "name": "V", "id": "v", "sessionId": "bbbbbbbb-1111"}])
    out = []
    v = sessions.SessionViewer(lambda kind, **f: out.append((kind, f)), load_config())
    v.out = out
    return v


def step(viewer):
    viewer.step(0.01)
    got, viewer.out[:] = list(viewer.out), []
    return got


def test_a_session_can_be_opened_before_it_says_anything_and_is_then_followed(viewer, path):
    viewer.open("a")
    [(kind, first)] = step(viewer)
    assert kind == "session" and first["items"] == [] and not first["more"] and not first["started_here"] and first["can_send"]
    assert step(viewer) == []
    file = path(user("hi"))
    [(kind, now)] = step(viewer)
    assert kind == "session" and seen(now["items"]) == [("user", "hi")]
    add(file, says("hello"))
    [(kind, more)] = step(viewer)
    assert kind == "session_items" and seen(more["items"]) == [("assistant", "hello")] and not more["older"]
    viewer.close()
    assert step(viewer) == [] and viewer._id is None


@pytest.mark.parametrize("ident", ["v", "A", "nope"])
def test_hidden_unknown_or_nearly_right_sessions_do_not_open(viewer, ident):
    viewer.open(ident)
    assert step(viewer) == [("session_problem", {"id": ident, "error": "That session is not running any more."})]
    assert step(viewer) == []  # said once, not every second


def test_sending_reports_how_it_went_and_only_to_that_exact_session(viewer, monkeypatch):
    done, sent = queue.Queue(), []
    viewer._emit = lambda kind, **f: done.put((kind, f))
    monkeypatch.setattr(actions, "send", lambda config, ident, text: sent.append((ident, text)))
    viewer.send("a", "go on")
    assert done.get(timeout=20) == ("session_sent", {"id": "a", "error": None})
    viewer.send("A", "go on")
    assert done.get(timeout=20)[1]["error"] == "That session is not running any more." and sent == [("a", "go on")]
    viewer._sending.add("a")
    with pytest.raises(ValueError):
        viewer.send("a", "again")
