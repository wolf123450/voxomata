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
from collections import deque
from dataclasses import asdict
from datetime import datetime
from logging.handlers import RotatingFileHandler

import numpy as np

from bridge import agents, projects

from . import history, voices
from .alerts import Watcher, spoken_name, spoken_question
from .approval import is_clear_no, is_clear_yes
from .config import ROOT, Config
from .conversation import Conversation, Hooks

log = logging.getLogger("voice.engine")
EVENTS_KEPT = 40
ALERT_SECONDS = 600  # an alert that could not be spoken for this long is only shown

TOOL_LABELS = {
    "get_status": "Checking your agents", "list_projects": "Looking through your projects",
    "project_details": "Looking at a project", "agent_details": "Checking on an agent",
    "list_files": "Looking through files", "read_file": "Reading a file", "search_files": "Searching files",
    "propose_agent": "Preparing an agent", "propose_message": "Preparing a message",
    "find_files": "Finding files", "read_reply": "Reading the reply", "get_call_settings": "Checking the voice settings",
    "change_call_settings": "Changing the voice settings",
}


class Approvals:
    """The only way to start an agent or message a session.

    A spoken yes counts only as the direct answer to the proposal: it must be the next thing the user says
    after hearing it. Anything else leaves it waiting for the Approve button.
    """

    def __init__(self, config: Config, emit, say=lambda text: None, carried_out=lambda proposal: None) -> None:
        self._say = say
        self._carried_out = carried_out
        self._config = config
        self._emit = emit
        self._asked: str | None = None    # proposal just read out, waiting for an answer
        self._proposed = False            # a proposal was made in the current reply
        waiting = agents.pending()
        self._known = waiting and waiting["id"]  # so a failed attempt is not mistaken for an older proposal
        self._lock = threading.Lock()

    @property
    def asking(self) -> bool:
        """The next words may be the answer. Nothing else may be said now, or a yes could mean something else."""
        if self._asked is None:
            return self._proposed
        waiting = agents.pending()
        return bool(waiting) and waiting["id"] == self._asked

    def show(self) -> None:
        if proposal := agents.pending():
            self._emit("proposal", proposal=proposal)

    def proposed(self) -> None:
        proposal = agents.pending()
        if proposal and proposal["id"] != self._known:
            self._known = proposal["id"]
            self._proposed = True
            self.show()

    def question(self) -> str | None:
        """Said by the app itself, so the project and permissions are always the real ones."""
        if not self._proposed:
            return None
        self._proposed = False
        if not (proposal := agents.pending()):
            return None
        self._asked = proposal["id"]
        if proposal.get("kind") == "message":  # all of it, because its wording may come from text Claude has read
            ask = "Send it?" if self._config.approve_by_voice else "Press Send if you want it."
            return f"For {proposal['target']}, in {proposal['project']}. The message is: {proposal['task']} — {ask}"
        rights = "and it can make changes" if proposal["can_edit"] else "read-only"
        ask = "Go ahead?" if self._config.approve_by_voice else "Press Approve if you want it."
        return f"That's in {proposal['project']}, {rights}. {ask}"

    def answer(self, text: str, heard_all: bool) -> str | None:
        """Returns a note for Claude about what the app did."""
        asked, self._asked, self._proposed = self._asked, None, False
        proposal = agents.pending()
        if not asked or not proposal or proposal["id"] != asked:
            return None
        message = proposal.get("kind") == "message"
        if is_clear_no(text):
            self.reject(asked)
            if message:
                return "The user turned down the message. It was not sent."
            return "The user turned down the proposed agent. It was not started."
        if self._config.approve_by_voice and heard_all and is_clear_yes(text):
            if message:
                self._say("Sending it.")  # takes a few seconds
            result = self.approve(asked)
            if message and result["state"] == "started":
                return (f"The user approved, and the app put the message in the inbox of {result['target']}. "
                        "The app will tell you both when it answers.")
            if message:
                return f"The user approved, but there was a problem: {result['error']}"
            if result["state"] == "started":
                return (f"The user approved, and the app started the agent in {result['project']}. "
                        f"Its id is {result['agent_id']}, for agent_details.")
            return f"The user approved, but the agent could not be started: {result['error']}"
        if message:
            return "The message was not sent. If the user still wants it, propose it again."
        return "The proposed agent was not started. If the user still wants it, propose it again."

    def approve(self, proposal_id: str) -> dict:
        with self._lock:
            waiting = agents.pending()
            if not waiting or waiting["id"] != proposal_id:
                raise ValueError("That proposal is no longer waiting for an answer.")
            self._emit("proposal", proposal={**waiting, "state": "starting"})
            result = agents.launch(self._config, proposal_id)
        log.info("proposal %s: %s", proposal_id, result["state"])
        self._emit("proposal", proposal=result)
        self._carried_out(result)
        return result

    def reject(self, proposal_id: str) -> None:
        self._emit("proposal", proposal=agents.set_state(proposal_id, "rejected"))


class Engine(Hooks):
    def __init__(self, send) -> None:
        self._send_line = send
        self.config = Config.load()
        self.approvals = Approvals(self.config, self.emit, self._say, self._record)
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
        self._events: deque[dict] = deque(maxlen=EVENTS_KEPT)  # newest last
        self._to_say: list[dict] = []
        self._statuses: dict[str, str] = {}
        self._replied: dict[str, float] = {}  # session: when its reply was reported

    def emit(self, kind: str, **fields) -> None:
        self._send_line(json.dumps({"type": kind, **fields}, ensure_ascii=False))

    def error(self, message: str, fatal: bool = False) -> None:
        self.emit("error", message=message, fatal=fatal)

    # --- start-up and background work ---

    def run(self) -> None:
        for target in (self._load, self._watch_status, self._watch_agents, self._watch_sessions, self._speak_alerts):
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

    # --- news about other sessions ---

    def _event(self, kind: str, title: str, text: str = "", when: str | None = None, new: bool = True) -> None:
        """Something the app did or noticed. Listed in the window, and part of the call if there is one."""
        event = {"id": uuid.uuid4().hex, "kind": kind, "title": title, "text": text,
                 "time": when or datetime.now().astimezone().isoformat(timespec="seconds")}
        self._events.append(event)
        if new:
            self.emit("event", event=event)
            self.message({**event, "role": "notice", "final": True, "interrupted": False})

    def _record(self, proposal: dict) -> None:
        """Shows what was done because the user asked for it."""
        ok = proposal["state"] == "started"
        if proposal.get("kind") == "message":
            where = f"{proposal['target']} in {proposal['project']}"
            title = f"Claude Voice sent your message to {where}" if ok else f"Your message to {where} had a problem"
        else:
            title = f"Agent {'started' if ok else 'did not start'} in {proposal['project']}"
        self._event("sent" if ok else "failed", title, proposal["task"] if ok else proposal["error"] or "")

    def _watch_sessions(self) -> None:
        for p in agents.sent_messages(self.config)[-EVENTS_KEPT // 2:]:
            where = f"{p['target']} in {p['project']}"
            self._event("sent", f"Claude Voice sent your message to {where}", p["task"],
                        p.get("sent_at") or p["created_at"], new=False)
            if p.get("reply"):
                self._event("reply", f"{where} replied", p["reply"], p["replied_at"], new=False)
        self._events = deque(sorted(self._events, key=lambda e: datetime.fromisoformat(e["time"])), EVENTS_KEPT)
        self.send_events()
        watcher = Watcher()
        while not self._closing:
            try:
                self._look_for_news(watcher)
            except Exception as error:
                log.warning("could not check the sessions: %s", error)
            time.sleep(4 if watcher.unsure else self.config.refresh_seconds)

    def _look_for_news(self, watcher: Watcher) -> None:
        for p in agents.check_replies(self.config):
            self._replied[p["session"]] = time.monotonic()
            self._event("reply", f"{p['target']} in {p['project']} replied", p["reply"])
            name = spoken_name({"name": p["target"], "project": p["project"]})
            self._announce(f"{name} replied.", f"{name} has answered the message the user sent it. Call read_reply to "
                           "read the answer, then tell the user what it says in one or two short sentences.", True)
        items = agents.watch_list(self.config)
        self._statuses = {a["id"]: a["status"] for a in items}
        for kind, agent in watcher.step(items, time.monotonic(), self.config.alert_after_seconds):
            if kind == "finished" and agent["_since"] <= self._replied.get(agent["_session"], -1):
                continue  # its reply was the news
            self._report(kind, agent)

    def _report(self, kind: str, agent: dict) -> None:
        name, shown = spoken_name(agent), f"{agent['name']} in {agent['project']}"
        if kind == "blocked":
            lines = agents.waiting_lines(agent, agents.waiting_info(self.config, agent))
            self._event(kind, f"{shown} needs you", "\n".join(lines))
            self._announce(f"{name} needs you. {spoken_question(lines[0])}",
                           f"The app told the user that {name} is waiting for them; agent_details has the question.",
                           agent_id=agent["id"])
            return
        latest = agents.agent_digest(self.config, agent).get("latest") or ""
        self._event(kind, f"{shown} {'finished' if kind == 'finished' else 'stopped with a problem'}", latest)
        said = f"{name} {'has finished' if kind == 'finished' else 'stopped with a problem'}."
        if agents.started_here(agent):
            self._announce(said, f"{said} The user started it from this app. Call agent_details for {agent['id']}, then "
                           "tell the user the result in one or two short sentences.", True)
        else:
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
                    if not self.approvals.asking and conversation.speak_up(item["text"], item["note"], item["carry_on"]):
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
        self.emit("events", items=list(self._events))

    # --- hooks from the conversation ---

    def _say(self, text: str) -> None:
        if conversation := self.conversation:
            conversation.say(text)

    def message(self, message: dict) -> None:
        if call := self.call:
            message["call_id"] = call.id
            call.put(message)
            self.emit("message", message=message)

    def activity(self, tool_id: str, name: str, state: str) -> None:
        tool = name.rsplit("__", 1)[-1]
        self.emit("activity", id=tool_id, label=TOOL_LABELS.get(tool, "Looking something up"), state=state)
        if tool in ("propose_agent", "propose_message") and state == "done":
            self.approvals.proposed()
        elif tool == "change_call_settings" and state == "done":
            self.config.update(asdict(Config.load()))  # before the next sentence is spoken
            self.send_settings()

    def before_send(self, text: str, heard_all: bool) -> str | None:
        note = self.approvals.answer(text, heard_all)
        self._refresh.set()
        return note

    def after_reply(self) -> str | None:
        return self.approvals.question()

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
        self.approvals.show()
        if self.call:
            self.emit("call", id=self.call.id, started_at=self.call.started_at, messages=self.call.messages)
        self._refresh.set()

    def do_start_call(self) -> None:
        from .brain import Brain
        from .player import Player
        from .turns import FRAME, SAMPLE_RATE, TurnDetector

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
        while (frame := frames.get()) is not None:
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

    def do_approve(self, id: str) -> None:
        self.approvals.approve(id)
        self._refresh.set()

    def do_reject(self, id: str) -> None:
        self.approvals.reject(id)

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
    options = [{"value": None, "label": "Windows default"}] + [{"value": n, "label": n} for n in dict.fromkeys(names)]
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
    for noisy in ("faster_whisper", "phonemizer"):
        logging.getLogger(noisy).setLevel(logging.ERROR)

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
