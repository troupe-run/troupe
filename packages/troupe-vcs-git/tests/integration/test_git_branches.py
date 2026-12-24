"""The git adapter's operations on a person step's branch, against real repositories (spec: vcs,
"A branch worktree makes exactly its branch", "The VCS port can make and read a person step's
branch", "The VCS port deletes a branch only at the tip it expects"; person-steps design D11,
D12)."""

from pathlib import Path

import pytest

from git_worktrees_shared import (
    adapter,
    git_in,
    put,
    repo_fixture,  # noqa: F401
)
from gitrepo import Repo
from troupe.core.errors import TroupeError
from troupe.core.files import clone_file
from troupe.core.vcs import BranchKept
from troupe_vcs_git import GitAdapter

BRANCH = "troupe/p1/review-1"


def branch_worktree(repo: Repo, name: str = "wt") -> tuple[GitAdapter, Path, str]:
    """A filled worktree of ``repo`` on the new branch BRANCH at its HEAD, and that commit."""
    git = adapter(repo)
    path = repo.path / ".troupe" / "local" / "worktrees" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    base = git.head()
    assert base is not None
    git.add_branch_worktree(path, BRANCH, base)
    git.fill_worktree(path, clone_file, frozenset(git.differing_from_head()))
    return git, path, base


def write(path: Path, relative: str, text: str) -> None:
    target = path / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(text.encode("utf-8"))


def commit_by_hand(repo: Repo, path: Path, message: str) -> str:
    git_in(repo, path, "add", "-A")
    git_in(repo, path, "commit", "--quiet", "--no-verify", "-m", message)
    return git_in(repo, path, "rev-parse", "HEAD").strip()


# Requirement: A branch worktree makes exactly its branch


def test_a_branch_worktree_adds_exactly_its_branch(repo: Repo) -> None:
    before = set(repo.git("for-each-ref", "--format=%(refname)").split())
    git, path, base = branch_worktree(repo)
    after = set(repo.git("for-each-ref", "--format=%(refname)").split())
    assert after - before == {f"refs/heads/{BRANCH}"}
    assert before - after == set()
    assert git_in(repo, path, "branch", "--show-current").strip() == BRANCH
    assert git.branch_tip(BRANCH) == base
    assert (path / "src" / "a.txt").read_bytes() == b"one\n"


def test_a_branch_that_exists_is_refused_and_nothing_changes(repo: Repo) -> None:
    git, _, base = branch_worktree(repo)
    worktrees = repo.git("worktree", "list")
    other = repo.path / ".troupe" / "local" / "worktrees" / "other"
    with pytest.raises(TroupeError) as raised:
        git.add_branch_worktree(other, BRANCH, base)
    assert raised.value.code == "vcs.failed"
    assert repo.git("worktree", "list") == worktrees
    assert not other.exists()


# Requirement: The VCS port can make and read a person step's branch


def as_ada(repo: Repo) -> None:
    """Give the repository the identity the person running troupe commits as."""
    repo.git("config", "user.name", "Ada")
    repo.git("config", "user.email", "ada@example.com")


def hook(repo: Repo, name: str, script: str) -> None:
    hooks = repo.path / ".git" / "hooks"
    hooks.mkdir(exist_ok=True)
    path = hooks / name
    path.write_bytes(f"#!/bin/sh\n{script}\n".encode())
    path.chmod(0o755)


def test_the_commit_holds_the_work_as_the_person_and_moves_only_its_branch(repo: Repo) -> None:
    as_ada(repo)
    git, path, base = branch_worktree(repo)
    head = repo.git("rev-parse", "HEAD").strip()
    write(path, "src/a.txt", "two\n")
    write(path, "post.md", "# post\n")
    commit = git.commit_worktree(path, "troupe: the work so far")
    assert commit is not None
    assert git.branch_tip(BRANCH) == commit
    assert git.descends(commit, base)
    assert git.commits_since(base, commit) == 1
    assert repo.git("rev-parse", "HEAD").strip() == head  # the theatre's branch hasn't moved
    shown = git_in(repo, path, "log", "-1", "--format=%an <%ae>|%cn <%ce>|%s")
    ada = "Ada <ada@example.com>"
    assert shown.strip() == f"{ada}|{ada}|troupe: the work so far"
    assert git.uncommitted_in(path) == ()


def test_the_persons_hooks_run_on_the_commit(repo: Repo) -> None:
    as_ada(repo)
    marker = repo.path.parent / "hook-ran"
    hook(repo, "pre-commit", f"touch '{marker.as_posix()}'")
    git, path, _ = branch_worktree(repo)
    write(path, "post.md", "# post\n")
    assert git.commit_worktree(path, "troupe: the work so far") is not None
    assert marker.exists()


def test_a_failing_hook_refuses_the_commit_and_leaves_the_branch(repo: Repo) -> None:
    as_ada(repo)
    hook(repo, "pre-commit", "echo 'lint failed' >&2; exit 1")
    git, path, base = branch_worktree(repo)
    write(path, "post.md", "# post\n")
    with pytest.raises(TroupeError) as raised:
        git.commit_worktree(path, "troupe: the work so far")
    assert raised.value.code == "vcs.failed"
    assert git.branch_tip(BRANCH) == base


def test_the_persons_signing_configuration_applies(repo: Repo) -> None:
    as_ada(repo)
    repo.git("config", "commit.gpgsign", "true")
    repo.git("config", "gpg.program", str(repo.path.parent / "no-such-gpg"))
    git, path, base = branch_worktree(repo)
    write(path, "post.md", "# post\n")
    with pytest.raises(TroupeError) as raised:
        git.commit_worktree(path, "troupe: the work so far")
    assert raised.value.code == "vcs.failed"
    assert git.branch_tip(BRANCH) == base


def test_the_commit_gets_the_persons_whole_environment_but_the_repositorys_location(
    repo: Repo, tmp_path: Path
) -> None:
    as_ada(repo)
    seen = repo.path.parent / "hook-env"
    hook(repo, "pre-commit", f"echo \"$LINT_TOKEN|$GIT_DIR\" > '{seen.as_posix()}'")
    elsewhere = tmp_path / "elsewhere.git"
    git = GitAdapter(
        repo.path,
        source={**repo.env, "LINT_TOKEN": "t0k", "GIT_DIR": str(elsewhere)},
    )
    path = repo.path / ".troupe" / "local" / "worktrees" / "wt"
    path.parent.mkdir(parents=True, exist_ok=True)
    base = git.head()
    assert base is not None
    git.add_branch_worktree(path, BRANCH, base)
    git.fill_worktree(path, clone_file, frozenset(git.differing_from_head()))
    write(path, "post.md", "# post\n")
    commit = git.commit_worktree(path, "troupe: the work so far")
    assert commit is not None
    assert git.branch_tip(BRANCH) == commit
    # The hook saw a variable outside git's usual policy, and git's own GIT_DIR for the worktree.
    lint, git_dir = seen.read_text(encoding="utf-8").strip().split("|")
    assert lint == "t0k"
    assert Path(git_dir).resolve() != elsewhere.resolve()
    assert not elsewhere.exists()


def tracked_hooks(repo: Repo, directory: str = ".githooks") -> Path:
    """A repository whose hooks are tracked in ``directory``, with core.hooksPath pointing there,
    and a pre-commit hook there that leaves a marker."""
    marker = repo.path.parent / "tracked-hook-ran"
    put(repo, f"{directory}/pre-commit", f"#!/bin/sh\ntouch '{marker.as_posix()}'\n")
    (repo.path / directory / "pre-commit").chmod(0o755)
    repo.commit_all("tracked hooks")
    repo.git("config", "core.hooksPath", directory)
    return marker


def test_a_tracked_hook_the_work_so_far_changes_runs_as_changed(repo: Repo) -> None:
    # troupe pauses for no hook file: the person's hooks run on the work as committed, an
    # agent's change to them included (owner, 2026-12-25, person-steps design D12).
    as_ada(repo)
    original = tracked_hooks(repo)
    git, path, _ = branch_worktree(repo)
    changed = repo.path.parent / "changed-hook-ran"
    write(path, ".githooks/pre-commit", f"#!/bin/sh\ntouch '{changed.as_posix()}'\n")
    (path / ".githooks" / "pre-commit").chmod(0o755)
    write(path, "post.md", "# post\n")
    assert git.commit_worktree(path, "troupe: the work so far") is not None
    assert changed.exists()
    assert not original.exists()


def test_an_unchanged_tracked_hook_runs_on_the_commit(repo: Repo) -> None:
    as_ada(repo)
    marker = tracked_hooks(repo)
    git, path, _ = branch_worktree(repo)
    write(path, "post.md", "# post\n")
    assert git.commit_worktree(path, "troupe: the work so far") is not None
    assert marker.exists()


def test_nothing_to_commit_makes_no_commit_and_leaves_the_branch(repo: Repo) -> None:
    as_ada(repo)
    hook(repo, "pre-commit", "exit 1")  # never reached: there's nothing to commit
    git, path, base = branch_worktree(repo)
    assert git.commit_worktree(path, "nothing") is None
    assert git.branch_tip(BRANCH) == base


def test_descent_and_the_count_between(repo: Repo) -> None:
    git, path, base = branch_worktree(repo)
    write(path, "one.txt", "1\n")
    c1 = commit_by_hand(repo, path, "c1")
    write(path, "two.txt", "2\n")
    c2 = commit_by_hand(repo, path, "c2")
    assert git.descends(c2, c1)
    assert git.descends(c2, base)
    assert git.descends(c1, c1)
    assert not git.descends(c1, c2)
    assert git.commits_since(c1, c2) == 1
    assert git.commits_since(base, c2) == 2


def test_a_commit_off_another_line_doesnt_descend(repo: Repo) -> None:
    git, path, base = branch_worktree(repo)
    write(path, "one.txt", "1\n")
    on_branch = commit_by_hand(repo, path, "on the branch")
    put(repo, "elsewhere.txt", "x\n")
    elsewhere = repo.commit_all("elsewhere")
    assert not git.descends(elsewhere, on_branch)
    assert git.descends(elsewhere, base)


def test_any_revision_naming_a_commit_resolves_and_nothing_else(repo: Repo) -> None:
    git, path, base = branch_worktree(repo)
    write(path, "one.txt", "1\n")
    commit = commit_by_hand(repo, path, "c1")
    repo.git("tag", "reviewed", commit)
    assert git.resolve_commit(BRANCH) == commit
    assert git.resolve_commit(commit) == commit
    assert git.resolve_commit(commit[:12]) == commit
    assert git.resolve_commit("reviewed") == commit
    assert git.resolve_commit(f"{BRANCH}~1") == base
    assert git.resolve_commit("nope") is None
    assert git.resolve_commit("--all") is None  # never read as an option
    tree = repo.git("rev-parse", "HEAD^{tree}").strip()
    assert git.resolve_commit(tree) is None  # a tree isn't a commit


def test_uncommitted_changes_in_the_worktree_are_named(repo: Repo) -> None:
    git, path, _ = branch_worktree(repo)
    assert git.uncommitted_in(path) == ()
    write(path, "src/a.txt", "changed\n")
    write(path, "new.txt", "new\n")
    write(path, "build/out.bin", "ignored\n")
    assert sorted(git.uncommitted_in(path)) == ["new.txt", "src/a.txt"]


def test_the_diff_between_two_commits_is_captured_with_troupe_left_out(
    repo: Repo, tmp_path: Path
) -> None:
    git, path, base = branch_worktree(repo)
    write(path, "src/a.txt", "two\n")
    write(path, "post.md", "# post\n")
    (path / "src" / "b.txt").unlink()
    write(path, ".troupe/performance/1-write/step.json", "{}\n")
    commit = commit_by_hand(repo, path, "the person's work")
    out = tmp_path / "step.diff"
    captured = git.capture_commits(base, commit, (".troupe",), out)
    assert (captured.added, captured.modified, captured.deleted) == (
        ("post.md",),
        ("src/a.txt",),
        ("src/b.txt",),
    )
    assert captured.left_out == (".troupe/performance/1-write/step.json",)
    assert b".troupe/performance" not in out.read_bytes()
    checked = git.check_apply(out)
    assert checked.applies
    git.apply(out, checked)
    assert (repo.path / "post.md").read_bytes() == b"# post\n"
    assert not (repo.path / "src" / "b.txt").exists()


def test_a_theatre_in_a_subdirectory_captures_the_whole_commit(repo: Repo, tmp_path: Path) -> None:
    put(repo, "apps/theatre/a.txt", "a\n")
    repo.commit_all("a theatre in a subdirectory")
    git = GitAdapter(repo.path / "apps" / "theatre", source=repo.env)
    path = tmp_path / "wt"
    base = git.head()
    assert base is not None
    git.add_branch_worktree(path, BRANCH, base)
    git.fill_worktree(path, clone_file, frozenset(git.differing_from_head()))
    write(path, "lib/x.py", "x = 1\n")  # outside the theatre's directory
    write(path, "apps/theatre/a.txt", "b\n")
    write(path, "apps/theatre/.troupe/performance/step.json", "{}\n")
    commit = commit_by_hand(repo, path, "the person's work")
    captured = git.capture_commits(base, commit, ("apps/theatre/.troupe",), tmp_path / "step.diff")
    assert (captured.added, captured.modified) == (("lib/x.py",), ("apps/theatre/a.txt",))
    assert captured.left_out == ("apps/theatre/.troupe/performance/step.json",)


def test_nothing_between_a_commit_and_itself(repo: Repo, tmp_path: Path) -> None:
    git, _, base = branch_worktree(repo)
    captured = git.capture_commits(base, base, (".troupe",), tmp_path / "none.diff")
    assert captured.empty


# Requirement: The VCS port deletes a branch only at the tip it expects


def test_a_branch_at_its_expected_tip_checked_out_nowhere_is_deleted(repo: Repo) -> None:
    git, path, base = branch_worktree(repo)
    git.remove_worktree(path)
    assert git.delete_branch(BRANCH, base) is None
    assert git.branch_tip(BRANCH) is None
    assert BRANCH not in repo.git("branch", "--list")


def test_a_branch_that_moved_is_kept_naming_its_tip(repo: Repo) -> None:
    git, path, base = branch_worktree(repo)
    write(path, "one.txt", "1\n")
    moved = commit_by_hand(repo, path, "after done")
    git.remove_worktree(path)
    assert git.delete_branch(BRANCH, base) == BranchKept(moved)
    assert git.branch_tip(BRANCH) == moved


def test_a_branch_checked_out_in_a_worktree_is_kept_naming_it(repo: Repo) -> None:
    git, path, base = branch_worktree(repo)
    kept = git.delete_branch(BRANCH, base)
    assert kept is not None
    assert kept.tip == base
    assert [p.resolve() for p in kept.checked_out] == [path.resolve()]
    assert git.branch_tip(BRANCH) == base


def test_a_branch_checked_out_in_the_main_checkout_is_kept(repo: Repo) -> None:
    git, path, base = branch_worktree(repo)
    git.remove_worktree(path)
    repo.git("switch", "--quiet", BRANCH)
    kept = git.delete_branch(BRANCH, base)
    assert kept is not None
    assert [p.resolve() for p in kept.checked_out] == [repo.path.resolve()]


def test_branch_kept_checks_as_delete_does_and_deletes_nothing(repo: Repo) -> None:
    git, path, base = branch_worktree(repo)
    # Checked out in its own worktree, which a rehearsal ignores as the discard removes it first.
    assert git.branch_kept(BRANCH, base, path) is None
    kept = git.branch_kept(BRANCH, base)
    assert kept is not None
    assert [p.resolve() for p in kept.checked_out] == [path.resolve()]
    other = repo.path.parent / "other"
    repo.git("worktree", "add", "--quiet", "--force", str(other), BRANCH)
    elsewhere = git.branch_kept(BRANCH, base, path)
    assert elsewhere is not None
    assert [p.resolve() for p in elsewhere.checked_out] == [other.resolve()]
    write(path, "one.txt", "1\n")
    moved = commit_by_hand(repo, path, "after done")
    assert git.branch_kept(BRANCH, base, path) == BranchKept(moved)
    assert git.branch_kept("troupe/none/review-1", base) is None
    assert git.branch_tip(BRANCH) == moved


def test_a_branch_that_doesnt_exist_is_nothing_to_delete(repo: Repo) -> None:
    git = adapter(repo)
    head = git.head()
    assert head is not None
    assert git.delete_branch(BRANCH, head) is None
