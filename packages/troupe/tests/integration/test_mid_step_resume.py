"""Resume carrying an agent's run on after a mid-step pause, through troupe's command line with
the scripted runner: the same run goes on from its conversation, and resume refuses what it can't
carry on (spec: pauses, "Resume carries an agent's run on as the same run", "An agent that waits
twice", "Resume refuses what it can't carry on"; runner-resume task 6.2)."""

import json
from typing import Any

from cli_runs_shared import cli, repo_fixture  # noqa: F401
from gitrepo import Repo
from storetesting import git_service
from troupe.core.exit_codes import ExitCode
from troupe.core.runs.queries import _recordings

INIT = {"event": {"type": "init", "runner": {"name": "scripted", "version": "0.1.0"}, "tools": []}}
OK = {"event": {"type": "result", "status": "ok", "message": "done"}}
RUN_TOPIC = "troupe.core.runs.aggregate:Run."


def _tester(repo: Repo, *steps: dict[str, Any]) -> None:
    repo.write("README.md", "a theatre\n")
    repo.commit_all()
    code, _, err = cli(
        "config",
        "set",
        "actors.tester.runner=scripted",
        "actors.tester.expect=[]",
        f"actors.tester.options.script.steps={json.dumps(list(steps))}",
        'actors.tester.tools=["wait"]',
    )
    assert code == 0, err


def _wait(call_id: str = "c7") -> dict[str, Any]:
    return {"tool": {"name": "wait", "input": {"for": "15m"}, "callId": call_id}}


def _history(repo: Repo) -> list[tuple[str, dict[str, Any]]]:
    recorded = [each for each in _recordings(git_service(repo)) if each.topic.startswith(RUN_TOPIC)]
    assert len({str(each.stream) for each in recorded}) == 1, "one run, carried on"
    return [
        (each.topic.rsplit(":", 1)[1], {**json.loads(each.state), "lineage": each.lineage or {}})
        for each in recorded
    ]


def _perform(repo: Repo) -> str:
    code, out, err = cli("perform", "tester")
    assert code == ExitCode.WAITING, err
    return out.split()[1].rstrip(":")[:8]


def test_resume_now_carries_tester_on_as_the_same_run_and_ends_it(repo: Repo) -> None:
    _tester(repo, INIT, _wait(), OK)
    short = _perform(repo)
    code, out, err = cli("resume", short, "--now", "--reason", "the build is done")
    assert code == ExitCode.OK, err
    history = _history(repo)
    topics = [topic for topic, _ in history]
    assert topics.count("Run.Started") == 1
    paused_at = topics.index("Run.Paused")
    assert topics[paused_at + 1] == "Run.Resumed"
    assert topics[-1] == "Run.Ended"
    [(_, resumed)] = [(t, s) for t, s in history if t == "Run.Resumed"]
    assert resumed["early"] is True
    assert resumed["lineage"]["reason"] == "the build is done"
    seqs = [s["seq"] for t, s in history if t == "Run.Reported"]
    assert seqs == list(range(len(seqs)))  # the resumed part numbers on from the paused result
    [(_, ended)] = [(t, s) for t, s in history if t == "Run.Ended"]
    assert ended["outcome"]["outcome"] == "succeeded"
    assert "succeeded" in out


def test_resume_before_the_wait_is_due_is_refused_and_tester_still_waits(repo: Repo) -> None:
    _tester(repo, INIT, _wait(), OK)
    short = _perform(repo)
    code, _, err = cli("resume", short)
    assert code != ExitCode.OK
    assert "which hasn't come yet" in err
    assert f"troupe resume {short} --now --reason" in err
    assert [topic for topic, _ in _history(repo)][-1] == "Run.Paused"


def test_an_agent_that_waits_twice_is_paused_twice_and_carried_on_twice(repo: Repo) -> None:
    _tester(repo, INIT, _wait("c7"), _wait("c8"), OK)
    short = _perform(repo)
    code, _, err = cli("resume", short, "--now", "--reason", "first")
    assert code == ExitCode.WAITING, err
    assert "tester called wait: waiting until" in err
    code, _, err = cli("resume", short, "--now", "--reason", "second")
    assert code == ExitCode.OK, err
    history = _history(repo)
    pauses = [state for topic, state in history if topic == "Run.Paused"]
    assert [pause["call"]["callId"] for pause in pauses] == ["c7", "c8"]
    assert [topic for topic, _ in history if topic in ("Run.Paused", "Run.Resumed")] == [
        "Run.Paused",
        "Run.Resumed",
        "Run.Paused",
        "Run.Resumed",
    ]
    assert history[-1][0] == "Run.Ended"


def test_the_call_s_result_carries_the_wait_s_output(repo: Repo) -> None:
    # The scripted runner ends its run with an error unless the result holds early: yes.
    waits = {"tool": {**_wait()["tool"], "resumed": {"early": "yes"}}}
    _tester(repo, INIT, waits, OK)
    short = _perform(repo)
    code, _, err = cli("resume", short, "--now", "--reason", "now")
    assert code == ExitCode.OK, err


def test_resume_refuses_a_run_whose_conversation_is_gone(repo: Repo) -> None:
    _tester(repo, INIT, _wait(), OK)
    short = _perform(repo)
    [(_, paused)] = [(t, s) for t, s in _history(repo) if t == "Run.Paused"]
    digest = paused["conversation"].removeprefix("sha256:")
    [stored] = [path for path in (repo.path / ".troupe").rglob("*") if digest in path.name]
    stored.unlink()
    code, _, err = cli("resume", short, "--now", "--reason", "now")
    assert code == ExitCode.FAILURE
    assert "can't be carried on: its conversation" in err
    assert f"troupe discard {short}" in err
    assert [topic for topic, _ in _history(repo)][-1] == "Run.Paused"
