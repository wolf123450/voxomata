"""Live check of a whole session by voice: start it, hear its question, answer, hear the result. Then a web search.

Runs the real engine, speech models, Claude and a real background session, but no microphone or speakers: another
synthetic voice plays the user. Not part of pytest: it uses your Claude plan. The session only runs `git status`.
Run: uv run python -m tests.live_round_trip [project]
"""
import json
import logging
import os
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

import numpy as np

PROJECT = sys.argv[1] if len(sys.argv) > 1 else "LocalAssistanctConnector"
settings = Path(tempfile.mkdtemp()) / "config.json"
settings.write_text(json.dumps({"session_model": "claude-haiku-5-5"}), encoding="utf-8")
os.environ["BRIDGE_CONFIG_FILE"] = str(settings)  # for the tools, which run in their own process

pending: list[np.ndarray] = []  # what the user says, in microphone frames


class FakeStream:
    """A sound card that runs in real time without touching the real one."""

    def __init__(self, samplerate, callback, blocksize=1024, **_):
        self._rate, self._callback, self._size, self._open = samplerate, callback, blocksize, True

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        due = time.perf_counter()
        while self._open:
            self._step()
            due += self._size / self._rate
            time.sleep(max(0, due - time.perf_counter()))

    def close(self):
        self._open = False


class Speaker(FakeStream):
    def _step(self):
        self._callback(np.empty((self._size, 1), np.float32), self._size, None, None)


class Microphone(FakeStream):
    def _step(self):
        frame = pending.pop(0) if pending else np.zeros(self._size, np.float32)
        noise = np.random.normal(0, 0.0005, self._size).astype(np.float32)
        self._callback((frame + noise)[:, None], self._size, None, None)


sys.modules["sounddevice"] = types.SimpleNamespace(OutputStream=Speaker, InputStream=Microphone)

import voice.engine  # noqa: E402
from bridge import records  # noqa: E402
from voice.config import Config  # noqa: E402
from voice.engine import Engine  # noqa: E402
from voice.turns import FRAME, SAMPLE_RATE  # noqa: E402

voice.engine.device_options = lambda *_: []
logging.basicConfig(level=logging.WARNING, stream=sys.stdout)
started = time.monotonic()
messages: dict[str, dict] = {}
fatal: list[str] = []
used: set[str] = set()  # what Claude did, as the window shows it


def on_event(line: str) -> None:
    event = json.loads(line)
    if event["type"] == "message":
        message = event["message"]
        if message["final"] and messages.get(message["id"]) != message:
            print(f"{time.monotonic() - started:6.1f}s  {message['role']:9} "
                  f"{' | '.join(t for t in (message.get('title'), message['text']) if t)}", flush=True)
        messages[message["id"]] = message
    elif event["type"] == "activity":
        used.add(event["label"])
    elif event["type"] == "error":
        fatal.append(event["message"])


engine = Engine(on_event)
engine.config = Config.load(settings)
before = {r["id"] for r in records.every()}


def new_records(kind: str) -> list[dict]:
    return [r for r in records.every() if r["id"] not in before and r["kind"] == kind and r["state"] != "starting"]


def wait(what: str, condition, timeout: float):
    end = time.monotonic() + timeout
    while not (result := condition()):
        if fatal or time.monotonic() > end:
            raise SystemExit(f"no {what}: {fatal or 'timed out'}")
        time.sleep(0.1)
    return result


def quiet() -> bool:
    return not pending and engine.conversation.status == "listening"


def say(text: str) -> None:
    wait("silence", quiet, 60)
    audio, rate = engine._synthesize._kokoro.create(text, voice="am_michael")
    count = int(len(audio) * SAMPLE_RATE / rate)
    audio = np.interp(np.linspace(0, len(audio) - 1, count), np.arange(len(audio)), audio).astype(np.float32)
    audio = np.pad(audio, (0, -len(audio) % FRAME))
    pending.extend(audio.reshape(-1, FRAME))


def update(kind: str) -> dict | None:
    return next((m for m in messages.values() if m["role"] == "notice" and m["kind"] == kind), None)


def spoken_after(notice: dict) -> bool:
    """Claude has said something about this update."""
    order = list(messages.values())
    return quiet() and any(m["role"] == "assistant" and m["final"] for m in order[order.index(notice) + 1:])


engine.run()
wait("speech models", lambda: engine._ready, 120)
engine.do_start_call()
time.sleep(6)

say(f"Start a session in {PROJECT}. Have it run git status, then ask me whether I like tea or coffee, and tell me what I chose. "
    "It should not change anything.")
(start,) = wait("session", lambda: new_records("start"), 90)
assert start["state"] == "started", start["error"]
question = wait("question", lambda: update("blocked"), 180)
wait("spoken question", lambda: spoken_after(question), 60)
say("Coffee, please.")
(answer,) = wait("answer", lambda: new_records("message"), 90)
assert (answer["state"], answer.get("via"), answer["agent_id"]) == ("started", "resume", start["agent_id"]), answer
result = wait("result", lambda: update("finished"), 180)
wait("spoken result", lambda: spoken_after(result), 60)
assert "coffee" in result["text"].lower(), result["text"]
assert len([m for m in messages.values() if m["role"] == "notice"]) == 4, "something was reported twice"
heard = len(messages)
say("Search the web. What is the newest stable version of Python?")
wait("web search", lambda: "Searching the web" in used, 60)
wait("search answer", lambda: quiet() and len(messages) > heard + 1 and list(messages.values())[-1]["final"], 90)
engine.close()
print(f"\nPassed. The task as sent: {start['text']!r}\nThe answer as sent: {answer['text']!r}\nSession: {start['session']}", flush=True)
os._exit(0)
