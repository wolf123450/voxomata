"""The local speech models. No audio leaves this machine."""
import logging
import os
import site
from functools import cache
from pathlib import Path

import numpy as np

from . import voices
from .config import ROOT, Config
from .stretch import faster
from .turns import FRAME, SAMPLE_RATE

log = logging.getLogger("voice.speech")
MODELS = ROOT / "models"
KOKORO_MAX_SPEED = 1.2  # no words were lost up to here; at 1.8 it lost one in ten
MAX_HOTWORDS = 40  # Whisper has little room for these


@cache
def _add_cuda_dlls() -> None:
    """Let CTranslate2 and ONNX Runtime find the CUDA libraries that pip installed in this environment."""
    for packages in site.getsitepackages():
        for folder in Path(packages, "nvidia").glob("*/bin"):
            os.add_dll_directory(str(folder))
            os.environ["PATH"] = f"{folder}{os.pathsep}{os.environ['PATH']}"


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
        _add_cuda_dlls()
        from faster_whisper import WhisperModel
        self._config = config
        self.extra_words: list[str] = []  # project names
        self._model = WhisperModel(str(MODELS / "whisper-turbo"), device="cuda", compute_type="float16")
        self(np.zeros(SAMPLE_RATE, np.float32))  # the first run is slow

    def __call__(self, audio: np.ndarray) -> str:
        segments, _ = self._model.transcribe(
            audio, language=self._config.language, beam_size=5, condition_on_previous_text=False,
            vad_filter=True,  # stops Whisper inventing "Thank you." from silence
            hotwords=", ".join([*self._config.vocabulary, *self.extra_words][:MAX_HOTWORDS]) or None)
        return " ".join(s.text.strip() for s in segments).strip()


class Synthesizer:
    def __init__(self, config: Config) -> None:
        _add_cuda_dlls()
        import onnxruntime as ort
        from kokoro_onnx import Kokoro
        self._config = config
        options = ort.SessionOptions()
        options.log_severity_level = 3  # the model triggers a harmless warning on every sentence
        session = ort.InferenceSession(str(MODELS / "kokoro-v1.0.onnx"), options,
                                       providers=["CUDAExecutionProvider", "CPUExecutionProvider"])
        log.info("speech synthesis runs on %s", session.get_providers()[0])
        self._kokoro = Kokoro.from_session(session, str(MODELS / "voices-v1.0.bin"))
        self.sample_rate = 24000
        self("Ready when you are.")  # the first run is slow

    def __call__(self, text: str) -> np.ndarray:
        speed = self._config.speech_speed
        # Kokoro swallows short words when it talks fast, so let it talk normally and play that faster.
        own_speed = speed if speed <= KOKORO_MAX_SPEED else 1.0
        audio, rate = self._kokoro.create(
            text, voice=self._config.voice, speed=own_speed, lang=voices.language(self._config.voice))
        assert rate == self.sample_rate
        audio = faster(audio.astype(np.float32), rate, speed / own_speed)
        return np.append(audio, np.zeros(int(rate * 0.15), np.float32))
