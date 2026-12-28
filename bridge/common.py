"""Shared helpers: errors, settings, paths, the claude command."""
from __future__ import annotations

import ctypes
import fnmatch
import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from voice import platforms
from voice.claude_cli import clean_env, find_claude  # noqa: F401
from voice.config import CONFIG_FILE, ROOT, Config


class BridgeError(Exception):
    """A failure whose text is short enough for the assistant to say aloud."""


# --- places -----------------------------------------------------------------------------------------------------


def data_dir() -> Path:
    return Path(os.environ.get("BRIDGE_DATA_DIR") or ROOT / "data")


def claude_home() -> Path:
    return Path(os.environ.get("BRIDGE_CLAUDE_HOME") or Path.home() / ".claude")


def load_config() -> Config:
    path = Path(os.environ.get("BRIDGE_CONFIG_FILE") or CONFIG_FILE)
    try:
        return Config.load(path)
    except Exception:
        raise BridgeError("The settings file cannot be read.") from None


def claude_argv() -> list[str]:
    """The claude command as a list. BRIDGE_CLAUDE (a JSON list) replaces it, for tests."""
    override = os.environ.get("BRIDGE_CLAUDE")
    if override:
        try:
            value = json.loads(override)
            if isinstance(value, list) and value and all(isinstance(v, str) for v in value):
                return value
        except ValueError:
            pass
        raise BridgeError("The Claude command setting is not valid.")
    try:
        return [find_claude()]
    except RuntimeError as error:
        raise BridgeError("Only the native claude.exe is supported." if "claude.exe" in str(error)
                          else "The Claude command is not installed.") from None


def no_window() -> int:
    return getattr(__import__("subprocess"), "CREATE_NO_WINDOW", 0)


# --- times ------------------------------------------------------------------------------------------------------


def iso(ts: float | None) -> str | None:
    if ts is None:
        return None
    return datetime.fromtimestamp(ts, timezone.utc).astimezone().isoformat(timespec="seconds")


def ago(ts: float | None, now: float | None = None) -> str:
    if ts is None:
        return "at an unknown time"
    seconds = max(0, int((now or datetime.now().timestamp()) - ts))
    if seconds < 90:
        return "just now"
    minutes = seconds // 60
    if minutes < 90:
        return f"{minutes} minutes ago"
    hours = minutes // 60
    if hours < 36:
        return f"{hours} hours ago"
    days = hours // 24
    if days < 60:
        return f"{days} days ago"
    return f"{days // 30} months ago"


# --- paths ------------------------------------------------------------------------------------------------------

_DEVICES = {"con", "prn", "aux", "nul", "conin$", "conout$", "clock$",
            *(f"com{i}" for i in range(0, 10)), *(f"lpt{i}" for i in range(0, 10))}
_BAD_CHARS = set('*?"<>|')


def _long_name(path: str) -> str:
    """Expand 8.3 short names for the part of the path that exists."""
    if os.name != "nt":
        return path
    buf = ctypes.create_unicode_buffer(32768)
    probe = path
    tail: list[str] = []
    while probe:
        if os.path.exists(probe):
            n = ctypes.windll.kernel32.GetLongPathNameW(probe, buf, len(buf))  # type: ignore[attr-defined]
            if 0 < n < len(buf):
                probe = buf.value
            break
        parent, name = os.path.split(probe)
        if parent == probe or not name:
            break
        tail.append(name)
        probe = parent
    return os.path.join(probe, *reversed(tail)) if tail else probe


def canon(path: str | os.PathLike) -> str:
    """Real, absolute, long-name path. Symlinks, junctions and `..` are resolved."""
    return _long_name(os.path.realpath(os.path.abspath(os.fspath(path))))


def key(path: str | os.PathLike) -> str:
    """A form of a canonical path that is safe to compare."""
    full = os.path.normcase(canon(path)).rstrip("\\/")
    # A Mac also opens a file by a name in other capitals or another Unicode form. Python's normcase does not cover that.
    return unicodedata.normalize("NFC", full).casefold() if platforms.is_mac() else full


def is_inside(child_key: str, parent_key: str) -> bool:
    return child_key == parent_key or child_key.startswith(parent_key + os.sep)


def inside_any(path: str | os.PathLike, folders: list[str]) -> bool:
    k = key(path)
    return any(f and is_inside(k, key(f)) for f in folders)


def components(path: str) -> list[str]:
    return [c for c in re.split(r"[\\/]+", path) if c]


def is_private(name: str, patterns: list[str]) -> bool:
    low = name.casefold()
    return any(fnmatch.fnmatchcase(low, p.casefold()) for p in patterns if p)


def check_name_safety(raw: str) -> None:
    """Reject strings that Windows reads in unexpected ways. Raises BridgeError."""
    if not isinstance(raw, str) or "\x00" in raw or any(ord(ch) < 32 for ch in raw):
        raise BridgeError("That path is not valid.")
    flat = raw.replace("/", "\\")
    if flat.startswith("\\\\") or flat.startswith("\\\\?\\") or flat.startswith("\\\\.\\"):
        raise BridgeError("Network and device paths are not allowed.")
    parts = components(flat)
    for i, part in enumerate(parts):
        if i == 0 and re.fullmatch(r"[A-Za-z]:", part):
            continue
        if ":" in part:
            raise BridgeError("That path is not valid.")
        if any(ch in _BAD_CHARS for ch in part):
            raise BridgeError("That path is not valid.")
        if part not in (".", "..") and (part.endswith(".") or part.endswith(" ")):
            raise BridgeError("That path is not valid.")
        if part.split(".", 1)[0].strip().casefold() in _DEVICES:
            raise BridgeError("Device names are not allowed.")


def shown_path(path: str | os.PathLike) -> str:
    """A full path for Claude. The home folder becomes ~, because its name identifies the user."""
    full, home = canon(path), canon(Path.home())
    if is_inside(key(full), key(home)):
        return "~" + full[len(home.rstrip("\\/")):]
    return full


def own_data_folder() -> str:
    return key(data_dir())


def is_temp_or_scratch(path: str) -> bool:
    """Temp folders and the Claude desktop scratch workspaces."""
    k = key(path)
    low = k.casefold()
    if "scratch-workspaces" in low:
        return True
    for var in ("TEMP", "TMP", "LOCALAPPDATA", "APPDATA"):
        base = os.environ.get(var)
        if not base:
            continue
        b = key(base)
        if var in ("TEMP", "TMP") and is_inside(k, b):
            return True
        if var in ("LOCALAPPDATA", "APPDATA"):
            rel = k[len(b) + 1:] if is_inside(k, b) and k != b else ""
            if rel.split(os.sep)[0].startswith("claude"):
                return True
    if platforms.is_mac() and is_inside(k, key(Path.home() / "Library")):
        return True
    try:
        import tempfile
        if is_inside(k, key(tempfile.gettempdir())):
            return True
    except Exception:
        pass
    return False


def log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)
