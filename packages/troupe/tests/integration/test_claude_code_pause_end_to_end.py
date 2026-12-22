"""A Claude Code actor pauses mid-step and is carried on, through troupe's command line, with the
stand-in claude in its defer mode first on PATH: it runs the runner's real pause hook and MCP
server, and keeps its session under a CLAUDE_CONFIG_DIR of the test's own (spec:
claude-code-pausing, "The Claude Code runner can carry a run on"; pauses, "Perform exits 4 at a
pause", "Resume carries an agent's run on as the same run"; claude-code-resume task 10.1)."""

import json
import os
from pathlib import Path
from typing import Any

import pytest

import claude_stand_in
from cli_runs_shared import cli, repo_fixture  # noqa: F401
from gitrepo import Repo
from storetesting import git_service
from troupe.core.exit_codes import ExitCode
from troupe.core.runs.queries import _recordings

RUN_TOPIC = "troupe.core.runs.aggregate:Run."


@pytest.fixture
def config_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, repo: Repo) -> Path:
    """reviewer, on Claude Code, offered wait; the stand-in claude first on PATH, deferring a
    call to wait; and Claude Code's config directory, which the test checks is left empty."""
    bin_dir = tmp_path / "bin"
    claude_stand_in.install(bin_dir, defer='["wait", {"for": "15m"}]', cost="0.25")
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    config = tmp_path / "claude-config"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config))
    repo.write("README.md", "a theatre\n")
    repo.commit_all()
    code, _, err = cli(
        "config",
        "set",
        "actors.reviewer.runner=claude-code",
        "actors.reviewer.expect=[]",
        'actors.reviewer.tools=["wait"]',
    )
    assert code == 0, err
    return config


def _history(repo: Repo) -> list[tuple[str, dict[str, Any]]]:
    recorded = [each for each in _recordings(git_service(repo)) if each.topic.startswith(RUN_TOPIC)]
    assert len({str(each.stream) for each in recorded}) == 1, "one run, carried on"
    return [(each.topic.rsplit(":", 1)[1], json.loads(each.state)) for each in recorded]


def _sessions(config: Path) -> list[Path]:
    return sorted(config.glob("projects/*/*"))


def _perform() -> str:
    code, out, err = cli("perform", "reviewer")
    assert code == ExitCode.WAITING, err
    assert "reviewer called wait" in err
    return out.split()[1].rstrip(":")[:8]


def test_a_claude_code_actor_pauses_mid_step_and_is_carried_on_as_the_same_run(
    repo: Repo, config_dir: Path
) -> None:
    short = _perform()
    history = _history(repo)
    assert history[-1][0] == "Run.Paused"
    [(_, paused)] = [(t, s) for t, s in history if t == "Run.Paused"]
    assert paused["call"]["tool"] == "wait"
    assert paused["part"]["result"]["pause"] == {
        "callId": "toolu_wait",
        "tool": "wait",
        "input": {"for": "15m"},
    }
    assert _sessions(config_dir) == []  # kept in troupe's conversation, not Claude Code's

    code, out, err = cli("resume", short, "--now", "--reason", "the build is done")
    assert code == ExitCode.OK, err
    history = _history(repo)
    topics = [topic for topic, _ in history]
    assert topics.count("Run.Started") == 1
    assert topics[topics.index("Run.Paused") + 1] == "Run.Resumed"
    assert topics[-2:] == ["Run.Ended", "Run.Exited"]
    [(_, ended)] = [(t, s) for t, s in history if t == "Run.Ended"]
    assert ended["outcome"]["outcome"] == "succeeded"
    reported = [s["event"] for t, s in history if t == "Run.Reported"]
    assert [e["seq"] for e in reported] == list(range(len(reported)))
    results = [e for e in reported if e["type"] == "result"]
    # Each part reports its own cost, so troupe's sum is Claude Code's total: 0.25 a part.
    assert [r["costUsd"] for r in results] == [0.25, 0.25]
    resumed_at = next(i for i, e in enumerate(reported) if e["type"] == "init" and i > 0)
    assert reported[resumed_at + 1]["type"] == "tool_result"
    assert reported[resumed_at + 1]["callId"] == "toolu_wait"
    assert _sessions(config_dir) == []
    assert "succeeded" in out


def test_rehearsing_a_claude_code_actor_offered_wait_isnt_refused(
    repo: Repo, config_dir: Path
) -> None:
    code, out, err = cli("perform", "reviewer", "--rehearse")
    assert code == ExitCode.WOULD_CHANGE, err
    assert "would perform reviewer" in out


def test_discarding_a_paused_claude_code_run_leaves_no_session_in_claude_codes_config(
    repo: Repo, config_dir: Path
) -> None:
    # The session is kept only in troupe's conversation artifact, which discard keeps as it keeps
    # the transcript (#653); Claude Code's config directory never holds it once a part has ended.
    short = _perform()
    code, _, err = cli("discard", short)
    assert code == ExitCode.OK, err
    assert _sessions(config_dir) == []
    code, _, err = cli("resume", short, "--now", "--reason", "too late")
    assert code != ExitCode.OK
