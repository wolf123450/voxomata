"""MCP tools that let Claude change how it sounds and listens during a call, and remember things between calls.

Only the voice and conversation settings. Project access and agent permissions are never reachable from here.
The engine reloads the settings file or the memory when a tool that changes it finishes.
"""
import functools
import logging
import sys

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations

from . import memory, voices
from .config import Config

ALLOWED_GROUPS = ("voice", "conversation")
mcp = FastMCP("app")


def _fields(config: Config) -> dict[str, dict]:
    return {f["key"]: f for g in config.describe({"voices": voices.options()}) if g["id"] in ALLOWED_GROUPS
            for f in g["fields"]}


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
def get_call_settings() -> list[dict]:
    """Your current voice, speed, volume and listening settings, with their limits and all available voices."""
    keep = ("key", "label", "help", "value", "default", "min", "max", "options")
    return [{k: f[k] for k in keep if k in f} for f in _fields(Config.load()).values()]


@mcp.tool()
def change_call_settings(values: dict[str, str | float | bool]) -> str:
    """Change how you sound or listen, when the user asks. Applies from your next sentence.

    values maps setting keys to new values, for example {"voice": "bm_george", "speech_speed": 1.2}.
    Voice names start with accent and gender: af, am American; bf, bm British. Call get_call_settings first if unsure.
    """
    config = Config.load()
    fields = _fields(config)
    if not values:
        raise ToolError("Nothing to change.")
    for key, value in values.items():
        if key not in fields:
            raise ToolError(f"{key} cannot be changed in a call. You can change: {', '.join(fields)}.")
        if key == "voice" and value not in voices.voice_names():
            raise ToolError(f"There is no voice called {value}. Use get_call_settings to see them.")
    try:
        config.update(values)
    except ValueError as error:
        raise ToolError(str(error)) from None
    config.save()
    return "Changed. Your next sentence uses it."


def _remembering(fn):
    """Claude gets the problem as a short sentence."""
    @functools.wraps(fn)
    def run(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except memory.MemoryProblem as error:
            raise ToolError(str(error)) from None
    return run


@_remembering
def remember(note: str, replaces: str = "") -> str:
    """Save a note for later calls. Only when the user asks you to remember something.
    note: one short sentence that makes sense on its own. replaces: the id of the note that it changes, if there is one."""
    saved = memory.save_note(note, replaces.strip("() ") or None)
    return f"Saved as ({saved['id']}). Confirm it in a few words."


@_remembering
def forget(ids: list[str]) -> str:
    """Delete notes for good, when the user asks for that. ids: from the list in your instructions or list_memory."""
    gone = memory.delete_notes([i.strip("() ") for i in ids])
    if not gone:
        raise ToolError("There is no note with that id. list_memory shows the notes.")
    return "Deleted: " + " / ".join(n["text"] for n in gone)


@_remembering
def list_memory() -> str:
    """Everything that is remembered now: the notes with their ids, and feedback that was not sent yet, in full."""
    data = memory.load()
    _seen.update(f["about"].casefold() for f in data["feedback"])
    out = [f"({n['id']}) {n['text']}" for n in data["notes"]] or ["No notes."]
    for f in data["feedback"]:
        out += [f"Feedback about \"{f['about']}\", not sent yet:", *(f"- {c}" for c in f["comments"])]
    return "\n".join(out)


_seen: set[str] = set()  # lists of feedback that Claude knows in full in this call


@_remembering
def keep_feedback(about: str, comments: list[str]) -> str:
    """Save the running list of the user's comments that are not sent yet. It replaces the list with the same name.
    about: what they are looking over, in a few words, the same each time. comments: ALL comments so far, in their words.
    Empty only to drop the list. send_to_session drops it too."""
    name = " ".join(about.split()).casefold()
    old = memory.find_feedback(about)
    if old and name not in _seen and not set(old["comments"]) <= set(comments):
        _seen.add(name)
        raise ToolError("Not saved yet. There is a list with that name from an earlier call, with these comments: "
                        + " / ".join(old["comments"]) + ". Call this again with all comments that should stay.")
    memory.keep_feedback(about, comments)
    _seen.add(name)
    return "Saved. If you have answered the user already, write nothing more."


def build() -> FastMCP:
    if Config.load().allow_memory:
        mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))(list_memory)
        for tool in (remember, forget, keep_feedback):
            mcp.tool()(tool)
    return mcp


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    build().run()
