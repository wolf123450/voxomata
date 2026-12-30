"""A session's conversation, for reading along in the window. Only the end of a transcript is read, because transcripts
can have hundreds of megabytes. What a session says is untrusted text, and only the user gets to see it, not Claude."""
from __future__ import annotations

import html
import json
import os
import re
from pathlib import Path

from . import actions, transcripts

PAGE = 80  # items
BLOCK = 1 << 20
BUDGET = 48 << 20  # bytes to look through for one page. Some transcripts are mostly log records
TEXT_LIMIT = 60_000
DETAIL_LIMIT = 8_000

_WANTED = re.compile(rb'"(?:user|assistant|queued_command)"')
_CROSS = re.compile(r"<cross-session-message([^>]*)>(.*?)</cross-session-message>", re.S)
_TAG = re.compile(r"^\s*\[" + re.escape(actions.TAG) + r"[^\]]*\]\s*")
_REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
_COMMAND = re.compile(r"<command-name>(.*?)</command-name>", re.S)
_ARGUMENTS = re.compile(r"<command-args>(.*?)</command-args>", re.S)
_SHELL = re.compile(r"<bash-input>(.*?)</bash-input>", re.S)
_MACHINE = re.compile(r"^<(?:system-reminder|task-notification|local-command-|command-|bash-|user-prompt-submit-hook)")
_ABOUT = ("description", "command", "file_path", "notebook_path", "path", "pattern", "query", "url", "skill", "prompt")


def _cap(text: str, limit: int) -> str:
    return text if len(text) <= limit else f"{text[:limit]}\n… {len(text) - limit:,} more characters"


def _words(content) -> str:
    """The text of a message or a tool result, with a placeholder for pictures."""
    if isinstance(content, str):
        return content
    parts = []
    for b in content if isinstance(content, list) else []:
        if isinstance(b, dict) and b.get("type") == "text":
            parts.append(str(b.get("text") or ""))
        elif isinstance(b, dict) and b.get("type") == "image":
            parts.append("[picture]")
    return "\n".join(parts)


def _from_user(text: str, meta: bool) -> tuple[str, str] | None:
    """Role and text of something that reached the session as a user message, or None for what Claude Code adds itself."""
    if crossed := _CROSS.search(text) if "<cross-session-message" in text[:400] else None:
        body = html.unescape(crossed[2]).strip()
        if _TAG.match(body):
            return "user", _TAG.sub("", body)
        name = re.search(r'from-name="([^"]*)"', crossed[1])
        return "note", f"Message from {html.unescape(name[1]) if name and name[1] else 'another session'}:\n\n{body}"
    if meta:
        return None
    text = _REMINDER.sub("", text).strip()
    if text.startswith("<"):
        if command := _COMMAND.search(text):
            args = _ARGUMENTS.search(text)
            return "user", f"{command[1].strip()} {args[1].strip() if args else ''}".strip()
        if shell := _SHELL.search(text):
            return "user", f"! {shell[1].strip()}"
    if text.startswith("[Request interrupted"):
        return "note", "Interrupted"
    if not text or _MACHINE.match(text):
        return None
    return "user", _TAG.sub("", text)


def _changed(old, new) -> str:
    return "\n".join([f"- {x}" for x in str(old or "").splitlines()] + [f"+ {x}" for x in str(new or "").splitlines()])


def _details(name: str, args: dict) -> str:
    """What a tool was asked to do, readable."""
    if name in ("Bash", "PowerShell") and isinstance(args.get("command"), str):
        return args["command"]
    if name == "Edit":
        return f"{args.get('file_path')}\n\n{_changed(args.get('old_string'), args.get('new_string'))}"
    if name == "Write":
        return f"{args.get('file_path')}\n\n{args.get('content')}"
    return "\n".join(f"{k}: {v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}" for k, v in args.items())


def _tool(block: dict, time) -> dict:
    name = str(block.get("name") or "a tool")
    args = block["input"] if isinstance(block.get("input"), dict) else {}
    about = next((args[k] for k in _ABOUT if isinstance(args.get(k), str) and args[k].strip()), "")
    item = {"id": str(block["id"]), "role": "tool", "time": time, "text": "", "state": "running",
            "name": re.sub(r"^mcp__.*__", "", name), "about": " ".join(about.split())[:300],
            "input": _cap(_details(name, args), DETAIL_LIMIT), "output": ""}
    if name == "AskUserQuestion":
        item["questions"] = transcripts._questions(block)
    elif name == "ExitPlanMode" and isinstance(args.get("plan"), str):
        item["plan"] = _cap(args["plan"], TEXT_LIMIT)
    return item


class SessionView:
    """Pages back through a transcript with older(), and follows it with newer(). Both return items, oldest first.
    An item that comes again has changed: a tool has its result now."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._tools: dict[str, dict] = {}
        self._results: dict[str, dict] = {}  # of tools on a page that was not read yet
        self._prompted = False  # the user wrote something after what older() reads next
        self._start = self._end = self._last_line_end()

    @property
    def more(self) -> bool:
        return self._start > 0

    def _last_line_end(self) -> int:
        with open(self._path, "rb") as f:
            pos = f.seek(0, os.SEEK_END)
            while pos > 0:
                step = min(BLOCK, pos)
                f.seek(pos - step)
                at = f.read(step).rfind(b"\n")
                if at >= 0:
                    return pos - step + at + 1
                pos -= step
        return 0

    def older(self) -> list[dict]:
        out: list[dict] = []
        begin = pos = self._start
        carry = b""  # the start of what was read, which belongs to a line that began earlier
        with open(self._path, "rb") as f:
            while pos > 0 and len(out) < PAGE and (begin - pos < BUDGET or self._start == begin):
                step = min(BLOCK, pos)
                pos -= step
                f.seek(pos)
                data = f.read(step) + carry
                cut = 0
                if pos > 0:
                    # carry ends with a line end of its own, so only one before that ends the cut line
                    cut = data.find(b"\n", 0, len(data) - 1) + 1
                    if not cut:
                        carry = data
                        continue
                carry, data = data[:cut], data[cut:]
                self._start = pos + len(carry)
                out = self._items(data.split(b"\n"), past=True) + out
        return out

    def newer(self) -> list[dict] | None:
        """None if the file was replaced by a shorter one, so everything has to be read again."""
        lines = []
        with open(self._path, "rb") as f:
            if f.seek(0, os.SEEK_END) < self._end:
                return None
            f.seek(self._end)
            for raw in f:
                if not raw.endswith(b"\n"):
                    break  # still being written
                self._end += len(raw)
                lines.append(raw)
        return self._items(lines, past=False)

    def _items(self, lines: list[bytes], past: bool) -> list[dict]:
        found: dict[str, dict] = {}
        prompted = False
        for raw in lines:
            if not _WANTED.search(raw):
                continue
            try:
                obj = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(obj, dict) or obj.get("isSidechain"):
                continue
            for item in self._line(obj):
                if item["role"] in ("user", "note") and obj.get("type") == "user":
                    prompted = True
                    for tool in self._tools.values() if not past else [i for i in found.values() if i["role"] == "tool"]:
                        if tool["state"] == "running":  # it never got a result, and the conversation went on
                            tool["state"] = "stopped"
                            found[tool["id"]] = tool
                found[item["id"]] = item
        if past:
            if self._prompted:
                for item in found.values():
                    if item.get("state") == "running":
                        item["state"] = "stopped"
            self._prompted = self._prompted or prompted
        return [dict(i) for i in found.values()]

    def _line(self, obj: dict) -> list[dict]:
        kind, time = obj.get("type"), obj.get("timestamp") if isinstance(obj.get("timestamp"), str) else ""
        ident = str(obj.get("uuid") or f"at-{time}")
        if kind == "attachment":
            attached = obj.get("attachment")
            if not isinstance(attached, dict) or attached.get("type") != "queued_command" or attached.get("commandMode", "prompt") != "prompt":
                return []
            said = _from_user(_words(attached.get("prompt")), False)
            return [self._said(ident, *said, time)] if said else []
        if kind not in ("user", "assistant"):
            return []
        content = obj["message"].get("content") if isinstance(obj.get("message"), dict) else None
        blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
        if kind == "user":
            if obj.get("isCompactSummary"):
                return [self._said(ident, "note", "Earlier messages were summed up to make room", time)]
            done = [t for b in blocks if b.get("type") == "tool_result" and (t := self._result(b))]
            said = _from_user(_words(content), bool(obj.get("isMeta")))
            return done + ([self._said(ident, *said, time)] if said else [])
        out = []
        for n, b in enumerate(blocks or [{"type": "text", "text": content}]):
            if b.get("type") == "text" and isinstance(b.get("text"), str) and b["text"].strip():
                role = "error" if obj.get("isApiErrorMessage") else "assistant"
                out.append(self._said(f"{ident}:{n}", role, b["text"].strip(), time))
            elif b.get("type") == "tool_use" and isinstance(b.get("id"), str):
                tool = self._tools[b["id"]] = _tool(b, time)
                tool.update(self._results.pop(b["id"], {}))
                out.append(tool)
        return out

    @staticmethod
    def _said(ident: str, role: str, text: str, time: str) -> dict:
        return {"id": ident, "role": role, "text": _cap(text, TEXT_LIMIT), "time": time}

    def _result(self, block: dict) -> dict | None:
        ident = str(block.get("tool_use_id"))
        result = {"state": "failed" if block.get("is_error") else "done",
                  "output": _cap(_words(block.get("content")).strip(), DETAIL_LIMIT)}
        tool = self._tools.get(ident)
        if tool is None:
            self._results[ident] = result
            return None
        tool.update(result)
        return tool
