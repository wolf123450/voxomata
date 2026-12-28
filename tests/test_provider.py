"""Gateways and other providers. Every key in here is invented."""
import json
import subprocess
import sys

import pytest

from bridge import common
from voice import claude_cli
from voice.brain import claude_command, system_prompt
from voice.claude_cli import (NO_MODEL, SIGN_IN, SIGN_IN_CLOUD, SIGN_IN_GATEWAY, SIGN_IN_KEY, UNREACHABLE, clean_env, explain,
                              provider, provider_options, redact, spoken)
from voice.config import Config

TOKEN = "invented-gateway-token-123"
GATEWAY = {"ANTHROPIC_BASE_URL": "https://llm.example.test", "ANTHROPIC_AUTH_TOKEN": TOKEN}


@pytest.fixture
def settings(tmp_path, monkeypatch):
    """Writes the user's Claude settings."""
    monkeypatch.setenv("BRIDGE_CLAUDE_HOME", str(tmp_path))
    monkeypatch.setenv("BRIDGE_DATA_DIR", str(tmp_path / "data"))
    return lambda **values: (tmp_path / "settings.json").write_text(json.dumps(values), encoding="utf-8")


def test_a_surrounding_session_is_dropped_but_the_provider_stays(monkeypatch):
    for name in ("CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_OAUTH_TOKEN",
                 "CLAUDE_CODE_PROVIDER_MANAGED_BY_HOST"):
        monkeypatch.setenv(name, "x")
    kept = {"CLAUDE_CONFIG_DIR": "c", "CLAUDE_CODE_USE_BEDROCK": "1", "CLAUDE_CODE_SKIP_BEDROCK_AUTH": "1",
            "CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS": "1", "ANTHROPIC_DEFAULT_SONNET_MODEL": "team/sonnet", **GATEWAY}
    for name, value in kept.items():
        monkeypatch.setenv(name, value)
    env = clean_env()
    assert {k: v for k, v in env.items() if k.startswith(("CLAUDE", "ANTHROPIC"))} == kept
    assert common.clean_env is clean_env  # the tools start Claude the same way


def test_a_gateway_that_is_only_in_the_claude_settings_is_used(settings, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://api.anthropic.com")
    settings(env={**GATEWAY, "CLAUDE_CODE_USE_VERTEX": 0, "MY_OTHER_SECRET": "x", "CLAUDE_CODE_EFFORT_LEVEL": "max"},
             hooks={"Stop": []}, permissions={"allow": ["Bash"]})
    env = clean_env()
    assert env["ANTHROPIC_BASE_URL"] == GATEWAY["ANTHROPIC_BASE_URL"] and env["ANTHROPIC_AUTH_TOKEN"] == TOKEN
    assert "MY_OTHER_SECRET" not in env and "CLAUDE_CODE_EFFORT_LEVEL" not in env
    assert provider() == "gateway" and provider_options() == []


def test_a_key_helper_reaches_the_conversation_and_no_other_setting_does(settings, monkeypatch):
    settings(apiKeyHelper=f"echo {TOKEN}", modelOverrides={"claude-sonnet-5-5": "arn:x"}, hooks={"Stop": []}, model="opus")
    monkeypatch.setattr("voice.brain.find_claude", lambda: "claude")
    command = claude_command(Config())
    assert command[command.index("--setting-sources") + 1] == ""
    assert TOKEN not in " ".join(command)  # other programs can see a command line
    with open(command[command.index("--settings") + 1], encoding="utf-8") as f:
        assert json.load(f) == {"apiKeyHelper": f"echo {TOKEN}", "modelOverrides": {"claude-sonnet-5-5": "arn:x"}}


@pytest.mark.parametrize("text", ["", "not json", "[]", '{"env": 3}'])
def test_unusable_claude_settings_do_not_stop_a_call(tmp_path, monkeypatch, text):
    monkeypatch.setenv("BRIDGE_CLAUDE_HOME", str(tmp_path))
    (tmp_path / "settings.json").write_text(text, encoding="utf-8")
    assert provider() == "login" and provider_options() == []


@pytest.mark.parametrize("env, kind", [
    ({}, "login"), ({"ANTHROPIC_BASE_URL": "https://api.anthropic.com"}, "login"), ({"ANTHROPIC_API_KEY": "k"}, "key"),
    (GATEWAY, "gateway"), ({"ANTHROPIC_BASE_URL": "http://localhost:4000"}, "gateway"),
    ({"ANTHROPIC_BASE_URL": "https://anthropic.com.example.test"}, "gateway"),
    ({"CLAUDE_CODE_USE_BEDROCK": "1"}, "cloud"), ({"CLAUDE_CODE_USE_BEDROCK": "0"}, "login")])
def test_the_provider_is_recognised(monkeypatch, env, kind):
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    assert provider() == kind


@pytest.mark.parametrize("error", ["Not logged in · Please run /login", "API Error: 401 Authentication Error, No api key passed in.",
                                   "Failed to authenticate. API Error: 401 Invalid proxy server token passed"])
def test_a_gateway_never_gets_the_advice_to_log_in_to_claude(monkeypatch, error, windows):
    assert explain("Not logged in · Please run /login") == SIGN_IN
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    assert explain(error).startswith(SIGN_IN_KEY)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://llm.example.test")
    assert explain(error).startswith(SIGN_IN_GATEWAY) and "claude auth login" not in explain(error)
    assert "gateway" in spoken(explain(error))
    monkeypatch.setenv("CLAUDE_CODE_USE_BEDROCK", "1")
    assert explain(error).startswith(SIGN_IN_CLOUD)


EXPIRED = "Failed to authenticate. OAuth session expired and could not be refreshed"


@pytest.mark.parametrize("where", [
    {"env": GATEWAY},
    {"env": {"ANTHROPIC_BASE_URL": GATEWAY["ANTHROPIC_BASE_URL"]}, "apiKeyHelper": f"echo {TOKEN}"}])
def test_an_old_claude_sign_in_does_not_hide_a_gateway_from_the_settings(settings, monkeypatch, where):
    """Seen on a Mac: the gateway was only in the settings file, and without it Claude fell back to an expired sign-in."""
    settings(**where, model="opus", hooks={"Stop": []})
    monkeypatch.setattr("voice.brain.find_claude", lambda: "claude")
    env, command = clean_env(), claude_command(Config())
    assert env["ANTHROPIC_BASE_URL"] == GATEWAY["ANTHROPIC_BASE_URL"]
    assert "ANTHROPIC_AUTH_TOKEN" in env or "--settings" in command  # either one comes before a stored sign-in
    assert explain(EXPIRED).startswith(SIGN_IN_GATEWAY) and "auth login" not in explain(EXPIRED)


def test_a_gateway_that_was_not_found_is_mentioned(settings, monkeypatch):
    monkeypatch.setattr(claude_cli.platforms, "SYSTEM", "win32")
    assert explain(EXPIRED) == SIGN_IN  # nothing hints at a gateway
    settings(env={"ANTHROPIC_DEFAULT_SONNET_MODEL": "team/sonnet"})
    assert "found no gateway" in explain(EXPIRED) and "settings.json" in explain(EXPIRED)
    assert spoken(explain(EXPIRED)) == spoken(SIGN_IN)
    settings()
    monkeypatch.setattr(claude_cli.platforms, "SYSTEM", "darwin")
    assert "found no gateway" in explain(EXPIRED)


def test_other_gateway_problems_say_what_to_do(monkeypatch):
    for name, value in GATEWAY.items():
        monkeypatch.setenv(name, value)
    model = "There's an issue with the selected model (claude-sonnet-5-5). It may not exist or you may not have access to it."
    assert explain(model).startswith(NO_MODEL) and model in explain(model)
    assert explain("API Error: 401 team not allowed to access model. This team can only access models=['x']").startswith(NO_MODEL)
    assert explain("API Error: 403 key not allowed to access model. This key can only access models=['x']").startswith(NO_MODEL)
    web = "API Error: 400 The model x: tool type web_search_20250305 is not supported"
    assert explain(web) == web
    assert explain("API Error: Unable to connect to API (ECONNREFUSED)").startswith(UNREACHABLE)
    assert explain("usage limit reached") == "usage limit reached"


def test_keys_are_never_shown(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", TOKEN)
    monkeypatch.setenv("ANTHROPIC_CUSTOM_HEADERS", "X-Team: blue-secret-42\nX-B: 1")
    shown = redact(f"401: got {TOKEN}, sk-abcd1234efgh, Bearer other.token.9, header blue-secret-42")
    assert shown == "401: got [hidden], [hidden], Bearer [hidden], header [hidden]"
    assert TOKEN not in explain(f"401 unauthorized {TOKEN}")


def test_a_call_goes_on_without_web_search(monkeypatch):
    monkeypatch.setattr("voice.brain.find_claude", lambda: "claude")
    assert "may not work with the user's Claude provider" not in system_prompt(Config())
    monkeypatch.setenv("CLAUDE_CODE_USE_BEDROCK", "1")
    assert "do not try it again in this call" in system_prompt(Config())
    off = Config(allow_web_search=False)
    command = claude_command(off)
    assert command[command.index("--tools") + 1] == ""
    assert command[command.index("--allowedTools") + 1] == "mcp__bridge,mcp__app"
    assert "cannot search the web in this call" in system_prompt(off)


# --- a Mac app that was opened from Finder ------------------------------------------------------------------------


def test_claude_is_found_without_the_path_of_the_shell(mac, monkeypatch, tmp_path):
    asked = []

    def which(name, path=None):
        asked.append(path)
        return str(tmp_path / "claude") if path else None

    monkeypatch.setattr(claude_cli.shutil, "which", which)
    assert claude_cli.find_claude() == str(tmp_path / "claude")  # no .exe needed
    assert "homebrew" in asked[1] and ".local" in asked[1]


def test_only_windows_needs_an_exe(monkeypatch):
    monkeypatch.setattr(claude_cli.platforms, "SYSTEM", "win32")
    monkeypatch.setattr(claude_cli.shutil, "which", lambda name, path=None: "C:/npm/claude.cmd")
    with pytest.raises(RuntimeError, match="claude.exe"):
        claude_cli.find_claude()
    with pytest.raises(common.BridgeError, match="claude.exe"):
        common.claude_argv()


def test_path_and_provider_come_from_the_login_shell(mac, monkeypatch, caplog):
    monkeypatch.delenv("TERM", raising=False)
    monkeypatch.setenv("PATH", "/usr/bin")
    monkeypatch.setattr(claude_cli.os, "pathsep", ":")
    out = (f"Welcome!\n{claude_cli._SHELL_MARK}PATH=/opt/tools:/usr/bin\0ANTHROPIC_AUTH_TOKEN={TOKEN}\0"
           "CLAUDE_CODE_USE_BEDROCK=1\0SECRET_OF_SOMETHING=x\0MULTI=a\nb\0").encode()
    monkeypatch.setattr(claude_cli.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, out, b""))
    # Set and delete, so that monkeypatch also removes what the function adds.
    for name in ("ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK"):
        monkeypatch.setenv(name, "x")
        monkeypatch.delenv(name)
    with caplog.at_level("INFO"):
        claude_cli.adopt_login_shell()
    env = claude_cli.os.environ
    assert env["PATH"].startswith("/opt/tools:/usr/bin") and "homebrew" in env["PATH"]
    assert env["ANTHROPIC_AUTH_TOKEN"] == TOKEN and env["CLAUDE_CODE_USE_BEDROCK"] == "1"
    assert "SECRET_OF_SOMETHING" not in env and TOKEN not in caplog.text


def test_a_job_in_the_profile_that_never_ends_costs_nothing_but_time(mac, monkeypatch):
    monkeypatch.delenv("TERM", raising=False)
    monkeypatch.setenv("PATH", "/usr/bin")

    def run(*args, **kwargs):
        raise subprocess.TimeoutExpired("zsh", 8, output=f"{claude_cli._SHELL_MARK}PATH=/opt/tools\0".encode())

    monkeypatch.setattr(claude_cli.subprocess, "run", run)
    claude_cli.adopt_login_shell()
    assert claude_cli.os.environ["PATH"].startswith("/opt/tools")


def test_a_broken_shell_profile_does_not_stop_the_app(mac, monkeypatch):
    monkeypatch.delenv("TERM", raising=False)
    monkeypatch.setenv("PATH", "/usr/bin")

    def run(*args, **kwargs):
        raise subprocess.TimeoutExpired("zsh", 10)

    monkeypatch.setattr(claude_cli.subprocess, "run", run)
    claude_cli.adopt_login_shell()
    assert "homebrew" in claude_cli.os.environ["PATH"]


def test_nothing_asks_a_shell_on_windows(monkeypatch):
    monkeypatch.setattr(claude_cli.platforms, "SYSTEM", "win32")
    monkeypatch.setattr(claude_cli.subprocess, "run", lambda *a, **k: pytest.fail("started a shell"))
    claude_cli.adopt_login_shell()


def test_the_fake_engine_of_the_window_still_starts():
    done = subprocess.run([sys.executable, "app/fake_engine.py"], input=b'{"type": "hello"}\n', capture_output=True, timeout=30)
    assert b'"status"' in done.stdout, done.stderr
