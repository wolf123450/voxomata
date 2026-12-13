"""What this app did because the user asked: sessions started, messages sent, sessions opened in the desktop app.

One JSON file each in data/actions, because the tools run in another process than the engine.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from .common import BridgeError, data_dir

KEPT = 100  # of each kind
_ID = re.compile(r"^[0-9a-f]{12}$")
_proc_lock = threading.Lock()


def _dir() -> Path:
    d = data_dir() / "actions"
    d.mkdir(parents=True, exist_ok=True)
    return d


@contextmanager
def _locked():
    """One writer at a time across threads and processes (the engine and the MCP server)."""
    with _proc_lock:
        lock = _dir() / ".lock"
        with open(lock, "a+b") as f:
            if lock.stat().st_size == 0:
                f.write(b"0")
                f.flush()
            if os.name == "nt":
                import msvcrt
                for _ in range(100):
                    f.seek(0)
                    try:
                        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError:
                        time.sleep(0.1)
                else:
                    raise BridgeError("Another change is in progress. Try again.")
                try:
                    yield
                finally:
                    f.seek(0)
                    try:
                        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
                    except OSError:
                        pass
            else:  # pragma: no cover
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    fcntl.flock(f, fcntl.LOCK_UN)


def _read(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("id") == path.stem else None


def _write(record: dict) -> None:
    path = _dir() / f"{record['id']}.json"
    part = path.with_name(f"{path.stem}.{uuid.uuid4().hex[:6]}.part")
    part.write_text(json.dumps(record, indent=2), encoding="utf-8")
    os.replace(part, path)


def every() -> list[dict]:
    """Oldest first."""
    out = [r for f in _dir().glob("*.json") if _ID.match(f.stem) and (r := _read(f))]
    out.sort(key=lambda r: r.get("created_at") or "")
    return out


def new(kind: str, state: str = "starting", **fields) -> dict:
    """kind: start, message, desktop or screenshot. Its state goes from starting to started or failed."""
    record = {"id": uuid.uuid4().hex[:12], "kind": kind, "state": state, "error": None, **fields,
              "created_at": datetime.now().astimezone().isoformat()}
    with _locked():
        _write(record)
        for old in [r for r in every() if r["kind"] == kind][:-KEPT]:  # screenshots must not push out sessions
            try:
                (_dir() / f"{old['id']}.json").unlink()
            except OSError:
                pass
    return record


def update(record: dict, **fields) -> dict:
    with _locked():
        record = {**(_read(_dir() / f"{record['id']}.json") or record), **fields}
        _write(record)
        return record


def started() -> dict[str, dict]:
    """Sessions this app started, by their short id."""
    return {r["agent_id"]: r for r in every() if r["kind"] == "start" and r["state"] == "started" and r.get("agent_id")}


def in_desktop(session: str | None) -> bool:
    return any(r["kind"] == "desktop" and r["state"] == "started" and r.get("session") == session for r in every())


def followed() -> dict[str, dict]:
    """Started sessions that are still in the background. In the desktop app the user reads along, so those are like
    any other session."""
    return {ident: r for ident, r in started().items() if not in_desktop(r.get("session"))}
