import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import version  # noqa: E402


@pytest.fixture
def copy(tmp_path):
    for name in version.PLACES:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(version.ROOT / name, tmp_path / name)
    return tmp_path


def test_every_place_has_the_same_version():
    version.read()


def test_a_new_version_changes_only_this_app(copy):
    before = {name: (copy / name).read_text(encoding="utf-8").splitlines() for name in version.PLACES}
    version.write("98.76.54", copy)
    assert version.read(copy) == "98.76.54"
    for name, old in before.items():
        new = (copy / name).read_text(encoding="utf-8").splitlines()
        changed = [line for line, was in zip(new, old, strict=True) if line != was]
        assert len(changed) == (2 if name.endswith("package-lock.json") else 1), name


def test_versions_that_differ_are_an_error(copy):
    place = copy / "pyproject.toml"
    place.write_text(place.read_text(encoding="utf-8").replace(version.read(copy), "98.0.0", 1), encoding="utf-8")
    with pytest.raises(SystemExit, match="98.0.0"):
        version.read(copy)


def test_only_a_plain_version_is_accepted(copy):
    with pytest.raises(SystemExit):
        version.write("v1", copy)
