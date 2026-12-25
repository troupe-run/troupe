"""A flow with a wait, end to end through troupe's own command line, each command its own process
on the real clock: perform stops at the wait with exit 4, resume before it's due is refused, and
resume --now with a reason runs the last step and lands both actor steps' work (spec: pauses;
pause-and-resume tasks 8.1)."""

import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest

from cli_runs_shared import TROUPE
from core_allowance import WITHIN
from flowtesting import actor, flow
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import ADA, ALLOW, INIT, OK, Harness, committed


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _troupe(repo: Repo, *argv: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [*TROUPE, *argv],
        cwd=repo.path,
        env={**os.environ, **ADA, **ALLOW},
        capture_output=True,
        text=True,
        timeout=6 * WITHIN,
        check=False,
    )


def test_perform_pauses_resume_is_refused_before_due_and_now_lands_the_work(repo: Repo) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, write("src/b.txt", "reviewed\n"), OK)
    flow(
        made,
        "review",
        [{"actor": "writer"}, {"tool": "wait", "with": {"for": "10m"}}, {"actor": "reviewer"}],
    )

    performed = _troupe(repo, "perform", "review")
    assert performed.returncode == 4, performed.stderr
    assert "troupe: step wait: waiting until " in performed.stderr
    performance = performed.stdout.split()[1].rstrip(":")
    short = performance[:8]
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") != "written\n"

    status = _troupe(repo, "status", short, "--json")
    assert status.returncode == 0, status.stderr
    shown = json.loads(status.stdout)["performances"][0]
    assert (shown["state"], shown["cue"]["tool"], shown["cue"]["step"]) == (
        "waiting",
        "wait",
        "wait",
    )

    early = _troupe(repo, "resume", short)
    assert early.returncode == 1
    assert "which hasn't come yet" in early.stderr
    assert f"troupe resume {short} --now --reason" in early.stderr

    no_reason = _troupe(repo, "resume", short, "--now")
    assert no_reason.returncode == 2
    assert "--reason" in no_reason.stderr

    resumed = _troupe(repo, "resume", short, "--now", "--reason", "the build is green")
    assert resumed.returncode == 0, resumed.stderr
    assert "troupe: step reviewer: run " in resumed.stderr
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"
    assert (repo.path / "src" / "b.txt").read_text(encoding="utf-8") == "reviewed\n"

    logs = _troupe(repo, "logs", short)
    assert logs.returncode == 0, logs.stderr
    assert ", cut short: the build is green" in logs.stdout
    ended = json.loads(_troupe(repo, "status", short, "--json").stdout)["performances"][0]
    assert (ended["state"], ended["outcome"]) == ("ended", "completed")


def test_perform_and_resume_rehearse_a_flow_with_tool_steps_on_the_command_line(repo: Repo) -> None:
    # A tool step rehearses as its tool and inputs, in perform's rehearsal and in resume's of
    # the steps that remain (spec: tools, "Rehearsing a flow with a wait"; #676 review).
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    flow(
        made,
        "review",
        [
            {"actor": "writer"},
            {"tool": "wait", "with": {"for": "10m"}},
            {"tool": "wait", "with": {"for": "5m"}},
        ],
    )

    rehearsed = _troupe(repo, "perform", "review", "--rehearse")
    assert rehearsed.returncode == 3, rehearsed.stderr
    lines = rehearsed.stdout.splitlines()
    assert "step writer: would perform writer" in lines
    assert "step wait: would run the tool wait (for 10m)" in lines
    assert "step wait-2: would run the tool wait (for 5m)" in lines

    performed = _troupe(repo, "perform", "review")
    assert performed.returncode == 4, performed.stderr
    short = performed.stdout.split()[1].rstrip(":")[:8]
    again = _troupe(repo, "resume", short, "--now", "--reason", "checking", "--rehearse")
    assert again.returncode == 3, again.stderr
    assert "step wait-2: would run the tool wait (for 5m)" in again.stdout.splitlines()


def test_perform_and_resume_say_what_landed_after_a_tool_step_or_why_it_waits(repo: Repo) -> None:
    # The landing step's work kept at the flow's end is named with its files; a conflict there
    # names the files, how to settle it and the worktree (spec: cli, "Perform says where a
    # worktree run works"; #676 review; remove-gates D3).
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    flow(made, "quick", [{"actor": "writer"}, {"tool": "wait", "with": {"for": "0s"}}])
    flow(made, "slow", [{"actor": "writer"}, {"tool": "wait", "with": {"for": "10m"}}])

    quick = _troupe(repo, "perform", "quick")
    assert quick.returncode == 0, quick.stderr
    assert "changes landed, unstaged: src/a.txt." in quick.stderr

    repo.git("checkout", "--", "src")
    repo.git("clean", "-fdq", "--", "src")
    slow = _troupe(repo, "perform", "slow")
    assert slow.returncode == 4, slow.stderr
    short = slow.stdout.split()[1].rstrip(":")[:8]
    (repo.path / "src" / "a.txt").write_text("mine meanwhile\n", encoding="utf-8")
    resumed = _troupe(repo, "resume", short, "--now", "--reason", "go")
    assert resumed.returncode == 4, resumed.stderr
    assert "the landing conflicts in src/a.txt: troupe accept " in resumed.stderr
    assert "its worktree, .troupe/local/worktrees/" in resumed.stderr


def test_perform_pauses_at_a_wait_until_in_the_zone_tz_names(repo: Repo) -> None:
    # perform runs in its own process on the wall clock, so the wait ends on 1 January next year,
    # always still to come, rather than on a fixed date that one day passes (#768).
    year = datetime.now(UTC).year + 1
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    flow(
        made,
        "later",
        [{"actor": "writer"}, {"tool": "wait-until", "with": {"until": f"{year}-01-01T09:00"}}],
    )

    performed = subprocess.run(
        [*TROUPE, "perform", "later"],
        cwd=repo.path,
        env={**os.environ, **ADA, **ALLOW, "TZ": "Europe/London"},
        capture_output=True,
        text=True,
        timeout=6 * WITHIN,
        check=False,
    )
    assert performed.returncode == 4, performed.stderr
    assert "troupe: step wait-until: waiting until " in performed.stderr
    short = performed.stdout.split()[1].rstrip(":")[:8]
    shown = json.loads(_troupe(repo, "status", short, "--json").stdout)["performances"][0]
    # A local timestamp is read in TZ's zone: 09:00 in London on 1 January is 09:00 UTC.
    assert shown["cue"]["until"] == f"{year}-01-01T09:00:00+00:00"


def _perform_with_tz(
    repo: Repo, until: dict[str, str], tz: str
) -> subprocess.CompletedProcess[str]:
    made = Harness(repo)
    flow(made, "later", [{"tool": "wait-until", "with": until}])
    return subprocess.run(
        [*TROUPE, "perform", "later"],
        cwd=repo.path,
        env={**os.environ, **ADA, **ALLOW, "TZ": tz},
        capture_output=True,
        text=True,
        timeout=6 * WITHIN,
        check=False,
    )


# spec: tools, "A machine whose zone can't be named is refused when a step needs it"


def test_perform_with_a_tz_that_isnt_a_zone_name_is_refused(repo: Repo) -> None:
    performed = _perform_with_tz(repo, {"until": "09:00"}, "AEST-10AEDT")
    assert performed.returncode == 1, performed.stderr
    assert "TZ is set, but not to an IANA zone name" in performed.stderr
    assert "Set TZ to an IANA zone name" in performed.stderr


def test_perform_with_a_bad_tz_pauses_when_the_step_names_its_zone(repo: Repo) -> None:
    performed = _perform_with_tz(repo, {"until": "09:00", "zone": "Europe/London"}, "AEST-10AEDT")
    assert performed.returncode == 4, performed.stderr
    assert "troupe: step wait-until: waiting until " in performed.stderr
