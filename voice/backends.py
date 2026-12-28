"""The engines that turn speech into text and text into speech, one class for each kind of hardware.

speech.py picks one by platform. A new one, such as a speech server on another computer, needs only the method of its
protocol and a line in RECOGNIZERS or SPEAKERS. The environment variables CLAUDE_VOICE_RECOGNIZER and CLAUDE_VOICE_SPEAKER
choose another one, for trying things out.
"""
import logging
import os
import re
import site
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from pathlib import Path
from typing import Callable, Protocol

import numpy as np

from . import platforms
from .config import ROOT
from .turns import FRAME, SAMPLE_RATE

log = logging.getLogger("voice.backends")
MODELS = ROOT / "models"
WHISPER = {"cuda": "whisper-turbo", "mlx": "whisper-turbo-mlx"}  # folders in MODELS. setup_models.py fills them


class Recognizer(Protocol):
    def recognize(self, audio: np.ndarray, language: str, words: list[str]) -> str:
        """The text in 16 kHz mono audio, or "" if nobody speaks. words: names that are likely to occur, best first."""


class Speaker(Protocol):
    def speak(self, text: str, voice: str, speed: float, language: str) -> tuple[np.ndarray, int]:
        """Mono float audio and its sample rate."""


@cache
def _add_cuda_dlls() -> None:
    """Let CTranslate2 and ONNX Runtime find the CUDA libraries that pip installed in this environment."""
    for packages in site.getsitepackages():
        for folder in Path(packages, "nvidia").glob("*/bin"):
            os.add_dll_directory(str(folder))
            os.environ["PATH"] = f"{folder}{os.pathsep}{os.environ['PATH']}"


# --- speech to text ---------------------------------------------------------------------------------------------


class CudaWhisper:
    """faster-whisper on an NVIDIA GPU."""

    def __init__(self, vad: Callable[[], Callable]) -> None:
        _add_cuda_dlls()
        from faster_whisper import WhisperModel
        self._model = WhisperModel(str(MODELS / WHISPER["cuda"]), device="cuda", compute_type="float16")
        self.recognize(np.zeros(SAMPLE_RATE, np.float32), "en", [])  # the first run is slow

    def recognize(self, audio: np.ndarray, language: str, words: list[str]) -> str:
        segments, _ = self._model.transcribe(
            audio, language=language, beam_size=5, condition_on_previous_text=False,
            vad_filter=True,  # stops Whisper inventing "Thank you." from silence
            hotwords=", ".join(words) or None)
        return " ".join(s.text.strip() for s in segments).strip()


class MlxWhisper:
    """mlx-whisper on the GPU of an Apple silicon Mac.

    It has no beam search, no hotwords and no voice filter. The words go into the prompt instead, and the filter is
    speech_only(). MLX ties what it computes to one thread, so loading and every run share a thread of their own.
    """

    def __init__(self, vad: Callable[[], Callable]) -> None:
        self._vad = vad()
        self._folder = MODELS / WHISPER["mlx"]
        if not (self._folder / "config.json").is_file():  # the library would look for that name on the internet
            raise FileNotFoundError(f"{self._folder} is missing")
        self._thread = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mlx")
        self._thread.submit(self._run, np.zeros(SAMPLE_RATE, np.float32), "en", None).result()  # loads the model too

    def _run(self, audio: np.ndarray, language: str, prompt: str | None) -> dict:
        import mlx_whisper
        return mlx_whisper.transcribe(audio, path_or_hf_repo=str(self._folder), language=language, initial_prompt=prompt,
                                      condition_on_previous_text=False, verbose=None)

    def recognize(self, audio: np.ndarray, language: str, words: list[str]) -> str:
        audio = speech_only(np.asarray(audio, np.float32), self._vad)
        if not len(audio):
            return ""
        # Whisper keeps only the end of a long prompt, so the most likely names go last.
        prompt = f"Names: {', '.join(reversed(words))}." if words else None
        result = self._thread.submit(self._run, audio, language, prompt).result()
        text = " ".join(s["text"].strip() for s in result["segments"]).strip()
        return "" if prompt and _repeats(text, prompt) else text


def speech_only(audio: np.ndarray, vad: Callable, threshold: float = 0.5, pad: float = 0.4, gap: float = 2.0) -> np.ndarray:
    """The audio without long silence, or nothing if nobody speaks. Whisper invents words such as "Thank you." from silence.

    vad: gives how likely speech is in one FRAME, and has reset(). pad: seconds kept around speech. gap: silence between
    words that is shorter than this many seconds stays."""
    vad.reset()
    padded = np.pad(audio, (0, -len(audio) % FRAME))
    spoken = np.flatnonzero([vad(frame) >= threshold for frame in padded.reshape(-1, FRAME)])
    if not len(spoken):
        return audio[:0]
    breaks = np.flatnonzero(np.diff(spoken) > gap * SAMPLE_RATE / FRAME)
    starts, ends = spoken[np.r_[0, breaks + 1]], spoken[np.r_[breaks, len(spoken) - 1]]
    keep = int(pad * SAMPLE_RATE)
    return np.concatenate([audio[max(0, s * FRAME - keep):(e + 1) * FRAME + keep] for s, e in zip(starts, ends)])


def _repeats(text: str, prompt: str) -> bool:
    """With unclear audio Whisper can write down its prompt. One or two names alone can be what the user said."""
    said, given = (re.findall(r"\w+", t.casefold()) for t in (text, prompt))
    return len(said) >= 4 and f" {' '.join(said)} " in f" {' '.join(given)} "


# --- text to speech ---------------------------------------------------------------------------------------------


class Kokoro:
    """Kokoro 82M through ONNX Runtime. providers: the hardware to use, best first."""

    def __init__(self, *providers: str) -> None:
        if "CUDAExecutionProvider" in providers:
            _add_cuda_dlls()
        import onnxruntime as ort
        from kokoro_onnx import Kokoro as Model
        options = ort.SessionOptions()
        options.log_severity_level = 3  # the model triggers a harmless warning on every sentence
        session = ort.InferenceSession(str(MODELS / "kokoro-v1.0.onnx"), options, providers=list(providers))
        log.info("speech synthesis runs on %s", session.get_providers()[0])
        self._model = Model.from_session(session, str(MODELS / "voices-v1.0.bin"))

    def speak(self, text: str, voice: str, speed: float, language: str) -> tuple[np.ndarray, int]:
        return self._model.create(text, voice=voice, speed=speed, lang=language)


# --- choosing ---------------------------------------------------------------------------------------------------

RECOGNIZERS: dict[str, Callable[..., Recognizer]] = {"cuda": CudaWhisper, "mlx": MlxWhisper}
SPEAKERS: dict[str, Callable[[], Speaker]] = {
    "cuda": lambda: Kokoro("CUDAExecutionProvider", "CPUExecutionProvider"),
    "cpu": lambda: Kokoro("CPUExecutionProvider"),
}


def recognizer_name() -> str:
    return _choose("CLAUDE_VOICE_RECOGNIZER", RECOGNIZERS, "mlx" if platforms.is_mac() else "cuda")


def speaker_name() -> str:
    return _choose("CLAUDE_VOICE_SPEAKER", SPEAKERS, "cpu" if platforms.is_mac() else "cuda")


def _choose(variable: str, known: dict, default: str) -> str:
    name = os.environ.get(variable, "").strip().lower() or default
    if name not in known:
        raise ValueError(f"{variable} is {name!r}, but it can only be {' or '.join(known)}")
    return name
