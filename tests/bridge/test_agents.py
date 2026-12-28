import json

import pytest

from bridge import agents
from bridge.common import BridgeError, load_config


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
    monkeypatch.setattr("shutil.which", lambda name, path=None: None)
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
