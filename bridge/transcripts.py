"""Claude session transcripts (~/.claude/projects/*/*.jsonl). Read tolerantly, never in full."""
from __future__ import annotations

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
