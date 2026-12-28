import sys
import time
from pathlib import Path

import pytest

from voice.claude_cli import REFUSED, UNREACHABLE
from voice.brain import SIGN_IN, SIGN_IN_BUSY, Brain, claude_command, explain, system_prompt
from voice.config import Config

FAKE = [sys.executable, str(Path(__file__).with_name("fake_claude.py"))]


class Log:
    def __init__(self):
        self.text, self.done, self.errors, self.tools = {}, [], [], []
        self.brain = Brain(Config(), self, FAKE)

    def on_done(self, turn):
        self.done.append(turn)

    def on_error(self, turn, message):
        self.errors.append((turn, message))

    def on_tool(self, turn, tool_id, name):
        self.tools.append((turn, tool_id, name))

    def on_tool_result(self, turn, tool_id, failed):
        self.tools.append((turn, tool_id, failed))

    def on_text(self, turn, delta):
        self.text[turn] = self.text.get(turn, "") + delta


@pytest.fixture
def run():
    r = Log()
    yield r
    r.brain.close()


def wait(condition, timeout=5):
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.005)


def test_reply_is_streamed(run):
    run.brain.ask("hi", 1)
    wait(lambda: run.done == [1])
    assert run.text == {1: "echo hi"}


def test_warm_up_is_hidden(run):
    run.brain.warm_up()
    run.brain.ask("hi", 1)
    wait(lambda: 1 in run.done)
    assert run.text == {1: "echo hi"}


def test_new_turn_cancels_the_old_reply(run):
    run.brain.ask("slow", 1)
    wait(lambda: run.text.get(1))
    started = time.monotonic()
    run.brain.ask("new", 2)
    wait(lambda: run.done == [2])
    assert time.monotonic() - started < 1.5  # the slow reply needs over 2 s
    assert run.text[2] == "echo new" and run.errors == []


def test_crash_is_reported_and_the_next_turn_recovers(run):
    run.brain.ask("crash", 1)
    wait(lambda: run.errors)
    assert run.errors[0][0] == 1
    run.brain.ask("hi", 2)
    wait(lambda: run.done == [2])


def test_a_new_sign_in_is_picked_up_without_a_new_call(run, windows):
    run.brain.ask("pid", 1)
    wait(lambda: run.done == [1])
    run.brain.ask("signed out", 2)
    wait(lambda: run.errors)
    assert run.errors == [(2, SIGN_IN)]
    run.brain.ask("pid", 3)
    wait(lambda: run.done == [1, 3])
    assert run.text[1] != run.text[3]  # a new process reads the new sign-in


@pytest.mark.parametrize("problem, message", [("wrong key", REFUSED), ("no network", UNREACHABLE)])
def test_a_gateway_problem_is_reported_while_claude_still_tries(run, monkeypatch, problem, message):
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://llm.example.test")
    run.brain.ask(problem, 1)
    wait(lambda: run.errors)
    run.brain.ask("hi", 2)
    wait(lambda: run.done == [2])
    [(turn, shown)] = run.errors
    assert turn == 1 and shown.startswith(message) and run.text == {2: "echo hi"}


def test_retries_with_a_claude_account_are_left_to_claude(run):
    run.brain.ask("wrong key", 1)
    wait(lambda: run.text.get(1))
    assert run.errors == []


def test_only_sign_in_problems_are_reworded(windows):
    busy = "Failed to refresh OAuth token: another Claude Code process is refreshing it or exited mid-refresh."
    assert explain(busy) == SIGN_IN_BUSY
    assert explain("Not logged in · Please run /login") == SIGN_IN
    assert explain("usage limit reached") == "usage limit reached"


def test_feedback_is_collected_only_if_it_can_be_sent():
    assert "How to handle feedback" in system_prompt(Config())
    assert "How to handle feedback" not in system_prompt(Config(allow_messages=False))


def test_tool_use_is_reported(run):
    run.brain.ask("tool", 1)
    wait(lambda: run.done == [1])
    assert run.tools == [(1, "t1", "mcp__bridge__get_status"), (1, "t1", False)]


def test_the_real_command_allows_web_search_and_our_tools_and_no_permission_bypass(monkeypatch):
    monkeypatch.setattr("voice.brain.find_claude", lambda: "claude")  # it need not be installed
    command = claude_command(Config())
    assert command[command.index("--tools") + 1] == "WebSearch"
    assert command[command.index("--allowedTools") + 1] == "WebSearch,mcp__bridge,mcp__app"
    assert command[command.index("--permission-mode") + 1] == "dontAsk"
    assert "--strict-mcp-config" in command
    assert not any("skip-permissions" in part for part in command)
