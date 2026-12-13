"""Decides whether a spoken answer approves a proposed agent. Strict on purpose: when in doubt, it is not a yes."""
import re

_YES = ("yes", "yeah", "yep", "yup", "sure", "approved", "definitely", "absolutely",
        "go ahead", "do it", "start it", "send it", "go for it", "please do")
_PADDING = set("please that thats sounds looks good great perfect thanks thank you claude it the agent go ahead for do "
               "start send okay ok alright lets now um uh oh and".split())
_NO = {"no", "nope", "nah", "cancel", "dont", "stop", "never", "reject", "forget"}


def _words(text: str) -> str:
    return " ".join(re.sub(r"[^a-z ]", " ", text.lower().replace("'", "").replace("’", "")).split())


def is_clear_yes(text: str) -> bool:
    """Every word must belong to an approval. "Yes, but the other project" is not one."""
    if "?" in text:
        return False
    words = _words(text)
    rest, found = f" {words} ", False
    for phrase in _YES:
        if f" {phrase} " in rest:
            found = True
            while f" {phrase} " in rest:
                rest = rest.replace(f" {phrase} ", " ")
    return found and all(word in _PADDING for word in rest.split())


def is_clear_no(text: str) -> bool:
    words = _words(text).split()
    return bool(words) and len(words) <= 6 and words[0] in _NO
