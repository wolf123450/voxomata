"""Stands in for the CLI: streams slowly, honours interrupts, and can crash."""
import json
import sys
import threading
import time

interrupted = threading.Event()


def emit(**event):
    print(json.dumps({"session_id": "s1", **event}), flush=True)


def answer(text):
    if text == "crash":
        import os
        os._exit(3)
    if text == "signed out":
        emit(type="result", subtype="success", is_error=True, result="OAuth token has expired. Please run /login")
        return
    if text in ("wrong key", "no network"):  # Claude tries again for minutes before it gives up
        for attempt in range(1, 6):
            emit(type="system", subtype="api_retry", attempt=attempt, error_status=401 if text == "wrong key" else None)
        emit(type="stream_event", event={"delta": {"type": "text_delta", "text": "too late"}})
        return
    if text == "pid":
        import os
        text = str(os.getpid())
    if text == "tool":
        emit(type="stream_event", event={"type": "content_block_start", "content_block": {
            "type": "tool_use", "id": "t1", "name": "mcp__bridge__get_status"}})
        emit(type="user", message={"content": [{"type": "tool_result", "tool_use_id": "t1"}]})
    for word in (["slow "] * 200 if text == "slow" else ["echo ", text]):
        if interrupted.is_set():
            emit(type="result", subtype="error_during_execution", is_error=True)
            return
        emit(type="stream_event", event={"delta": {"type": "text_delta", "text": word}})
        time.sleep(0.01)
    emit(type="result", subtype="success", is_error=False, result="")


for line in sys.stdin:
    message = json.loads(line)
    if message["type"] == "control_request":
        interrupted.set()
    else:
        interrupted.clear()
        threading.Thread(target=answer, args=(message["message"]["content"],), daemon=True).start()
