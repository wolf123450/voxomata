"""Claude session transcripts (~/.claude/projects/*/*.jsonl). Read tolerantly, never in full."""
from __future__ import annotations

import html
import json
import os
import re
from pathlib import Path
from typing import Iterator

from .common import claude_home, is_private

_SESSION_ID = re.compile(r"^[0-9A-Za-z-]{8,64}$")
_cwd_cache: dict[str, tuple[float, str | None]] = {}


def transcript_dirs() -> list[Path]:
    root = claude_home() / "projects"
    try:
        return [Path(e.path) for e in os.scandir(root) if e.is_dir(follow_symlinks=False)]
    except OSError:
        return []


def _jsonl_files(folder: Path) -> list[tuple[float, Path]]:
    out = []
    try:
        for e in os.scandir(folder):
            if e.name.endswith(".jsonl") and e.is_file(follow_symlinks=False):
                out.append((e.stat().st_mtime, Path(e.path)))
    except OSError:
        pass
    return out


def read_cwd(path: Path, limit: int = 2_000_000) -> str | None:
    """The working folder recorded inside a transcript. Folder names are lossy, so the file is the truth."""
    try:
        with open(path, "rb") as f:
            read = 0
            for raw in f:
                read += len(raw)
                if read > limit:
                    return None
                if b'"cwd"' not in raw:
                    continue
                try:
                    obj = json.loads(raw)
                except ValueError:
                    continue
                cwd = obj.get("cwd") if isinstance(obj, dict) else None
                if isinstance(cwd, str) and cwd:
                    return cwd
    except OSError:
        return None
    return None


def session_folders() -> list[tuple[str, float]]:
    """(working folder, newest transcript time) for every transcript folder."""
    result = []
    for folder in transcript_dirs():
        files = _jsonl_files(folder)
        if not files:
            continue
        newest_time, newest = max(files)
        cached = _cwd_cache.get(str(folder))
        if cached and cached[0] == newest_time:
            cwd = cached[1]
        else:
            cwd = read_cwd(newest)
            if cwd is None:
                for _, other in sorted(files, reverse=True)[1:4]:
                    cwd = read_cwd(other)
                    if cwd:
                        break
            _cwd_cache[str(folder)] = (newest_time, cwd)
        if cwd:
            result.append((cwd, newest_time))
    return result


def find_transcript(session_id: str | None) -> Path | None:
    if not session_id or not _SESSION_ID.match(session_id):
        return None
    for folder in transcript_dirs():
        candidate = folder / f"{session_id}.jsonl"
        if candidate.is_file():
            return candidate
    return None


def tail_lines(path: Path, window: int = 262_144) -> Iterator[dict]:
    """Newest-first parsed lines from the end of a file. Lines that do not parse are skipped."""
    try:
        size = path.stat().st_size
        with open(path, "rb") as f:
            start = max(0, size - window)
            f.seek(start)
            data = f.read()
    except OSError:
        return
    lines = data.split(b"\n")
    if start > 0 and lines:
        lines = lines[1:]  # the first line is probably cut in half
    for raw in reversed(lines):
        raw = raw.strip()
        if not raw:
            continue
        try:
            obj = json.loads(raw)
        except ValueError:
            continue
        if isinstance(obj, dict):
            yield obj


def _blocks(message) -> list[dict]:
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    if isinstance(content, list):
        return [b for b in content if isinstance(b, dict)]
    return []


def _clip(text: str, n: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _tool_hint(block: dict, private: list[str]) -> str:
    name = str(block.get("name") or "a tool")
    args = block.get("input")
    if isinstance(args, dict):
        target = args.get("file_path") or args.get("path") or args.get("notebook_path")
        if isinstance(target, str) and target:
            base = re.split(r"[\\/]", target.rstrip("\\/"))[-1]
            if base and not is_private(base, private):
                return f"{name} {base}"
    return name


def digest(path: Path | None, private: list[str]) -> dict:
    """Short summary of where a session is: request, latest text, current tool, time. Never raises."""
    out: dict = {"request": None, "latest": None, "tool": None, "time": None}
    if path is None:
        return out
    try:
        for window in (262_144, 3_000_000):
            pending_results: set[str] = set()
            seen = 0
            for obj in tail_lines(path, window):
                seen += 1
                ts = obj.get("timestamp")
                if out["time"] is None and isinstance(ts, str):
                    out["time"] = ts
                kind = obj.get("type")
                message = obj.get("message")
                if kind == "user":
                    blocks = _blocks(message)
                    for b in blocks:
                        if b.get("type") == "tool_result" and isinstance(b.get("tool_use_id"), str):
                            pending_results.add(b["tool_use_id"])
                    if out["request"] is None and not obj.get("isMeta") and not obj.get("isSidechain"):
                        text = " ".join(str(b.get("text", "")) for b in blocks if b.get("type") == "text").strip()
                        if text and not text.startswith(("<", "[Request interrupted", "Caveat:")):
                            out["request"] = _clip(text, 240)
                elif kind == "assistant" and not obj.get("isSidechain"):
                    blocks = _blocks(message)
                    if out["tool"] is None:
                        for b in reversed(blocks):
                            if b.get("type") == "tool_use" and b.get("id") not in pending_results:
                                out["tool"] = _tool_hint(b, private)
                                break
                    if out["latest"] is None:
                        text = " ".join(str(b.get("text", "")) for b in blocks if b.get("type") == "text").strip()
                        if text:
                            out["latest"] = _clip(text, 320)
                if out["request"] and out["latest"] and out["time"]:
                    break
            if out["request"] and out["latest"]:
                break
    except Exception:
        pass
    return out


_WINDOWS = (262_144, 3_000_000, 16_000_000)  # big tool results and log records can push the last turn far back


def _text(blocks: list[dict]) -> str:
    return " ".join(str(b.get("text", "")) for b in blocks if b.get("type") == "text").strip()


def _clip_end(text: str, n: int) -> str:
    """Keep the end, because that is where a question is."""
    text = " ".join(text.split())
    return text if len(text) <= n else "…" + text[-(n - 1):].lstrip()


def _mentions_private(text: str, private: list[str]) -> bool:
    words = re.split(r"[\s\"'`;|&<>()=,:]+", text)
    return any(is_private(part, private) for w in words for part in re.split(r"[\\/]", w) if part)


def _step(block: dict, private: list[str], full: bool = False) -> str:
    """One tool call in words. `full` adds the command or address, for a permission prompt."""
    hint = _tool_hint(block, private)
    args = block.get("input") if isinstance(block.get("input"), dict) else {}
    if any(isinstance(v, str) and _mentions_private(v, private) for v in args.values()):
        return f"{hint} (details hidden, it mentions a private file)"
    about = args.get("description")
    if isinstance(about, str) and about.strip():
        hint += f": {_clip(about, 100)}"
    if full:
        for name in ("command", "url", "query"):
            if isinstance(args.get(name), str) and args[name].strip():
                hint += f" [{name}: {_clip(args[name], 300)}]"
                break
    return hint


def _questions(block: dict) -> list[dict]:
    args = block.get("input")
    items = args.get("questions") if isinstance(args, dict) else None
    out = []
    for q in items if isinstance(items, list) else []:
        if isinstance(q, dict) and isinstance(q.get("question"), str):
            options = q.get("options") if isinstance(q.get("options"), list) else []
            out.append({"question": _clip(q["question"], 500), "options": [
                _clip(o["label"], 80) + (f": {_clip(o['description'], 160)}" if isinstance(o.get("description"), str) else "")
                for o in options if isinstance(o, dict) and isinstance(o.get("label"), str)]})
    return out


def waiting(path: Path | None, private: list[str], steps: int = 8) -> dict:
    """What a session waits on, and its last steps (oldest first). Never raises.

    questions: asked with options. plan: a plan to approve. tools: calls without a result, so a permission prompt
    is for one of them. last_words: the end of its last message, if it simply stopped and wrote something.
    """
    out: dict = {"questions": [], "plan": None, "tools": [], "last_words": None, "recent": []}
    if path is None:
        return out
    try:
        for window in _WINDOWS:
            answered: set[str] = set()
            found: dict = {"questions": [], "plan": None, "tools": [], "last_words": None, "recent": []}
            open_turn = True  # until a message from the user: anything older is no longer waiting
            for obj in tail_lines(path, window):
                if obj.get("isSidechain") or obj.get("type") not in ("user", "assistant"):
                    continue
                blocks = _blocks(obj.get("message"))
                when = obj.get("timestamp") if isinstance(obj.get("timestamp"), str) else None
                if obj["type"] == "user":
                    results = {b["tool_use_id"] for b in blocks
                               if b.get("type") == "tool_result" and isinstance(b.get("tool_use_id"), str)}
                    answered |= results
                    if not results and not obj.get("isMeta") and _text(blocks):
                        open_turn = False
                    continue
                for b in reversed(blocks):
                    if b.get("type") == "text" and str(b.get("text", "")).strip():
                        if open_turn and not found["recent"]:
                            found["last_words"] = _clip_end(str(b["text"]), 700)
                        found["recent"].append((when, "Said: " + _clip(str(b["text"]), 160)))
                    elif b.get("type") == "tool_use":
                        pending = open_turn and b.get("id") not in answered
                        if pending and b.get("name") == "AskUserQuestion":
                            found["questions"] = _questions(b) + found["questions"]
                        elif pending and b.get("name") == "ExitPlanMode":
                            plan = b["input"].get("plan") if isinstance(b.get("input"), dict) else None
                            found["plan"] = _clip(plan, 700) if isinstance(plan, str) and plan.strip() else "(no text)"
                        elif pending:
                            found["tools"].insert(0, _step(b, private, full=True))
                        found["recent"].append((when, _step(b, private)))
                if len(found["recent"]) >= steps:
                    break
            out = found
            if len(found["recent"]) >= steps or path.stat().st_size <= window:
                break
        out["recent"] = out["recent"][:steps][::-1]
    except Exception:
        pass
    return out


def size(session_id: str | None) -> int | None:
    path = find_transcript(session_id)
    try:
        return path.stat().st_size if path else None
    except OSError:
        return None


class TurnReader:
    """Follows a session's transcript and returns what it says at the end of each turn."""

    def __init__(self, session_id: str, offset: int) -> None:
        self._session, self.offset = session_id, offset

    def read(self) -> list[str]:
        path = find_transcript(self._session)
        out: list[str] = []
        if path is None:
            return out
        with open(path, "rb") as f:
            f.seek(self.offset)
            for raw in f:
                if not raw.endswith(b"\n"):
                    break  # still being written
                self.offset += len(raw)
                if text := _final_text(raw):
                    out.append(text)
        return out


def _final_text(raw: bytes) -> str | None:
    """The text of a transcript line that ends a turn of the session itself, not of a helper."""
    if b'"end_turn"' not in raw:
        return None
    try:
        obj = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(obj, dict) or obj.get("isSidechain") or obj.get("type") != "assistant":
        return None
    message = obj.get("message")
    if not isinstance(message, dict) or message.get("stop_reason") != "end_turn":
        return None
    return _text(_blocks(message)) or None


def last_message(path: Path | None, limit: int) -> str | None:
    """The newest text a session wrote, with its line breaks. The end is kept, because a question is there."""
    for obj in tail_lines(path, 3_000_000) if path else ():
        if obj.get("type") == "assistant" and not obj.get("isSidechain"):
            if text := _text(_blocks(obj.get("message"))):
                return text if len(text) <= limit else "…" + text[-limit:]
    return None


class ReplyReader:
    """Follows a transcript from where it ended when a message was sent, until the session has answered it."""

    def __init__(self, session_id: str, offset: int, message: str) -> None:
        self._session, self._offset = session_id, offset
        self._message = self._flat(message)
        self._received = False

    @staticmethod
    def _flat(text: str) -> str:
        return " ".join(html.unescape(text).split())

    def read(self) -> str | None:
        """The text that ended the session's turn after the message arrived, or None so far."""
        path = find_transcript(self._session)
        if path is None:
            return None
        with open(path, "rb") as f:
            f.seek(self._offset)
            for raw in f:
                if not raw.endswith(b"\n"):
                    break  # still being written
                self._offset += len(raw)
                if reply := self._line(raw):
                    return reply
        return None

    def _line(self, raw: bytes) -> str | None:
        if self._received:
            return _final_text(raw)
        if b"cross-session-message" not in raw:
            return None
        try:
            obj = json.loads(raw)
        except ValueError:
            return None
        if not isinstance(obj, dict) or obj.get("isSidechain"):
            return None
        attached = obj.get("attachment")  # how it arrives while the session is working
        text = (_text(_blocks(obj.get("message"))) if obj.get("type") == "user"
                else str(attached.get("prompt") or "") if isinstance(attached, dict) else "")
        self._received = self._message in self._flat(text)
        return None


def _job(agent_id: str | None) -> dict:
    """Claude Code's own file about a background session. Not documented, so nothing may depend on it alone."""
    if not isinstance(agent_id, str) or not re.fullmatch(r"[0-9a-f]{8}", agent_id):
        return {}
    try:
        data = json.loads((claude_home() / "jobs" / agent_id / "state.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def job_needs(agent_id: str | None) -> str | None:
    """What a background agent says it needs. Only a fallback."""
    data = _job(agent_id)
    needs = data.get("needs")
    return _clip(needs, 400) if data.get("state") == "blocked" and isinstance(needs, str) and needs.strip() else None


def job_busy(agent_id: str | None) -> bool:
    """True if the session has commands or helpers running in the background. Stopping it would stop them too."""
    running = _job(agent_id).get("inFlight")
    return isinstance(running, dict) and any(running.get(k) for k in ("tasks", "queued", "drainableMonitors"))
