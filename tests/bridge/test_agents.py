import json
import sys
import threading
import time

import pytest

from voice.config import Config
from bridge import agents, projects
from bridge.common import BridgeError, load_config
from .conftest import FAKE


def raw(box, **kw):
    base = {"kind": "interactive", "cwd": str(box.roots / "alpha"), "startedAt": 1797106246481, "name": "A",
            "sessionId": "aaaaaaaa-1111-2222-3333-444444444444", "pid": 1, "status": "busy"}
    return base | kw


def test_mapping_and_exclusions(box):
    box.project("alpha", "a.txt")
    hidden = box.project("vault", "a.txt")
    box.set_config(hidden_folders=[str(hidden)])
    box.set_agents([
        raw(box, status="busy"),
        raw(box, status="waiting", sessionId="bbbbbbbb-1", name="B"),
        raw(box, status="idle", sessionId="cccccccc-1", name="C"),
        raw(box, kind="background", id="7c5dcf5d", state="blocked", status=None, name="D", sessionId="dddddddd-1"),
        raw(box, kind="background", id="deadbeef", state="done", name="gone", sessionId="eeeeeeee-1"),
        raw(box, cwd=str(box.data), name="voice own", sessionId="ffffffff-1"),
        raw(box, cwd=str(box.data / "sub"), name="voice own 2", sessionId="ffffffff-2"),
        raw(box, cwd=str(hidden), name="hidden one", sessionId="99999999-1"),
        raw(box, status="somethingnew", name="E", sessionId="11111111-1", extra={"x": 1}),
    ])
    got = {a["name"]: a for a in agents.list_agents(load_config())}
    assert set(got) == {"A", "B", "C", "D", "E"}
    assert got["A"]["status"] == "busy" and got["B"]["status"] == "blocked" and got["C"]["status"] == "idle"
    assert got["D"]["status"] == "blocked" and got["D"]["id"] == "7c5dcf5d" and got["D"]["kind"] == "background"
    assert got["E"]["status"] == "unknown"
    assert got["A"]["project"] == "alpha"
    assert got["A"]["started_at"].startswith("2026")
    assert set(got["A"]) == {"id", "name", "project", "folder", "kind", "status", "started_at"}


@pytest.mark.parametrize("text", ["", "not json", "{}", '{"a": 1}', "[1, 2, null, \"x\"]", "[{\"cwd\": 5}]", "[{}]"])
def test_malformed_agents_json(box, text):
    box.set_agents(text)
    try:
        assert agents.list_agents(load_config()) == []
    except BridgeError as e:
        assert "agent list" in str(e)


def test_missing_fields_tolerated(box):
    box.project("alpha", "a.txt")
    box.set_agents([{"cwd": str(box.roots / "alpha")}, {"cwd": str(box.roots / "alpha"), "startedAt": "soon", "kind": 5}])
    out = agents.list_agents(load_config())
    assert len(out) == 2 and all(a["status"] == "unknown" and a["kind"] == "interactive" for a in out)


def test_claude_missing_gives_sentence(box, monkeypatch):
    monkeypatch.delenv("BRIDGE_CLAUDE")
    monkeypatch.setattr("shutil.which", lambda name: None)
    with pytest.raises(BridgeError, match="not installed"):
        agents.list_agents(load_config())


def test_digest_from_transcript_tail(box):
    f = box.project("alpha", "a.txt")
    sid = "aaaaaaaa-1111-2222-3333-444444444444"
    rows = [{"type": "user", "cwd": str(f), "timestamp": "2026-12-12T10:00:00Z", "message": {"content": "please fix the parser"}}]
    rows += [{"type": "attachment", "x": "y" * 50} for _ in range(5)]
    rows += [{"type": "assistant", "timestamp": "2026-12-12T10:01:00Z", "message": {"content": [
        {"type": "text", "text": "Looking at the parser now."},
        {"type": "tool_use", "id": "t1", "name": "Edit", "input": {"file_path": str(f / "parser.py")}}]}}]
    box.transcript(f, sid, rows)
    path = agents.transcripts.find_transcript(sid)
    d = agents.transcripts.digest(path, load_config().private_files)
    assert d["request"] == "please fix the parser" and d["latest"].startswith("Looking") and d["tool"] == "Edit parser.py"
    assert d["time"] == "2026-12-12T10:01:00Z"
    rows.append({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": "ok"}]}})
    box.transcript(f, sid, rows)
    assert agents.transcripts.digest(path, load_config().private_files)["tool"] is None


def test_digest_hides_private_file_names_and_survives_garbage(box):
    f = box.project("alpha", "a.txt")
    sid = "aaaaaaaa-1111-2222-3333-444444444444"
    path = box.transcript(f, sid, [{"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": "t", "name": "Read", "input": {"file_path": ".env"}}]}}])
    with open(path, "a", encoding="utf-8") as fh:
        fh.write("{not json\n\n[1,2]\n")
    d = agents.transcripts.digest(path, load_config().private_files)
    assert d["tool"] == "Read"
    assert agents.transcripts.digest(None, [])["request"] is None
    assert agents.transcripts.digest(box.base / "missing.jsonl", [])["request"] is None


def test_digest_reads_only_the_tail_of_a_big_file(box):
    f = box.project("alpha", "a.txt")
    sid = "aaaaaaaa-1111-2222-3333-444444444444"
    path = box.transcript(f, sid, [{"type": "user", "message": {"content": "old request"}}])
    with open(path, "a", encoding="utf-8") as fh:
        for i in range(3000):
            fh.write(json.dumps({"type": "attachment", "pad": "p" * 200}) + "\n")
        fh.write(json.dumps({"type": "user", "message": {"content": "new request"}}) + "\n")
    assert agents.transcripts.digest(path, [])["request"] == "new request"


def test_find_agent_by_fuzzy_name_and_id(box):
    box.project("alpha", "a.txt")
    box.set_agents([raw(box, name="Dispatcher run", sessionId="aaaaaaaa-1"), raw(box, name="Itch library app", sessionId="bbbbbbbb-1")])
    assert agents.find_agent(load_config(), "dispatcher")["name"] == "Dispatcher run"
    assert agents.find_agent(load_config(), "bbbbbbbb")["name"] == "Itch library app"
    with pytest.raises(BridgeError):
        agents.find_agent(load_config(), "zzzz qqqq")


# --- proposals and launch -----------------------------------------------------------------------------------------

READ_ONLY = ["Read", "Glob", "Grep"]


def propose(box, project="alpha", task="Summarize the readme"):
    return agents.propose(load_config(), project, task)


def test_propose_replaces_pending_and_validates(box):
    box.project("alpha", "a.txt")
    p1 = propose(box)
    assert agents.pending()["id"] == p1["id"]
    p2 = propose(box, task="Another thing")
    assert agents.pending()["id"] == p2["id"]
    assert agents.get(p1["id"])["state"] == "replaced"
    assert set(p2) == {"id", "kind", "target", "session", "project", "folder", "task", "can_edit", "allowed_tools", "state", "error", "agent_id", "created_at"}
    assert p2["can_edit"] is False and p2["allowed_tools"] == READ_ONLY
    assert not list((box.data / "proposals").glob("*.part"))


def test_propose_refusals(box):
    box.project("alpha", "a.txt")
    with pytest.raises(BridgeError, match="do not know"):
        propose(box, project="nothing like it")
    with pytest.raises(BridgeError, match="What should"):
        propose(box, task="   ")
    with pytest.raises(BridgeError, match="too long"):
        propose(box, task="x" * 3000)
    box.set_config(allow_agents=False)
    with pytest.raises(BridgeError, match="turned off"):
        propose(box)


@pytest.mark.parametrize("bad", ["../x", "..\\..\\x", "abc", "ABCDEF123456", "0123456789ab/../x", "", None, "0123456789abc", "con"])
def test_proposal_ids_are_validated(box, bad):
    with pytest.raises(BridgeError):
        agents.set_state(bad, "rejected")
    with pytest.raises(BridgeError):
        agents.launch(load_config(), bad)
    with pytest.raises(BridgeError):
        agents.get(bad)


def test_set_state(box):
    box.project("alpha", "a.txt")
    p = propose(box)
    out = agents.set_state(p["id"], "rejected")
    assert out["state"] == "rejected" and agents.pending() is None
    with pytest.raises(BridgeError):
        agents.set_state(p["id"], "bogus")
    with pytest.raises(BridgeError):
        agents.set_state("0123456789ab", "rejected")


def prompt_of(call):
    return call["argv"][-1]


def test_exact_command_read_only(box):
    folder = box.project("alpha", "a.txt")
    p = propose(box, task="--dangerously-skip-permissions do things")
    out = agents.launch(load_config(), p["id"])
    assert out["state"] == "started" and out["agent_id"] == "7c5dcf5d"
    (call,) = box.calls()
    assert call["cwd"].lower() == str(folder).lower()
    argv = call["argv"]
    name = argv[argv.index("--name") + 1]
    assert name == "Voice: dangerously-skip-permissions do things"
    assert argv[:-1] == ["--bg", "--name", name, "--model", "claude-sonnet-5-5", "--tools", "Read,Glob,Grep",
                         "--disallowedTools", *agents.deny_rules(load_config()), "--strict-mcp-config",
                         "--permission-mode", "dontAsk", "--setting-sources", "", "--restricted", "--"]
    assert argv[-1].startswith("You are a background agent") and "Task: --dangerously-skip-permissions do things" in argv[-1]
    assert "bypassPermissions" not in " ".join(argv[:-1]) and "--dangerously-skip-permissions" not in argv[:-1]


def test_exact_command_edit_agent(box):
    folder = box.project("alpha", "a.txt")
    box.set_config(agent_model="claude-haiku-5-5", project_rules=[{"folder": str(folder), "allowed_tools": ["Edit", "Bash(git status)"]}])
    p = propose(box)
    assert p["can_edit"] is True and p["allowed_tools"] == ["Read", "Glob", "Grep", "Edit", "Bash(git status)"]
    agents.launch(load_config(), p["id"])
    argv = box.calls()[0]["argv"]
    name = argv[argv.index("--name") + 1]
    assert argv[:-1] == ["--bg", "--name", name, "--model", "claude-haiku-5-5", "--tools", "Read,Glob,Grep,Edit,Bash",
                         "--allowedTools", "Read", "Glob", "Grep", "Edit", "Bash(git status)",
                         "--disallowedTools", *agents.deny_rules(load_config()),
                         "--strict-mcp-config", "--permission-mode", "dontAsk", "--setting-sources", "", "--restricted", "--"]


def test_private_files_and_hidden_folders_are_denied_to_agents():
    rules = agents.deny_rules(Config(private_files=[".env"], hidden_folders=["Q:\\Stuff\\Hidden"]))
    assert rules == ["Read(//**/.env)", "Edit(//**/.env)", "Read(//q/Stuff/Hidden/**)", "Edit(//q/Stuff/Hidden/**)"]


def test_launch_refuses_if_the_project_became_editable_after_the_proposal(box):
    folder = box.project("alpha", "a.txt")
    p = propose(box)
    box.set_config(project_rules=[{"folder": str(folder), "allowed_tools": ["Edit"]}])
    out = agents.launch(load_config(), p["id"])
    assert out["state"] == "failed" and "Propose it again" in out["error"]
    assert box.calls() == []


def test_launch_recomputes_permissions_from_config(box):
    folder = box.project("alpha", "a.txt")
    box.set_config(project_rules=[{"folder": str(folder), "allowed_tools": ["Edit"]}])
    p = propose(box)
    assert p["can_edit"]
    # The rule is removed before launch: the stored file must not be trusted.
    box.set_config(project_rules=[])
    agents.launch(load_config(), p["id"])
    argv = box.calls()[0]["argv"]
    assert "--allowedTools" not in argv and argv[argv.index("--tools") + 1] == "Read,Glob,Grep"
    # And a tampered file cannot grant edits.
    box.project("beta", "a.txt")
    projects.clear_cache()
    q = propose(box, project="beta")
    path = box.data / "proposals" / f"{q['id']}.json"
    data = json.loads(path.read_text())
    data.update(can_edit=True, allowed_tools=["Bash", "Write"])
    path.write_text(json.dumps(data))
    agents.launch(load_config(), q["id"])
    argv = box.calls()[1]["argv"]
    assert "--allowedTools" not in argv and "Bash" not in argv[argv.index("--tools") + 1]


def test_launch_refuses_hidden_or_unknown_project(box):
    folder = box.project("alpha", "a.txt")
    p = propose(box)
    box.set_config(hidden_folders=[str(folder)])
    out = agents.launch(load_config(), p["id"])
    assert out["state"] == "failed" and "no longer" in out["error"] and box.calls() == []
    box.set_config(hidden_folders=[])
    q = propose(box)
    path = box.data / "proposals" / f"{q['id']}.json"
    data = json.loads(path.read_text())
    data["folder"] = str(box.base)  # a folder that is not a project
    path.write_text(json.dumps(data))
    assert agents.launch(load_config(), q["id"])["state"] == "failed" and box.calls() == []


def test_launch_refuses_when_agents_turned_off_and_non_pending(box):
    box.project("alpha", "a.txt")
    p = propose(box)
    box.set_config(allow_agents=False)
    assert agents.launch(load_config(), p["id"])["state"] == "failed"
    with pytest.raises(BridgeError, match="already used"):
        agents.launch(load_config(), p["id"])
    box.set_config(allow_agents=True)
    q = propose(box)
    agents.set_state(q["id"], "rejected")
    with pytest.raises(BridgeError, match="already used"):
        agents.launch(load_config(), q["id"])
    assert box.calls() == []


def test_launch_only_once_when_racing(box, monkeypatch):
    box.project("alpha", "a.txt")
    monkeypatch.setenv("FAKE_CLAUDE_DELAY", "0.8")
    p = propose(box)
    results = []

    def go():
        try:
            results.append(agents.launch(load_config(), p["id"]))
        except BridgeError as e:
            results.append(str(e))

    threads = [threading.Thread(target=go) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(box.calls()) == 1
    assert sum(1 for r in results if isinstance(r, dict) and r["state"] == "started") == 1
    assert sum(1 for r in results if isinstance(r, str)) == 3
    assert agents.get(p["id"])["state"] == "started"


def test_launch_only_once_across_processes(box):
    box.project("alpha", "a.txt")
    p = propose(box)
    import os
    import subprocess
    code = ("from bridge import agents\nfrom bridge.common import load_config\n"
            "import sys\n"
            f"try:\n    print(agents.launch(load_config(), '{p['id']}')['state'])\nexcept Exception as e:\n    print('refused')\n")
    env = {**os.environ, "FAKE_CLAUDE_DELAY": "0.8"}
    procs = [subprocess.Popen([sys.executable, "-c", code], env=env, stdout=subprocess.PIPE, text=True,
                              cwd=str(FAKE.parents[2])) for _ in range(3)]
    outs = [pr.communicate()[0].strip() for pr in procs]
    assert sorted(outs) == ["refused", "refused", "started"]
    assert len(box.calls()) == 1


def test_launch_failure_reported_plainly(box, monkeypatch):
    box.project("alpha", "a.txt")
    monkeypatch.setenv("FAKE_CLAUDE_FAIL", "1")
    out = agents.launch(load_config(), propose(box)["id"])
    assert out["state"] == "failed" and "does not trust" in out["error"] and "Traceback" not in out["error"]


def test_name_is_safe(box):
    assert agents.agent_name("--model x; rm -rf & do\nthis") == "Voice: model x rm -rf do this"


def test_finished_agents_are_listed_only_if_this_app_started_them(box):
    folder = box.project("alpha", "a.txt")
    p = propose(box, task="look around")
    agents.launch(load_config(), p["id"])
    base = {"kind": "background", "cwd": str(folder), "state": "done", "startedAt": time.time() * 1000}
    box.set_agents([{**base, "id": "7c5dcf5d", "name": "Voice: look around"}, {**base, "id": "ffffffff", "name": "other"},
                    ])
    agents._cache.clear()
    assert [(a["id"], a["status"]) for a in agents.list_agents(load_config())] == [("7c5dcf5d", "done")]
    box.set_agents([{**base, "id": "7c5dcf5d", "startedAt": (time.time() - 2 * 86400) * 1000}])
    agents._cache.clear()
    assert agents.list_agents(load_config()) == []


# --- messages ---------------------------------------------------------------------------------------------------


def ready(box, **kw):
    box.project("alpha", "a.txt")
    box.set_agents([raw(box, name="Dispatcher", **kw)])
    agents._cache.clear()


def test_message_waits_then_is_sent_once_as_written(box):
    ready(box)
    p = agents.propose_message(load_config(), "dispatcher", "Please  finish the fire card first.")
    assert (p["kind"], p["target"], p["state"]) == ("message", "Dispatcher", "pending") and box.calls() == []
    assert agents.launch(load_config(), p["id"])["state"] == "started"
    sent = [c for c in box.calls() if "sent" in c]
    assert len(sent) == 1 and sent[0]["sent"]["to"] == "Dispatcher"
    assert sent[0]["sent"]["message"].endswith(": Please finish the fire card first.")
    argv = sent[0]["argv"]
    assert argv[argv.index("--tools") + 1] == "SendMessage" and not any("fire card" in a for a in argv)
    with pytest.raises(BridgeError):
        agents.launch(load_config(), p["id"])


@pytest.mark.parametrize("mode, problem", [("changed", "not exactly"), ("refused", "not delivered"), ("silent", "not delivered"),
                                           ("twice", "not exactly")])
def test_message_problems_are_reported(box, monkeypatch, mode, problem):
    ready(box)
    p = agents.propose_message(load_config(), "dispatcher", "Hello")
    monkeypatch.setenv("FAKE_SEND", mode)
    done = agents.launch(load_config(), p["id"])
    assert done["state"] == "failed" and problem in done["error"]


def test_message_refusals(box):
    ready(box)
    for bad, why in (("", "What should"), ("x" * 700, "too long"), ("See [this](http://a.b)", "plain words"),
                     ("a [wait] b", "plain words"), ("a\u200bb", "plain words")):
        with pytest.raises(BridgeError, match=why):
            agents.propose_message(load_config(), "dispatcher", bad)
    box.set_agents([raw(box, name="Dispatcher"), raw(box, name="dispatcher", sessionId="bbbbbbbb-1")])
    with pytest.raises(BridgeError, match="Two sessions"):
        agents.propose_message(load_config(), "aaaaaaaa", "Hello")
    ready(box, pid=None)
    with pytest.raises(BridgeError, match="not open"):
        agents.propose_message(load_config(), "dispatcher", "Hello")
    ready(box)
    box.set_config(allow_messages=False)
    with pytest.raises(BridgeError, match="turned off"):
        agents.propose_message(load_config(), "dispatcher", "Hello")


def test_message_is_not_sent_if_things_changed_after_the_proposal(box):
    ready(box)
    for change in (lambda: box.set_agents([]), lambda: box.set_agents([raw(box, name="Other")]),
                   lambda: box.set_config(hidden_folders=[str(box.roots / "alpha")])):
        ready(box)
        p = agents.propose_message(load_config(), "dispatcher", "Hello")
        change()
        agents._cache.clear()
        assert agents.launch(load_config(), p["id"])["state"] == "failed"
    assert box.calls() == []


SID = "aaaaaaaa-1111-2222-3333-444444444444"


def said(*blocks, **extra):
    return {"type": "assistant", "timestamp": "2026-12-12T10:00:00Z", "message": {"content": list(blocks)}, **extra}


def tool(ident, name, **args):
    return {"type": "tool_use", "id": ident, "name": name, "input": args}


def result(ident):
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": ident, "content": "ok"}]}}


def waiting(box, *rows, pad=0):
    path = box.transcript(box.project("alpha", "a.txt"), SID, [*rows, *[{"type": "log", "x": "y" * 1000}] * pad])
    return agents.transcripts.waiting(path, load_config().private_files)


def lines(box, info, **raw_fields):
    return agents.waiting_lines({"id": "abcdef12", "kind": "interactive", **raw_fields}, info)


ASK = tool("q", "AskUserQuestion", questions=[
    {"question": "Which leg?", "options": [{"label": "Straight", "description": "Looks strong"}, {"label": "Bent"}]},
    {"question": "Ship it?", "options": "junk"}])


def test_waiting_finds_the_open_question_behind_a_lot_of_log_data(box):
    info = waiting(box, {"type": "user", "message": {"content": "go"}}, said(tool("a", "Read", file_path="x.png")),
                   result("a"), said(ASK), pad=400)
    assert lines(box, info) == ["Question 1 of 2: Which leg?", "  Option: Straight: Looks strong", "  Option: Bent",
                                "Question 2 of 2: Ship it?"]
    assert [what for _, what in info["recent"]] == ["Read x.png", "AskUserQuestion"]


def test_answered_or_abandoned_questions_are_not_waiting(box):
    assert not waiting(box, said(ASK), result("q"))["questions"]
    assert not waiting(box, said(ASK), {"type": "user", "message": {"content": "never mind"}})["questions"]
    assert not waiting(box, said(ASK, isSidechain=True))["questions"]


def test_waiting_shows_permission_plan_and_last_words(box):
    info = waiting(box, said(tool("b", "Bash", command="npm publish", description="Publish it")))
    assert lines(box, info) == ["Probably waiting for permission for: Bash: Publish it [command: npm publish]"]
    info = waiting(box, said(tool("p", "ExitPlanMode", plan="Step one")))
    assert lines(box, info) == ["It wants approval for this plan: Step one"]
    info = waiting(box, said({"type": "text", "text": "x" * 900 + " Shall I go on?"}))
    assert lines(box, info)[0].endswith("Shall I go on?")


def test_waiting_hides_commands_about_private_files(box):
    info = waiting(box, said(tool("b", "Bash", command="cat config/.env | grep KEY", description="Read .env")))
    shown = str(lines(box, info)) + str(info["recent"])
    assert "private file" in shown and ".env" not in shown and "KEY" not in shown


def test_background_agent_falls_back_to_its_job_file(box):
    empty = agents.transcripts.waiting(None, [])
    assert "could not find" in lines(box, empty, kind="background")[0]
    job = box.home / "jobs" / "abcdef12"
    job.mkdir(parents=True)
    (job / "state.json").write_text(json.dumps({"state": "blocked", "needs": "which file?"}), encoding="utf-8")
    assert lines(box, empty, kind="background") == ["It needs: which file?"]
    assert agents.transcripts.job_needs("..\\evil") is None


def final(text, reason="end_turn", **extra):
    row = said({"type": "text", "text": text}, **extra)
    row["message"]["stop_reason"] = reason
    return row


def note(text, attached=False):
    text = f'Another Claude session sent a message:\n<cross-session-message from="x">\nFrom the user: {text}\n</cross-session-message>'
    if attached:
        return {"type": "attachment", "attachment": {"type": "queued_command", "prompt": text}}
    return {"type": "user", "isMeta": True, "message": {"role": "user", "content": text}}


def append(path, *rows):
    with open(path, "a", encoding="utf-8") as f:
        f.writelines(json.dumps(r) + "\n" for r in rows)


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


def test_a_half_written_line_is_read_later(box):
    path = box.transcript(box.project("alpha", "a.txt"), SID, [note("hi")])
    reader = agents.transcripts.ReplyReader(SID, 0, "hi")
    line = json.dumps(final("Hello."))
    with open(path, "a", encoding="utf-8") as f:
        f.write(line[:20])
    assert reader.read() is None
    with open(path, "a", encoding="utf-8") as f:
        f.write(line[20:] + "\n")
    assert reader.read() == "Hello."


def test_replies_to_sent_messages_are_found_once(box):
    folder = box.project("alpha", "a.txt")
    path = box.transcript(folder, SID, [final("Old.")])
    box.set_agents([raw(box, name="Dispatcher", sessionId=SID, cwd=str(folder))])
    config = load_config()
    sent = agents.launch(config, agents.propose_message(config, "Dispatcher", "Fix the parser")["id"])
    assert sent["state"] == "started" and sent["awaiting"]
    assert agents.check_replies(config) == [] and not agents.find_reply(config, "dispatcher").get("reply")
    append(path, note("Fix the parser"), final("Parser fixed."))
    assert [p["reply"] for p in agents.check_replies(config)] == ["Parser fixed."]
    assert agents.check_replies(config) == []
    assert agents.find_reply(config, "dispatcher")["reply"] == "Parser fixed."
    assert agents.find_reply(config, "zebra") is None
    box.set_config(hidden_folders=[str(folder)])
    assert agents.sent_messages(load_config()) == []
