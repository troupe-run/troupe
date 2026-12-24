"""The git adapter's operations on a person step's branch (spec: vcs, person-steps; person-steps
design D11, D12).

A person step's worktree is a ``git worktree`` on a new branch of its own, made with
``--no-checkout`` as a run's is, so git writes no file and runs no hook; troupe fills it as it fills
any worktree. The performance's work so far is then committed on that branch as troupe's commit,
so the person's own commit can be checked for descending from it and diffed against it.

Nothing to commit makes no commit: the worktree's tree is compared with its HEAD's first, so the
branch stays where it is. Otherwise it's ``git commit``, as the person running troupe would commit:
their identity, their signing configuration and their hooks, none overridden, with their whole
environment but the repository-location variables (``GIT_COMMIT_ENVIRONMENT``; owner, 2026-12-24,
person-steps design D12). A hook that fails, or signing that does, refuses it as vcs.failed, with
git's output. The hooks run on the work as committed, hook files and hook config an agent changed
included: troupe pauses for none of them (owner, 2026-12-25, person-steps design D12).

Deleting the branch is ``git update-ref -d`` with the commit expected, so a branch that moved since
troupe last looked is never deleted, after ``git worktree list`` says it's checked out nowhere.
A name from the person's command line is resolved only by ``resolve_commit``, after
``--end-of-options``; a branch is always passed as its full ref. The other operations take commit
ids, as ``resolve_commit`` gives them or events record them, so none is read as an option.
"""

from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from troupe.core.vcs import BranchKept, Captured
from troupe.platform.processes import Completed
from troupe_vcs_git import defaults

if TYPE_CHECKING:
    from troupe_vcs_git import GitAdapter
    from troupe_vcs_git.worktrees import Worktrees

_HEADS = "refs/heads/"
_UNKNOWN = 128
"""git's exit status for a name that isn't a commit, or an ancestry it can't read."""
_NOT_ANCESTOR = 1


class Branches:
    """A person step's branch operations, run through one adapter's git and its worktree
    operations."""

    def __init__(self, adapter: GitAdapter, worktrees: Worktrees) -> None:
        self.adapter = adapter
        self.worktrees = worktrees

    def _git(
        self, cwd: Path | None, *args: str, allow: Sequence[int] = (0,), input: bytes | None = None
    ) -> Completed:
        return self.adapter.git_in(
            self.adapter.theatre if cwd is None else cwd,
            *args,
            allow=allow,
            input=input,
            timeout=self.adapter.worktree_timeout,
            max_output_bytes=self.adapter.worktree_max_output_bytes,
        )

    def _out(self, completed: Completed) -> str:
        return completed.stdout.decode("utf-8").strip()

    def add_branch_worktree(self, path: Path, branch: str, at: str) -> None:
        # -b refuses a branch that exists, changing nothing (git checks before it writes).
        self._git(None, "worktree", "add", "--no-checkout", "-b", branch, str(path), at)

    def uncommitted_in(self, path: Path) -> tuple[str, ...]:
        return self.worktrees.differing_in(path)

    def commit_worktree(self, path: Path, message: str) -> str | None:
        self._git(path, "add", "-A")
        tree = self._out(self._git(path, "write-tree"))
        if tree == self._out(self._git(path, "rev-parse", "--verify", "HEAD^{tree}")):
            return None
        self.adapter.git_in(
            path,
            "commit",
            "--quiet",
            "--file=-",
            input=message.encode(),
            timeout=self.adapter.worktree_timeout,
            max_output_bytes=self.adapter.worktree_max_output_bytes,
            policy=defaults.GIT_COMMIT_ENVIRONMENT,
        )
        return self._out(self._git(path, "rev-parse", "--verify", "HEAD^{commit}"))

    def resolve_commit(self, name: str) -> str | None:
        found = self._git(
            None,
            "rev-parse",
            "--verify",
            "--quiet",
            "--end-of-options",
            f"{name}^{{commit}}",
            allow=(0, 1, _UNKNOWN),
        )
        return self._out(found) if found.returncode == 0 else None

    def descends(self, commit: str, base: str) -> bool:
        checked = self._git(
            None, "merge-base", "--is-ancestor", base, commit, allow=(0, _NOT_ANCESTOR)
        )
        return checked.returncode == 0

    def commits_since(self, base: str, tip: str) -> int:
        return int(self._out(self._git(None, "rev-list", "--count", f"{base}..{tip}")))

    def capture_commits(
        self, base: str, commit: str, leave_out: tuple[str, ...], out: Path
    ) -> Captured:
        # From the repository's top, as ``capture`` runs at a worktree's: a theatre in a
        # subdirectory still captures the whole commit, and ``leave_out`` is from the top too.
        top = self.worktrees.repository_top()
        return self.worktrees.diff_between(top, base, commit, leave_out, out)

    def branch_tip(self, branch: str) -> str | None:
        found = self._git(
            None, "rev-parse", "--verify", "--quiet", f"{_HEADS}{branch}", allow=(0, 1)
        )
        return self._out(found) if found.returncode == 0 else None

    def checked_out(self, branch: str) -> tuple[Path, ...]:
        """Every worktree, the main checkout included, that has ``branch`` checked out."""
        listed = self._git(None, "worktree", "list", "--porcelain", "-z").stdout.decode("utf-8")
        found: list[Path] = []
        path: str | None = None
        for field in listed.split("\0"):
            if field.startswith("worktree "):
                path = field.removeprefix("worktree ")
            elif field == f"branch {_HEADS}{branch}" and path is not None:
                found.append(Path(path))
        return tuple(found)

    def branch_kept(
        self, branch: str, expected: str, ignoring: Path | None = None
    ) -> BranchKept | None:
        tip = self.branch_tip(branch)
        if tip is None:
            return None
        if tip != expected:
            return BranchKept(tip)
        skip = ignoring.resolve() if ignoring is not None else None
        if at := tuple(path for path in self.checked_out(branch) if path.resolve() != skip):
            return BranchKept(tip, at)
        return None

    def delete_branch(self, branch: str, expected: str) -> BranchKept | None:
        # The same check a rehearsal makes (branch_kept), then the delete, only at ``expected``.
        kept = self.branch_kept(branch, expected)
        if kept is None and self.branch_tip(branch) is not None:
            self._git(None, "update-ref", "-d", f"{_HEADS}{branch}", expected)
        return kept
