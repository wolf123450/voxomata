"""What the app offers on a Mac, checked on any system."""
import json
import os
import plistlib
import queue
import subprocess
import sys
import tomllib
from pathlib import Path

import numpy as np
import pytest

from bridge import actions, common, screen
from bridge.common import BridgeError
from voice import engine
from voice.brain import system_prompt
from voice.config import Config
from voice.turns import FRAME

ROOT = Path(__file__).resolve().parents[2]
TAURI = ROOT / "app" / "src-tauri"


def fields(config):
    return {f["key"]: f for g in config.describe() for f in g["fields"]}


def test_settings_that_do_nothing_on_a_mac_are_not_shown(mac):
    shown = fields(Config())
    assert not {"allow_screenshots", "private_windows", "start_in"} & set(shown) and "session_model" in shown
    assert "screen" not in [g["id"] for g in Config().describe()]
    json.dumps(Config().describe())


def test_windows_still_shows_them(monkeypatch):
    monkeypatch.setattr(common.platforms, "SYSTEM", "win32")
    assert {"allow_screenshots", "private_windows", "start_in"} <= set(fields(Config()))
    assert "take a screenshot" in system_prompt(Config()) and "terminal or desktop app" in system_prompt(Config())


def test_claude_is_not_told_about_the_screen_or_the_desktop_app(mac):
    prompt = system_prompt(Config())
    assert "screenshot" not in prompt and "terminal or desktop app" not in prompt


def test_nothing_that_needs_windows_is_done(mac, box):
    box.project("alpha", "a.txt")
    config = common.load_config()
    with pytest.raises(BridgeError, match="this Mac"):
        screen.take(config)
    with pytest.raises(BridgeError, match="this Mac"):
        actions.start(config, "alpha", "Look at this", screenshot="window")
    with pytest.raises(BridgeError, match="desktop app"):
        actions.start(config, "alpha", "Do it", app="desktop")
    with pytest.raises(BridgeError, match="desktop app"):
        actions.open_in_desktop(config, "alpha")
    assert box.calls() == []
    config.start_in = "desktop"  # from a settings file that came from a PC
    assert actions.start(config, "alpha", "Do it")["desktop"] is False


SERVER = """
import asyncio, json, sys
import mcp.server.fastmcp  # needs the real system
sys.modules["PIL"] = sys.modules["ctypes.wintypes"] = None  # as on a Mac: importing them fails
sys.platform = "darwin"
from bridge import server
tools = asyncio.run(server.build().list_tools())
print(json.dumps({t.name: [sorted(t.inputSchema["properties"]), t.description] for t in tools}))
"""


def test_the_tools_import_and_offer_only_what_works(box):
    env = {**os.environ, **box.env(), "PYTHONPATH": str(ROOT)}
    done = subprocess.run([sys.executable, "-c", SERVER], capture_output=True, text=True, env=env, timeout=60, cwd=ROOT)
    assert done.returncode == 0, done.stderr
    tools = json.loads(done.stdout)
    assert not {"take_screenshot", "list_windows", "open_in_desktop"} & set(tools)
    assert tools["start_session"][0] == ["name", "project", "task"]
    assert tools["send_to_session"][0] == ["agent", "feedback", "words"]
    for name in ("start_session", "send_to_session"):
        assert "screenshot" not in tools[name][1] and "desktop" not in tools[name][1]
    assert "keep_feedback" in tools["send_to_session"][1]  # the other arguments are still explained


def test_other_capitals_do_not_open_a_hidden_folder(mac, tmp_path):
    assert common.inside_any(tmp_path / "SECRET" / "x", [str(tmp_path / "Secret")])
    assert common.key(tmp_path / "Cafe\u0301") == common.key(tmp_path / "Caf\u00e9")


def test_a_microphone_that_is_not_allowed_is_reported_once(mac):
    class Listening:
        config, _level = Config(), 0.0
        errors = []
        error = errors.append

    class Conversation:
        def feed(self, frame):
            pass

    frames = queue.Queue()
    for _ in range(int(engine.SILENT_SECONDS * 16000 / FRAME * 3)):
        frames.put(np.zeros(FRAME, np.float32))
    frames.put(None)
    engine.Engine._listen(Listening, Conversation(), frames)
    assert Listening.errors == [engine.NO_MICROPHONE]

    Listening.errors.clear()
    frames.put(np.full(FRAME, 1e-5, np.float32))  # a quiet room is never exactly zero
    for _ in range(500):
        frames.put(np.zeros(FRAME, np.float32))
    frames.put(None)
    engine.Engine._listen(Listening, Conversation(), frames)
    assert Listening.errors == []


def test_the_default_device_is_named_after_the_system(mac, monkeypatch):
    monkeypatch.setattr(engine, "_devices", lambda direction: [(0, "MacBook Pro Microphone")])
    assert [o["label"] for o in engine.device_options("input", None)] == ["macOS default", "MacBook Pro Microphone"]


def test_the_mac_app_may_ask_for_the_microphone():
    info = plistlib.loads((TAURI / "Info.plist").read_bytes())
    rights = plistlib.loads((TAURI / "Entitlements.plist").read_bytes())
    assert info["NSMicrophoneUsageDescription"] and rights["com.apple.security.device.audio-input"] is True
    mac, all_systems = (json.loads((TAURI / f).read_text(encoding="utf-8")) for f in ("tauri.macos.conf.json", "tauri.conf.json"))
    assert (TAURI / mac["bundle"]["macOS"]["entitlements"]).is_file()
    # The Mac file replaces the whole list of windows, so what is not about the title bar must stay the same.
    [here], [there] = mac["app"]["windows"], all_systems["app"]["windows"]
    assert {k: v for k, v in here.items() if k not in ("decorations", "titleBarStyle", "hiddenTitle")} == {
        k: v for k, v in there.items() if k != "decorations"}


def test_the_lock_file_has_both_systems():
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    assert any("darwin" in m and "arm64" in m for m in lock["supported-markers"])
    packages = {p["name"]: p for p in lock["package"]}
    for name in ("mlx", "mlx-metal", "onnxruntime", "numba", "sounddevice"):
        assert any("macosx" in w["url"] and "arm64" in w["url"] or "none-any" in w["url"] for w in packages[name]["wheels"]), name
    assert packages["onnxruntime-gpu"]["version"] == "1.22.0" and "torch" not in packages
