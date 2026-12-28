import hashlib
import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest

FAKE = Path(__file__).parent / "fake_claude.py"


@dataclass
class Box:
    base: Path
    config: dict = field(default_factory=dict)

    @property
    def roots(self) -> Path:
        return self.base / "projects"

    @property
    def data(self) -> Path:
        return self.base / "data"

    @property
    def home(self) -> Path:
        return self.base / "claudehome"

    @property
    def fake_dir(self) -> Path:
        return self.base / "fake"

    def project(self, name: str, *files: str) -> Path:
        folder = self.roots / name
        folder.mkdir(parents=True, exist_ok=True)
        for f in files:
            p = folder / f
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(f"content of {f}\n", encoding="utf-8")
        return folder

    def set_config(self, **values) -> None:
        self.config.update(values)
        (self.base / "config.json").write_text(json.dumps(self.config), encoding="utf-8")

    def set_agents(self, raw) -> None:
        text = raw if isinstance(raw, str) else json.dumps(raw)
        (self.fake_dir / "agents.txt").write_text(text, encoding="utf-8")

    def calls(self) -> list[dict]:
        f = self.fake_dir / "calls.jsonl"
        return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []

    def transcript(self, cwd: Path, name: str = "s1", lines: list[dict] | None = None, mtime: float | None = None) -> Path:
        folder = self.home / "projects" / ("C--" + hashlib.md5(str(cwd).encode()).hexdigest()[:10])
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{name}.jsonl"
        rows = lines if lines is not None else [{"type": "user", "cwd": str(cwd), "message": {"content": "hi"}}]
        path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        if mtime:
            os.utime(path, (mtime, mtime))
        return path

    def env(self) -> dict:
        return {"BRIDGE_DATA_DIR": str(self.data), "BRIDGE_CLAUDE_HOME": str(self.home),
                "BRIDGE_CONFIG_FILE": str(self.base / "config.json"), "FAKE_CLAUDE_DIR": str(self.fake_dir),
                "BRIDGE_CLAUDE": json.dumps([sys.executable, str(FAKE)])}


@pytest.fixture
def box(tmp_path, monkeypatch):
    b = Box(tmp_path / "box")
    for d in (b.roots, b.data, b.home / "projects", b.fake_dir):
        d.mkdir(parents=True)
    for k, v in b.env().items():
        monkeypatch.setenv(k, v)
    b.set_config(project_roots=[str(b.roots)])
    from bridge import agents, projects
    projects.clear_cache()
    agents._cache.clear()
    yield b
    projects.clear_cache()
    agents._cache.clear()


@pytest.fixture
def cfg(box):
    from bridge.common import load_config
    return lambda: load_config()


def make_junction(link: Path, target: Path) -> bool:
    """A link to a folder, which needs no special rights: a junction on Windows, a symlink elsewhere."""
    if sys.platform != "win32":
        os.symlink(target, link, target_is_directory=True)
        return True
    done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
    return done.returncode == 0


@pytest.fixture
def real_temp_rules(box, monkeypatch):
    """The test folders live in the real temp folder; point the temp rules somewhere else."""
    import tempfile
    fake = box.base / "faketemp"
    fake.mkdir()
    for var in ("TEMP", "TMP"):
        monkeypatch.setenv(var, str(fake))
    for var in ("LOCALAPPDATA", "APPDATA"):
        monkeypatch.setenv(var, str(box.base / "fakeapp"))
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(fake))
    return fake
