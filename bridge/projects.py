"""Find the user's projects, say how recently each was touched, and match spoken names to them."""
from __future__ import annotations

import difflib
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime

from voice.config import Config

from . import transcripts
from .common import (BridgeError, canon, claude_home, inside_any, is_inside, is_temp_or_scratch, iso, key,
                     own_data_folder)

CACHE_SECONDS = 30
SKIP_DIRS = {"node_modules", ".git", ".venv", "venv", "env", "__pycache__", "target", "dist", "build", "bin", "obj",
             ".next", ".nuxt", ".cache", ".gradle", ".idea", ".vs", "out", "coverage", ".tox", ".mypy_cache",
             ".pytest_cache", ".ruff_cache", "site-packages", "vendor", ".svn", ".hg", "library", "logs"}
WALK_DEPTH = 3
WALK_LIMIT = 300  # entries looked at per project

GROUPS = ("active", "recent", "older", "archived")


@dataclass
class Project:
    name: str
    folder: str
    group: str = "older"
    last_activity: datetime | None = None
    agents: list = field(default_factory=list, repr=False)  # live agent dicts (Agent shape), filled in per call

    def to_dict(self) -> dict:
        return {"name": self.name, "folder": self.folder, "group": self.group,
                "last_activity": self.last_activity.isoformat(timespec="seconds") if self.last_activity else None}


@dataclass
class Match:
    project: Project | None
    candidates: list[Project]


_lock = threading.Lock()
_cache: dict = {}


def _settings_key(config: Config) -> tuple:
    return (tuple(config.project_roots), tuple(config.hidden_folders))


def is_hidden(config: Config, path: str) -> bool:
    return inside_any(path, config.hidden_folders)


def _skip_name(name: str) -> bool:
    return name.startswith(".") or name.casefold() in {"$recycle.bin", "system volume information"}


def project_folder_for(config: Config, path: str) -> str | None:
    """Which project folder a working folder belongs to, or None if it should be ignored."""
    try:
        p = canon(path)
    except Exception:
        return None
    k = key(p)
    if is_hidden(config, p) or is_inside(k, own_data_folder()):
        return None
    for root in config.project_roots:
        if not root:
            continue
        rc = canon(root)
        rk = key(rc)
        if k != rk and is_inside(k, rk):
            first = p[len(rc):].lstrip("\\/").split(os.sep)[0]
            real = os.path.join(rc, first)
            if not first or _skip_name(first) or not os.path.isdir(real):
                return None
            return canon(real)
    # Outside every root: only worth a project if it is a real, ordinary folder.
    if not os.path.isdir(p) or is_temp_or_scratch(p):
        return None
    if k == key(os.path.expanduser("~")) or os.path.dirname(p) == p or is_inside(k, key(claude_home())):
        return None
    if any(part.startswith(".") for part in k.split(os.sep)[1:]):
        return None
    return p


def _git_time(folder: str) -> float | None:
    """Time of the newest git log entry, read from the file. No git process."""
    git = os.path.join(folder, ".git")
    try:
        if os.path.isfile(git):
            with open(git, "r", encoding="utf-8", errors="replace") as f:
                line = f.readline().strip()
            if line.startswith("gitdir:"):
                git = os.path.normpath(os.path.join(folder, line[7:].strip()))
        log = os.path.join(git, "logs", "HEAD")
        size = os.path.getsize(log)
        with open(log, "rb") as f:
            f.seek(max(0, size - 4096))
            last = f.read().strip().splitlines()[-1].decode("utf-8", "replace")
        m = re.search(r">\s+(\d{9,11})\s+[+-]\d{4}", last)
        return float(m.group(1)) if m else None
    except (OSError, IndexError):
        return None


def _file_time(folder: str) -> float | None:
    newest = 0.0
    seen = 0
    level = [folder]
    for depth in range(WALK_DEPTH + 1):
        nxt = []
        for d in level:
            try:
                with os.scandir(d) as it:
                    for e in it:
                        seen += 1
                        if seen > WALK_LIMIT:
                            return newest or None
                        try:
                            if e.is_dir(follow_symlinks=False):
                                if e.name.casefold() in SKIP_DIRS or e.name.startswith("."):
                                    continue
                                newest = max(newest, e.stat().st_mtime)
                                if depth < WALK_DEPTH:
                                    nxt.append(e.path)
                            else:
                                newest = max(newest, e.stat().st_mtime)
                        except OSError:
                            continue
            except OSError:
                continue
        level = nxt
        if not level:
            break
    return newest or None


def _scan(folder: str) -> float | None:
    times = [t for t in (_git_time(folder), _file_time(folder)) if t]
    return max(times) if times else None


def _base_projects(config: Config) -> list[Project]:
    """Folders and their last activity. Cached for a short time."""
    stamp = _settings_key(config)
    with _lock:
        hit = _cache.get("base")
        if hit and hit[0] == stamp and time.time() - hit[1] < CACHE_SECONDS:
            return hit[2]
    folders: dict[str, str] = {}  # key -> folder
    session_time: dict[str, float] = {}
    for root in config.project_roots:
        try:
            with os.scandir(root) as it:
                for e in it:
                    if e.is_dir() and not _skip_name(e.name):
                        f = project_folder_for(config, e.path)
                        if f:
                            folders.setdefault(key(f), f)
        except OSError:
            continue
    for cwd, ts in transcripts.session_folders():
        f = project_folder_for(config, cwd)
        if f:
            folders.setdefault(key(f), f)
            session_time[key(f)] = max(session_time.get(key(f), 0.0), ts)
    names = list(folders.items())
    with ThreadPoolExecutor(max_workers=8) as pool:
        scans = list(pool.map(lambda kv: _scan(kv[1]), names))
    projects = []
    for (k, folder), scanned in zip(names, scans):
        times = [t for t in (scanned, session_time.get(k)) if t]
        projects.append(Project(name=os.path.basename(folder.rstrip("\\/")) or folder, folder=folder,
                                last_activity=datetime.fromtimestamp(max(times)).astimezone() if times else None))
    projects.sort(key=lambda p: p.name.casefold())
    with _lock:
        _cache["base"] = (stamp, time.time(), projects)
    return projects


def clear_cache() -> None:
    with _lock:
        _cache.clear()


def group_for(config: Config, last: datetime | None, live: bool, busy: bool, now: float | None = None) -> str:
    if busy:
        return "active"
    if live:
        return "recent"
    if last is None:
        return "older"
    age = ((now or time.time()) - last.timestamp()) / 86400
    if age > config.archived_days:
        return "archived"
    return "recent" if age <= config.recent_days else "older"


def list_projects(config: Config, live_agents: list[dict] | None = None, now: float | None = None) -> list[Project]:
    """All projects with their group. `live_agents` (Agent shape plus `folder`) is looked up if not given."""
    if live_agents is None:
        try:
            from . import agents
            live_agents = agents.list_agents(config)
        except BridgeError:
            live_agents = []
    base = _base_projects(config)
    by_folder: dict[str, list[dict]] = {}
    for a in live_agents:
        f = project_folder_for(config, a.get("folder") or "")
        if f:
            by_folder.setdefault(key(f), []).append(a)
    extra = []
    result = []
    known = {key(p.folder) for p in base}
    for k, items in by_folder.items():
        if k not in known:  # a live session in a folder that is not otherwise a project
            f = project_folder_for(config, items[0]["folder"])
            extra.append(Project(name=os.path.basename(f.rstrip("\\/")) or f, folder=f))
    for p in [*base, *extra]:
        mine = by_folder.get(key(p.folder), [])
        busy = any(a.get("status") in ("busy", "blocked") for a in mine)
        out = Project(p.name, p.folder, last_activity=p.last_activity, agents=mine)
        if mine and out.last_activity is None:
            out.last_activity = datetime.fromtimestamp(now or time.time()).astimezone()
        out.group = group_for(config, out.last_activity, bool(mine), busy, now)
        result.append(out)
    result.sort(key=lambda p: p.name.casefold())
    return result


def counts(projects: list[Project]) -> dict[str, int]:
    out = {g: 0 for g in GROUPS}
    for p in projects:
        out[p.group] += 1
    return out


# --- fuzzy names ------------------------------------------------------------------------------------------------


def _compact(text: str) -> str:
    text = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", text)  # ReaderOCR -> Reader OCR
    return re.sub(r"[^a-z0-9]", "", text.casefold())


def _score(query: str, name: str) -> float:
    q, n = _compact(query), _compact(name)
    if not q or not n:
        return 0.0
    if q == n:
        return 1.0
    best = difflib.SequenceMatcher(None, q, n).ratio()
    if len(q) >= 3 and (q in n or n in q):
        shorter, longer = sorted((len(q), len(n)))
        best = max(best, 0.7 + 0.25 * shorter / longer)
    qt = [t for t in re.split(r"[^a-z0-9]+", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name).casefold()) if t]
    if len(q) >= 3 and any(t == q for t in qt):
        best = max(best, 0.8)
    return best


def match_project(name: str, projects: list[Project]) -> Match:
    """One project when the name is clear, otherwise the close candidates (best first)."""
    scored = sorted(((_score(name, p.name), p) for p in projects), key=lambda sp: (-sp[0], sp[1].name.casefold()))
    scored = [(s, p) for s, p in scored if s >= 0.6]
    if not scored:
        return Match(None, [])
    best, project = scored[0]
    second = scored[1][0] if len(scored) > 1 else 0.0
    if best >= 0.85 and best - second >= 0.08:
        return Match(project, [])
    return Match(None, [p for _, p in scored[:4]])


def resolve(config: Config, name: str, live_agents: list[dict] | None = None) -> Project:
    """The project for a spoken name, or a BridgeError that says what to ask."""
    if not isinstance(name, str) or not name.strip():
        raise BridgeError("Which project?")
    match = match_project(name, list_projects(config, live_agents))
    if match.project:
        return match.project
    if match.candidates:
        names = ", ".join(p.name for p in match.candidates)
        raise BridgeError(f"I am not sure which project you mean. Close names are: {names}.")
    raise BridgeError(f"I do not know a project called {name.strip()[:40]}.")
