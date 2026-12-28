"""Which speech engine is used, and what surrounds it. No model is loaded here."""
import sys
import threading
import types

import numpy as np
import pytest

from voice import backends, speech
from voice.backends import _repeats, speech_only
from voice.config import Config
from voice.turns import FRAME, SAMPLE_RATE


class FakeVad:
    """Loud frames are speech."""
    resets = 0

    def reset(self):
        self.resets += 1

    def __call__(self, frame):
        assert len(frame) == FRAME
        return float(np.abs(frame).max() > 0.1)


def sound(*parts):
    """(seconds, loudness) pairs."""
    return np.concatenate([np.full(int(s * SAMPLE_RATE), level, np.float32) for s, level in parts])


def test_each_system_has_its_own_engines(monkeypatch):
    monkeypatch.setattr(backends.platforms, "SYSTEM", "win32")
    assert (backends.recognizer_name(), backends.speaker_name()) == ("cuda", "cuda")
    monkeypatch.setattr(backends.platforms, "SYSTEM", "darwin")
    assert (backends.recognizer_name(), backends.speaker_name()) == ("mlx", "cpu")
    monkeypatch.setenv("CLAUDE_VOICE_SPEAKER", "CUDA")
    assert backends.speaker_name() == "cuda"
    monkeypatch.setenv("CLAUDE_VOICE_RECOGNIZER", "tape")
    with pytest.raises(ValueError, match="cuda or mlx"):
        backends.recognizer_name()


def test_another_engine_can_be_plugged_in(monkeypatch, caplog):
    heard = []

    class Server:
        def __init__(self, vad):
            pass

        def recognize(self, audio, language, words):
            heard.append((language, words))
            return "hello"

        def speak(self, text, voice, speed, language):
            return np.zeros(2400, np.float32), 24000

    monkeypatch.setitem(backends.RECOGNIZERS, "server", Server)
    monkeypatch.setitem(backends.SPEAKERS, "server", lambda: Server(None))
    monkeypatch.setenv("CLAUDE_VOICE_RECOGNIZER", "server")
    monkeypatch.setenv("CLAUDE_VOICE_SPEAKER", "server")
    config = Config(vocabulary=["Kestrel"], language="fr")
    transcribe = speech.Transcriber(config)
    transcribe.extra_words = [f"project-{n}" for n in range(60)]
    with caplog.at_level("INFO"):
        assert transcribe(np.zeros(SAMPLE_RATE, np.float32)) == "hello"
        assert len(speech.Synthesizer(config)("Hi")) > 2400  # with the pause at the end
    language, words = heard[-1]
    assert language == "fr" and words[:2] == ["Kestrel", "project-0"] and len(words) == speech.MAX_HOTWORDS
    assert "recognized 1.0s of audio in" in caplog.text and "of speech in" in caplog.text


def test_silence_is_not_given_to_whisper():
    vad = FakeVad()
    assert len(speech_only(sound((3, 0.0)), vad)) == 0 and vad.resets == 1
    assert len(speech_only(np.zeros(0, np.float32), vad)) == 0


def test_speech_keeps_its_edges_and_short_pauses():
    out = speech_only(sound((3, 0.0), (1, 0.5), (1, 0.0), (1, 0.5), (5, 0.0), (0.5, 0.5), (2, 0.0)), FakeVad())
    assert int((out > 0.1).sum()) == int(2.5 * SAMPLE_RATE)  # nothing that was said is lost
    assert 5.0 < len(out) / SAMPLE_RATE < 5.4  # 3 s and 0.5 s with speech, and 0.4 s around each


def test_a_repeated_prompt_is_not_what_the_user_said():
    prompt = "Names: Orchard, Kestrel, Ship Building, ReaderOCR."
    assert _repeats("Orchard, Kestrel, Ship Building.", prompt)
    assert not _repeats("Kestrel.", prompt)
    assert not _repeats("Open Kestrel and Ship Building.", prompt)


@pytest.fixture
def mlx(monkeypatch, tmp_path):
    """A made-up mlx_whisper. Returns its calls."""
    calls = []

    def transcribe(audio, **options):
        calls.append({"thread": threading.get_ident(), "seconds": len(audio) / SAMPLE_RATE, **options})
        return {"segments": [{"text": " Hello "}, {"text": " there."}]}

    monkeypatch.setitem(sys.modules, "mlx_whisper", types.SimpleNamespace(transcribe=transcribe))
    monkeypatch.setattr(backends, "MODELS", tmp_path)
    folder = tmp_path / backends.WHISPER["mlx"]
    folder.mkdir()
    (folder / "config.json").write_text("{}")
    return calls


def test_mlx_uses_one_thread_the_names_and_no_silence(mlx):
    recognizer = backends.MlxWhisper(FakeVad)
    texts = []
    audio = sound((5, 0.0), (1, 0.5), (5, 0.0))
    threads = [threading.Thread(target=lambda: texts.append(recognizer.recognize(audio, "en", ["Kestrel", "Orchard"])))
               for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert texts == ["Hello there."] * 3
    assert len({c["thread"] for c in mlx}) == 1 and mlx[0]["thread"] != threading.get_ident()
    assert mlx[-1]["initial_prompt"] == "Names: Orchard, Kestrel." and mlx[-1]["seconds"] < 2
    assert mlx[-1]["condition_on_previous_text"] is False
    count = len(mlx)
    assert recognizer.recognize(sound((3, 0.0)), "en", []) == "" and len(mlx) == count


def test_a_missing_mlx_model_is_not_looked_up_online(mlx):
    (backends.MODELS / backends.WHISPER["mlx"] / "config.json").unlink()
    with pytest.raises(FileNotFoundError):
        backends.MlxWhisper(FakeVad)
    assert mlx == []
