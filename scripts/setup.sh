#!/bin/bash
# Gets the Python packages and speech models that Voxomata needs. Safe to run again, for example after an update.
set -e
cd "$(dirname "$0")"
export PATH="$PATH:$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin"
if ! command -v uv >/dev/null; then
  echo "Voxomata needs uv. Install it and run this again:"
  echo "https://docs.astral.sh/uv/getting-started/installation/"
  exit 1
fi
echo "Getting the Python packages and speech models. This is about 3 GB the first time."
uv sync --frozen --no-dev "$@"
uv run --frozen --no-dev python setup_models.py
# The app is not notarized by Apple. macOS blocks such an app after a download, and runs it from a temporary folder where
# it cannot find the files beside it. This takes the download mark off this one app.
if [ -d Voxomata.app ]; then
  xattr -dr com.apple.quarantine Voxomata.app 2>/dev/null || true
fi
echo
echo "Ready. Open Voxomata.app in this folder: $PWD"
