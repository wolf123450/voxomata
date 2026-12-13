"""Turns streamed model text into sentences that can be spoken."""
import re

_SENTENCE_END = re.compile(r"(?<=[.!?])[\"')\]]*\s+|\n+")
_CLAUSE_END = re.compile(r"(?<=[,;:])\s+")
_SOURCE = re.compile(r"\W*Sources:?\W*|\s*(?:[-*•]|\d+\.)?\s*\[[^\]]+\]\([^)]+\)\s*", re.I)  # a list of links after a web search
FIRST_CLAUSE_CHARS = 25  # shorter pieces than this sound choppy
_BACKCHANNELS = {"mhm", "mm", "mmhmm", "uhhuh", "yeah", "yep", "ok", "okay", "right", "sure", "gotcha", "i see"}


class SentenceSplitter:
    def __init__(self) -> None:
        self._buffer = ""
        self._started = False

    def feed(self, delta: str) -> list[str]:
        self._buffer += delta
        out = []
        while match := _SENTENCE_END.search(self._buffer):
            out.append(self._buffer[:match.end()])
            self._buffer = self._buffer[match.end():]
        if not out and not self._started:
            # Start talking at the first comma instead of waiting for the whole first sentence.
            for match in _CLAUSE_END.finditer(self._buffer):
                if match.start() >= FIRST_CLAUSE_CHARS:
                    out.append(self._buffer[:match.end()])
                    self._buffer = self._buffer[match.end():]
                    break
        self._started = self._started or bool(out)
        return [s for s in map(speakable, out) if s]

    def flush(self) -> list[str]:
        rest, self._buffer = speakable(self._buffer), ""
        return [rest] if rest else []


def speakable(text: str) -> str:
    """Remove the [wait] marker and any markdown that slipped through."""
    text = text.replace("[wait]", "")
    if _SOURCE.fullmatch(text):
        return ""  # still on screen
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"[*`#>]+", "", text).replace("_", " ")
    text = re.sub(r"\s+", " ", text).strip()
    return text if re.search(r"\w", text) else ""


def is_backchannel(text: str) -> bool:
    """True for "mm-hmm" style noises that mean "go on", not "stop"."""
    words = re.sub(r"[^a-z ]", "", text.lower().replace("-", "")).strip()
    return words in _BACKCHANNELS
