"""Notes and unsent feedback that are kept between calls."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from voice import engine, memory, tools
from voice.brain import system_prompt
from voice.config import Config

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("BRIDGE_DATA_DIR", str(tmp_path))
    tools._seen.clear()
    return tmp_path


def texts():
    return [n["text"] for n in memory.load()["notes"]]


def test_a_note_is_saved_changed_and_forgotten():
    assert "Saved as" in tools.remember("The user likes\n short  answers.")
    (note,) = memory.load()["notes"]
    assert note["text"] == "The user likes short answers."
    tools.remember("The user likes long answers.", replaces=f"({note['id']})")
    assert texts() == ["The user likes long answers."]
    assert note["id"] in tools.list_memory()
    assert "long answers" in tools.forget([note["id"]])
    assert texts() == []
    with pytest.raises(ToolError, match="no note"):
        tools.forget([note["id"]])
    with pytest.raises(ToolError, match="not exist"):
        tools.remember("x", replaces=note["id"])


def test_a_note_is_not_kept_twice():
    first = memory.save_note("Demo is on Friday.")
    assert memory.save_note("demo is on friday.") == first
    other = memory.save_note("Demo is on Monday.")
    assert memory.save_note("Demo is on Friday.", other["id"]) == first
    assert texts() == ["Demo is on Friday."]


@pytest.mark.parametrize("text", [
    "My password is hunter2", "The number is 123-45-6789", "Card 4111 1111 1111 1111", "Write to a.b@example.com",
    "Use ghp_abcdefghij0123456789", "The PIN for the door is 4711"])
def test_secrets_are_refused(text):
    with pytest.raises(ToolError, match="did not save"):
        tools.remember(text)
    assert texts() == []


def test_ordinary_notes_are_not_mistaken_for_secrets():
    for text in ("The password page needs work", "Pin the header to the top", "The meeting is on 2026-12-14 at 10:30"):
        memory.save_note(text)
    assert len(texts()) == 3


def test_limits(monkeypatch):
    for bad, why in (("  ", "empty"), ("x" * 301, "too long")):
        with pytest.raises(memory.MemoryProblem, match=why):
            memory.save_note(bad)
    monkeypatch.setattr(memory, "NOTES_KEPT", 2)
    memory.save_note("a")
    b = memory.save_note("b")
    with pytest.raises(memory.MemoryProblem, match="full"):
        memory.save_note("c")
    memory.save_note("c", b["id"])  # a change still fits
    assert texts() == ["a", "c"]


@pytest.mark.parametrize("content", ["{broken", "[]", '{"notes": [1], "feedback": []}'])
def test_a_damaged_file_is_reported_and_never_overwritten(data, content):
    (data / "memory.json").write_text(content, encoding="utf-8")
    with pytest.raises(ToolError, match="cannot be read"):
        tools.remember("x")
    assert (data / "memory.json").read_text(encoding="utf-8") == content


def test_processes_that_write_at_the_same_time_lose_nothing():
    code = "import sys\nfrom voice import memory\nfor n in range(10): memory.save_note(f'{sys.argv[1]} {n}')"
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    running = [subprocess.Popen([sys.executable, "-c", code, name], env=env, cwd=ROOT,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) for name in "abc"]
    for _ in range(200):
        memory.load()  # the engine reads meanwhile
    assert [p.wait(60) for p in running] == [0, 0, 0]
    assert len(texts()) == 30


# --- feedback ---


def test_the_running_list_is_replaced_and_dropped():
    tools.keep_feedback("fire page", ["Title too small."])
    tools.keep_feedback("Fire  page", ["Red is hard to read."])
    assert [(f["about"], f["comments"]) for f in memory.load()["feedback"]] == [("fire page", ["Red is hard to read."])]
    tools.keep_feedback("fire page", [])
    assert memory.load()["feedback"] == []


def test_a_list_from_an_earlier_call_is_not_overwritten_unseen():
    tools.keep_feedback("fire page", ["Title too small."])
    tools._seen.clear()  # the next call
    with pytest.raises(ToolError, match="Title too small"):
        tools.keep_feedback("fire page", ["Red is hard to read."])
    assert memory.find_feedback("fire page")["comments"] == ["Title too small."]
    tools.keep_feedback("fire page", ["Title too small.", "Red is hard to read."])
    assert len(memory.find_feedback("fire page")["comments"]) == 2


# --- the call ---


def test_a_call_starts_with_what_is_remembered():
    note = memory.save_note("Use {braces} as they are.")
    memory.keep_feedback("fire page", ["Secret plan."])
    prompt = system_prompt(Config(), memory.load())
    assert f"({note['id']}) {note['time'][:10]}: Use {{braces}} as they are." in prompt
    assert '"fire page", 1 comments' in prompt and "Secret plan" not in prompt
    off = system_prompt(Config(allow_memory=False), memory.load())
    assert "braces" not in off and "remember" not in off


def test_the_tools_are_there_only_if_memory_is_on():
    code = ("import asyncio, json, sys\nfrom voice import tools\nfrom voice.config import Config\n"
            "Config.load = classmethod(lambda cls: cls(allow_memory=sys.argv[1] == 'on'))\n"
            "print(json.dumps([t.name for t in asyncio.run(tools.build().list_tools())]))")
    names = {}
    for mode in ("on", "off"):
        done = subprocess.run([sys.executable, "-c", code, mode], env={**os.environ, "PYTHONPATH": str(ROOT)}, cwd=ROOT,
                              capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        names[mode] = set(json.loads(done.stdout))
    assert names["on"] - names["off"] == {"remember", "forget", "list_memory", "keep_feedback"}


# --- the engine ---


@pytest.fixture
def app():
    sent = []
    app = engine.Engine(lambda line: sent.append(json.loads(line)))
    app.heard = lambda kind: [m for m in sent if m["type"] == kind]
    yield app
    app._closing = True


def test_what_claude_saved_is_shown_under_updates(app):
    tools.remember("Demo is on Friday.")
    app.activity("t1", "mcp__app__remember", "done")
    ident = memory.load()["notes"][0]["id"]
    tools.remember("Demo is on Monday.", ident)
    app._show_memory()
    tools.forget([ident])
    app._show_memory()
    app._show_memory()
    events = [m["event"] for m in app.heard("event")]
    assert [(e["kind"], e["title"]) for e in events] == [
        ("memory", "Remembered"), ("memory", "Changed a note"), ("memory", "Forgot")]
    assert "Friday" in events[1]["text"] and "Monday" in events[1]["text"]
    assert len(app.heard("memory")) == 3


def test_changes_in_the_window_are_saved_and_are_not_news(app):
    app.handle({"type": "save_note", "text": "Demo is on Friday."})
    ident = app.heard("memory")[-1]["notes"][0]["id"]
    app.handle({"type": "save_note", "text": "Demo is on Monday.", "id": ident})
    assert texts() == ["Demo is on Monday."]
    memory.keep_feedback("page", ["x"])
    app.handle({"type": "drop_feedback", "about": "page"})
    app.handle({"type": "delete_notes", "ids": [ident]})
    assert app.heard("memory")[-1] == {"type": "memory", "notes": [], "feedback": [], "error": None}
    with pytest.raises(ValueError, match="did not save"):
        app.handle({"type": "save_note", "text": "The password is x"})
    assert app.heard("event") == []


def test_a_damaged_file_is_shown_and_is_not_news(app, data):
    memory.save_note("x")
    app._show_memory()
    (data / "memory.json").write_text("broken", encoding="utf-8")
    app._show_memory()
    assert "cannot be read" in app.heard("memory")[-1]["error"] and len(app.heard("event")) == 1
