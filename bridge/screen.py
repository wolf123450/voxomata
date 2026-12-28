"""Pictures of the screen, for when the user asks Claude to look at it.

A window is drawn by itself, so nothing that lies on top of it gets into the picture. In a picture of the whole screen,
private windows are painted black. Finding windows is adapted from the user's GameCoachMCP project.

This works only on Windows. Elsewhere the module can be imported, but nothing offers it: see voice/platforms.py.
"""
from __future__ import annotations

import ctypes
import fnmatch
import io
import re
import secrets
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from voice import platforms
from voice.config import Config

from . import records
from .common import BridgeError

if sys.platform == "win32":
    from ctypes import wintypes

    from PIL import Image, ImageDraw, ImageGrab

Rect = tuple[int, int, int, int]  # left, top, right, bottom in pixels
MAX_EDGE = 1568  # Claude shrinks larger pictures, so sending more only takes longer
SMALLEST = 40  # pixels: anything smaller is a helper window
OWN_APPS = {"voxomata", "claude-voice"}  # the second is a build from before the app was renamed
SYSTEM_TITLES = {"Program Manager", "NVIDIA GeForce Overlay", "Windows Input Experience"}
PARTS = ("top", "bottom", "left", "right", "middle")
SESSION_FOLDER = (".claude", "voice-screenshots")  # in the session's own folder, so it can read them without asking
KEEP_DAYS = 7


@dataclass(frozen=True)
class Window:
    handle: int
    title: str
    app: str  # program name without .exe
    rect: Rect
    minimized: bool = False

    @property
    def listed(self) -> bool:
        width, height = self.rect[2] - self.rect[0], self.rect[3] - self.rect[1]
        return bool(self.title) and self.title not in SYSTEM_TITLES and (
            self.minimized or (width >= SMALLEST and height >= SMALLEST))


# --- Windows itself ---------------------------------------------------------------------------------------------


if sys.platform == "win32":
    class _MonitorInfo(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT), ("work", wintypes.RECT),
                    ("flags", wintypes.DWORD)]


def _api():
    """user32, kernel32 and dwmapi with the types for 64-bit handles. Positions are then in real pixels."""
    user, kernel, dwm = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32"), ctypes.WinDLL("dwmapi")
    user.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    user.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # per monitor. Fails harmlessly the second time
    user.GetForegroundWindow.restype = wintypes.HWND
    user.MonitorFromWindow.argtypes, user.MonitorFromWindow.restype = [wintypes.HWND, wintypes.DWORD], wintypes.HMONITOR
    user.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MonitorInfo)]
    user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.IsWindowVisible.argtypes = user.IsIconic.argtypes = [wintypes.HWND]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    dwm.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    return user, kernel, dwm


def _app_name(user, kernel, handle: int) -> str:
    pid = wintypes.DWORD()
    user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
    process = kernel.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not process:
        return ""
    try:
        text, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        return Path(text.value).stem if kernel.QueryFullProcessImageNameW(process, 0, text, ctypes.byref(size)) else ""
    finally:
        kernel.CloseHandle(process)


def windows() -> list[Window]:
    """Every window that is open on this desktop, front to back, also those without a title."""
    user, kernel, dwm = _api()
    handles: list[int] = []
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(
        lambda handle, _: handles.append(handle) or True)
    user.EnumWindows(callback, 0)
    out = []
    for handle in handles:
        hidden = ctypes.c_int()
        dwm.DwmGetWindowAttribute(handle, 14, ctypes.byref(hidden), 4)  # on another desktop, or a suspended app
        if not user.IsWindowVisible(handle) or hidden.value:
            continue
        title, rect = ctypes.create_unicode_buffer(512), wintypes.RECT()
        user.GetWindowTextW(handle, title, 512)
        if dwm.DwmGetWindowAttribute(handle, 9, ctypes.byref(rect), ctypes.sizeof(rect)):  # without the shadow
            user.GetWindowRect(handle, ctypes.byref(rect))
        out.append(Window(handle, title.value.strip(), _app_name(user, kernel, handle),
                          (rect.left, rect.top, rect.right, rect.bottom), bool(user.IsIconic(handle))))
    return out


def _foreground() -> int:
    return _api()[0].GetForegroundWindow() or 0


def _screen_area(handle: int) -> Rect:
    """The monitor with this window, or the main one."""
    user = _api()[0]
    info = _MonitorInfo(size=ctypes.sizeof(_MonitorInfo))
    user.GetMonitorInfoW(user.MonitorFromWindow(handle, 1 if not handle else 2), ctypes.byref(info))
    r = info.monitor
    return r.left, r.top, r.right, r.bottom


def _all_screens() -> Rect:
    left, top, width, height = (_api()[0].GetSystemMetrics(n) for n in (76, 77, 78, 79))
    return left, top, left + width, top + height


def _grab_window(handle: int) -> Image.Image:
    _api()
    return ImageGrab.grab(window=handle)


def _grab_area(area: Rect) -> Image.Image:
    _api()
    return ImageGrab.grab(area, all_screens=True)


# --- choosing and taking ----------------------------------------------------------------------------------------


def is_private(config: Config, window: Window) -> bool:
    return any(fnmatch.fnmatchcase(text.casefold(), pattern.casefold())
               for pattern in config.private_windows if pattern for text in (window.title, window.app))


def label(window: Window) -> str:
    """For Claude and the Updates list. The home folder can be in a title, and its name identifies the user."""
    title = window.title.replace(str(Path.home()), "~")
    title = title if len(title) <= 100 else title[:99] + "…"
    return title if not window.app or window.app.casefold() in title.casefold() else f"{title} ({window.app})"


def _front(config: Config, found: list[Window]) -> Window:
    """What the user is looking at: the window in use, but not the voice app's own."""
    candidates = [w for w in found if w.listed and not w.minimized and w.app.casefold() not in OWN_APPS]
    if not candidates:
        raise BridgeError("No window is open.")
    now = _foreground()
    front = next((w for w in candidates if w.handle == now), candidates[0])
    if is_private(config, front):
        raise BridgeError("The window in front is on the private list, so I cannot look at it.")
    return front


def _named(config: Config, found: list[Window], name: str) -> Window:
    def flat(text: str) -> str:
        return re.sub(r"[^\w]+", "", text).casefold()

    wanted = flat(name)
    fits = [w for w in found if w.listed and wanted and (wanted in flat(w.title) or wanted in flat(w.app))]
    allowed = [w for w in fits if not is_private(config, w)]
    if fits and not allowed:
        raise BridgeError("That window is on the private list, so I cannot look at it.")
    if not allowed:
        raise BridgeError("I do not see a window with that name. list_windows shows what is open.")
    shown = [w for w in allowed if not w.minimized]
    if not shown:
        raise BridgeError(f"{label(allowed[0])} is minimized. It has to be open before I can look at it.")
    return shown[0]  # the one nearest the front


def _crop(picture: Image.Image, part: str) -> Image.Image:
    words = part.casefold().replace("center", "middle").replace("centre", "middle").split()
    if unknown := [w for w in words if w not in PARTS]:
        raise BridgeError(f"I do not know the part {unknown[0][:20]}. Use top, bottom, left, right or middle.")
    width, height = picture.size
    left, top, right, bottom = 0, 0, width, height
    if "middle" in words:
        left, top, right, bottom = width // 4, height // 4, width - width // 4, height - height // 4
    if "left" in words:
        left, right = 0, width // 2
    if "right" in words:
        left, right = width // 2, width
    if "top" in words:
        top, bottom = 0, height // 2
    if "bottom" in words:
        top, bottom = height // 2, height
    return picture.crop((left, top, right, bottom))


def _without_private(config: Config, area: Rect) -> Image.Image:
    """The area with private windows painted black, also if they moved while the picture was taken."""
    private = [w for w in windows() if is_private(config, w)]
    picture = _grab_area(area)
    private += [w for w in windows() if is_private(config, w)]
    draw = ImageDraw.Draw(picture)
    for w in private:
        if not w.minimized:
            draw.rectangle([w.rect[0] - area[0], w.rect[1] - area[1], w.rect[2] - area[0], w.rect[3] - area[1]], "black")
    return picture


def open_windows(config: Config) -> list[str]:
    """Front to back, without private ones."""
    return [label(w) + (", minimized" if w.minimized else "") for w in windows() if w.listed and not is_private(config, w)]


def take(config: Config, what: str = "", part: str = "", record: bool = True) -> tuple[str, bytes]:
    """What it shows, and a JPEG. what: empty for the window in front, "screen", "all screens" or a window's name.
    record: False when the picture goes to a session, because the message's record tells of it."""
    if not platforms.screenshots():
        raise BridgeError(f"I cannot take pictures of the screen on this {platforms.computer()} yet.")
    if not config.allow_screenshots:
        raise BridgeError("Looking at the screen is turned off in the settings.")
    wanted = " ".join((what or "").casefold().split())
    found = windows()
    try:
        if wanted in ("screen", "all screens"):
            front = next((w.handle for w in found if w.listed and not w.minimized), 0)
            shown = "all screens" if wanted == "all screens" else "the whole screen"
            picture = _without_private(config, _all_screens() if wanted == "all screens" else _screen_area(_foreground() or front))
        else:
            window = _named(config, found, what) if wanted else _front(config, found)
            shown, picture = label(window), _grab_window(window.handle)
    except OSError:
        raise BridgeError("Windows did not let me take that picture.") from None
    if not picture.convert("L").getextrema()[1]:
        raise BridgeError("The picture came out black. That app does not allow pictures of its window.")
    picture = _crop(picture, part)
    picture.thumbnail((MAX_EDGE, MAX_EDGE), Image.Resampling.LANCZOS)
    data = io.BytesIO()
    picture.convert("RGB").save(data, "JPEG", quality=85)
    if record:
        records.new("screenshot", "started", target=shown + (f", {part}" if part.strip() else ""), project="", text="")
    return shown, data.getvalue()


def save_for_session(folder: str, picture: bytes) -> Path:
    """Put a picture where a session that works in `folder` can open it. Git ignores the folder, and pictures older than
    KEEP_DAYS are deleted. Returns the file."""
    place = Path(folder, *SESSION_FOLDER)
    try:
        place.mkdir(parents=True, exist_ok=True)
        ignore = place / ".gitignore"
        if not ignore.exists():
            ignore.write_text("# Screenshots that the voice app sent to sessions\n*\n", encoding="utf-8")
        old = time.time() - KEEP_DAYS * 86400
        for f in place.glob("*.jpg"):
            try:
                if f.stat().st_mtime < old:
                    f.unlink()
            except OSError:
                pass
        path = place / f"{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(2)}.jpg"
        path.write_bytes(picture)
    except OSError:
        raise BridgeError("I could not save the picture in that session's folder.") from None
    return path
