"""What differs between Windows and macOS, in one place. Import the module, not the names, so tests can change SYSTEM."""
import sys
from pathlib import Path

SYSTEM = sys.platform


def is_mac() -> bool:
    return SYSTEM == "darwin"


def screenshots() -> bool:
    """Can this app take pictures of the screen here? bridge/screen.py is written for Windows only."""
    return SYSTEM == "win32"


def desktop_app() -> bool:
    """Can a session move to the Claude desktop app? `claude --desktop` needs a terminal, and only the hidden console that
    Windows offers for that has been tried."""
    return SYSTEM == "win32"


def name() -> str:
    return {"win32": "Windows", "darwin": "macOS"}.get(SYSTEM, "system")


def computer() -> str:
    return "Mac" if is_mac() else "PC"


def default_project_roots() -> list[str]:
    return ["D:\\Projects"] if SYSTEM == "win32" else [str(Path.home() / "Projects")]
