import os
import re

import pytest

from voice import platforms

PROVIDER = re.compile(r"ANTHROPIC_|CLAUDE|AWS_|GOOGLE_|(HTTPS?|NO|ALL)_PROXY$", re.I)


@pytest.fixture(autouse=True)
def no_real_provider(monkeypatch, tmp_path):
    """No test reads the user's Claude settings or depends on the provider they use."""
    for name in [k for k in os.environ if PROVIDER.match(k)]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("BRIDGE_CLAUDE_HOME", str(tmp_path / "no-claude-home"))


@pytest.fixture
def mac(monkeypatch):
    """What the app offers on a Mac. The real system stays the same, so nothing that needs macOS runs."""
    monkeypatch.setattr(platforms, "SYSTEM", "darwin")


@pytest.fixture
def windows(monkeypatch):
    """What the app offers on Windows, for tests that also run on a Mac."""
    monkeypatch.setattr(platforms, "SYSTEM", "win32")
