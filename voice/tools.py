"""MCP tools that let Claude change how it sounds and listens during a call.

Only the voice and conversation settings. Project access and agent permissions are never reachable from here.
The engine reloads the settings file when a change tool finishes.
"""
import logging
import sys

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations

from . import voices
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


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    mcp.run()
