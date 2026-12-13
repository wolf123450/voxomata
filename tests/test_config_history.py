import json

import pytest

from voice import history
from voice.config import Config


def test_settings_survive_a_save(tmp_path):
    config = Config()
    config.update({"voice": "bm_george", "pause_seconds": 1, "vocabulary": [" Foo ", ""]})
    config.save(tmp_path / "c.json")
    again = Config.load(tmp_path / "c.json")
    assert (again.voice, again.pause_seconds, again.vocabulary) == ("bm_george", 1.0, ["Foo"])


def test_one_bad_value_changes_nothing():
    config = Config()
    with pytest.raises(ValueError, match="Volume"):
        config.update({"voice": "bm_george", "volume": 99})
    assert config.voice == Config().voice


def test_lists_are_not_shared_between_configs():
    Config().private_files.clear()
    assert ".env" in Config().private_files


def test_every_setting_can_be_shown():
    groups = Config().describe()
    json.dumps(groups)
    assert all(f["label"] and "default" in f for g in groups for f in g["fields"])


def message(n, role, text, final=True):
    return {"id": str(n), "role": role, "text": text, "final": final}


def test_calls_are_saved_listed_and_deleted(tmp_path):
    call = history.Call(tmp_path)
    call.put(message(1, "user", "Can you hear me?"))
    call.put(message(2, "assistant", "Yes", final=False))
    call.put(message(2, "assistant", "Yes, I can."))
    call.put(message(3, "user", "I want to talk about the garden planner, and " + "so on " * 20))
    (tmp_path / "20200101-000000-0.json").write_text("broken")
    [item] = history.list_calls(tmp_path)
    assert item["title"].startswith("I want to talk about the garden") and len(item["title"]) <= 60
    assert [m["text"] for m in history.load_call(call.id, tmp_path)["messages"]][1] == "Yes, I can."
    history.delete_call(call.id, tmp_path)
    assert history.list_calls(tmp_path) == []


@pytest.mark.parametrize("bad", ["../voice_config", "..\\x", "", "C:x"])
def test_call_ids_cannot_leave_the_folder(tmp_path, bad):
    with pytest.raises(ValueError):
        history.load_call(bad, tmp_path)


def test_models_show_exact_versions():
    fields = {f["key"]: f for g in Config().describe() for f in g["fields"]}
    assert fields["session_model"]["options"][0]["value"] is None  # the user's own Claude setting
    for key in ("model", "session_model"):
        labels = [o["label"] for o in fields[key]["options"] if o["value"]]
        assert all(any(c.isdigit() for c in label) for label in labels), labels
        assert fields[key]["value"] in [o["value"] for o in fields[key]["options"]]


def test_old_family_names_become_the_version_they_ran(tmp_path):
    path = tmp_path / "c.json"
    path.write_text(json.dumps({"model": "opus"}), encoding="utf-8")
    assert Config.load(path).model == "claude-opus-5-5"


def test_settings_that_no_longer_exist_do_not_stop_the_app(tmp_path):
    path = tmp_path / "c.json"
    path.write_text(json.dumps({"approve_by_voice": True, "project_rules": [], "agent_model": "sonnet", "volume": 0.5}),
                    encoding="utf-8")
    config = Config.load(path)
    assert (config.volume, config.session_model) == (0.5, None)
