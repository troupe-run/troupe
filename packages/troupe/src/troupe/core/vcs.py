"""The version-control port (spec: vcs; event-store design D1, D4, D7).

troupe reads the working tree's state only through a VCS adapter: the branch, HEAD, which files are
committed, and the identity the VCS is configured with. Adapters are separately packaged and found
by name through the ``troupe.vcs`` entry point group (load_vcs); troupe never imports one.

Paths given to and returned by an adapter are relative to the theatre, with ``/`` separators, except
where the worktree operations say otherwise.

The worktree operations (worktree-stage design D4, D10) are what a run's own worktree needs: a
checkout of HEAD made for one run, its changes captured as a diff, the diff applied to the theatre,
and the worktree removed. A theatre can sit in a subdirectory of its repository, so these speak in
paths relative to the repository's top level, and ``theatre_prefix`` says where the theatre is in
it. An adapter that can't make worktrees refuses each of them with vcs.worktrees-unsupported
(``worktrees_unsupported``).
"""

import importlib.metadata
import os
from collections.abc import Callable, Hashable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Protocol

from troupe.core import plugins
from troupe.core.errors import TroupeError

ENTRY_POINT_GROUP = "troupe.vcs"


Clone = Callable[[Path, Path], str]
"""Clones a file (the theatre's) to a path in a worktree and returns the mechanism it used:
troupe.platform.clones.clone_file, given through the core so adapters stay off the platform."""


@dataclass(frozen=True)
class Filled:
    """How a worktree's files were written."""

    mechanisms: tuple[str, ...]
    """The clone mechanisms used, sorted, each once: empty when every file was checked out."""
    cloned: int
    checked_out: int
    baseline: str
    """The tree of the worktree as the run starts, as the VCS sees it: what its diff is from."""


@dataclass(frozen=True)
class Captured:
    """What a worktree's diff holds, by repository-relative path, and what was left out of it."""

    added: tuple[str, ...]
    modified: tuple[str, ...]
    deleted: tuple[str, ...]
    left_out: tuple[str, ...]

    @property
    def empty(self) -> bool:
        return not (self.added or self.modified or self.deleted)


class FileStates(Protocol):
    """A reader of one directory's file states, located in its repository once and read as often
    as asked: the working tree's, or with ``at``, a tree's (git-once-per-command design D4)."""

    def __call__(self, at: str | None = None) -> Mapping[str, str]: ...


@dataclass(frozen=True)
class Applicability:
    """Whether a diff applies to the theatre's working tree: the files it changes, and those of them
    that don't apply cleanly (none, when it applies)."""

    files: tuple[str, ...]
    failing: tuple[str, ...]

    @property
    def applies(self) -> bool:
        return not self.failing


@dataclass(frozen=True)
class BranchKept:
    """Why a branch wasn't deleted: its tip isn't the commit it was expected at, or it's checked out
    in a worktree or checkout, each named (person-steps design D5)."""

    tip: str
    checked_out: tuple[Path, ...] = ()


SharedKind = Literal["refs", "config", "hooks"]
Change = Literal["added", "changed", "removed"]


@dataclass(frozen=True)
class SharedChange:
    name: str
    change: Change


@dataclass(frozen=True)
class SharedChanges:
    """What changed between two snapshots of the state every worktree shares (design D10)."""

    refs: tuple[SharedChange, ...] = ()
    config: tuple[SharedChange, ...] = ()
    hooks: tuple[SharedChange, ...] = ()

    @property
    def empty(self) -> bool:
        return not (self.refs or self.config or self.hooks)


def _compare(before: Mapping[str, str], after: Mapping[str, str]) -> tuple[SharedChange, ...]:
    changes = [
        SharedChange(
            name, "added" if name not in before else "removed" if name not in after else "changed"
        )
        for name in sorted(before.keys() | after.keys())
        if before.get(name) != after.get(name)
    ]
    return tuple(changes)


@dataclass(frozen=True)
class SharedState:
    """The state a repository's worktrees share: each ref and what it points to, each config file's
    hash, and each hook's hash and mode. An adapter with no shared state gives an empty one."""

    refs: Mapping[str, str] = field(default_factory=dict)
    config: Mapping[str, str] = field(default_factory=dict)
    hooks: Mapping[str, str] = field(default_factory=dict)

    def compare(self, after: SharedState) -> SharedChanges:
        return SharedChanges(
            refs=_compare(self.refs, after.refs),
            config=_compare(self.config, after.config),
            hooks=_compare(self.hooks, after.hooks),
        )


@dataclass(frozen=True)
class MergeSides:
    """The versions a merge combined into one path (config-projection-conflicts design D2).

    ``conflicted``: git left the path unmerged, and ``sides`` are ours and theirs from the index.
    ``clean``: git merged it with no conflict, in the merge in progress or in HEAD's merge commit,
    ``sides`` are the two parents' versions, and ``merged`` is what the merge gave. A side is
    ``None`` where it has no file. The base isn't given: whether a file is safe to replace depends
    only on the versions it came from.
    """

    kind: Literal["conflicted", "clean"]
    sides: tuple[bytes | None, ...]
    merged: bytes | None = None
    index: str | None = field(default=None, compare=False)
    """Conflicted only: the adapter's own record of the unmerged entries it read, given back to
    ``mark_resolved`` so it can tell whether the index has moved since. Opaque to core, and never
    compared with troupe's hashes (mark-config-resolved design D4). None from an adapter with no
    index."""


@dataclass(frozen=True)
class Resolve:
    """What to mark one path resolved with: the merge sides read for it, and the bytes troupe wrote,
    or None when it removed the file (mark-config-resolved design D4)."""

    sides: MergeSides
    data: bytes | None


Unmarked = Literal["no-index", "index-changed", "failed"]
"""Why a path wasn't marked resolved: the adapter has no index, the index no longer holds the
sides that were read, or git failed."""


@dataclass(frozen=True)
class Marked:
    """What marking paths resolved did: for each path given, None when it was marked, else why
    not, and git's message when it failed."""

    paths: Mapping[str, Unmarked | None]
    message: str | None = None


def worktrees_unsupported(adapter: str) -> TroupeError:
    """vcs.worktrees-unsupported, for an adapter that can't make worktrees."""
    return TroupeError(
        "vcs.worktrees-unsupported",
        problem=f"The {adapter!r} version-control adapter can't make a worktree, so a run can't "
        "work in one of its own.",
        fix="Run the actor in the theatre instead: troupe config set "
        "actors.<name>.workspace=theatre, or keep the theatre in git.",
        details={"adapter": adapter},
    )


def not_a_repository(adapter: str, directory: Path, fix: str) -> TroupeError:
    """vcs.not-a-repository: ``directory`` isn't in one of ``adapter``'s repositories, and ``fix``
    says how to make one."""
    return TroupeError(
        "vcs.not-a-repository",
        problem=f"{directory} isn't in a {adapter} repository, so troupe can't make a theatre "
        "here: a theatre's history and config live in its repository.",
        fix=fix,
        path=str(directory),
        details={"directory": str(directory), "adapter": adapter},
    )


class Vcs(Protocol):
    """What troupe needs to know about version control. Callers depend only on this."""

    @property
    def name(self) -> str:
        """The adapter's name, as lineage records it: ``git`` or ``files``."""
        ...

    def check_repository(self) -> None:
        """Raise vcs.not-a-repository (``not_a_repository``) when the adapter's directory isn't in
        one of its repositories, with a fix only the adapter can give: how to make one
        (init-and-audition design D7)."""
        ...

    def branch(self) -> str | None:
        """The checked-out branch; None when HEAD is detached or there are no branches.

        It is the branch at the time of the call. An adapter may answer from a cache only while
        its branch token is unchanged (cache-vcs-state design D5).
        """
        ...

    def head(self) -> str | None:
        """The HEAD commit; None before the first commit or without version control.

        It is HEAD at the time of the call, cached only as ``branch`` may be.
        """
        ...

    def branch_token(self) -> Hashable:
        """A cheap value that changes whenever the branch, HEAD or what is committed changes.

        It changes whichever process made the change. Reading it runs no command while nothing has
        moved, so a caller asks for the branch again only when the token changes (event-store
        design D4). An adapter that can't promise this returns a value that never compares equal,
        such as a fresh ``object()``, which turns its callers' caching off (cache-vcs-state D5).
        """
        ...

    def committed_under(self, directory: str) -> frozenset[str]:
        """Every committed file under ``directory``: in HEAD or the index (staged counts).

        A committed file no longer travels with a branch switch; an uncommitted one does.
        """
        ...

    def merge_sides_under(self, *directories: str) -> Mapping[str, MergeSides]:
        """Each path under any of ``directories`` that a merge combined, by theatre-relative path:
        unmerged in the index, or merged cleanly in the merge in progress or HEAD's merge commit,
        when git reproduces that clean merge exactly. A path in no merge is left out; an adapter
        with no merges gives none (config-projection-conflicts design D2, D3). The merge is looked
        up once for every directory asked for together, so a caller asks for them all in one call
        (git-once-per-command design D1)."""
        ...

    def mark_resolved(self, paths: Mapping[str, Resolve]) -> Marked:
        """Mark each theatre-relative path resolved, as ``git add`` would: one entry with the given
        bytes, or none when they're None, in place of its unmerged entries. Only a path the index
        still holds unmerged exactly as its sides were read is marked; the working file is never
        read, and no other path changes (mark-config-resolved design D4, D5). An adapter with no
        index marks none."""
        ...

    def configured_identities(self) -> tuple[str, ...]:
        """The identity the VCS is configured with, from its most specific setting.

        Empty when none is set (or it is set empty). More than one value means the setting is
        ambiguous, and the caller must refuse rather than pick one.
        """
        ...

    def remote_url(self, name: str) -> str | None:
        """The URL of the remote ``name``, as the VCS holds it, or None when there's no such
        remote (spec: vcs, "The VCS port reads a remote's URL"; signal-sources design D9). It may
        carry user info, which a caller strips before showing or sending it."""
        ...

    # The worktree operations (worktree-stage design D4). Paths are repository-relative.

    def theatre_prefix(self) -> str:
        """Where the theatre is in its repository: ``""`` at the top, else ``"sub/dir/"``."""
        ...

    def differing_from_head(self) -> tuple[str, ...]:
        """The paths that differ from HEAD: staged, unstaged, and untracked but not ignored."""
        ...

    def add_worktree(self, path: Path, at: str) -> None:
        """Register an empty worktree at ``path``, detached at commit ``at``, writing no file."""
        ...

    def fill_worktree(self, path: Path, clone: Clone, skip: frozenset[str]) -> Filled:
        """Write HEAD's files into the worktree at ``path``: clone each from the theatre with
        ``clone``, except those in ``skip``, check out the rest, then check out again from the VCS
        each file that differs from HEAD. Returns the baseline its diff is taken from."""
        ...

    def capture(self, path: Path, baseline: str, leave_out: tuple[str, ...], out: Path) -> Captured:
        """Write the worktree's changes since ``baseline`` (from fill_worktree) to ``out`` as a
        binary diff, leaving out the paths under each of ``leave_out``. Everything the VCS doesn't
        ignore counts."""
        ...

    def check_apply(self, diff: Path) -> Applicability:
        """Whether the diff at ``diff`` applies cleanly to the theatre's working tree."""
        ...

    def already_applied(self, diff: Path) -> bool:
        """Whether the diff at ``diff`` is already in the theatre's working tree: its reverse
        applies cleanly. Keeping a run's work that's already there records it without applying it
        twice (#553 decider, R5 [51])."""
        ...

    def apply(self, diff: Path, checked: Applicability) -> tuple[str, ...]:
        """Apply the diff at ``diff`` to the working tree, unstaged, all or nothing; the files it
        changed. ``checked`` is what ``check_apply`` said of it just now: the adapter doesn't
        check again (git-once-per-command design D3). Refused, changing nothing, when ``checked``
        doesn't apply, or when the working tree has changed since so that any part doesn't."""
        ...

    def apply_in_worktree(self, path: Path, diff: Path) -> str:
        """Apply the diff at ``diff`` inside the worktree at ``path``, all or nothing, and return
        the tree it leaves: the baseline the next capture of that worktree is taken from, so a
        flow's step diffs only its own changes (actor-sequences design D3). Refused with
        vcs.failed, changing nothing, when any part doesn't apply."""
        ...

    def remove_worktree(self, path: Path) -> None:
        """Remove the worktree at ``path`` and its registration, also when the directory is
        already gone."""
        ...

    # A person step's branch (person-steps design D11): its worktree is on a branch of its own,
    # holding the performance's work so far as a commit, and the person's commit is read from it.

    def add_branch_worktree(self, path: Path, branch: str, at: str) -> None:
        """Register an empty worktree at ``path`` on the new branch ``branch``, made at commit
        ``at``, writing no file. Refused, changing nothing, when ``branch`` already exists."""
        ...

    def uncommitted_in(self, path: Path) -> tuple[str, ...]:
        """The paths in the worktree at ``path`` that differ from its HEAD commit: staged, unstaged,
        and untracked but not ignored, relative to the repository's top level."""
        ...

    def commit_worktree(self, path: Path, message: str) -> str | None:
        """Commit every file in the worktree at ``path`` that the VCS doesn't ignore as one commit
        on its branch, as the person running troupe would commit it: their identity, their signing
        and their hooks, with their whole environment but the repository's location (owner,
        2026-12-24, person-steps design D12). Returns the commit; None, making no commit and
        leaving the branch where it is, when nothing differs from its HEAD. Refused with vcs.failed
        when the VCS refuses it, a hook's failure included. Nothing is paused for first, changed
        hook files included: the person's hooks run on the work as committed (owner, 2026-12-25,
        person-steps design D12)."""
        ...

    def resolve_commit(self, name: str) -> str | None:
        """The commit ``name`` names in the repository, or None when it names none: any revision
        that names a commit (its id or a prefix of it, a branch, a tag, ``HEAD~1``), never an
        option, a tree or a blob."""
        ...

    def descends(self, commit: str, base: str) -> bool:
        """Whether ``commit`` is ``base`` or has it among its ancestors: both commit ids as
        ``resolve_commit`` gives them, never a name read from elsewhere."""
        ...

    def commits_since(self, base: str, tip: str) -> int:
        """How many commits ``tip`` has that ``base`` hasn't: both commit ids, as for
        ``descends``."""
        ...

    def capture_commits(
        self, base: str, commit: str, leave_out: tuple[str, ...], out: Path
    ) -> Captured:
        """Write the changes from commit ``base`` to commit ``commit`` to ``out`` as a binary diff
        of the same form as ``capture``'s, leaving out the paths under each of ``leave_out``. Both
        are commit ids, as for ``descends``."""
        ...

    def branch_tip(self, branch: str) -> str | None:
        """The commit the branch ``branch`` is at, or None when there's no such branch."""
        ...

    def delete_branch(self, branch: str, expected: str) -> BranchKept | None:
        """Delete the branch ``branch`` when it's at commit ``expected`` and checked out nowhere;
        otherwise leave it and say why. A branch that doesn't exist is nothing to delete."""
        ...

    def branch_kept(
        self, branch: str, expected: str, ignoring: Path | None = None
    ) -> BranchKept | None:
        """Why ``delete_branch`` would keep ``branch``, deleting nothing: the check it makes, with
        ``ignoring``, a worktree about to be removed, not counted as checking it out. None when it
        would delete it, or there's no such branch (person-steps design D5: a rehearsal)."""
        ...

    def has_tree(self, tree: str) -> bool:
        """Whether the tree ``tree`` (a baseline from fill_worktree or apply_in_worktree) is still
        in the VCS's store: carrying a run on after a pause diffs against it (runner-resume design
        D11)."""
        ...

    def shared_state(self) -> SharedState:
        """A snapshot of what every worktree of the repository shares (design D10)."""
        ...

    def file_states(self, directory: Path, at: str | None = None) -> Mapping[str, str]:
        """Every file the VCS would record under ``directory`` (the theatre, or the theatre's
        directory in a run's worktree): tracked, and untracked but not ignored, by its path
        relative to ``directory`` with ``/``, to an id that changes when its content does. With
        ``at``, a tree or commit, the files it holds instead of the working tree's. Leaves out
        ``.git`` and everything under ``.troupe/`` (spec: effects, "The audit sees changes as git
        sees them"; declared-effects design D4). Ids are comparable only within one adapter."""
        ...

    def file_states_in(self, directory: Path) -> FileStates:
        """A reader of ``file_states(directory, at)`` that works out where ``directory`` is in its
        repository on its first read, and not again: a run's audit reads its start and end from
        one (git-once-per-command design D4). It reads nothing until it's called."""
        ...


def is_committed(vcs: Vcs, path: str) -> bool:
    """Whether the theatre-relative ``path`` is committed."""
    parent = path.rpartition("/")[0] or "."
    return path in vcs.committed_under(parent)


def installed_adapters() -> dict[str, importlib.metadata.EntryPoint]:
    return plugins.entry_points(group=ENTRY_POINT_GROUP)


def load_vcs(name: str, theatre: str | os.PathLike[str]) -> Vcs:
    """The VCS adapter registered as ``name``, for the theatre at ``theatre``."""
    adapters = installed_adapters()
    if name not in adapters:
        installed = ", ".join(sorted(adapters)) or "none"
        raise TroupeError(
            "vcs.unknown-adapter",
            problem=f"No version-control adapter named {name!r} is installed "
            f"(installed: {installed}).",
            fix="Use one of the installed adapters, or install the package that provides this one.",
            details={"adapter": name, "installed": sorted(adapters)},
        )
    factory = adapters[name].load()
    vcs: Vcs = factory(Path(theatre))
    return vcs
