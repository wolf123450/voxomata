"""Notices when a session finishes or gets stuck. No sound or window here, so it is easy to test."""
import re

ENDED = ("idle", "done", "failed")


class Watcher:
    """Compares each agent list with the one before. A change counts only when it is seen twice in a row,
    because sessions are often idle for a moment between two steps."""

    def __init__(self) -> None:
        self._seen: dict[str, dict] = {}
        self._first = True

    @property
    def unsure(self) -> bool:
        """True if a change was seen once. Look again soon."""
        return any(s["maybe"] for s in self._seen.values())

    def step(self, agents: list[dict], now: float, min_work: float, always: set[str] = frozenset()) -> list[tuple[str, dict]]:
        """Returns (kind, agent) for each change: blocked, finished or failed. `_since` is when its last work began.
        Work shorter than min_work is left out, except for the sessions in `always`."""
        out = []
        seen = {}
        for agent in agents:
            status = agent["status"]
            old = self._seen.get(agent["id"])
            if old is None:
                # What was already waiting when the app started is old news. The user can ask.
                old = {"status": status if self._first or status in ENDED else "new", "since": now, "maybe": None}
            seen[agent["id"]] = old
            if status in (old["status"], "unknown"):
                old["maybe"] = None
            elif status == "busy":
                old.update(status="busy", since=now, maybe=None)
            elif old["maybe"] != status:
                old.update(maybe=status, ended=now)
            else:
                worked = old["ended"] - old["since"]
                if status == "blocked":
                    out.append(("blocked", {**agent, "_since": old["since"]}))
                elif old["status"] == "busy" and (worked >= min_work or agent["id"] in always):
                    out.append(("failed" if status == "failed" else "finished", {**agent, "_since": old["since"]}))
                old.update(status=status, maybe=None)
        self._seen = seen
        self._first = False
        return out


def spoken_name(agent: dict) -> str:
    """The name and project in plain words. Session names can hold anything, so keep only harmless characters."""
    name = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", "", plain(agent["name"], 80)).strip(" -")
    name = re.sub(r"^Voice: ", "", name)
    project = plain(agent["project"], 60)
    return f"{name} in {project}" if name and name.casefold() != project.casefold() else project


def plain(text: str, limit: int) -> str:
    text = " ".join(re.sub(r"[\[\]{}<>\"\\`*#|]", " ", text).split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def spoken_question(line: str) -> str:
    """Short enough to hear: no links, at most about 30 words."""
    return plain(re.sub(r"\S*https?://\S+", "", line), 180)
