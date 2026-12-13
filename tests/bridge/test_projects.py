import os
import time

from bridge import projects
from bridge.common import load_config

DAY = 86400


def touch(path, age_days):
    t = time.time() - age_days * DAY
    os.utime(path, (t, t))


def by_name(plist):
    return {p.name: p for p in plist}


def test_grouping_boundaries(box):
    box.set_config(recent_days=14, archived_days=365)
    for name, age in (("fresh", 0.1), ("edge-recent", 13.9), ("just-older", 14.1), ("edge-old", 364), ("gone", 366)):
        f = box.project(name, "a.txt")
        touch(f / "a.txt", age)
        touch(f, age)
    got = by_name(projects.list_projects(load_config(), live_agents=[]))
    assert got["fresh"].group == "recent"
    assert got["edge-recent"].group == "recent"
    assert got["just-older"].group == "older"
    assert got["edge-old"].group == "older"
    assert got["gone"].group == "archived"


def test_active_blocked_and_idle(box):
    for n in ("worker", "waiter", "sleeper", "quiet"):
        f = box.project(n, "a.txt")
        touch(f / "a.txt", 100)
    agents = [
        {"id": "1", "name": "w", "folder": str(box.roots / "worker"), "status": "busy"},
        {"id": "2", "name": "x", "folder": str(box.roots / "waiter"), "status": "blocked"},
        {"id": "3", "name": "y", "folder": str(box.roots / "sleeper"), "status": "idle"},
    ]
    got = by_name(projects.list_projects(load_config(), live_agents=agents))
    assert got["worker"].group == "active"
    assert got["waiter"].group == "active"
    assert got["sleeper"].group == "recent"  # an idle open session counts as recent
    assert got["quiet"].group == "older"


def test_hidden_folders_and_below_are_skipped(box):
    box.project("shown", "a.txt")
    hidden = box.project("secretplans", "a.txt")
    box.set_config(hidden_folders=[str(hidden)])
    box.transcript(hidden / "sub")  # a session below the hidden folder
    names = {p.name for p in projects.list_projects(load_config(), live_agents=[])}
    assert "shown" in names and "secretplans" not in names and "sub" not in names


def test_hidden_folder_nested_in_project_does_not_hide_project(box):
    p = box.project("outer", "a.txt")
    box.set_config(hidden_folders=[str(p / "inner")])
    assert "outer" in {x.name for x in projects.list_projects(load_config(), live_agents=[])}


def test_session_history_adds_project_outside_roots_and_reads_real_cwd(box, real_temp_rules):
    other = box.base / "elsewhere" / "My_Project-x"  # underscores and dashes: the transcript folder name is lossy
    other.mkdir(parents=True)
    box.transcript(other)
    got = by_name(projects.list_projects(load_config(), live_agents=[]))
    assert got["My_Project-x"].group == "recent"
    assert got["My_Project-x"].folder.lower() == str(other).lower()


def test_session_in_subfolder_belongs_to_project(box):
    f = box.project("parent", "src/a.txt")
    box.transcript(f / "src")
    names = [p.name for p in projects.list_projects(load_config(), live_agents=[])]
    assert names == ["parent"]


def test_scratch_temp_and_data_folder_skipped(box, real_temp_rules):
    ok = box.base / "elsewhere" / "ordinary"
    ok.mkdir(parents=True)
    box.transcript(ok)
    scratch = box.base / "x" / "scratch-workspaces" / "abc" / "scratch-1"
    scratch.mkdir(parents=True)
    box.transcript(scratch)
    own = box.data / "voice"
    own.mkdir()
    box.transcript(own)
    (real_temp_rules / "job").mkdir()
    box.transcript(real_temp_rules / "job")
    app = box.base / "fakeapp" / "Claude" / "Data" / "ws"
    app.mkdir(parents=True)
    box.transcript(app)
    names = {p.name for p in projects.list_projects(load_config(), live_agents=[])}
    assert names == {"ordinary"}


def test_dotfolders_in_roots_skipped(box):
    box.project(".hidden-dot", "a.txt")
    box.project("ok", "a.txt")
    assert [p.name for p in projects.list_projects(load_config(), live_agents=[])] == ["ok"]


def test_activity_ignores_node_modules_and_uses_newest(box):
    f = box.project("app", "a.txt", "node_modules/x/b.js", "src/c.txt")
    touch(f / "a.txt", 200)
    touch(f / "src" / "c.txt", 50)
    touch(f / "src", 50)
    touch(f / "node_modules" / "x" / "b.js", 0)
    p = projects.list_projects(load_config(), live_agents=[])[0]
    age = (time.time() - p.last_activity.timestamp()) / DAY
    assert 49 < age < 51


def test_git_commit_time_counts(box):
    f = box.project("repo", "a.txt")
    touch(f / "a.txt", 300)
    touch(f, 300)
    logs = f / ".git" / "logs"
    logs.mkdir(parents=True)
    stamp = int(time.time() - 2 * DAY)
    (logs / "HEAD").write_text(f"0 1 Someone <a@b> {stamp} +0000\tcommit: x\n", encoding="utf-8")
    p = projects.list_projects(load_config(), live_agents=[])[0]
    assert p.group == "recent"


def test_session_transcript_time_counts(box):
    f = box.project("talk", "a.txt")
    touch(f / "a.txt", 300)
    touch(f, 300)
    box.transcript(f, mtime=time.time() - 3 * DAY)
    assert projects.list_projects(load_config(), live_agents=[])[0].group == "recent"


def test_cache_is_used_briefly(box):
    box.project("one", "a.txt")
    projects.list_projects(load_config(), live_agents=[])
    box.project("two", "a.txt")
    assert len(projects.list_projects(load_config(), live_agents=[])) == 1
    projects.clear_cache()
    assert len(projects.list_projects(load_config(), live_agents=[])) == 2


def test_fuzzy_names(box):
    for n in ("ship-building", "ReaderOCR", "ReaderApp", "LocalAssistantConnector", "totk-pc-recomp", "Hookshot"):
        box.project(n, "a.txt")
    plist = projects.list_projects(load_config(), live_agents=[])
    assert projects.match_project("ship building", plist).project.name == "ship-building"
    assert projects.match_project("Ship Building", plist).project.name == "ship-building"
    assert projects.match_project("read her OCR", plist).project.name == "ReaderOCR"
    assert projects.match_project("hook shot", plist).project.name == "Hookshot"
    m = projects.match_project("reader", plist)
    assert m.project is None and {p.name for p in m.candidates} == {"ReaderOCR", "ReaderApp"}
    assert projects.match_project("banana submarine", plist).candidates == []


def test_resolve_messages(box):
    box.project("ReaderOCR", "a.txt")
    box.project("ReaderApp", "a.txt")
    import pytest
    from bridge.common import BridgeError
    with pytest.raises(BridgeError, match="not sure.*ReaderApp"):
        projects.resolve(load_config(), "reader", [])
    with pytest.raises(BridgeError, match="do not know"):
        projects.resolve(load_config(), "zebra", [])


def test_hidden_project_never_a_candidate(box):
    h = box.project("ReaderSecret", "a.txt")
    box.project("ReaderOCR", "a.txt")
    box.set_config(hidden_folders=[str(h)])
    m = projects.match_project("reader", projects.list_projects(load_config(), live_agents=[]))
    assert all(p.name != "ReaderSecret" for p in m.candidates)
