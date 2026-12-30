"""Claude Code sessions: list them and say what they are doing."""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time

from voice.config import Config

from . import projects, records, transcripts
from .common import BridgeError, canon, claude_argv, clean_env, iso, is_inside, key, no_window, own_data_folder

LIST_TIMEOUT = 20
CACHE_SECONDS = 8
FINISHED_SECONDS = 24 * 3600
_cache: dict = {}
_cache_lock = threading.Lock()


# --- listing ----------------------------------------------------------------------------------------------------


def _status_of(raw: dict) -> str:
    """Map the preview fields onto the contract's status values. Unknown values never raise."""
    values = []
    for field in ("state", "status") if raw.get("kind") == "background" else ("status", "state"):
        v = raw.get(field)
        if isinstance(v, str):
            values.append(v.strip().lower())
    for v in values:
        if v in ("waiting", "blocked"):
            return "blocked"
        if v in ("busy", "working"):
            return "busy"
        if v == "done":
            return "done"
        if v in ("failed", "stopped"):
            return "failed"
        if v == "idle":
            return "idle"
    if raw.get("waitingFor"):
        return "blocked"
    return "unknown"


def _is_live(raw: dict) -> bool:
    state = raw.get("state")
    return not (isinstance(state, str) and state.strip().lower() in ("done", "failed", "stopped"))


def raw_agents(fresh: bool = False) -> list[dict]:
    """The parsed output of `claude agents --json`. Raises BridgeError."""
    with _cache_lock:
        hit = _cache.get("raw")
        if hit and not fresh and time.time() - hit[0] < CACHE_SECONDS:
            return hit[1]
    cmd = [*claude_argv(), "agents", "--json", "--all"]
    # This command starts renewing an expired sign-in but exits before it is done, which leaves a lock that keeps
    # every Claude from signing in for minutes. The list is local, so a placeholder skips the sign-in.
    env = {**clean_env(), "CLAUDE_CODE_OAUTH_TOKEN": "not-needed-for-listing"}
    try:
        done = subprocess.run(cmd, capture_output=True, timeout=LIST_TIMEOUT, env=env, stdin=subprocess.DEVNULL,
                              creationflags=no_window())
    except subprocess.TimeoutExpired:
        raise BridgeError("The agent list took too long.") from None
    except OSError:
        raise BridgeError("I could not run the Claude command.") from None
    if done.returncode != 0:
        raise BridgeError("The agent list is not available right now.")
    try:
        data = json.loads(done.stdout.decode("utf-8", "replace"))
    except ValueError:
        raise BridgeError("The agent list came back in a form I could not read.") from None
    if not isinstance(data, list):
        raise BridgeError("The agent list came back in a form I could not read.")
    items = [d for d in data if isinstance(d, dict)]
    with _cache_lock:
        _cache["raw"] = (time.time(), items)
    return items


def forget_list() -> None:
    with _cache_lock:
        _cache.pop("raw", None)


def _ms_to_seconds(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value / 1000 if value > 1e11 else float(value)


def normalise(config: Config, raw: dict) -> dict | None:
    cwd = raw.get("cwd")
    if not isinstance(cwd, str) or not cwd:
        return None
    try:
        c = canon(cwd)
    except Exception:
        return None
    if is_inside(key(c), own_data_folder()) or projects.is_hidden(config, c):
        return None  # the voice app's own conversation, or a hidden project
    folder = projects.project_folder_for(config, c)
    if folder:
        name = os.path.basename(folder.rstrip("\\/")) or folder
    else:
        name = "a scratch chat"
        folder = c
    kind = raw.get("kind") if raw.get("kind") in ("interactive", "background") else "interactive"
    session = raw.get("sessionId") if isinstance(raw.get("sessionId"), str) else None
    ident = raw.get("id") if isinstance(raw.get("id"), str) and raw.get("id") else (session[:8] if session else str(raw.get("pid", "")))
    label = raw.get("name") if isinstance(raw.get("name"), str) and raw.get("name").strip() else None
    return {
        "id": ident, "name": (label or name)[:80], "project": name, "folder": folder, "kind": kind,
        "status": _status_of(raw), "started_at": iso(_ms_to_seconds(raw.get("startedAt"))),
        "_session": session, "_waiting_for": raw.get("waitingFor") if isinstance(raw.get("waitingFor"), str) else None,
        "_live": _is_live(raw), "_pid": raw.get("pid"), "_cwd": c,
    }


def _once(items: list[dict]) -> list[dict]:
    """A session that moved to the desktop app can be listed twice. Keep the one that is open."""
    open_now = {a.get("sessionId") for a in items if a.get("pid")}
    return [a for a in items if a.get("pid") or not a.get("sessionId") or a["sessionId"] not in open_now]


def _live(config: Config) -> list[dict]:
    """Live agents, plus finished ones that this app started today, with private `_` fields. Raises BridgeError."""
    day_ago = time.time() - FINISHED_SECONDS
    ours = records.started()
    out = []
    for raw in _once(raw_agents()):
        item = normalise(config, raw)
        if item and (item["_live"] or (item["id"] in ours and (_ms_to_seconds(raw.get("startedAt")) or 0) > day_ago)):
            out.append(item)
    order = ("blocked", "busy", "done", "failed")
    out.sort(key=lambda a: (order.index(a["status"]) if a["status"] in order else 9, a["name"].casefold()))
    return out


def watch_list(config: Config) -> list[dict]:
    """Every agent that is not hidden, finished ones too, read fresh, with private `_` fields. Raises BridgeError."""
    return [a for a in (normalise(config, raw) for raw in _once(raw_agents(fresh=True))) if a]


def list_agents(config: Config) -> list[dict]:
    """Agent shape from the contract. Raises BridgeError."""
    return [public(a) for a in _live(config)]


def public(agent: dict) -> dict:
    return {k: v for k, v in agent.items() if not k.startswith("_")}


def by_id(config: Config, ident: str) -> dict:
    """Exactly that agent, with private `_` fields. Raises BridgeError."""
    for attempt in range(2):
        if agent := next((a for a in _live(config) if a["id"] == ident), None):
            return agent
        if not attempt:
            raw_agents(fresh=True)  # it may have started just now
    raise BridgeError("That session is not running any more.")


def find_agent(config: Config, name: str) -> dict:
    if not isinstance(name, str) or not name.strip():
        raise BridgeError("Which agent?")
    agents = _live(config)
    q = name.strip()
    for a in agents:
        if q.casefold() in (a["id"].casefold(), (a.get("_session") or "").casefold()):
            return a
    exact = [a for a in agents if q.casefold() in (a["name"].casefold(), a["project"].casefold())]
    if len(exact) == 1:
        return exact[0]
    pool = exact or agents
    scored = sorted(((max(projects._score(q, a["name"]), projects._score(q, a["project"])), a) for a in pool),
                    key=lambda s: -s[0])
    scored = [(s, a) for s, a in scored if s >= 0.6]
    if len(scored) == 1 or (scored and scored[0][0] >= 0.85 and (len(scored) < 2 or scored[0][0] - scored[1][0] >= 0.08)):
        return scored[0][1]
    if scored:
        raise BridgeError("More than one agent fits. Close names are: " + ", ".join(a["name"] for _, a in scored[:4]) + ".")
    raise BridgeError(f"I do not know an agent called {q[:40]}.")


def agent_digest(config: Config, agent: dict) -> dict:
    """What the agent is doing, from the end of its transcript. Safe for hidden-project rules: listed agents only."""
    path = transcripts.find_transcript(agent.get("_session"))
    d = transcripts.digest(path, config.private_files)
    d["waiting_for"] = agent.get("_waiting_for")
    return d


def waiting_lines(agent: dict, info: dict) -> list[str]:
    """What a blocked agent waits on, most certain source first. The text in it is untrusted."""
    out = []
    for n, q in enumerate(info["questions"], 1):
        count = f" {n} of {len(info['questions'])}" if len(info["questions"]) > 1 else ""
        out.append(f"Question{count}: {q['question']}")
        out += [f"  Option: {o}" for o in q["options"]]
    if info["plan"]:
        out.append(f"It wants approval for this plan: {info['plan']}")
    if not out and info["tools"]:
        out.append("Probably waiting for permission for: " + "; ".join(info["tools"][:4]))
    if not out:
        needs = transcripts.job_needs(agent["id"]) if agent["kind"] == "background" else None
        if needs:
            out.append(f"It needs: {needs}")
        if info["last_words"]:
            out.append(f"Its last message ends with: {info['last_words']}")
    return out or ["I could not find what it is waiting for."]


def waiting_info(config: Config, agent: dict) -> dict:
    return transcripts.waiting(transcripts.find_transcript(agent.get("_session")), config.private_files)


def describe(config: Config, agent: dict) -> str:
    """One short spoken line about an agent."""
    d = agent_digest(config, agent)
    bits = [f"{agent['name']} in {agent['project']} is {agent['status']}"]
    if agent["status"] == "blocked":
        reason = f" ({d['waiting_for'][:100]})" if d.get("waiting_for") else ""
        bits.append(f"waiting for you{reason}. {waiting_lines(agent, waiting_info(config, agent))[0][:240]}")
    elif agent["status"] == "busy" and d.get("tool"):
        bits.append(f"using {d['tool']}")
    if agent["status"] == "done" and d.get("latest"):
        bits.append(f"result: {d['latest'][:300]}")
    elif d.get("request"):
        bits.append(f"asked: {d['request'][:120]}")
    return "; ".join(bits)
