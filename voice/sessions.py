"""The session that is open in the window: what it says, live, and the words that the user types to it."""
import logging
import queue
import threading

from bridge import actions, agents, records, transcripts
from bridge.common import BridgeError
from bridge.session_view import SessionView

log = logging.getLogger("voice.sessions")
LOOK_SECONDS = 1.0


class SessionViewer:
    """Commands only queue work, because finding a session and reading its transcript can take seconds."""

    def __init__(self, emit, config, sent=lambda: None) -> None:
        self._emit, self._config, self._sent = emit, config, sent
        self._commands: queue.Queue = queue.Queue()
        self._id: str | None = None
        self._session: str | None = None
        self._view: SessionView | None = None  # None until the session has written something
        self._broken = False
        self._sending: set[str] = set()
        self._lock = threading.Lock()

    def open(self, ident: str) -> None:
        self._commands.put(("open", ident))

    def close(self) -> None:
        self._commands.put(("close", None))

    def older(self, ident: str) -> None:
        self._commands.put(("older", ident))

    def send(self, ident: str, text: str) -> None:
        with self._lock:
            if ident in self._sending:
                raise ValueError("Your last message to that session is still on its way.")
            self._sending.add(ident)
        threading.Thread(target=self._send, args=(ident, text), daemon=True).start()

    def _send(self, ident: str, text: str) -> None:
        problem = None
        try:
            agents.by_id(self._config, ident)  # never let a name that is nearly the same get the words
            actions.send(self._config, ident, text)
        except BridgeError as error:
            problem = str(error)
        except Exception as error:
            log.exception("could not send to a session")
            problem = f"Something went wrong: {error}"
        with self._lock:
            self._sending.discard(ident)
        self._emit("session_sent", id=ident, error=problem)
        self._sent()

    # --- on its own thread ---

    def run(self) -> None:
        while True:
            self.step(LOOK_SECONDS)

    def step(self, wait: float) -> None:
        """Do one command, or look for news if there is none."""
        try:
            command, ident = self._commands.get(timeout=wait if self._id else None)
        except queue.Empty:
            command, ident = "look", self._id
        try:
            if command == "open":
                self._id, self._session, self._view, self._broken = ident, None, None, False
                self._start()
            elif command == "close":
                self._id = self._view = None
            elif ident == self._id and command == "older" and self._view:
                items = self._view.older()
                self._emit("session_items", id=ident, items=items, older=True, more=self._view.more)
            elif command == "look" and not self._broken:
                self._look()
        except Exception as error:
            if not isinstance(error, (BridgeError, OSError)):
                log.exception("could not read a session")
            self._broken = command != "older"  # do not repeat the same problem every second
            self._emit("session_problem", id=ident, error=str(error) if isinstance(error, BridgeError)
                       else "I could not read that session's conversation.")

    def _start(self) -> None:
        self._session = agents.by_id(self._config, self._id)["_session"]
        path = transcripts.find_transcript(self._session)
        self._view = SessionView(path) if path else None
        items = self._view.older() if self._view else []
        self._emit("session", id=self._id, items=items, more=bool(self._view and self._view.more),
                   started_here=self._id in records.followed(), can_send=self._config.allow_messages)

    def _look(self) -> None:
        if self._view is None:
            if self._session is None:
                self._session = agents.by_id(self._config, self._id)["_session"]
            if transcripts.find_transcript(self._session):
                self._start()
            return
        items = self._view.newer()
        if items is None:
            self._start()
        elif items:
            self._emit("session_items", id=self._id, items=items, older=False, more=self._view.more)
