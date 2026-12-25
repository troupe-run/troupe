"""The whole flow through troupe's command line against git (person-steps tasks 10.1): ``write``, a
scripted agent's step, then ``review``, sam's as ``editor``; sam sends it back with ``amend``,
``write`` runs again told why, and ``review``'s second visit waits on ``review-2``; sam commits
there and approves, the work lands, the logs and the landing's lineage name sam, the role and
each visit, and no step's branch or worktree is left; and an exit to a step at its visit limit,
refused, rehearsed and taken with ``--override`` (spec: person-steps, "An exit to a step at its
visit limit"; flows, "A person step's message is the next step's brief"; lineage; status-and-logs;
person-steps design D19)."""

import json
from pathlib import Path
from typing import Any

import pytest

from cli_runs_shared import cli
from configrecording import record_change
from flowtesting import ADA, actor, events
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import ALLOW, INIT, OK, Harness, committed
from storetesting import git_service
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config

SAM = {"TROUPE_ACTOR": "human:sam@example.com"}


@pytest.fixture
def made(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Harness:
    repo = committed(tmp_path)
    repo.git("config", "user.name", "Ada")
    repo.git("config", "user.email", "ada@example.com")
    harness = Harness(repo)
    actor(harness, "writer", INIT, write("post.md", "# post\n"), OK)
    store = git_service(repo, env={**ADA, **harness.env})
    flow: dict[str, Any] = {
        "start": "write",
        "steps": {
            "write": {"performer": "writer", "next": "review"},
            "review": {"performer": "editor", "next": {"approve": "land", "amend": "write"}},
        },
    }
    record_change(
        store,
        [
            (["roles"], {"editor": {"description": "Edits drafts"}}),
            (["people", "sam"], {"emails": ["sam@example.com"], "roles": ["editor"]}),
            (["flows", "publish"], flow),
        ],
    )
    flush(repo.path, read_config(store).config, {})
    repo.commit_all("config")
    for name, value in {**harness.env, **ADA, **ALLOW}.items():
        monkeypatch.setenv(name, value)
    # sam's commit in the worktree is theirs: a git that runs these tests from its own hook
    # exports its commit's identity, which would name its author instead.
    for name in (
        "GIT_AUTHOR_NAME",
        "GIT_AUTHOR_EMAIL",
        "GIT_COMMITTER_NAME",
        "GIT_COMMITTER_EMAIL",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(repo.path)
    return harness


def _worktree(repo: Repo, branch: str) -> Path:
    """The worktree git has ``branch`` checked out in."""
    listed = repo.git("worktree", "list", "--porcelain").split("\n\n")
    [found] = [entry for entry in listed if f"branch refs/heads/{branch}" in entry]
    return Path(found.splitlines()[0].removeprefix("worktree "))


def test_amend_then_approve_lands_with_lineage_logs_and_no_branch_left(
    made: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = made.repo
    code, out, err = cli("perform", "publish")
    assert code == 4, err
    performance = out.split("performance ", 1)[1].split(":", 1)[0]
    short = performance[:8]
    monkeypatch.setenv("TROUPE_ACTOR", SAM["TROUPE_ACTOR"])
    # sam sends it back: write runs again, and review's second visit waits on its own branch.
    code, out, err = cli("done", short, "--exit", "amend", "--message", "The intro is too long")
    assert code == 4, err
    second = f"troupe/{performance}/review-2"
    assert f"on the branch {second}" in out + err
    # sam commits on the second visit's branch and approves: the work lands.
    worktree = _worktree(repo, second)
    (worktree / "post.md").write_text("# post\n\nShorter.\n", "utf-8")
    repo.git("-C", str(worktree), "commit", "-q", "-am", "Shorten the intro")
    code, out, err = cli(
        "done", short, "--exit", "approve", "--commit", second, "--message", "Reads well"
    )
    assert code == 0, err
    assert (repo.path / "post.md").read_text("utf-8") == "# post\n\nShorter.\n"
    # The logs show each visit, who did review, and its exits.
    code, out, err = cli("logs", performance)
    assert code == 0, err
    for visit in (1, 2):
        branch = f"troupe/{performance}/review-{visit}"
        assert f"step review (editor): for a person who holds editor, on {branch}" in out
    assert 'exit: amend ("The intro is too long") on to write' in out
    assert 'exit: approve ("Reads well") to land' in out
    assert "done by sam, as editor (holds it)" in out
    # The landing's lineage names each step's visit, its exit, and sam as editor.
    code, out, err = cli("logs", performance, "--json")
    assert code == 0, err
    runs = [step["runId"] for step in json.loads(out)["steps"]]
    approvals = [
        approval
        for stream in (performance, *runs)
        for _, data in events(made, stream)
        for approval in data["_lineage"].get("approvals") or []
        if "step" in approval
    ]
    taken = [(a["step"], a["visit"], a["exit"]) for a in approvals]
    assert taken == [
        ("write", 1, "done"),
        ("review", 1, "amend"),
        ("write", 2, "done"),
        ("review", 2, "approve"),
    ]
    for approval in approvals:
        if approval["step"] == "review":
            assert approval["actor"]["person"]["handle"] == "sam"
            assert (approval["role"], approval["holder"]) == ("editor", True)
    # No step's branch or worktree is left.
    assert repo.git("for-each-ref", "--format=%(refname)", "refs/heads/troupe/").strip() == ""
    assert repo.git("worktree", "list", "--porcelain").count("worktree ") == 1


def test_an_exit_to_a_step_at_its_visit_limit_is_refused_then_taken_with_override(
    made: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TROUPE_SETTING_STEP_VISITS", "1")
    code, out, err = cli("perform", "publish")
    assert code == 4, err
    performance = out.split("performance ", 1)[1].split(":", 1)[0]
    short = performance[:8]
    monkeypatch.setenv("TROUPE_ACTOR", SAM["TROUPE_ACTOR"])
    amend = ("done", short, "--exit", "amend", "--message", "Still too long")
    # Refused, naming the limit, what set it and the exit still open, with both ways on.
    code, out, err = cli(*amend)
    assert code == 1, out + err
    assert "write has already run 1 time in this performance, its visit limit (set by " in err
    assert "TROUPE_SETTING_STEP_VISITS). The exit still open is approve." in err
    assert f'Choose it: troupe done {short} --exit approve --message "Still too long"' in err
    assert f'troupe done {short} --exit amend --message "Still too long" --override' in err
    # The rehearsal of the override says the step would exit failed, and the performance fail.
    code, out, err = cli(*amend, "--override", "--rehearse")
    assert code == 3, out + err
    assert "exit chosen: amend, to step write, which has already run 1 time, its visit " in out
    assert "  exit: failed → failed: the performance would fail, its work held" in out
    # With --override, review exits failed, and the performance fails with the limit's notice.
    code, out, err = cli(*amend, "--override")
    assert code == 1, out + err
    assert "So write doesn't run again, and review takes its failed exit instead" in err
    code, out, err = cli("logs", performance)
    assert code == 0, err
    assert (
        "  exit: failed (it chose amend, but write had already run 1 time, its visit limit), "
        "ending the performance failed"
    ) in out
    assert "done by sam, as editor (holds it): no commit" in out
