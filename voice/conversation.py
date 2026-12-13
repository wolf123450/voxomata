"""Joins listening, thinking and talking into one conversation.

When the user speaks over Claude, playback only pauses. What happens next depends on what they said:
nothing (a cough) or "mm-hmm" resumes it, anything else replaces it.
"""
import logging
import queue
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

import numpy as np

from .brain import SIGN_IN, SIGN_IN_BUSY
from .config import Config
from .player import Player
from .text import SentenceSplitter, is_backchannel, speakable
from .turns import STARTED, Turn, TurnDetector

log = logging.getLogger("voice.conversation")

# A short "yeah" this close to the end of a reply is an answer, not a "go on".
ANSWER_WINDOW_SECONDS = 1.5
# With this little left, the reply counts as heard: only the closing "Go ahead?" can be missing.
HEARD_SECONDS = 0.8
ECHO_TAIL_SECONDS = 0.4
QUIET_SECONDS = 4  # of silence before the app speaks up by itself, so it does not answer for the user
WAIT = "[wait]"
STILL_LOOKING_SECONDS = 5  # of silence during lookups
FILLERS = ("Let me check.", "One moment.", "Let me have a look.")


@dataclass
class Prompt:
    """Something from the app that Claude carries on from, instead of something the user said."""
    lead: str  # spoken at once
    note: str


class Hooks:
    """What the engine adds to a conversation. Every method is optional."""

    def message(self, message: dict) -> None:
        """A message was added, or changed (same id)."""

    def activity(self, tool_id: str, name: str, state: str) -> None:
        """Claude is using a tool. state: running, done or failed."""

    def before_send(self, text: str, heard_all: bool) -> str | None:
        """May return a note for Claude. heard_all: the last reply was spoken to the end, or nearly."""

    def after_reply(self) -> str | None:
        """May return something for the app to say after Claude's reply."""


class Conversation:
    def __init__(self, *, config: Config, vad, detector: TurnDetector, transcribe: Callable[[np.ndarray], str],
                 synthesize: Callable[[str], np.ndarray], player: Player, make_brain: Callable,
                 hooks: Hooks | None = None) -> None:
        self._config = config
        self._vad = vad
        self.detector = detector
        self._transcribe = transcribe
        self._synthesize = synthesize
        self._player = player
        self._hooks = hooks or Hooks()
        self._turns: queue.Queue = queue.Queue()
        self._sentences: queue.Queue = queue.Queue()
        self._lock = threading.RLock()
        self._reply_id = 0
        self._replying = False      # Claude is still writing
        self._unspoken = 0          # sentences waiting for, or in, speech synthesis
        self._splitter = SentenceSplitter()
        self._reply: dict | None = None
        self._reply_text = ""
        self._tools: dict[str, str] = {}
        self._last_spoke = 0.0
        self._asked_at = 0.0
        self._first_text = self._first_audio = False
        self._last_heard = 0.0
        self._app_notes: list[str] = []  # what the app said by itself since the user last spoke
        self._closed = False
        self._brain = make_brain(self)
        for target in (self._turn_worker, self._speech_worker):
            threading.Thread(target=target, daemon=True).start()

    # --- listening (audio thread) ---

    def feed(self, frame: np.ndarray) -> None:
        speaking = self._player.speaking
        if speaking:
            self._last_spoke = time.monotonic()
        if not self._config.headphones and time.monotonic() - self._last_spoke < ECHO_TAIL_SECONDS:
            if not self.detector.in_speech:
                return  # on speakers, do not listen to ourselves
        event = self.detector.feed(frame, self._vad(frame), speaking)
        if self.detector.in_speech:
            self._last_heard = time.monotonic()
        if event is STARTED:
            self._player.pause()
        elif event is not None:
            self._turns.put((event, time.monotonic()))

    def send_text(self, text: str) -> None:
        """The user typed instead of speaking."""
        if text.strip():
            self._turns.put((text.strip(), time.monotonic()))

    def stop_speaking(self) -> None:
        with self._lock:
            self._drop_reply()
        self._brain.cancel()

    @property
    def status(self) -> str:
        if self.detector.in_speech:
            return "hearing"
        if self._player.speaking:
            return "speaking"
        if self._replying or self._unspoken or self._turns.unfinished_tasks:
            return "thinking"
        return "listening"

    def say(self, text: str) -> None:
        """Start the reply with something from the app, while it does what the user just approved."""
        self.on_text(self._reply_id, text + "\n")

    def speak_up(self, text: str, note: str, carry_on: bool = False) -> bool:
        """Say something nobody asked for. Returns False if someone is talking or thinking; try again later.

        note: tells Claude about it. With carry_on Claude speaks next, otherwise it gets the note with the
        user's next words.
        """
        with self._lock:
            quiet = time.monotonic() - max(self._last_spoke, self._last_heard) > QUIET_SECONDS
            if self._closed or not quiet or self.status != "listening" or self._player.seconds_left() > 0:
                return False
            if carry_on:
                self._turns.put((Prompt(text, note), time.monotonic()))
                return True
            self._drop_reply()
            self._app_notes.append(note)
            self._first_audio = True  # this is not a reply, so do not time it
            self._queue_sentences([s for s in (speakable(text),) if s])
            return True

    # --- understanding ---

    def _turn_worker(self) -> None:
        while (item := self._turns.get()) is not None:
            try:
                self._handle_turn(*item)
            except Exception as error:
                log.exception("turn failed")
                self._replying = False
                self._player.resume()
                self._add_message("error", str(error))
            finally:
                self._turns.task_done()

    def _handle_turn(self, said: Turn | str | Prompt, ended: float) -> None:
        if isinstance(said, Prompt):
            return self._handle_prompt(said, ended)
        typed = isinstance(said, str)
        text = said if typed else self._transcribe(said.audio)
        left = self._player.seconds_left()
        busy = self._replying or self._unspoken > 0 or left > 0
        written = not self._replying and not self._unspoken
        heard_all = written and left <= HEARD_SECONDS
        if not typed and (not text or (busy and is_backchannel(text)
                                       and not (written and left <= ANSWER_WINDOW_SECONDS))):
            log.info("ignored %r, carrying on", text)
            if not self.detector.in_speech:
                self._player.resume()
            return

        with self._lock:
            heard = self._drop_reply()  # anything still being written or synthesized is now stale
            self._replying = True
            self._first_text = self._first_audio = False
            turn = self._reply_id
        self._add_message("user", text)
        if typed:
            log.info("you typed: %s", text)
        else:
            log.info("you: %s (paused %.2fs, sounded %s, transcribed in %.2fs)", text, said.pause,
                     "finished" if said.sounded_finished else "unfinished", time.monotonic() - ended)
        if self.detector.in_speech:
            self._player.pause()  # they have already started talking again

        self._asked_at = ended
        notes, self._app_notes = self._app_notes, []
        if notes:
            notes = [f"While you were quiet: {' '.join(notes)}"]  # the last thing spoken was not your reply
        elif not heard_all:
            part = f'they heard only: "{heard}"' if heard else "they heard none of it"
            notes.append(f"The user spoke before your last reply finished; {part}.")
        if note := self._hooks.before_send(text, heard_all):
            notes.append(note)
        self._brain.ask(f"[{' '.join(notes)}] {text}" if notes else text, turn)

    def _handle_prompt(self, prompt: Prompt, started: float) -> None:
        with self._lock:
            self._drop_reply()
            self._replying = True
            self._first_text = self._first_audio = False
            turn = self._reply_id
        self._asked_at = started
        self.on_text(turn, prompt.lead + "\n")
        notes, self._app_notes = [*self._app_notes, prompt.note], []
        self._brain.ask(f"[{' '.join(notes)}]", turn)

    def _drop_reply(self) -> str:
        """Make the current reply stale and silent. Returns what was heard of it. Needs the lock."""
        unfinished = self._replying or self._unspoken > 0 or self._player.seconds_left() > HEARD_SECONDS
        if self._reply and unfinished:
            self._reply.update(interrupted=True, final=True)
            self._hooks.message(dict(self._reply))
        for tool_id, name in self._tools.items():
            self._hooks.activity(tool_id, name, "failed")
        self._tools.clear()
        self._reply = None
        self._reply_id += 1
        self._unspoken = 0
        self._replying = False
        self._splitter = SentenceSplitter()
        self._reply_text = ""
        return self._player.clear()

    def _add_message(self, role: str, text: str, final: bool = True) -> dict:
        message = {"id": uuid.uuid4().hex, "role": role, "text": text, "final": final, "interrupted": False,
                   "time": datetime.now().astimezone().isoformat(timespec="milliseconds")}
        self._hooks.message(dict(message))
        return message

    # --- talking (called by the brain's reader thread) ---

    def on_text(self, turn: int, delta: str) -> None:
        with self._lock:
            if turn != self._reply_id:
                return
            if not self._first_text and delta.strip():
                self._first_text = True
                log.info("first text %.2fs after the turn ended", time.monotonic() - self._asked_at)
            self._reply_text += delta
            self._show_reply()
            self._queue_sentences(self._splitter.feed(delta))

    def on_tool(self, turn: int, tool_id: str, name: str) -> None:
        with self._lock:
            if turn == self._reply_id:
                if not self._reply_text.strip():
                    # Tools take seconds. Say something now instead of leaving the user in silence.
                    self.on_text(turn, FILLERS[turn % len(FILLERS)] + "\n")
                elif (self._first_audio and not self._unspoken and not self._player.speaking
                      and time.monotonic() - self._last_spoke > STILL_LOOKING_SECONDS):
                    self._last_spoke = time.monotonic()
                    self._queue_sentences(["Still looking."])
                self._tools[tool_id] = name
                self._hooks.activity(tool_id, name, "running")

    def on_tool_result(self, turn: int, tool_id: str, failed: bool) -> None:
        with self._lock:
            if turn == self._reply_id and (name := self._tools.pop(tool_id, None)):
                log.info("tool %s %s", name, "failed" if failed else "done")
                self._hooks.activity(tool_id, name, "failed" if failed else "done")

    def on_done(self, turn: int) -> None:
        with self._lock:
            if turn != self._reply_id or not turn:
                return
            self._queue_sentences(self._splitter.flush())
            if extra := self._hooks.after_reply():
                self._reply_text += f" {extra}"
                splitter = SentenceSplitter()
                self._queue_sentences(splitter.feed(extra) + splitter.flush())
            self._replying = False
            self._show_reply(final=True)
            log.info("claude: %s", " ".join(self._reply_text.split()))

    def on_error(self, turn: int, message: str) -> None:
        with self._lock:
            if turn != self._reply_id:
                return
            self._replying = False
            self._show_reply(final=True)
            self._queue_sentences([{SIGN_IN: "Claude needs you to sign in again. The steps are on screen.",
                                    SIGN_IN_BUSY: "Claude is renewing its sign-in. Try again in a minute."}.get(
                message, "Sorry, something went wrong with Claude. The details are on screen.")])
        self._add_message("error", message)

    def _show_reply(self, final: bool = False) -> None:
        text = " ".join(self._reply_text.split())
        if WAIT.startswith(text):
            return  # empty, or possibly the start of a [wait]
        text = text.replace(WAIT, "").strip()
        if not text:
            return
        if self._reply is None:
            self._reply = self._add_message("assistant", text, final)
        elif (text, final) != (self._reply["text"], self._reply["final"]):
            self._reply.update(text=text, final=final)
            self._hooks.message(dict(self._reply))

    def _queue_sentences(self, sentences: list[str]) -> None:
        for sentence in sentences:
            self._unspoken += 1
            self._sentences.put((self._reply_id, sentence))

    def _speech_worker(self) -> None:
        while (item := self._sentences.get()) is not None:
            reply_id, sentence = item
            if reply_id != self._reply_id:
                continue
            try:
                audio = self._synthesize(sentence)
            except Exception as error:
                log.exception("speech synthesis failed for %r", sentence)
                self._add_message("error", f"Could not speak: {error}")
                audio = None
            with self._lock:
                if reply_id != self._reply_id:
                    continue
                self._unspoken -= 1
                if audio is None:
                    continue
                self._player.add(sentence, audio)
                if not self._first_audio:
                    self._first_audio = True
                    log.info("first audio %.2fs after the turn ended", time.monotonic() - self._asked_at)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        with self._lock:
            self._drop_reply()
        self._turns.put(None)
        self._sentences.put(None)
        self._brain.close()
