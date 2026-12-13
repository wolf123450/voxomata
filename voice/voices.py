"""The Kokoro voices this app can use, with names people can ask for."""
from functools import cache

import numpy as np

from .config import ROOT

VOICES_FILE = ROOT / "models" / "voices-v1.0.bin"
# First letter of a voice -> (espeak language, accent). Japanese and Chinese voices need extra packages.
KINDS = {"a": ("en-us", "American"), "b": ("en-gb", "British"), "e": ("es", "Spanish"), "f": ("fr-fr", "French"),
         "h": ("hi", "Hindi"), "i": ("it", "Italian"), "p": ("pt-br", "Portuguese")}


@cache
def voice_names() -> list[str]:
    with np.load(VOICES_FILE) as voices:
        return sorted(v for v in voices.files if v[0] in KINDS)


def language(voice: str) -> str:
    return KINDS[voice[0]][0]


def label(voice: str) -> str:
    kind, _, name = voice.partition("_")
    return f"{name.capitalize()} ({KINDS[kind[0]][1]}, {'female' if kind[1] == 'f' else 'male'})"


def options() -> list[dict]:
    return [{"value": v, "label": label(v)} for v in voice_names()]
