"""The list under Updates: what the app did and noticed. Kept on disk until the user clears it."""
import json
import logging
import os
import threading
from pathlib import Path

log = logging.getLogger("voice.updates")
KEPT = 200


class Updates:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._items: list[dict] = []  # newest last
        try:
            items = json.loads(path.read_text(encoding="utf-8"))
            self._items = [e for e in items if isinstance(e, dict) and e.get("id")]
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as error:
            log.warning("could not read the updates: %s", error)

    def items(self) -> list[dict]:
        with self._lock:
            return list(self._items)

    def add(self, event: dict) -> None:
        with self._lock:
            self._items = [*self._items, event][-KEPT:]
            self._save()

    def remove(self, ids: list[str]) -> None:
        with self._lock:
            gone = set(ids)
            self._items = [e for e in self._items if e["id"] not in gone]
            self._save()

    def _save(self) -> None:
        part = self._path.with_suffix(".part")
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            part.write_text(json.dumps(self._items, indent=1, ensure_ascii=False), encoding="utf-8")
            os.replace(part, self._path)
        except OSError as error:
            log.warning("could not save the updates: %s", error)
