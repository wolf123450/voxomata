"""Put the built app and everything it needs into one zip file in dist/, for a release.

Build the app first. The app looks for voice/ and pyproject.toml in the folders above it, so it runs from the unpacked
folder. The Python packages and the speech models are too large to include: the setup script in the zip gets them.
"""
import shutil
import subprocess
import sys
from pathlib import Path

from version import ROOT, read

CODE = ["voice", "bridge", "pyproject.toml", "uv.lock", "setup_models.py", "README.md"]
BUILT = ROOT / "app/src-tauri/target/release"


def package() -> Path:
    mac = sys.platform == "darwin"
    name = f"Voxomata-{read()}-{'mac-arm64' if mac else 'windows-x64'}"
    dist = ROOT / "dist"
    folder = dist / "Voxomata"
    if folder.exists():
        shutil.rmtree(folder)
    # Only files that git knows, so that no private file can get into a release.
    tracked = subprocess.run(["git", "ls-files", "-z", "--", *CODE], cwd=ROOT, capture_output=True, check=True, text=True)
    for file in filter(None, tracked.stdout.split("\0")):
        target = folder / file
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / file, target)

    archive = dist / f"{name}.zip"
    archive.unlink(missing_ok=True)
    if mac:
        shutil.copy2(ROOT / "scripts/setup.sh", folder)
        shutil.copytree(BUILT / "bundle/macos/Voxomata.app", folder / "Voxomata.app", symlinks=True)
        # ditto keeps the signature and the permissions of the app
        subprocess.run(["ditto", "-c", "-k", "--keepParent", str(folder), str(archive)], check=True)
    else:
        shutil.copy2(ROOT / "scripts/setup.cmd", folder)
        shutil.copy2(BUILT / "voxomata.exe", folder / "voxomata.exe")
        shutil.make_archive(str(archive.with_suffix("")), "zip", dist, "Voxomata")
    return archive


if __name__ == "__main__":
    print(package())
