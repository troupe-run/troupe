"""Each troupe command asks git a given question once (spec: vcs, "A command asks git each question
once"; git-once-per-command design D5; troupe#604).

``config set``, ``perform`` and ``approve`` run through the in-process CLI with ``GIT_TRACE`` on, so
git itself lists every command it ran. A spy on ``subprocess.Popen`` gives each one's directory,
which ``GIT_TRACE`` doesn't print. A command repeated with the same arguments in the same directory
fails the test, unless ``DELIBERATE`` names it, with why it's asked again."""

import json
import re
import shlex
import subprocess
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from cli_runs_shared import cli
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import ADA, ALLOW, INIT, OK, committed, script

MERGE_LOOKUP = ("rev-parse", "--git-path", "MERGE_HEAD")
HEAD_PARENTS = ("rev-parse", "HEAD^@")
UNMERGED = ("ls-files", "-u", "-z", "--")
LAYOUT = ("rev-parse", "--show-toplevel", "--show-prefix")
DIFF_FILES = ("apply", "--numstat", "-z")
DIFF_CHECK = ("apply", "--check")


@dataclass(frozen=True)
class Deliberate:
    """A question a command asks again on purpose: its arguments' start, the commands it's asked
    again in, at most how often (None: as often as the adapter's cache needs), and why."""

    starts: tuple[str, ...]
    commands: frozenset[str]
    most: int | None
    why: str


DELIBERATE = (
    Deliberate(
        ("rev-parse", "--git-common-dir", "--git-path", "HEAD"),
        frozenset({"config set", "perform", "approve"}),
        None,
        "the adapter's branch token locating the files it watches: its own cache reads again "
        "after a racy read (vcs spec, 'A state read at a racy time is read again'), so how often "
        "depends on timing",
    ),
    Deliberate(
        ("rev-parse", "HEAD", "--symbolic-full-name"),
        frozenset({"config set", "perform", "approve"}),
        None,
        "the adapter's branch-and-HEAD read: its own cache, read again after a racy read or when "
        "its token moves (git status refreshing the index moves it), so how often depends on "
        "timing",
    ),
    *(
        Deliberate(
            starts,
            frozenset({"perform"}),
            2,
            "perform syncs twice, a rehearsal and then the real sync just before the run, and "
            "each reads the merge state once: reusing the rehearsal's answer would act on a state "
            "read moments earlier (owner, through the orchestrator, 2026-12-02)",
        )
        for starts in (MERGE_LOOKUP, HEAD_PARENTS, UNMERGED)
    ),
    *(
        Deliberate(
            starts,
            frozenset({"perform"}),
            2,
            "the shared repository's state is snapshotted before the run and again after it, to "
            "see what the run changed there (worktree design D10)",
        )
        for starts in (
            ("for-each-ref",),
            ("rev-parse", "--git-common-dir", "--git-path", "config.worktree"),
        )
    ),
    *(
        Deliberate(
            starts,
            frozenset({"perform"}),
            2,
            "in the run's worktree, once filling it (its baseline) and once capturing the run's "
            "work: the worktree has changed in between",
        )
        for starts in (("add", "-A"), ("write-tree",))
    ),
)


@dataclass(frozen=True)
class Asked:
    """One git command: its arguments after ``git``, and where it ran."""

    argv: tuple[str, ...]
    where: str


def _deliberate(command: str, asked: Asked) -> Deliberate | None:
    return next(
        (
            known
            for known in DELIBERATE
            if command in known.commands and asked.argv[: len(known.starts)] == known.starts
        ),
        None,
    )


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Repo:
    made = committed(tmp_path)
    for name, value in {**made.env, **ADA, **ALLOW}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.chdir(made.path)
    return made


class Traced:
    """Runs CLI commands, recording every git command each one runs."""

    def __init__(self, repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.repo, self.tmp_path, self.monkeypatch = repo, tmp_path, monkeypatch

    def run(self, *argv: str, expect: int = 0) -> tuple[list[Asked], str]:
        trace = self.tmp_path / f"{len(list(self.tmp_path.glob('*.trace')))}.trace"
        spied: list[Asked] = []
        real = subprocess.Popen
        theatre = self.repo.path.resolve()

        def where(cwd: Any) -> str:  # noqa: ANN401
            path = Path(cwd).resolve() if cwd is not None else Path.cwd().resolve()
            if path == theatre:
                return "theatre"
            if (theatre / ".troupe" / "local" / "worktrees") in path.parents:
                return "worktree"
            return str(path)

        class Spy(real):  # type: ignore[valid-type, misc]
            def __init__(self, args: Any, *rest: Any, **options: Any) -> None:  # noqa: ANN401
                if args and Path(str(args[0])).stem == "git":
                    spied.append(Asked(tuple(map(str, args[1:])), where(options.get("cwd"))))
                super().__init__(args, *rest, **options)

        with self.monkeypatch.context() as patched:
            patched.setattr(subprocess, "Popen", Spy)
            patched.setenv("GIT_TRACE", str(trace))
            code, out, err = cli(*argv)
        assert code == expect, err
        traced = _top_level(trace)
        # Every command git ran is one troupe started: nothing reached git past the spy.
        assert [line[0] for line in traced] == [asked.argv[0] for asked in spied], (traced, spied)
        return spied, out


def _top_level(trace: Path) -> list[list[str]]:
    """Each command git traced, leaving out any a git command started itself."""
    lines = trace.read_text(encoding="utf-8", errors="replace").splitlines()
    found: list[list[str]] = []
    child = False
    for line in lines:
        if "trace: run_command:" in line:
            child = True
            continue
        if "trace: built-in: git " in line:
            if child:
                child = False
                continue
            found.append(shlex.split(line.split("trace: built-in: git ", 1)[1], posix=False))
    assert found, f"GIT_TRACE listed no git command in {trace}"
    return found


@pytest.fixture
def traced(repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Traced:
    (tmp_path / "traces").mkdir()
    return Traced(repo, tmp_path / "traces", monkeypatch)


def _repeats(command: str, asked: list[Asked]) -> dict[Asked, int]:
    """Each command asked more often than once and not on purpose, or more often than its
    purpose allows."""
    found: dict[Asked, int] = {}
    for one, times in Counter(asked).items():
        if times == 1:
            continue
        known = _deliberate(command, one)
        if known is None or (known.most is not None and times > known.most):
            found[one] = times
    return found


def _count(asked: list[Asked], starts: tuple[str, ...], where: str = "theatre") -> int:
    return sum(1 for one in asked if one.argv[: len(starts)] == starts and one.where == where)


def _gated_actor(repo: Repo) -> None:
    actor = {
        "runner": "scripted",
        "options": script(INIT, write("src/a.txt", "two\n"), OK),
        "expect": [],
        "effects": {"write": ["**"]},
        "workspace": "worktree",
        "approvers": ["director"],
    }
    (repo.path / "actor.json").write_text(json.dumps(actor), encoding="utf-8")


def test_config_set_asks_git_each_question_once(repo: Repo, traced: Traced) -> None:
    _gated_actor(repo)
    asked, _ = traced.run("config", "set", "actors.tester=@actor.json")
    assert _repeats("config set", asked) == {}
    assert _count(asked, MERGE_LOOKUP) == 1
    assert _count(asked, HEAD_PARENTS) == 1
    assert _count(asked, UNMERGED) == 1


def test_perform_asks_git_each_question_once_but_the_merge_state_once_per_sync(
    repo: Repo, traced: Traced
) -> None:
    _gated_actor(repo)
    traced.run("config", "set", "actors.tester=@actor.json")
    repo.commit_all("config")
    asked, _ = traced.run("perform", "tester", expect=4)  # 4: waiting at director's gate
    assert _repeats("perform", asked) == {}
    assert _count(asked, MERGE_LOOKUP) == 2
    assert _count(asked, HEAD_PARENTS) == 2
    assert _count(asked, LAYOUT, "worktree") == 1


def test_approve_asks_git_each_question_once(repo: Repo, traced: Traced) -> None:
    _gated_actor(repo)
    traced.run("config", "set", "actors.tester=@actor.json")
    repo.commit_all("config")
    traced.run("perform", "tester", expect=4)
    _, out = traced.run("status", "--json")
    run_id = re.search(r'"runId": ?"([0-9a-f-]{36})"', out)
    assert run_id is not None, out
    asked, _ = traced.run("approve", run_id.group(1))
    assert _repeats("approve", asked) == {}
    assert _count(asked, DIFF_FILES) == 1
    assert _count(asked, DIFF_CHECK) == 1
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "two\n"


def test_each_deliberate_repeat_is_still_asked_more_than_once_somewhere(
    repo: Repo, traced: Traced
) -> None:
    # A reason for a repeat that no longer happens would hide the next one: each entry must
    # still describe what a command does. The branch-and-HEAD reads repeat only when a read is
    # racy, so they may not repeat here.
    _gated_actor(repo)
    traced.run("config", "set", "actors.tester=@actor.json")
    repo.commit_all("config")
    asked, _ = traced.run("perform", "tester", expect=4)
    counts = Counter(asked)
    for known in DELIBERATE:
        if known.most is None:
            continue
        assert any(
            times > 1 and one.argv[: len(known.starts)] == known.starts
            for one, times in counts.items()
        ), known.why
