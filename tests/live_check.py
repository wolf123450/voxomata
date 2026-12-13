"""Live check with the real models and the real Claude, but no microphone or speakers.

Another synthetic voice plays the user, in real time. Not part of pytest: it uses your Claude plan.
Run: uv run python -m tests.live_check
"""
import logging
import sys
import threading
import time

import numpy as np

from voice.brain import Brain
from voice.config import Config
from voice.conversation import Conversation, Hooks
from voice.player import Player
from voice.speech import EndOfTurn, Synthesizer, Transcriber, VoiceActivity
from voice.turns import FRAME, FRAME_SECONDS, SAMPLE_RATE, TurnDetector

logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(relativeCreated)7d %(message)s")
logging.getLogger("faster_whisper").setLevel(logging.WARNING)

config = Config(allow_agents=False)  # never leaves a proposal behind
synthesize = Synthesizer(config)
player = Player(synthesize.sample_rate, config)


class Log(Hooks):
    def __init__(self):
        self.by_id = {}

    def message(self, message):
        self.by_id[message["id"]] = message

    @property
    def messages(self):
        return [(m["role"], m["text"]) for m in self.by_id.values()]


record = Log()


def brain(listener):
    b = Brain(config, listener)
    b.warm_up()
    return b


call = Conversation(config=config, vad=VoiceActivity(), detector=TurnDetector(EndOfTurn(), config),
                    transcribe=Transcriber(config),
                    synthesize=synthesize, player=player, make_brain=brain, hooks=record)
pending: list[np.ndarray] = []
rng = np.random.default_rng(0)


def clock():
    """Real-time sound card: one mic frame in and one speaker block out every 32 ms."""
    out = np.empty(int(player.sample_rate * FRAME_SECONDS), np.float32)
    due = time.perf_counter()
    while True:
        frame = pending.pop(0) if pending else np.zeros(FRAME, np.float32)
        call.feed(frame + rng.normal(0, 0.0005, FRAME).astype(np.float32))
        player.fill(out)
        due += FRAME_SECONDS
        time.sleep(max(0, due - time.perf_counter()))


def say(*parts):
    """Text is spoken, numbers are seconds of silence."""
    chunks = []
    for part in parts:
        if isinstance(part, str):
            audio, rate = synthesize._kokoro.create(part, voice="am_michael")
            count = int(len(audio) * SAMPLE_RATE / rate)
            chunks.append(np.interp(np.linspace(0, len(audio) - 1, count), np.arange(len(audio)), audio))
        else:
            chunks.append(np.zeros(int(part * SAMPLE_RATE)))
    audio = np.concatenate(chunks).astype(np.float32)
    audio = np.pad(audio, (0, -len(audio) % FRAME))
    print(f"--- user says {parts}")
    pending.extend(audio.reshape(-1, FRAME))


def until(status, timeout=60):
    end = time.monotonic() + timeout
    while call.status != status or pending:
        if time.monotonic() > end:
            raise SystemExit(f"timed out waiting for {status}, status is {call.status}")
        time.sleep(0.02)


threading.Thread(target=clock, daemon=True).start()
time.sleep(5)

say("So I've been thinking about my ship building project, and the, um,", 1.2, "the tests are really slow.")
until("speaking")
until("listening")
say("What do you think usually makes tests slow? Give me a long answer, five sentences.")
until("speaking")
time.sleep(2.5)
say("Hold on a second.")
while call.status != "hearing":
    time.sleep(0.02)
until("listening")
assert record.messages[-1] == ("user", "Hold on a second."), record.messages[-1]  # Claude said nothing
say("Okay. Just find the ten slowest ones. Don't change anything.")
until("speaking")
until("listening")
say("Yes, go ahead.")
until("speaking")
until("listening")
call.close()
print("longest reply:", max(len(t.split()) for who, t in record.messages if who == "assistant"), "words")
print("\n".join(f"{who}: {text}" for who, text in record.messages))
