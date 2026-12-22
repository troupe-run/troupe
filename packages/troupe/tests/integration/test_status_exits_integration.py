"""Status and logs show each step's exit, its reason and where it went, and a performance an exit
ended says where and what settles it, through troupe's command line in process (spec:
status-and-logs, "Status and logs show each step's exit and where it went"; step-exits design D7,
D10, D11)."""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from cli_runs_shared import cli
from flowtesting import actor
from gitrepo import Repo
from protocol_schemas import PROTOCOL_BASE, validator_for
from run_workspaces_shared import write
from runtesting import ADA, ALLOW, INIT, OK, Harness, committed
from troupe.core.exit_codes import ExitCode

STATUS = validator_for(PROTOCOL_BASE + "client/status-result.schema.json")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Repo:
    made = committed(tmp_path)
    for name, value in {**made.env, **ADA, **ALLOW}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.chdir(made.path)
    return made


def _finish(exit_: str, reason: str) -> dict[str, Any]:
    return {"tool": {"name": "Finish", "input": {"exit": exit_, "reason": reason}}}


def _perform(repo: Repo, steps: dict[str, Any]) -> str:
    """Set the flow ``post`` with ``steps`` (``write`` first) and perform it: its short id."""
    flow = {"start": "write", "steps": steps}
    code, _, err = cli("config", "set", f"flows.post={json.dumps(flow)}")
    assert code == 0, err
    repo.commit_all("config")
    code, out, err = cli("perform", "post")
    [started] = re.findall(r"performance ([0-9a-f-]{36}) \(post", err)
    _performed.update(code=code, out=out, err=err)
    return str(started)[:8]


_performed: dict[str, Any] = {}
"""The last perform's exit code and standard output."""


def _status(short: str) -> list[str]:
    code, out, err = cli("status", short)
    assert code == ExitCode.OK, err
    return out.splitlines()


def test_status_and_logs_show_an_exit_chosen_its_reason_and_the_step_it_went_on_to(
    repo: Repo,
) -> None:
    # spec: status-and-logs, "A step that chose an exit"
    made = Harness(repo)
    actor(made, "writer", INIT, OK)
    actor(made, "editor", INIT, _finish("amend", "the intro repeats itself"), OK)
    short = _perform(
        repo,
        {
            "write": {"performer": "writer", "next": "review"},
            "review": {"performer": "editor", "next": {"approve": "land", "amend": "rewrite"}},
            "rewrite": {"performer": "writer"},
        },
    )
    said = '  exit: amend ("the intro repeats itself") on to rewrite'
    assert said in _status(short)
    assert "  exit: done on to review" in _status(short)
    assert "  exit: done to land" in _status(short)
    code, out, err = cli("logs", short)
    assert code == ExitCode.OK, err
    assert said in out.splitlines()
    code, out, err = cli("status", short, "--json")
    assert code == ExitCode.OK, err
    result = json.loads(out)
    assert list(STATUS.iter_errors(result)) == []
    [review] = [run for run in result["runs"] if run["step"] == "review"]
    assert review["exit"] == {
        "exit": "amend",
        "reason": "the intro repeats itself",
        "route": {"step": "rewrite"},
    }


def test_a_timed_out_performance_says_where_with_its_work_held_and_what_settles_it(
    repo: Repo,
) -> None:
    # spec: status-and-logs, "A timed-out performance"
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), {"hang": True})
    actor(made, "editor", INIT, OK)
    short = _perform(
        repo,
        {
            "write": {"performer": "writer", "timeout": "1s", "next": "review"},
            "review": {"performer": "editor"},
        },
    )
    [line] = [line for line in _status(short) if line.startswith(short)]
    assert line.endswith(
        f"timed-out at step write (exit timeout), its work held: troupe accept {short} or "
        f"troupe discard {short}"
    )
    assert "  exit: timeout, ending the performance timed-out" in _status(short)
    # spec: performances, "A timed-out performance"
    assert _performed["code"] == ExitCode.FAILURE
    assert (
        f"{short} timed out at step write: its work is held, and troupe accept" in _performed["out"]
    )


def test_an_exit_that_discarded_says_so_with_nothing_to_do(repo: Repo) -> None:
    # spec: status-and-logs, "An exit that discarded"
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "editor", INIT, _finish("reject", "it breaks main"), OK)
    short = _perform(
        repo,
        {
            "write": {"performer": "writer", "next": "review"},
            "review": {"performer": "editor", "next": {"done": "land", "reject": "discard"}},
        },
    )
    [line] = [line for line in _status(short) if line.startswith(short)]
    assert line.endswith("rejected at step review's exit reject, with nothing to do")
    assert '  exit: reject ("it breaks main") to discard' in _status(short)
    # spec: performances, "A discarding exit"
    assert _performed["code"] == ExitCode.FAILURE
    assert f"{short} ended at step review: its exit reject discarded the work" in _performed["out"]


def test_a_stopped_performance_names_its_step_exit_and_what_settles_it(repo: Repo) -> None:
    # spec: status-and-logs, "A stopped performance"
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "editor", INIT, _finish("hold", "wait for the release"), OK)
    short = _perform(
        repo,
        {
            "write": {"performer": "writer", "next": "review"},
            "review": {"performer": "editor", "next": {"done": "land", "hold": "stop"}},
        },
    )
    [line] = [line for line in _status(short) if line.startswith(short)]
    assert line.endswith(
        f"stopped at step review (exit hold), its work held: troupe accept {short} or "
        f"troupe discard {short}"
    )
    # spec: flows, "A step that stops"; performances, "A stopped performance"
    assert _performed["code"] == ExitCode.FAILURE
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") != "written\n"
    code, _, err = cli("accept", short)
    assert code == ExitCode.OK, err
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"


@pytest.mark.parametrize(("chose", "rewrote"), [("approve", False), ("amend", True)])
def test_the_same_step_s_exit_lands_the_work_or_takes_it_on_to_the_step_it_routes_to(
    repo: Repo, chose: str, *, rewrote: bool
) -> None:
    # spec: flows, "A step's work goes on by its exit", "A branch not taken"
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    edits = write("src/b.txt", "edited\n")
    actor(made, "editor", INIT, edits, _finish(chose, "why"), OK)
    short = _perform(repo, POST_TWO_WAYS)
    assert _performed["code"] == ExitCode.OK, _performed["err"]
    assert (repo.path / "src" / "b.txt").read_text(encoding="utf-8") == "edited\n"
    shown = "\n".join(_status(short))
    assert ("rewrite" in shown) is rewrote
    assert "troupe approve" not in shown


def test_an_exit_that_discards_lands_nothing(repo: Repo) -> None:
    # spec: flows, "Discarding at an exit"
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    edits = write("src/b.txt", "edited\n")
    actor(made, "editor", INIT, edits, _finish("reject", "no"), OK)
    short = _perform(
        repo,
        {
            "write": {"performer": "writer", "next": "review"},
            "review": {"performer": "editor", "next": {"done": "land", "reject": "discard"}},
        },
    )
    code, out, err = cli("status", "--json")
    assert code == ExitCode.OK, err
    assert json.loads(out)["cues"] == []
    [line] = [line for line in _status(short) if line.startswith(short)]
    assert line.endswith("rejected at step review's exit reject, with nothing to do")
    assert (repo.path / "src" / "b.txt").read_text(encoding="utf-8") != "edited\n"


POST_TWO_WAYS = {
    "write": {"performer": "writer", "next": "review"},
    "review": {"performer": "editor", "next": {"approve": "land", "amend": "rewrite"}},
    "rewrite": {"performer": "writer"},
}
