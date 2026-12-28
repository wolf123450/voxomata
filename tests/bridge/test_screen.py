"""No test here looks at the real screen or at other windows."""
import io
import tomllib
from pathlib import Path

import pytest

pytest.importorskip("PIL", reason="screenshots are for Windows only")
from PIL import Image

from bridge import records, screen
from bridge.common import BridgeError, load_config
from bridge.screen import Window
from voice.engine import describe_action

EDITOR = Window(1, "main.py - Editor", "Code", (0, 0, 800, 600))
VAULT = Window(2, "Vault", "Bitwarden", (100, 100, 300, 200))
BROWSER = Window(3, "News", "firefox", (0, 0, 4000, 1000))
OWN = Window(4, "Voxomata", "voxomata", (0, 0, 500, 500))
SMALL = Window(5, "Old notes", "notepad", (-32000, -32000, -31840, -31972), True)


@pytest.fixture
def desk(box, monkeypatch):
    """A made-up desktop. Returns its state, which a test can change."""
    state = {"windows": [OWN, EDITOR, VAULT, BROWSER, SMALL], "front": OWN.handle, "grabbed": [], "color": "white"}

    def grab_window(handle):
        state["grabbed"].append(handle)
        rect = next(w.rect for w in state["windows"] if w.handle == handle)
        return Image.new("RGB", (rect[2] - rect[0], rect[3] - rect[1]), state["color"])

    monkeypatch.setattr(screen, "windows", lambda: state["windows"])
    monkeypatch.setattr(screen, "_foreground", lambda: state["front"])
    monkeypatch.setattr(screen, "_grab_window", grab_window)
    monkeypatch.setattr(screen, "_screen_area", lambda handle: (50, 50, 450, 350))
    monkeypatch.setattr(screen, "_all_screens", lambda: (-100, 0, 1900, 1000))
    monkeypatch.setattr(screen, "_grab_area", lambda a: Image.new("RGB", (a[2] - a[0], a[3] - a[1]), "white"))
    return state


def take(what="", part=""):
    shown, data = screen.take(load_config(), what, part)
    assert data[:2] == b"\xff\xd8"
    return shown, Image.open(io.BytesIO(data))


def test_the_window_in_use_is_taken_but_not_the_voice_app(desk):
    assert take()[0] == "main.py - Editor (Code)"  # the voice app is in front, so the next one
    desk["front"] = BROWSER.handle
    shown, picture = take()
    assert shown == "News (firefox)" and picture.size == (screen.MAX_EDGE, 392)


def test_a_build_with_the_old_name_is_left_out_too(desk):
    old = Window(6, "Claude Voice", "claude-voice", (0, 0, 500, 500))
    desk["windows"].insert(0, old)
    desk["front"] = old.handle
    assert take()[0] == "main.py - Editor (Code)"


def test_the_app_knows_its_own_program_name():
    cargo = tomllib.loads((Path(__file__).parents[2] / "app/src-tauri/Cargo.toml").read_text(encoding="utf-8"))
    assert cargo["package"]["name"] in screen.OWN_APPS


def test_a_window_is_found_by_title_or_program(desk):
    assert take("Fire Fox")[0] == "News (firefox)"
    assert take("main.py")[0].startswith("main.py")
    assert take("voxomata")[0] == "Voxomata"  # the program name says nothing new
    with pytest.raises(BridgeError, match="minimized"):
        take("notes")
    with pytest.raises(BridgeError, match="do not see"):
        take("zebra")


def test_private_windows_are_never_taken_or_listed(desk):
    with pytest.raises(BridgeError, match="private"):
        take("vault")
    desk["front"] = VAULT.handle
    with pytest.raises(BridgeError, match="private"):
        take()
    assert desk["grabbed"] == [] and records.every() == []
    names = screen.open_windows(load_config())
    assert not any("Vault" in n for n in names) and "Old notes (notepad), minimized" in names


def test_private_windows_are_black_in_a_picture_of_the_screen(desk):
    _, picture = take("screen")
    assert picture.size == (400, 300)
    assert picture.getpixel((150, 100))[0] < 30 and picture.getpixel((350, 250))[0] > 225
    shown, picture = take("All  screens")
    assert shown == "all screens" and picture.size == (screen.MAX_EDGE, 784)


def test_a_private_window_that_moves_during_the_picture_is_black_in_both_places(desk, monkeypatch):
    moved = Window(2, "Vault", "Bitwarden", (350, 250, 450, 350))
    looks = iter([[EDITOR, VAULT], [EDITOR, VAULT], [EDITOR, moved]])
    monkeypatch.setattr(screen, "windows", lambda: next(looks))
    _, picture = take("screen")
    assert picture.getpixel((150, 100))[0] < 30 and picture.getpixel((350, 250))[0] < 30


def test_one_part_can_be_taken_to_read_small_text(desk):
    assert take("editor", "top left")[1].size == (400, 300)
    assert take("editor", "center")[1].size == (400, 300)
    assert take("editor", "bottom")[1].size == (800, 300)
    with pytest.raises(BridgeError, match="do not know the part"):
        take("editor", "somewhere")


def test_a_black_picture_and_a_refusal_are_explained(desk, monkeypatch):
    desk["color"] = "black"
    with pytest.raises(BridgeError, match="came out black"):
        take()

    def refuse(handle):
        raise OSError("screen grab failed")
    monkeypatch.setattr(screen, "_grab_window", refuse)
    with pytest.raises(BridgeError, match="did not let me"):
        take()


def test_it_can_be_turned_off(box, desk):
    box.set_config(allow_screenshots=False)
    with pytest.raises(BridgeError, match="turned off"):
        take()
    assert desk["grabbed"] == []


def test_each_picture_is_listed_without_a_copy(desk):
    take("editor", "top")
    (record,) = records.every()
    assert describe_action(record)[:2] == ("sent", "Looked at main.py - Editor (Code), top")
    assert not [f for f in records._dir().parent.rglob("*") if f.suffix.lower() in (".jpg", ".jpeg", ".png")]


def test_many_pictures_do_not_push_out_a_session(box, monkeypatch):
    monkeypatch.setattr(records, "KEPT", 2)
    session = records.new("start", "started", agent_id="abc")
    for _ in range(4):
        records.new("screenshot", "started")
    assert [r["kind"] for r in records.every()] == ["start", "screenshot", "screenshot"]
    assert records.started()["abc"]["id"] == session["id"]


def test_the_home_folder_is_not_in_a_title(monkeypatch):
    home = screen.Path.home()
    assert screen.label(Window(1, rf"{home}\notes.txt", "", (0, 0, 9, 9))) == r"~\notes.txt"
