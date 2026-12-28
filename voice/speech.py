"""The local speech models. No audio leaves this machine. What differs by hardware is in backends.py."""
import logging
import time

import numpy as np

from . import backends, voices
from .backends import MODELS
from .config import Config
from .stretch import faster
from .turns import FRAME, SAMPLE_RATE

log = logging.getLogger("voice.speech")
KOKORO_MAX_SPEED = 1.2  # no words were lost up to here; at 1.8 it lost one in ten
MAX_HOTWORDS = 40  # Whisper has little room for these


def _cpu_session(name: str):
    import onnxruntime as ort
    options = ort.SessionOptions()
    options.inter_op_num_threads = 1
    options.intra_op_num_threads = 1
    return ort.InferenceSession(str(MODELS / name), options, providers=["CPUExecutionProvider"])


class VoiceActivity:
    """Silero VAD: how likely is it that this 32 ms frame contains speech?"""
    CONTEXT = 64

    def __init__(self) -> None:
        self._session = _cpu_session("silero_vad.onnx")
        self.reset()

    def reset(self) -> None:
        self._state = np.zeros((2, 1, 128), np.float32)
        self._context = np.zeros(self.CONTEXT, np.float32)

    def __call__(self, frame: np.ndarray) -> float:
        assert len(frame) == FRAME
        out, self._state = self._session.run(None, {
            "input": np.concatenate([self._context, frame])[None],
            "state": self._state,
            "sr": np.array(SAMPLE_RATE, np.int64),
        })
        self._context = frame[-self.CONTEXT:]
        return float(out[0, 0])


class EndOfTurn:
    """Smart Turn: did that sound like a finished thought, judged from the voice itself?"""
    SECONDS = 8

    def __init__(self) -> None:
        from transformers import WhisperFeatureExtractor
        self._features = WhisperFeatureExtractor(chunk_length=self.SECONDS)
        self._session = _cpu_session("smart-turn-v3.2-cpu.onnx")

    def __call__(self, audio: np.ndarray) -> float:
        size = self.SECONDS * SAMPLE_RATE
        audio = audio[-size:]
        audio = np.pad(audio, (size - len(audio), 0))  # the model expects padding at the front
        features = self._features(audio, sampling_rate=SAMPLE_RATE, return_tensors="np", padding="max_length",
                                  max_length=size, truncation=True, do_normalize=True).input_features
        return float(self._session.run(None, {"input_features": features.astype(np.float32)})[0][0].item())


class Transcriber:
    def __init__(self, config: Config) -> None:
        self._config = config
        self.extra_words: list[str] = []  # project names
        self.name = backends.recognizer_name()
        started = time.monotonic()
        self._backend = backends.RECOGNIZERS[self.name](VoiceActivity)
        log.info("speech recognition (%s) loaded in %.1fs", self.name, time.monotonic() - started)

    def __call__(self, audio: np.ndarray) -> str:
        started = time.monotonic()
        text = self._backend.recognize(audio, self._config.language,
                                       [*self._config.vocabulary, *self.extra_words][:MAX_HOTWORDS])
        log.info("recognized %.1fs of audio in %.2fs (%s)", len(audio) / SAMPLE_RATE, time.monotonic() - started, self.name)
        return text


class Synthesizer:
    def __init__(self, config: Config) -> None:
        self._config = config
        self.name = backends.speaker_name()
        self.sample_rate = 24000
        started = time.monotonic()
        self.backend = backends.SPEAKERS[self.name]()
        self("Ready when you are.")  # the first run is slow
        log.info("the voice (%s) loaded in %.1fs", self.name, time.monotonic() - started)

    def __call__(self, text: str) -> np.ndarray:
        started = time.monotonic()
        speed = self._config.speech_speed
        # Kokoro swallows short words when it talks fast, so let it talk normally and play that faster.
        own_speed = speed if speed <= KOKORO_MAX_SPEED else 1.0
        audio, rate = self.backend.speak(text, self._config.voice, own_speed, voices.language(self._config.voice))
        assert rate == self.sample_rate
        audio = faster(audio.astype(np.float32), rate, speed / own_speed)
        log.info("made %.1fs of speech in %.2fs (%s)", len(audio) / rate, time.monotonic() - started, self.name)
        return np.append(audio, np.zeros(int(rate * 0.15), np.float32))
