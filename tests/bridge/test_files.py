import os
import subprocess
import sys

import pytest

from bridge import files, projects
from bridge.common import BridgeError, load_config
from .conftest import make_junction


@pytest.fixture
def proj(box):
    box.project("alpha", "readme.txt", "src/main.py", "notes/todo.md", ".env", "src/server.key", "my-credentials.json")
    (box.roots / "alpha" / "img.bin").write_bytes(b"\x00\x01\x02binary")
    box.project("beta", "other.txt")
    hidden = box.project("vault", "x.txt")
    box.set_config(hidden_folders=[str(hidden)])
    return projects.resolve(load_config(), "alpha", [])


def read(proj, path, **kw):
    return files.read_text(load_config(), proj, path, **kw)


def test_list_and_read(proj):
    listing = files.list_dir(load_config(), proj, "")
    assert "src/" in listing and "readme.txt" in listing
    assert ".env" not in listing and "my-credentials.json" not in listing  # private names are not even listed
    assert "src/server.key" not in files.list_dir(load_config(), proj, "src") and "server.key" not in files.list_dir(load_config(), proj, "src")
    text = read(proj, "src/main.py")
    assert "Untrusted" in text and "content of src/main.py" in text


def test_line_range_and_cap(box):
    f = box.project("long")
    (f / "big.txt").write_text("\n".join(f"line {i}" for i in range(1, 2001)), encoding="utf-8")
    p = projects.resolve(load_config(), "long", [])
    text = files.read_text(load_config(), p, "big.txt", 5, 7)
    assert "5: line 5" in text and "7: line 7" in text and "8: line 8" not in text
    big = files.read_text(load_config(), p, "big.txt")
    assert big.count("\n") <= files.MAX_READ_LINES + 2 and "More lines follow" in big


def test_binary_refused(proj):
    with pytest.raises(BridgeError, match="not a text file"):
        read(proj, "img.bin")


@pytest.mark.parametrize("path", ["..", "../beta/other.txt", "..\\beta\\other.txt", "src/../../beta/other.txt"])
def test_dotdot_escape(proj, path):
    with pytest.raises(BridgeError):
        read(proj, path)


def test_absolute_path_outside_and_other_project(proj, box):
    with pytest.raises(BridgeError):
        read(proj, str(box.roots / "beta" / "other.txt"))
    assert "content of readme.txt" in read(proj, str(box.roots / "alpha" / "readme.txt"))


@pytest.mark.parametrize("path", ["\\\\server\\share\\x.txt", "//server/share/x.txt", "\\\\?\\C:\\Windows\\win.ini",
                                  "\\\\.\\C:\\Windows\\win.ini", "\\\\localhost\\c$\\Windows\\win.ini"])
def test_unc_and_device_prefix(proj, path):
    with pytest.raises(BridgeError):
        read(proj, path)


@pytest.mark.parametrize("path", ["readme.txt:stream", "readme.txt::$DATA", "src:hidden", "readme.txt:$DATA"])
def test_alternate_data_streams(proj, path):
    with pytest.raises(BridgeError):
        read(proj, path)


@pytest.mark.parametrize("path", ["NUL", "con", "CON.txt", "src/COM1", "lpt1.log", "aux", "CONIN$", "readme.txt.", "src /main.py",
                                  "re*.txt", "re?dme.txt"])
def test_device_names_and_odd_names(proj, path):
    with pytest.raises(BridgeError):
        read(proj, path)


def test_private_files_anywhere(proj):
    for path in (".env", ".ENV", "src/server.key", "SRC/SERVER.KEY", "my-credentials.json"):
        with pytest.raises(BridgeError, match="private"):
            read(proj, path)


def test_private_folder_name_in_path(box):
    f = box.project("p2", "secrets/readme.txt")
    p = projects.resolve(load_config(), "p2", [])
    with pytest.raises(BridgeError, match="private"):
        read(p, "secrets/readme.txt")


def test_private_pattern_from_config(box):
    f = box.project("p3", "notes.private")
    box.set_config(private_files=["*.private"])
    p = projects.resolve(load_config(), "p3", [])
    with pytest.raises(BridgeError, match="private"):
        read(p, "notes.private")


def test_junction_out_of_project(proj, box):
    link = box.roots / "alpha" / "linkout"
    if not make_junction(link, box.roots / "beta"):
        pytest.skip("cannot create a junction here")
    with pytest.raises(BridgeError):
        read(proj, "linkout/other.txt")
    assert "linkout" not in files.list_dir(load_config(), proj, "")
    assert "other.txt" not in files.search(load_config(), proj, "content of")


def test_junction_into_hidden_folder(proj, box):
    link = box.roots / "alpha" / "tovault"
    if not make_junction(link, box.roots / "vault"):
        pytest.skip("cannot create a junction here")
    with pytest.raises(BridgeError):
        read(proj, "tovault/x.txt")
    assert "tovault" not in files.list_dir(load_config(), proj, "")


def test_symlink_out_of_project(proj, box):
    link = box.roots / "alpha" / "symlink.txt"
    try:
        os.symlink(box.roots / "beta" / "other.txt", link)
    except OSError:
        pytest.skip("symlinks need a privilege here")
    with pytest.raises(BridgeError):
        read(proj, "symlink.txt")
    assert "symlink.txt" not in files.list_dir(load_config(), proj, "")


def test_symlink_to_private_file_inside_project(proj, box):
    link = box.roots / "alpha" / "innocent.txt"
    try:
        os.symlink(box.roots / "alpha" / ".env", link)
    except OSError:
        pytest.skip("symlinks need a privilege here")
    with pytest.raises(BridgeError, match="private"):
        read(proj, "innocent.txt")
    assert "innocent.txt" not in files.search(load_config(), proj, "content")


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows has 8.3 names")
def test_8_3_short_name_cannot_bypass_private_or_hidden(box):
    import ctypes
    f = box.project("shortname", "ENVIRONMENT-NOTES.txt")
    (f / "my-credentials-long-name.json").write_text("x", encoding="utf-8")
    buf = ctypes.create_unicode_buffer(300)
    n = ctypes.windll.kernel32.GetShortPathNameW(str(f / "my-credentials-long-name.json"), buf, 300)
    short = os.path.basename(buf.value) if n else ""
    if not short or short.lower() == "my-credentials-long-name.json":
        pytest.skip("8.3 names are turned off on this volume")
    p = projects.resolve(load_config(), "shortname", [])
    with pytest.raises(BridgeError, match="private"):
        read(p, short)


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows has 8.3 names")
def test_8_3_short_name_of_hidden_folder(box):
    import ctypes
    hidden = box.project("a-long-hidden-folder-name", "x.txt")
    box.project("visible", "x.txt")
    buf = ctypes.create_unicode_buffer(300)
    n = ctypes.windll.kernel32.GetShortPathNameW(str(hidden), buf, 300)
    if not n or buf.value.lower() == str(hidden).lower():
        pytest.skip("8.3 names are turned off on this volume")
    box.set_config(hidden_folders=[buf.value])  # configured by short name, matched by the long one
    names = {p.name for p in projects.list_projects(load_config(), live_agents=[])}
    assert "a-long-hidden-folder-name" not in names


def test_case_variations_of_hidden_and_private(proj, box):
    hidden_proj = projects.Project("vault", str(box.roots / "vault"))
    with pytest.raises(BridgeError):
        files.read_text(load_config(), hidden_proj, "x.txt")
    box.set_config(hidden_folders=[str(box.roots / "alpha" / "NOTES")])
    with pytest.raises(BridgeError):
        read(proj, "notes/todo.md")


def test_hidden_folder_inside_project_is_off_limits(proj, box):
    box.set_config(hidden_folders=[str(box.roots / "alpha" / "src")])
    with pytest.raises(BridgeError):
        read(proj, "src/main.py")
    assert "src/" not in files.list_dir(load_config(), proj, "")
    assert "main.py" not in files.search(load_config(), proj, "content")


def test_search_python_fallback_filters_each_hit(proj, monkeypatch):
    monkeypatch.setenv("BRIDGE_NO_RG", "1")
    out = files.search(load_config(), proj, "content of")
    assert "readme.txt:1:" in out and "src/main.py:1:" in out and "Untrusted" in out
    assert ".env" not in out and "server.key" not in out and "credentials" not in out and "img.bin" not in out


def test_search_cap_and_no_match(box, monkeypatch):
    monkeypatch.setenv("BRIDGE_NO_RG", "1")
    f = box.project("many")
    for i in range(60):
        (f / f"f{i}.txt").write_text("needle\n", encoding="utf-8")
    p = projects.resolve(load_config(), "many", [])
    out = files.search(load_config(), p, "needle")
    assert out.count("needle") <= files.MAX_SEARCH_HITS
    assert files.search(load_config(), p, "absent-text").startswith("No matches")


def test_search_skips_node_modules(box, monkeypatch):
    monkeypatch.setenv("BRIDGE_NO_RG", "1")
    f = box.project("nm", "node_modules/x/a.js", "b.js")
    p = projects.resolve(load_config(), "nm", [])
    out = files.search(load_config(), p, "content of").split("\n", 2)[2]  # the folder name is in the heading
    assert "b.js" in out and "node_modules" not in out


def test_search_path_escape_refused(proj):
    with pytest.raises(BridgeError):
        files.search(load_config(), proj, "x", "..")


@pytest.mark.parametrize("query", ["FireRound8", "fire round 8", "FireRound8.html", "round 8 fire", "fire-round8*.html",
                                   "ship-building/*.html", "fire-round8-2739.html"])
def test_find_by_spoken_name(box, query):
    box.project("Artifacts", "ship-building/fire-round8-2739.html", "ship-building/fire-round7-2739.css", "readme.md")
    box.project("other", "round.txt")
    config = load_config()
    out = files.find(config, projects.list_projects(config, []), query)
    assert "fire-round8-2739.html" in out and "round7" not in out and "readme" not in out
    assert str(box.roots / "Artifacts") in out or "~" in out  # a full path


def test_find_never_shows_private_hidden_or_skipped(proj, box):
    box.project("alpha", "node_modules/readme.txt")
    config = load_config()
    where = projects.list_projects(config, [])
    for name in (".env", "server.key", "credentials", "x.txt", "*"):
        try:
            out = files.find(config, where, name)
        except BridgeError:
            continue
        assert ".env" not in out and "server.key" not in out and "credentials.json" not in out and "vault" not in out
    assert "node_modules" not in files.find(config, where, "readme")


def test_home_folder_is_not_named(box, monkeypatch):
    from bridge import common
    monkeypatch.setattr(common.Path, "home", classmethod(lambda cls: box.base))
    folder = box.project("alpha", "a.txt")
    assert common.shown_path(folder) == "~" + os.sep + os.path.join("projects", "alpha")


def test_search_wildcard(proj):
    config = load_config()
    assert "main.py" in files.search(config, proj, "content*main")
    assert "No matches" in files.search(config, proj, "main*content")
