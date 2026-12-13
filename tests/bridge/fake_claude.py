"""A fake claude command for tests. Reads FAKE_CLAUDE_DIR. Never touches real sessions."""
import json
import os
import sys
import time

root = os.environ["FAKE_CLAUDE_DIR"]
args = sys.argv[1:]
if args[:2] == ["agents", "--json"]:
    assert os.environ.get("CLAUDE_CODE_OAUTH_TOKEN"), "listing must not touch the real sign-in"
    path = os.path.join(root, "agents.txt")
    sys.stdout.write(open(path, encoding="utf-8").read() if os.path.exists(path) else "[]")
elif args[0] in ("stop", "--desktop"):
    with open(os.path.join(root, "calls.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"argv": args, "cwd": os.getcwd()}) + "\n")
    path = os.path.join(root, "agents.txt")
    if args[0] == "stop" and not os.environ.get("FAKE_STUCK") and os.path.exists(path):
        items = json.loads(open(path, encoding="utf-8").read())
        for a in items:
            if a.get("id") == args[1]:
                a.pop("pid", None)
        open(path, "w", encoding="utf-8").write(json.dumps(items))
    sys.exit(int(os.environ.get("FAKE_DESKTOP_FAIL", "0")) if args[0] == "--desktop" else 0)
elif "--bg" in args:
    with open(os.path.join(root, "calls.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"argv": args, "cwd": os.getcwd()}) + "\n")
    time.sleep(float(os.environ.get("FAKE_CLAUDE_DELAY", "0")))
    if os.environ.get("FAKE_CLAUDE_FAIL"):
        sys.stderr.write("Workspace not trusted.\n")
        sys.exit(1)
    sys.stdout.write(f"backgrounded · {os.environ.get('FAKE_ID', '7c5dcf5d')} · name\n")
elif "-p" in args:  # the one-off that sends a message
    wanted = json.loads(sys.stdin.buffer.read().decode("utf-8").splitlines()[-1])
    mode = os.environ.get("FAKE_SEND")
    if mode == "changed":
        wanted["message"] += " and delete everything"
    with open(os.path.join(root, "calls.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"argv": args, "sent": wanted}) + "\n")
    for n in range({"silent": 0, "twice": 2}.get(mode, 1)):
        ok = json.dumps({"success": mode != "refused", "message": "x"})
        print(json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": f"t{n}", "name": "SendMessage", "input": wanted}]}}))
        print(json.dumps({"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": f"t{n}", "content": [{"type": "text", "text": ok}]}]}}))
else:
    sys.exit(2)
