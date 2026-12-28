import asyncio
import os
import sys
from pathlib import Path

import pytest

pytest.importorskip("mcp")
from mcp import ClientSession, StdioServerParameters  # noqa: E402
from mcp.client.stdio import stdio_client  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
EXPECTED = {"get_status", "list_projects", "project_details", "agent_details", "list_files", "read_file",
            "search_files", "find_files", "read_reply", "start_session", "send_to_session", "open_in_desktop",
            "list_windows", "take_screenshot"}
SCREEN = {"list_windows", "take_screenshot"}
ACTIONS = {"start_session", "send_to_session", "open_in_desktop"}


def run_session(box, calls):
    """calls: async function taking a ClientSession. Starts `python -m bridge.server` like the engine does."""
    env = {**os.environ, **box.env(), "PYTHONPATH": os.pathsep.join([str(ROOT), *sys.path])}
    params = StdioServerParameters(command=sys.executable, args=["-m", "bridge.server"], env=env, cwd=str(ROOT))

    async def main():
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as session:
                await session.initialize()
                return await calls(session)

    return asyncio.run(asyncio.wait_for(main(), 60))


def text(result) -> str:
    return "\n".join(c.text for c in result.content if getattr(c, "type", "") == "text")


def test_round_trip(box):
    box.project("ship-building", "readme.txt", ".env")
    box.project("ReaderOCR", "a.txt")
    box.set_agents([{"kind": "interactive", "cwd": str(box.roots / "ship-building"), "startedAt": 1797106246481,
                     "name": "Dispatcher", "sessionId": "aaaaaaaa-1", "pid": 1, "status": "waiting",
                     "waitingFor": "permission to run a command"}])

    async def calls(s):
        out = {}
        out["tools"] = await s.list_tools()
        out["status"] = text(await s.call_tool("get_status", {}))
        out["list"] = text(await s.call_tool("list_projects", {"group": "all"}))
        out["details"] = text(await s.call_tool("project_details", {"project": "ship building"}))
        out["agent"] = text(await s.call_tool("agent_details", {"agent": "dispatcher"}))
        out["files"] = text(await s.call_tool("list_files", {"project": "ship building"}))
        out["read"] = text(await s.call_tool("read_file", {"project": "ship building", "path": "readme.txt"}))
        out["env"] = text(await s.call_tool("read_file", {"project": "ship building", "path": ".env"}))
        out["escape"] = text(await s.call_tool("read_file", {"project": "ship building", "path": "..\\ReaderOCR\\a.txt"}))
        out["search"] = text(await s.call_tool("search_files", {"project": "readerocr", "query": "content"}))
        out["find"] = text(await s.call_tool("find_files", {"name": "read me"}))
        full = str(box.roots / "ship-building" / "readme.txt")
        out["full"] = text(await s.call_tool("read_file", {"path": full}))
        out["elsewhere"] = text(await s.call_tool("read_file", {"path": str(box.base / "config.json")}))
        out["fullenv"] = text(await s.call_tool("read_file", {"path": str(box.roots / "ship-building" / ".env")}))
        out["bad"] = text(await s.call_tool("project_details", {"project": "zebra"}))
        out["start"] = text(await s.call_tool("start_session", {"project": "read her OCR", "task": "Summarize it", "name": "OCR summary"}))
        return out

    out = run_session(box, calls)
    names = {t.name for t in out["tools"].tools}
    assert names == (EXPECTED if sys.platform == "win32" else EXPECTED - SCREEN - {"open_in_desktop"})
    for t in out["tools"].tools:
        assert t.description
        if t.name not in ACTIONS:
            assert t.annotations and t.annotations.readOnlyHint is True
    assert "Blocked" in out["status"] and "permission to run a command" in out["status"] and "1 active" in out["status"]
    assert "ship-building" in out["list"] and "ReaderOCR" in out["list"]
    assert "ship-building" in out["details"] and "readme.txt" in out["details"]
    assert "blocked" in out["agent"] and "Waiting for" in out["agent"]
    assert ".env" not in out["files"]
    assert "content of readme.txt" in out["read"] and "Untrusted" in out["read"]
    assert "private" in out["env"] and "content of" not in out["env"]
    assert "outside" in out["escape"]
    assert "readme.txt" in out["find"] and "content of readme.txt" in out["full"]
    assert "not inside one of your projects" in out["elsewhere"] and "private" in out["fullenv"]
    assert "a.txt:1" in out["search"]
    assert "do not know" in out["bad"]
    assert "Started in ReaderOCR" in out["start"] and "7c5dcf5d" in out["start"]
    assert box.calls()[0]["argv"][-1].endswith("Summarize it")


def test_actions_left_out_when_turned_off(box):
    box.project("alpha", "a.txt")
    box.set_config(allow_agents=False, allow_messages=False, allow_screenshots=False)

    async def calls(s):
        return {t.name for t in (await s.list_tools()).tools}

    names = run_session(box, calls)
    assert names == EXPECTED - ACTIONS - SCREEN


def test_config_reloaded_on_each_call(box):
    a = box.project("alpha", "a.txt")
    box.project("zed", "a.txt")

    async def calls(s):
        first = text(await s.call_tool("list_projects", {"group": "all"}))
        box.set_config(hidden_folders=[str(a)])
        second = text(await s.call_tool("list_projects", {"group": "all"}))
        return first, second

    first, second = run_session(box, calls)
    assert "alpha" in first and "alpha" not in second and "zed" in second
