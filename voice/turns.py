"""Decides when the user starts talking and when they have finished a thought."""
from collections import deque
from dataclasses import dataclass
from typing import Callable

import numpy as np

from .config import Config

SAMPLE_RATE = 16000
FRAME = 512  # samples per frame, fixed by the Silero model (32 ms)
FRAME_SECONDS = FRAME / SAMPLE_RATE

CONTINUE_MARGIN = 0.15  # once speaking, quieter speech still counts
START_FRAMES = 3        # about 0.1 s of speech starts a turn
PREROLL_SECONDS = 0.5   # audio kept from before the start, so the first word is not clipped
MAX_TURN_SECONDS = 180
RECHECK_SECONDS = 0.25

STARTED = "started"


@dataclass
class Turn:
    audio: np.ndarray
    pause: float            # seconds of silence before the turn was closed
    sounded_finished: bool  # False if we gave up waiting


class TurnDetector:
    """Feed it one frame at a time. Returns STARTED, a finished Turn, or None.

    Settings are read on every frame, so changes in the app apply at once.
    """

    def __init__(self, finished_probability: Callable[[np.ndarray], float], config: Config):
        self.finished_probability = finished_probability
        self.config = config
        self.reset()

    def reset(self) -> None:
        self.in_speech = False
        self._before: deque[np.ndarray] = deque()
        self._frames: list[np.ndarray] = []
        self._run = 0
        self._silent = 0
        self._next_check = 0.0

    def feed(self, frame: np.ndarray, prob: float, assistant_speaking: bool = False):
        config = self.config
        if not self.in_speech:
            needed = START_FRAMES
            if assistant_speaking:
                needed = max(needed, round(config.interrupt_seconds / FRAME_SECONDS))
            self._before.append(frame)
            while len(self._before) > needed + PREROLL_SECONDS / FRAME_SECONDS:
                self._before.popleft()
            self._run = self._run + 1 if prob >= config.speech_threshold else 0
            if self._run < needed:
                return None
            self.in_speech = True
            self._frames = list(self._before)
            return STARTED

        self._frames.append(frame)
        if prob >= config.speech_threshold - CONTINUE_MARGIN:
            self._silent = 0
            self._next_check = 0.0
        else:
            self._silent += 1

        quiet = self._silent * FRAME_SECONDS
        longest = max(config.max_pause_seconds, config.pause_seconds)
        gave_up = quiet >= longest or len(self._frames) * FRAME_SECONDS >= MAX_TURN_SECONDS
        finished = False
        if not gave_up and quiet >= max(config.pause_seconds, self._next_check):
            self._next_check = quiet + RECHECK_SECONDS
            # The longer the silence, the less sure the model has to be. A thought that sounds almost
            # finished gets a short extra wait, and only a clear "and then..." gets the full one.
            waited = (quiet - config.pause_seconds) / max(longest - config.pause_seconds, 0.01)
            needed = config.finished_threshold * (1 - waited)
            finished = self.finished_probability(np.concatenate(self._frames)) > needed
        if not finished and not gave_up:
            return None
        turn = Turn(np.concatenate(self._frames), quiet, finished)
        self.reset()
        return turn
