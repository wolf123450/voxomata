"""A fake claude command for tests. Reads FAKE_CLAUDE_DIR. Never touches real sessions."""
import json
import os
import sys
import time

root = os.environ["FAKE_CLAUDE_DIR"]
args = sys.argv[1:]
if args[:2] == ["agents", "--json"]:
    path = os.path.join(root, "agents.txt")
    sys.stdout.write(open(path, encoding="utf-8").read() if os.path.exists(path) else "[]")
elif "--bg" in args:
    with open(os.path.join(root, "calls.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"argv": args, "cwd": os.getcwd()}) + "\n")
    time.sleep(float(os.environ.get("FAKE_CLAUDE_DELAY", "0")))
    if os.environ.get("FAKE_CLAUDE_FAIL"):
        sys.stderr.write("Workspace not trusted.\n")
        sys.exit(1)
    sys.stdout.write("backgrounded · 7c5dcf5d · name\n")
else:
    sys.exit(2)
