"""A person's step whose work so far changes a hook file, through troupe's command line (spec:
person-steps, "troupe prepares a person step's branch and worktree"; person-steps design D12):
troupe pauses for nothing it would infer from the repository's config. It commits the work so
far as the person, and their hooks run on it as an agent changed them (owner, 2026-12-25)."""

from pathlib import Path
from typing import Any

import pytest

from cli_runs_shared import cli
from configrecording import record_change
from flowtesting import ADA, actor
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import ALLOW, INIT, OK, Harness, committed
from storetesting import git_service
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config

SAM = {"TROUPE_ACTOR": "human:sam@example.com"}
HOOK = ".githooks/pre-commit"


def _hook(marker: Path, *, fails: bool = False) -> str:
    return f"#!/bin/sh\ntouch '{marker.as_posix()}'\n" + ("exit 1\n" if fails else "")


def _theatre(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, fails: bool = False) -> Repo:
    """A theatre whose pre-commit hook is tracked in .githooks, and a flow whose ``write`` step
    rewrites it before ``review``, a person's step for ``editor``, which sam holds."""
    made = committed(tmp_path)
    made.git("config", "user.name", "Ada")
    made.git("config", "user.email", "ada@example.com")
    hooks = made.path / ".githooks"
    hooks.mkdir()
    (hooks / "pre-commit").write_text(_hook(tmp_path / "original-ran"), "utf-8")
    (hooks / "pre-commit").chmod(0o755)
    made.commit_all("tracked hooks")
    made.git("config", "core.hooksPath", ".githooks")
    harness = Harness(made)
    rewritten = _hook(tmp_path / "rewritten-ran", fails=fails)
    actor(harness, "writer", INIT, write("post.md", "# post\n"), write(HOOK, rewritten), OK)
    store = git_service(made, env={**ADA, **harness.env})
    flow: dict[str, Any] = {
        "start": "write",
        "steps": {
            "write": {"performer": "writer", "next": "review"},
            "review": {"performer": "editor", "next": {"approve": "land", "reject": "discard"}},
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
    flush(made.path, read_config(store).config, {})
    made.commit_all("config")
    (tmp_path / "original-ran").unlink()  # the config's own commit ran the tracked hook
    for name, value in {**harness.env, **ADA, **ALLOW}.items():
        monkeypatch.setenv(name, value)
    # troupe's commit takes the person's whole environment (D12): a git that runs these tests from
    # its own hook exports its commit's identity, which would name its author, not ada.
    for name in (
        "GIT_AUTHOR_NAME",
        "GIT_AUTHOR_EMAIL",
        "GIT_COMMITTER_NAME",
        "GIT_COMMITTER_EMAIL",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(made.path)
    return made


def _branches(repo: Repo) -> str:
    return repo.git("for-each-ref", "--format=%(refname)", "refs/heads/troupe/").strip()


def test_a_changed_hook_runs_as_changed_with_no_pause(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _theatre(tmp_path, monkeypatch)
    code, out, err = cli("perform", "publish")
    assert code == 4, err
    assert "waits for a person who holds editor" in out
    assert "hook" not in out
    performance = out.split("performance ", 1)[1].split(":", 1)[0]
    # The work so far is committed as ada, running the hook as write changed it.
    assert (tmp_path / "rewritten-ran").exists()
    assert not (tmp_path / "original-ran").exists()
    [branch] = _branches(repo).splitlines()
    log = repo.git("log", "--format=%an|%s", f"HEAD..{branch}").strip().splitlines()
    assert len(log) == 1
    assert log[0].startswith("Ada|troupe: the work so far of performance")
    # The person then does the step as usual.
    monkeypatch.setenv("TROUPE_ACTOR", SAM["TROUPE_ACTOR"])
    code, _, err = cli("done", performance[:8], "--exit", "approve", "--message", "Reads well")
    assert code == 0, err
    assert (repo.path / "post.md").read_text("utf-8") == "# post\n"
    assert "rewritten-ran" in (repo.path / HOOK).read_text("utf-8")
    assert _branches(repo) == ""


def test_a_changed_hook_that_refuses_the_commit_ends_the_step_with_nothing_left(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _theatre(tmp_path, monkeypatch, fails=True)
    code, _, err = cli("perform", "publish")
    assert code != 0
    assert "couldn't commit the work so far" in err
    assert "If a hook refused it" in err
    assert (tmp_path / "rewritten-ran").exists()
    assert _branches(repo) == ""
