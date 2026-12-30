"""The background process behind the window. See docs/CONTRACT.md for the messages.

One JSON object per line: commands on stdin, events on stdout. Logs go to stderr and logs/voice.log.
"""
import json
import logging
import os
import queue
import sys
import threading
import time
import uuid
from dataclasses import asdict
from datetime import datetime
from logging.handlers import RotatingFileHandler

import numpy as np

from bridge import actions, agents, projects, records
from bridge.common import data_dir

from . import history, memory, platforms, voices
from .alerts import Watcher, spoken_name, spoken_question
from .claude_cli import adopt_login_shell
from .config import ROOT, Config
from .conversation import Conversation, Hooks
from .sessions import SessionViewer
from .turns import SAMPLE_RATE
from .updates import Updates

log = logging.getLogger("voice.engine")
SILENT_SECONDS = 15  # of nothing but zeros from the microphone. macOS sends those when it does not allow the app to listen
NO_MICROPHONE = ("The microphone gives no sound at all. Allow Voxomata under System Settings, Privacy & Security, Microphone, "
                 "then restart the app. If it is allowed, choose another microphone in the settings.")
ALERT_SECONDS = 600  # an alert that could not be spoken for this long is only shown

TOOL_LABELS = {
    "get_status": "Checking your agents", "list_projects": "Looking through your projects",
    "project_details": "Looking at a project", "agent_details": "Checking on an agent",
    "list_files": "Looking through files", "read_file": "Reading a file", "search_files": "Searching files",
    "start_session": "Starting a session", "send_to_session": "Sending your words",
    "open_in_desktop": "Opening the desktop app", "WebSearch": "Searching the web",
    "find_files": "Finding files", "read_reply": "Reading the reply", "get_call_settings": "Checking the voice settings",
    "change_call_settings": "Changing the voice settings",
    "remember": "Remembering that", "forget": "Forgetting that", "list_memory": "Looking at my notes",
    "keep_feedback": "Noting your feedback",
    "take_screenshot": "Looking at your screen", "list_windows": "Checking the open windows",
}
ACTIONS = ("start_session", "send_to_session", "open_in_desktop", "take_screenshot")
MEMORY_CHANGES = ("remember", "forget", "keep_feedback", "send_to_session")


def describe_action(record: dict) -> tuple[str, str, str]:
    """Kind, title and text of the update about something the user asked for."""
    if record["kind"] == "screenshot":
        return "sent", f"Looked at {record['target']}", "A picture of it was sent to Claude. This app did not keep a copy."
    where = f"{record['target']} in {record['project']}"
    words = "feedback" if record.get("feedback") else "words"
    done, problem = {
        "start": (f"Started a session in {record['project']}", f"Could not start a session in {record['project']}"),
        "message": (f"Sent your {words} to {where}", f"Your {words} did not reach {where}"),
        "desktop": (f"Opened {where} in the desktop app", f"Could not open {where} in the desktop app"),
    }[record["kind"]]
    if record["state"] == "started":
        picture = record.get("screenshot")
        return "sent", done, record["text"] + (f"\n\nWith a picture of {picture}, saved in that folder for the session."
                                               if picture else "")
    return "failed", problem, "\n\n".join(t for t in (record["error"], record["text"]) if t)


class Engine(Hooks):
    def __init__(self, send) -> None:
        self._send_line = send
        self.config = Config.load()
        self.call: history.Call | None = None
        self.conversation: Conversation | None = None
        self._streams: list = []
        self._frames: queue.Queue | None = None
        self._ready = False
        self._status: tuple | None = None
        self._detail = "Loading speech models"
        self._level = 0.0
        self._project_names: list[str] = []
        self._refresh = threading.Event()
        self._call_lock = threading.Lock()
        self._closing = False
        self._updates = Updates(data_dir() / "updates.json")
        self._actions_lock = threading.Lock()
        self._shown = {r["id"] for r in records.every()}  # actions already listed under Updates
        self._memory_lock = threading.Lock()
        self._memory = self._read_memory()
        self._to_say: list[dict] = []
        self._statuses: dict[str, str] = {}
        self._viewer = SessionViewer(self.emit, self.config, self._after_send)
        self._told: dict[str, float] = {}  # session: when its last message was reported

    def emit(self, kind: str, **fields) -> None:
        self._send_line(json.dumps({"type": kind, **fields}, ensure_ascii=False))

    def error(self, message: str, fatal: bool = False) -> None:
        self.emit("error", message=message, fatal=fatal)

    # --- start-up and background work ---

    def run(self) -> None:
        for target in (self._load, self._watch_status, self._watch_agents, self._watch_sessions, self._speak_alerts,
                       self._viewer.run):
            threading.Thread(target=target, daemon=True).start()

    def _load(self) -> None:
        try:
            from .speech import EndOfTurn, Synthesizer, Transcriber, VoiceActivity
            self._vad = VoiceActivity()
            self._end_of_turn = EndOfTurn()
            self._detail = "Loading speech recognition"
            self._transcribe = Transcriber(self.config)
            self._detail = "Loading the voice"
            self._synthesize = Synthesizer(self.config)
        except Exception as error:
            log.exception("loading failed")
            self._detail = "Speech models could not be loaded"
            self.error(f"Could not load the speech models: {error}. Run setup_models.py first.", fatal=True)
            return
        self._ready = True
        self._detail = None
        self.send_settings()

    def _watch_status(self) -> None:
        while not self._closing:
            if conversation := self.conversation:
                self.emit("level", mic=round(min(1.0, self._level * 8), 3))
                status = conversation.status
            else:
                status = "off" if self._ready else "loading"
            self.send_status(status)
            time.sleep(0.066)

    def send_status(self, status: str, again: bool = False) -> None:
        if again or (status, self._detail) != self._status:
            self._status = (status, self._detail)
            self.emit("status", state=status, detail=self._detail)

    def _watch_agents(self) -> None:
        while not self._closing:
            self._refresh.clear()
            items, problem = [], None
            try:
                items = agents.list_agents(self.config)
            except Exception as error:
                log.warning("could not list agents: %s", error)
                problem = str(error)
            self.emit("agents", items=items, error=problem, updated_at=time.strftime("%Y-%m-%dT%H:%M:%S%z"))
            try:
                self._project_names = [p.name for p in projects.list_projects(self.config)]
            except Exception as error:
                log.warning("could not list projects: %s", error)
            self._refresh.wait(self.config.refresh_seconds)

    # --- news about sessions ---

    def _event(self, kind: str, title: str, text: str = "", agent_id: str | None = None) -> None:
        """Something the app did or noticed. Listed under Updates, and part of the call if there is one."""
        event = {"id": uuid.uuid4().hex, "kind": kind, "title": title, "text": text, "agent_id": agent_id,
                 "time": datetime.now().astimezone().isoformat(timespec="seconds")}
        self._updates.add(event)
        self.emit("event", event=event)
        self.message({**event, "role": "notice", "final": True, "interrupted": False})

    def _show_actions(self) -> None:
        """Show what the tools did since the last look. They run in another process and leave a record."""
        with self._actions_lock:
            for r in records.every():
                if r["id"] not in self._shown and r["state"] != "starting":
                    self._shown.add(r["id"])
                    self._event(*describe_action(r), r.get("agent_id"))

    # --- memory ---

    def _read_memory(self) -> dict:
        try:
            return {**memory.load(), "error": None}
        except memory.MemoryProblem as error:
            return {"notes": [], "feedback": [], "error": str(error)}

    def send_memory(self) -> None:
        self.emit("memory", **self._memory)

    def _show_memory(self) -> None:
        """Show what the tools changed in the memory. They run in another process."""
        with self._memory_lock:
            old, new = self._memory, self._read_memory()
            if new == old:
                return
            self._memory = new
            if not (old["error"] or new["error"]):
                before = {n["id"]: n["text"] for n in old["notes"]}
                after = {n["id"]: n["text"] for n in new["notes"]}
                for ident, text in after.items():
                    if ident not in before:
                        self._event("memory", "Remembered", text)
                    elif before[ident] != text:
                        self._event("memory", "Changed a note", f"{text}\n\nBefore: {before[ident]}")
                if gone := [text for ident, text in before.items() if ident not in after]:
                    self._event("memory", "Forgot", "\n".join(gone))
            self.send_memory()

    def _change_memory(self, change, *args) -> None:
        """A change the user made in the window, so it is not news."""
        self._show_memory()
        with self._memory_lock:
            change(*args)
            self._memory = self._read_memory()
            self.send_memory()

    def do_save_note(self, text: str, id: str | None = None) -> None:
        self._change_memory(memory.save_note, text, id)

    def do_delete_notes(self, ids: list[str]) -> None:
        self._change_memory(memory.delete_notes, ids)

    def do_drop_feedback(self, about: str) -> None:
        self._change_memory(memory.drop_feedback, about)

    def _watch_sessions(self) -> None:
        watcher = Watcher()
        while not self._closing:
            working = False
            try:
                working = self._look_for_news(watcher)
            except Exception as error:
                log.warning("could not check the sessions: %s", error)
            time.sleep(3 if working or watcher.unsure else self.config.refresh_seconds)

    def _look_for_news(self, watcher: Watcher) -> bool:
        """Returns True if a session from this app is working, so its answer may come soon."""
        self._show_actions()
        self._show_memory()
        now = time.monotonic()  # before any message is reported, see _told below
        for r in actions.check_replies(self.config):
            self._told[r["agent_id"]] = time.monotonic()
            self._event("reply", f"{r['target']} in {r['project']} replied", r["reply"], r["agent_id"])
            name = spoken_name({"name": r["target"], "project": r["project"]})
            self._announce(f"{name} replied.", f"{name} has answered the message the user sent it. Call read_reply to "
                           "read the answer, then tell the user what it says in one or two short sentences.", True)
        items = agents.watch_list(self.config)
        self._statuses = {a["id"]: a["status"] for a in items}
        ours = records.followed()
        for said in actions.check_started(self.config, items):
            self._report_said(**said)
        for kind, agent in watcher.step(items, now, self.config.alert_after_seconds, set(ours)):
            if agent["id"] in ours and kind == "finished":
                continue  # check_started reports what it said
            info = agents.waiting_info(self.config, agent) if kind == "blocked" else None
            if agent["_since"] <= self._told.get(agent["id"], -1) and not (
                    info and (info["questions"] or info["plan"] or info["tools"])):
                continue  # its message was the news
            self._report(kind, agent, info, agent["id"] in ours)
        return any(self._statuses.get(ident) == "busy" for ident in ours)

    def _report_said(self, record: dict, text: str, status: str) -> None:
        """A session that was started from this app ended a turn with a message."""
        ident = record["agent_id"]
        self._told[ident] = time.monotonic()
        name = spoken_name({"name": record["target"], "project": record["project"]})
        shown = f"{record['target']} in {record['project']}"
        kind, title, said = {
            "blocked": ("blocked", "asks you something", "has a question."),
            "failed": ("failed", "stopped with a problem", "stopped with a problem."),
            "done": ("finished", "finished", "has finished."),
        }.get(status, ("reply", "replied", "replied."))
        self._event(kind, f"{shown} {title}", text, ident)
        note = f"{name} {said} The user started it from this app. Call agent_details for {ident} to read its latest message, "
        note += ("then tell the user what it asks. Send their answer with send_to_session." if kind == "blocked"
                 else "then tell the user what it says in one or two short sentences.")
        self._announce(f"{name} {said}", note, True, ident if kind == "blocked" else None)
        if status == "done" and record.get("desktop"):
            try:
                actions.open_in_desktop(self.config, ident)
            except Exception as error:
                log.warning("could not open %s in the desktop app: %s", ident, error)
            self._show_actions()

    def _report(self, kind: str, agent: dict, info: dict | None, ours: bool) -> None:
        name, shown = spoken_name(agent), f"{agent['name']} in {agent['project']}"
        if kind == "blocked":
            lines = agents.waiting_lines(agent, info)
            self._event(kind, f"{shown} needs you", "\n".join(lines), agent["id"])
            answer = " If the user answers, send their words to it with send_to_session." if ours else ""
            self._announce(f"{name} needs you. {spoken_question(lines[0])}",
                           f"The app told the user that {name} is waiting for them; agent_details has the question.{answer}",
                           agent_id=agent["id"])
            return
        latest = agents.agent_digest(self.config, agent).get("latest") or ""
        said = f"{name} {'has finished' if kind == 'finished' else 'stopped with a problem'}."
        self._event(kind, f"{shown} {'finished' if kind == 'finished' else 'stopped with a problem'}", latest, agent["id"])
        self._announce(said, f"The app told the user: {said} agent_details has more, if they ask.")

    def _announce(self, text: str, note: str, carry_on: bool = False, agent_id: str | None = None) -> None:
        if self.config.alerts != "show":
            self._to_say.append({"text": text, "note": note, "carry_on": carry_on, "blocked": agent_id,
                                 "time": time.monotonic()})

    def _speak_alerts(self) -> None:
        while not self._closing:
            time.sleep(0.3)
            while self._to_say and self._stale(self._to_say[0]):
                self._to_say.pop(0)
            if not self._to_say:
                continue
            item = self._to_say[0]
            try:
                if conversation := self.conversation:
                    if conversation.speak_up(item["text"], item["note"], item["carry_on"]):
                        log.info("told the user: %s", item["text"])
                        self._to_say.pop(0)
                else:
                    self._to_say.pop(0)
                    if self.config.alerts == "always" and self._ready:
                        self._play(item["text"])
            except Exception as error:
                log.warning("could not speak an alert: %s", error)
                if item in self._to_say:
                    self._to_say.remove(item)

    def _stale(self, item: dict) -> bool:
        answered = item["blocked"] and self._statuses.get(item["blocked"]) != "blocked"
        return bool(answered) or time.monotonic() - item["time"] > ALERT_SECONDS

    def send_events(self) -> None:
        self.emit("events", items=self._updates.items())

    # --- hooks from the conversation ---

    def message(self, message: dict) -> None:
        if message["role"] == "user":
            self._refresh.set()  # they may ask about sessions next
        if call := self.call:
            message["call_id"] = call.id
            call.put(message)
            self.emit("message", message=message)

    def activity(self, tool_id: str, name: str, state: str) -> None:
        tool = name.rsplit("__", 1)[-1]
        self.emit("activity", id=tool_id, label=TOOL_LABELS.get(tool, "Looking something up"), state=state)
        if tool in MEMORY_CHANGES and state != "running":
            self._show_memory()
        if tool in ACTIONS and state != "running":
            self._show_actions()
            self._refresh.set()
        elif tool == "change_call_settings" and state == "done":
            self.config.update(asdict(Config.load()))  # before the next sentence is spoken
            self.send_settings()

    # --- commands from the window ---

    def handle(self, command: dict) -> None:
        action = getattr(self, f"do_{command.get('type')}", None)
        if not action:
            raise ValueError(f"Unknown command: {command.get('type')}")
        action(**{k: v for k, v in command.items() if k != "type"})

    def do_hello(self) -> None:
        self.send_status(self._status[0] if self._status else "loading", again=True)
        self.send_settings()
        self.send_calls()
        self.send_events()
        self.send_memory()
        if self.call:
            self.emit("call", id=self.call.id, started_at=self.call.started_at, messages=self.call.messages)
        self._refresh.set()

    def do_start_call(self) -> None:
        from .brain import Brain
        from .player import Player
        from .turns import FRAME, TurnDetector

        with self._call_lock:
            if self.conversation:
                return
            if not self._ready:
                raise ValueError("The speech models are still loading.")
            import sounddevice as sd
            self._vad.reset()
            self._transcribe.extra_words = self._project_names
            player = Player(self._synthesize.sample_rate, self.config)
            self.call = history.Call()

            def make_brain(listener):
                brain = Brain(self.config, listener)
                brain.warm_up()
                return brain

            conversation = None
            try:
                conversation = Conversation(
                    config=self.config, vad=self._vad, transcribe=self._transcribe, synthesize=self._synthesize,
                    player=player, detector=TurnDetector(self._end_of_turn, self.config), make_brain=make_brain,
                    hooks=self)
                frames: queue.Queue = queue.Queue()

                def on_mic(data, _count, _time, status):
                    if status:
                        log.warning("microphone: %s", status)
                    frames.put(data[:, 0].copy())

                def on_speaker(out, _count, _time, _status):
                    mono = np.empty(len(out), np.float32)
                    player.fill(mono)
                    out[:] = mono[:, None]

                self._streams.append(sd.OutputStream(
                    samplerate=player.sample_rate, channels=1, dtype="float32", latency="low", callback=on_speaker,
                    device=find_device(self.config.output_device, "output")))
                self._streams.append(sd.InputStream(
                    samplerate=SAMPLE_RATE, blocksize=FRAME, channels=1, dtype="float32", callback=on_mic,
                    device=find_device(self.config.input_device, "input")))
                for stream in self._streams:
                    stream.start()
            except Exception:
                self._close_call(conversation)
                raise
            self._frames = frames
            threading.Thread(target=self._listen, args=(conversation, frames), daemon=True).start()
            self.conversation = conversation
            self.emit("call", id=self.call.id, started_at=self.call.started_at, messages=[])
            log.info("call started")

    def _listen(self, conversation: Conversation, frames: queue.Queue) -> None:
        silent = 0  # samples since the start of the call, until the first sound
        while (frame := frames.get()) is not None:
            if silent is not None and platforms.is_mac():
                silent = None if frame.any() else silent + len(frame)
                if silent and silent >= SILENT_SECONDS * SAMPLE_RATE:
                    silent = None
                    log.warning("the microphone sends only zeros")
                    self.error(NO_MICROPHONE)
            try:
                self._level = float(np.sqrt(np.mean(frame ** 2)))
                conversation.feed(frame)
            except Exception as error:
                log.exception("listening failed")
                self.error(f"Listening stopped: {error}")
                return

    def do_end_call(self) -> None:
        with self._call_lock:
            if self.conversation:
                self._close_call(self.conversation)
                log.info("call ended")
        self.send_calls()

    def _close_call(self, conversation: Conversation | None) -> None:
        self.conversation = None
        for stream in self._streams:
            stream.close()
        self._streams = []
        if self._frames:
            self._frames.put(None)
            self._frames = None
        if conversation:
            conversation.close()
        self.call = None

    def do_send_text(self, text: str) -> None:
        self._in_call().send_text(text)

    def do_stop_speaking(self) -> None:
        self._in_call().stop_speaking()

    def _in_call(self) -> Conversation:
        if not self.conversation:
            raise ValueError("Start a call first.")
        return self.conversation

    def do_clear_updates(self, ids: list[str]) -> None:
        self._updates.remove(ids)
        self.send_events()

    def do_set(self, values: dict) -> None:
        try:
            self.config.update(values)
            self.config.save()
        finally:
            self.send_settings()
        if {"project_roots", "hidden_folders", "refresh_seconds"} & set(values):
            self._refresh.set()

    def do_preview_voice(self) -> None:
        if not self._ready:
            raise ValueError("The voice is still loading.")
        self._play("Hi, this is how I sound. Two agents are working, and one is waiting for you.")

    def _play(self, text: str) -> None:
        import sounddevice as sd
        audio = self._synthesize(text)
        sd.play(audio * self.config.volume, self._synthesize.sample_rate,
                device=find_device(self.config.output_device, "output"))

    def do_get_call(self, id: str) -> None:
        if self.call and self.call.id == id:
            self.emit("call", id=id, started_at=self.call.started_at, messages=self.call.messages)
        else:
            self.emit("call", **history.load_call(id))

    def do_delete_call(self, id: str) -> None:
        if self.call and self.call.id == id:
            raise ValueError("End the call before deleting it.")
        history.delete_call(id)
        self.send_calls()

    def do_refresh_agents(self) -> None:
        self._refresh.set()

    def do_open_session(self, id: str) -> None:
        self._viewer.open(id)

    def do_close_session(self) -> None:
        self._viewer.close()

    def do_older_items(self, id: str) -> None:
        self._viewer.older(id)

    def do_send_to_session(self, id: str, text: str) -> None:
        self._viewer.send(id, text)

    def _after_send(self) -> None:
        self._show_actions()
        self._refresh.set()

    def send_calls(self) -> None:
        self.emit("calls", items=history.list_calls())

    def send_settings(self) -> None:
        options = {"voices": voices.options(), "input_devices": device_options("input", self.config.input_device),
                   "output_devices": device_options("output", self.config.output_device)}
        self.emit("settings", groups=self.config.describe(options))

    def close(self) -> None:
        self._closing = True
        with self._call_lock:
            if self.conversation:
                self._close_call(self.conversation)


def _devices(direction: str) -> list[tuple[int, str]]:
    """Windows lists every device once per audio system. Use the default one only."""
    import sounddevice as sd
    api = sd.query_hostapis(sd.default.hostapi)
    return [(i, sd.query_devices(i)["name"]) for i in api["devices"]
            if sd.query_devices(i)[f"max_{direction}_channels"] > 0]


def find_device(name: str | None, direction: str) -> int | None:
    if not name:
        return None
    for index, found in _devices(direction):
        if found == name:
            return index
    raise ValueError(f"The {'microphone' if direction == 'input' else 'speaker'} \"{name}\" is not connected.")


def device_options(direction: str, current: str | None) -> list[dict]:
    try:
        names = [name for _, name in _devices(direction) if "Sound Mapper" not in name]
    except Exception:
        log.exception("could not list audio devices")
        names = []
    options = [{"value": None, "label": f"{platforms.name()} default"}] + [{"value": n, "label": n} for n in dict.fromkeys(names)]
    if current and current not in names:
        options.append({"value": current, "label": f"{current} (not connected)"})
    return options


def main() -> None:
    # Keep the real stdout for the protocol. Anything a library prints goes to stderr instead.
    protocol = os.fdopen(os.dup(1), "w", encoding="utf-8", newline="\n")
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    logs = ROOT / "logs"
    logs.mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s", handlers=[
        RotatingFileHandler(logs / "voice.log", maxBytes=2_000_000, backupCount=2, encoding="utf-8"),
        logging.StreamHandler(sys.stderr)])
    for noisy in ("faster_whisper", "phonemizer", "numba"):
        logging.getLogger(noisy).setLevel(logging.ERROR)

    adopt_login_shell()
    lock = threading.Lock()

    def send(line: str) -> None:
        with lock:
            try:
                protocol.write(line + "\n")
                protocol.flush()
            except (OSError, ValueError):
                pass  # the window has gone; stdin closes next

    engine = Engine(send)
    engine.run()
    for raw in sys.stdin.buffer:
        try:
            engine.handle(json.loads(raw.decode("utf-8")))
        except Exception as error:
            log.warning("command failed: %s", error, exc_info=not isinstance(error, ValueError))
            engine.error(str(error))
    engine.close()
    os._exit(0)  # do not wait for model or audio threads


if __name__ == "__main__":
    main()
