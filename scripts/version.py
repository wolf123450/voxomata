"""The version of the app. It is written in six places, and they must agree.

python scripts/version.py          prints it, and fails if the places do not agree
python scripts/version.py 0.2.0    changes it everywhere. Pushing that to main makes a release
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLACES = {  # file -> what comes just before the version of this app
    "app/package.json": r'"version": "',
    "app/package-lock.json": r'"name": "voxomata-app",\s+"version": "',
    "app/src-tauri/Cargo.toml": r'name = "voxomata"\s+version = "',
    "app/src-tauri/Cargo.lock": r'name = "voxomata"\s+version = "',
    "pyproject.toml": r'name = "voice-bridge"\s+version = "',
    "uv.lock": r'name = "voice-bridge"\s+version = "',
}


def pattern(before: str) -> re.Pattern:
    return re.compile(f'({before})([^"]+)(")')


def read(root: Path = ROOT) -> str:
    found = {}
    for name, before in PLACES.items():
        versions = {m[2] for m in pattern(before).finditer((root / name).read_text(encoding="utf-8"))}
        found[name] = " and ".join(sorted(versions)) or "nothing"
    if len(set(found.values())) != 1:
        raise SystemExit("The versions differ:\n" + "\n".join(f"  {name}: {v}" for name, v in found.items()))
    return found["pyproject.toml"]


def write(version: str, root: Path = ROOT) -> None:
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise SystemExit(f"{version!r} is not a version such as 0.2.0")
    for name, before in PLACES.items():
        # bytes, so that the line endings stay as they are
        text = (root / name).read_bytes().decode("utf-8")
        (root / name).write_bytes(pattern(before).sub(rf"\g<1>{version}\g<3>", text).encode("utf-8"))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        write(sys.argv[1])
    print(read())
