import pytest
from mcp.server.fastmcp.exceptions import ToolError

from voice import tools, voices
from voice.config import Config


@pytest.fixture
def saved(tmp_path, monkeypatch):
    path = tmp_path / "c.json"
    load, save = Config.load, Config.save
    monkeypatch.setattr(Config, "load", classmethod(lambda cls: load(path)))
    monkeypatch.setattr(Config, "save", lambda self: save(self, path))
    monkeypatch.setattr(voices, "voice_names", lambda: ["af_heart", "bm_george"])
    return Config.load


def test_claude_can_change_its_voice(saved):
    tools.change_call_settings({"voice": "bm_george", "speech_speed": 1.3})
    assert (saved().voice, saved().speech_speed) == ("bm_george", 1.3)


@pytest.mark.parametrize("values", [
    {"voice": "zz_nobody"}, {"speech_speed": 9}, {}, {"approve_by_voice": True}, {"hidden_folders": "x"},
    {"project_roots": "C:\\"}, {"project_rules": "x"}, {"private_files": "x"}, {"model": "opus"}])
def test_nothing_else_can_be_changed(saved, values):
    with pytest.raises(ToolError):
        tools.change_call_settings(values)
    assert saved() == Config()


def test_settings_listing_has_voices_and_no_private_settings(saved):
    listed = {s["key"]: s for s in tools.get_call_settings()}
    assert {"value": "bm_george", "label": "George (British, male)"} in listed["voice"]["options"]
    assert not {"project_roots", "approve_by_voice", "hidden_folders"} & set(listed)
