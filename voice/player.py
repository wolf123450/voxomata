"""Queue of spoken sentences that can be paused, resumed or dropped at any moment."""
import threading
from collections import deque

import numpy as np

from .config import Config


class Player:
    def __init__(self, sample_rate: int, config: Config) -> None:
        self._config = config
        self.sample_rate = sample_rate
        self._lock = threading.Lock()
        self._queue: deque[tuple[str, np.ndarray]] = deque()
        self._position = 0
        self._paused = False
        self._heard: list[str] = []

    def add(self, text: str, audio: np.ndarray) -> None:
        with self._lock:
            self._queue.append((text, audio))

    def fill(self, out: np.ndarray) -> None:
        """Called by the sound card: write the next samples into `out` (1-D float32)."""
        out[:] = 0
        with self._lock:
            if self._paused:
                return
            done = 0
            while done < len(out) and self._queue:
                text, audio = self._queue[0]
                part = audio[self._position:self._position + len(out) - done]
                out[done:done + len(part)] = np.clip(part * self._config.volume, -1, 1)
                done += len(part)
                self._position += len(part)
                if self._position >= len(audio):
                    self._heard.append(text)
                    self._queue.popleft()
                    self._position = 0

    @property
    def speaking(self) -> bool:
        with self._lock:
            return bool(self._queue) and not self._paused

    def seconds_left(self) -> float:
        with self._lock:
            return (sum(len(a) for _, a in self._queue) - self._position) / self.sample_rate

    def pause(self) -> None:
        with self._lock:
            self._paused = True

    def resume(self) -> None:
        with self._lock:
            self._paused = False

    def clear(self) -> str:
        """Drop everything. Returns the sentences that were heard in full since the last clear."""
        with self._lock:
            heard = " ".join(self._heard)
            self._heard.clear()
            self._queue.clear()
            self._position = 0
            self._paused = False
            return heard
