"""A stand-in for `voice.engine`, for developing the window without the real engine.

Speaks docs/CONTRACT.md on stdin/stdout. Only debug builds of the app start it, and only when the
environment variable VOXOMATA_FAKE=1 is set. Settings come from voice/config.py (in memory only:
nothing is saved). All names and texts are invented.
"""
import json
import random
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
lock = threading.Lock()
timers: list[threading.Timer] = []


def emit(obj: dict) -> None:
    with lock:
        sys.stdout.write(json.dumps(obj) + "\n")
        sys.stdout.flush()


def iso(minutes_ago: float = 0) -> str:
    return (datetime.now(timezone.utc).astimezone() - timedelta(minutes=minutes_ago)).isoformat(timespec="seconds")


def later(seconds: float, fn) -> None:
    t = threading.Timer(seconds, fn)
    t.daemon = True
    timers.append(t)
    t.start()


def load_config():
    sys.path.insert(0, str(ROOT))
    from voice.config import Config
    return Config()


config = load_config()
OPTIONS = {
    "voices": [{"value": "af_heart", "label": "Heart"}, {"value": "am_adam", "label": "Adam"}],
    "input_devices": [{"value": None, "label": "System default"}, {"value": "usb", "label": "USB headset"}],
    "output_devices": [{"value": None, "label": "System default"}, {"value": "usb", "label": "USB headset"}],
}

state = "loading"
call_id = ""
call_no = 0
live: list[dict] = []
events: list[dict] = []
notes: list[dict] = [{"id": "n1", "text": "Orchard tests need the local database to run.", "time": iso(40)}]
feedback: list[dict] = [{"about": "watering page", "comments": ["Move the legend to the top."], "time": iso(1500)}]
calls = {
    "c1": {"id": "c1", "started_at": iso(1500), "title": "Garden planner: unfinished work", "messages": [
        {"id": "c1-1", "call_id": "c1", "role": "user", "text": "What did I leave unfinished?", "time": iso(1500), "final": True, "interrupted": False},
        {"id": "c1-2", "call_id": "c1", "role": "assistant", "text": "The router migration is half done.", "time": iso(1499), "final": True, "interrupted": False},
    ]},
}
agents = [
    {"id": "a1", "name": "Fix flaky login test", "project": "orchard-api", "folder": "D:\\Projects\\orchard-api", "kind": "interactive", "status": "blocked", "started_at": iso(42)},
    {"id": "a2", "name": "Migrate to new router", "project": "garden-planner", "folder": "D:\\Projects\\garden-planner", "kind": "background", "status": "busy", "started_at": iso(9)},
    {"id": "a3", "name": "Explore caching", "project": "orchard-api", "folder": "D:\\Projects\\orchard-api", "kind": "interactive", "status": "idle", "started_at": iso(180)},
]
level_on = threading.Event()


def set_state(s: str, detail: str = "") -> None:
    global state
    state = s
    emit({"type": "status", "state": s, "detail": detail})


def send_calls() -> None:
    emit({"type": "calls", "items": [
        {"id": c["id"], "started_at": c["started_at"], "title": c["title"], "message_count": len(c["messages"])}
        for c in sorted(calls.values(), key=lambda c: c["started_at"], reverse=True)]})


def send_agents() -> None:
    emit({"type": "agents", "items": agents, "updated_at": iso(), "error": None})


def send_memory() -> None:
    emit({"type": "memory", "notes": notes, "feedback": feedback, "error": None})


def put(role: str, text: str, final: bool = True) -> dict:
    m = {"id": f"{call_id}-{len(live) + 1}", "call_id": call_id, "role": role, "text": text,
         "time": iso(), "final": final, "interrupted": False}
    live.append(m)
    emit({"type": "message", "message": m})
    return m


def level_loop() -> None:
    lvl = 0.0
    while True:
        level_on.wait()
        target = random.uniform(0.25, 0.9) if state == "hearing" else random.uniform(0, 0.08)
        lvl += (target - lvl) * 0.5
        emit({"type": "level", "mic": round(lvl, 2)})
        time.sleep(1 / 15)


def reply(user_text: str) -> None:
    put("user", user_text)
    set_state("thinking")
    n = len(live)
    later(0.8, lambda: emit({"type": "activity", "id": f"act-{n}", "label": "Checking running agents", "state": "running"}))

    def answer() -> None:
        emit({"type": "activity", "id": f"act-{n}", "label": "Checking running agents", "state": "done"})
        wants = any(w in user_text.lower() for w in ("agent", "fix", "start"))
        full = ("I started a session in orchard-api." if wants
                else "Three agents are running. One of them is waiting on you.")
        words = full.split()
        m = put("assistant", "", final=False)
        set_state("speaking")

        def step(i: int) -> None:
            if state != "speaking" or m.get("interrupted"):
                return
            m["text"] = " ".join(words[:i])
            m["final"] = i >= len(words)
            emit({"type": "message", "message": dict(m)})
            if not m["final"]:
                later(0.2, lambda: step(i + 2))
            else:
                if wants:
                    start_session(user_text)
                later(0.5, lambda: set_state("listening") if state == "speaking" else None)

        step(2)

    later(1.6, answer)


def start_session(task: str) -> None:
    agents.insert(0, {"id": f"a{len(agents) + 1}", "name": f"Voice: {task[:40]}", "project": "orchard-api",
                      "folder": "D:\\Projects\\orchard-api", "kind": "background", "status": "busy", "started_at": iso()})
    send_agents()
    event = {"id": f"e-{time.time()}", "kind": "sent", "title": "Started a session in orchard-api", "text": task, "time": iso()}
    events.append(event)
    emit({"type": "event", "event": event})


def handle(m: dict) -> None:
    global call_id, call_no, live
    t = m.get("type")
    if t == "hello":
        set_state("loading", "Loading speech models")
        def ready() -> None:
            set_state("off")
            emit({"type": "settings", "groups": config.describe(OPTIONS)})
            send_calls()
            send_agents()
            emit({"type": "events", "items": events})
            send_memory()
        later(0.6, ready)
    elif t == "start_call":
        call_no += 1
        call_id = f"live-{call_no}"
        live = []
        put("notice", "Call started")
        set_state("listening")
        level_on.set()
        later(1.5, lambda: set_state("hearing") if state == "listening" else None)
        def heard() -> None:
            if state == "hearing":
                set_state("listening")
                reply("Which of my agents is waiting on me?")
        later(4.0, heard)
    elif t == "end_call":
        for tm in timers:
            tm.cancel()
        level_on.clear()
        if call_id:
            put("notice", "Call ended")
            calls[call_id] = {"id": call_id, "started_at": live[0]["time"], "title": f"Fake call {call_no}", "messages": list(live)}
            send_calls()
        set_state("off")
    elif t == "send_text":
        if state not in ("off", "loading"):
            reply(str(m.get("text", "")))
    elif t == "stop_speaking":
        last = next((x for x in reversed(live) if x["role"] == "assistant"), None)
        if last and not last["final"]:
            last["final"] = True
            last["interrupted"] = True
            emit({"type": "message", "message": dict(last)})
        if state == "speaking":
            set_state("listening")
    elif t == "clear_updates":
        events[:] = [e for e in events if e["id"] not in m["ids"]]
        emit({"type": "events", "items": events})
    elif t == "save_note":
        notes[:] = [n for n in notes if n["id"] != m.get("id")]
        notes.append({"id": m.get("id") or f"n{time.time()}", "text": m["text"], "time": iso()})
        send_memory()
    elif t == "delete_notes":
        notes[:] = [n for n in notes if n["id"] not in m["ids"]]
        send_memory()
    elif t == "drop_feedback":
        feedback[:] = [f for f in feedback if f["about"] != m["about"]]
        send_memory()
    elif t == "set":
        try:
            config.update(m.get("values") or {})
        except ValueError as e:
            emit({"type": "error", "message": str(e), "fatal": False})
        emit({"type": "settings", "groups": config.describe(OPTIONS)})
    elif t == "preview_voice":
        if state == "off":
            set_state("speaking", "Preview")
            later(1.5, lambda: set_state("off"))
    elif t == "get_call":
        c = calls.get(m.get("id"))
        if c:
            emit({"type": "call", "id": c["id"], "started_at": c["started_at"], "messages": c["messages"]})
        else:
            emit({"type": "error", "message": "That call no longer exists.", "fatal": False})
    elif t == "delete_call":
        calls.pop(m.get("id"), None)
        send_calls()
    elif t == "open_session":
        emit({"type": "session", "id": m["id"], "more": False, "started_here": True, "can_send": True, "items": [
            {"id": "s1", "role": "user", "text": "Please fix the failing test.", "time": iso(4)},
            {"id": "s2", "role": "tool", "text": "", "time": iso(3), "state": "done", "name": "Bash", "about": "Run the tests",
             "input": "npm test", "output": "13 passed"},
            {"id": "s3", "role": "assistant", "text": "It passes **now**.", "time": iso(2)}]})
    elif t == "send_to_session":
        emit({"type": "session_sent", "id": m["id"], "error": None})
    elif t == "refresh_agents":
        send_agents()


def main() -> None:
    print("fake engine started", file=sys.stderr, flush=True)
    threading.Thread(target=level_loop, daemon=True).start()
    for line in sys.stdin:  # ends when the app closes stdin
        line = line.strip()
        if not line:
            continue
        try:
            handle(json.loads(line))
        except Exception as e:  # keep running whatever the app sends
            print(f"fake engine error: {e!r}", file=sys.stderr, flush=True)
    print("fake engine: stdin closed, bye", file=sys.stderr, flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
