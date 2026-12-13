"""Past calls, one JSON file each in data/calls. They stay on this PC."""
import json
import logging
import os
import re
import threading
from datetime import datetime
from pathlib import Path

from .config import ROOT

log = logging.getLogger("voice.history")
CALLS = ROOT / "data" / "calls"
TITLE_LENGTH = 60


class Call:
    """The call in progress. Saved whenever a message is final."""

    def __init__(self, folder: Path = CALLS) -> None:
        now = datetime.now().astimezone()
        self.id = now.strftime("%Y%m%d-%H%M%S-%f")
        self.started_at = now.isoformat(timespec="seconds")
        self._folder = folder
        self._messages: dict[str, dict] = {}
        self._lock = threading.Lock()

    @property
    def messages(self) -> list[dict]:
        with self._lock:
            return list(self._messages.values())

    def put(self, message: dict) -> None:
        with self._lock:
            self._messages[message["id"]] = message
            if not message["final"]:
                return
            self._folder.mkdir(parents=True, exist_ok=True)
            part = self._folder / f"{self.id}.part"
            part.write_text(json.dumps({"id": self.id, "started_at": self.started_at,
                                        "messages": list(self._messages.values())}, ensure_ascii=False, indent=1),
                            encoding="utf-8")
            os.replace(part, self._folder / f"{self.id}.json")


def _path(call_id: str, folder: Path) -> Path:
    if not re.fullmatch(r"[0-9-]+", call_id):
        raise ValueError("That call does not exist.")
    return folder / f"{call_id}.json"


def load_call(call_id: str, folder: Path = CALLS) -> dict:
    path = _path(call_id, folder)
    if not path.exists():
        raise ValueError("That call does not exist.")
    return json.loads(path.read_text(encoding="utf-8"))


def delete_call(call_id: str, folder: Path = CALLS) -> None:
    _path(call_id, folder).unlink(missing_ok=True)


def list_calls(folder: Path = CALLS) -> list[dict]:
    items = []
    for path in sorted(folder.glob("*.json"), reverse=True):
        try:
            call = json.loads(path.read_text(encoding="utf-8"))
            said = [m["text"] for m in call["messages"] if m["role"] == "user"]
            # The first thing said is often "can you hear me?", so prefer the first longer message.
            title = next((t for t in said if len(t) > 30), said[0] if said else "Empty call")
            items.append({"id": call["id"], "started_at": call["started_at"], "message_count": len(call["messages"]),
                          "title": title if len(title) <= TITLE_LENGTH else title[:TITLE_LENGTH - 1].rstrip() + "…"})
        except (ValueError, KeyError, OSError):
            log.warning("skipping unreadable call %s", path.name)
    return items
