"""A run's workspace: its own worktree, or the theatre (spec: run-workspaces, stages;
worktree-stage design D1, D2, D7, D8, D10; account-for-every-worktree design D2).

A worktree run works in a git worktree made for it at the theatre's HEAD, under
``.troupe/local/worktrees/<run id>``, through the VCS port, so any stage can use one: the local
stage runs the actor in it, and a Docker stage can mount it later. Making one is in two steps, so
the run's start can name the worktree between them: planning it writes nothing and says when the
theatre has changes the run won't see, then making it adds and fills it. This module also snapshots
the state every worktree of the repository shares, captures the run's changes into the artifact
store when it ends, and removes the worktree when the person settles them.

A worktree contains nothing: the process can still write outside it, and what it does to the
repository's refs, config and hooks lands in the person's own repository. So a worktree never
changes what a stage enforces; troupe reports those shared changes, and discarding can't undo them.

Every operation here can read or write every file of the repository, so each is announced with
workspace.waiting once it has run for WORKSPACE_ANNOUNCE_AFTER_SECONDS, and is bounded by the VCS
adapter's own timeouts.
"""

import contextlib
import threading
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal

from troupe.core import defaults
from troupe.core.artifacts import ArtifactStore
from troupe.core.config_paths import shown
from troupe.core.errors import TroupeError
from troupe.core.files import clone_file
from troupe.core.notices import Notice
from troupe.core.stores import local_dir
from troupe.core.vcs import Captured, SharedChange, SharedChanges, SharedState, Vcs

Kind = Literal["worktree", "theatre"]
Announce = Callable[[Notice], None]

_COPY_CHUNK_BYTES = 1024 * 1024


HISTORY = ".troupe/performance"
"""Where a flow's step's worktree holds the history of the steps before it, relative to the
theatre's place in the worktree (actor-sequences design D6)."""


def worktrees_dir(theatre: Path) -> Path:
    return local_dir(theatre) / defaults.WORKTREES_DIR


def worktree_path(theatre: Path, run_id: str) -> Path:
    """Where the run ``run_id``'s worktree is, if it has one."""
    return worktrees_dir(theatre) / run_id


def relative(theatre: Path, path: Path) -> str:
    """``path`` relative to the theatre, with / separators, as events record it."""
    return path.relative_to(theatre).as_posix()


@contextlib.contextmanager
def announced(what: str, announce: Announce, after: float) -> Iterator[None]:
    """Announce ``what`` with workspace.waiting if it is still going after ``after`` seconds."""
    timer = threading.Timer(
        after,
        lambda: announce(
            Notice(
                "workspace.waiting",
                problem=f"troupe is still {what}, after {after:g}s.",
                fix="Nothing to do: a large repository takes longer. It stops at the version "
                "control adapter's timeout if something is holding it up.",
                details={"operation": what, "waitedSeconds": after},
            )
        ),
    )
    timer.daemon = True
    timer.start()
    try:
        yield
    finally:
        timer.cancel()


def worktree_base(vcs: Vcs, actor: str) -> tuple[str, str]:
    """The commit a worktree run starts from and the theatre's prefix in its repository, or a
    refusal: vcs.worktrees-unsupported, or workspace.no-head before the first commit."""
    prefix = vcs.theatre_prefix()  # refused here by an adapter that can't make worktrees
    base = vcs.head()
    if base is None:
        raise TroupeError(
            "workspace.no-head",
            problem=f"Actor {actor} works in its own worktree, made at HEAD, and this theatre "
            "has no commit yet.",
            fix=f"Commit your files first, or run {actor} in the theatre: troupe config set "
            f"{shown(('actors', actor, 'workspace'))}=theatre",
            details={"actor": actor},
        )
    return base, prefix


@dataclass(frozen=True)
class Planned:
    """A run's worktree before it is made: where it goes, what it starts from, and what differs
    from HEAD, which the run won't see."""

    path: Path
    base: str
    prefix: str
    differing: frozenset[str]
    dirty: tuple[str, ...]

    def record(self, theatre: Path, built_on: str | None = None) -> dict[str, Any]:
        """The workspace as the run's start records it, before any part of it exists. A flow's
        step after the first names the run whose work so far it's built on (actor-sequences
        design D3)."""
        data: dict[str, Any] = {
            "kind": "worktree",
            "path": relative(theatre, self.path),
            "base": self.base,
            "dirty": bool(self.dirty),
        }
        if self.prefix:
            data["prefix"] = self.prefix
        if built_on is not None:
            data["builtOn"] = built_on
        return data


@dataclass(frozen=True)
class Worktree:
    """A run's worktree, made and filled."""

    path: Path
    base: str
    prefix: str
    clones: tuple[str, ...]
    baseline: str
    """The worktree's starting tree, as the VCS sees it, which the run's diff is taken from."""
    own_baseline: str | None = None
    """For a flow's step after the first, the tree the worktree holds once the performance's
    diff so far is applied: the step's own diff is taken from it (actor-sequences design D3).
    Not the run it was built on, which its start records as builtOn."""

    @property
    def cwd(self) -> Path:
        """Where the run works: the theatre's place in the worktree."""
        return self.path.joinpath(*self.prefix.rstrip("/").split("/")) if self.prefix else self.path


def plan_worktree(
    vcs: Vcs, theatre: Path, run_id: str, base: str, prefix: str, announce: Announce
) -> Planned:
    """The run's worktree at ``base``, planned, saying first what the run won't see. Writes
    nothing."""
    with announced(
        "looking for changes the run won't see", announce, defaults.WORKSPACE_ANNOUNCE_AFTER_SECONDS
    ):
        differing = vcs.differing_from_head()
    # troupe's own state under .troupe/ is never the actor's to see, and is left out of the diff,
    # so only the person's other changes make the theatre dirty (worktree-stage design D2).
    troupe = f"{prefix}.troupe"
    dirty = tuple(p for p in differing if p != troupe and not p.startswith(f"{troupe}/"))
    if dirty:
        announce(_uncommitted(dirty, base))
    return Planned(worktree_path(theatre, run_id), base, prefix, frozenset(differing), dirty)


def make_worktree(vcs: Vcs, planned: Planned, announce: Announce) -> Worktree:
    """Make the planned worktree and fill it. On any failure, whatever part of it was made is
    removed again before the error is raised."""
    path = planned.path
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with announced(
            "making the run's worktree", announce, defaults.WORKSPACE_ANNOUNCE_AFTER_SECONDS
        ):
            vcs.add_worktree(path, planned.base)
            filled = vcs.fill_worktree(path, clone_file, planned.differing)
    except BaseException:
        with contextlib.suppress(Exception):
            vcs.remove_worktree(path)
        raise
    return Worktree(path, planned.base, planned.prefix, filled.mechanisms, filled.baseline)


def make_branch_worktree(vcs: Vcs, planned: Planned, branch: str, announce: Announce) -> Worktree:
    """Make the planned worktree on the new ``branch`` at its base, for a person's step, and fill
    it (person-steps design D9). On any failure, whatever part of it was made is removed again
    before the error is raised: the branch only once troupe has made it, so a branch that was
    there already, which the port refuses changing nothing, is never deleted."""
    path = planned.path
    path.parent.mkdir(parents=True, exist_ok=True)
    made = False
    try:
        with announced(
            "making the step's branch and worktree",
            announce,
            defaults.WORKSPACE_ANNOUNCE_AFTER_SECONDS,
        ):
            vcs.add_branch_worktree(path, branch, planned.base)
            made = True
            filled = vcs.fill_worktree(path, clone_file, planned.differing)
    except BaseException:
        with contextlib.suppress(Exception):
            vcs.remove_worktree(path)
        if made:
            with contextlib.suppress(Exception):
                vcs.delete_branch(branch, planned.base)
        raise
    return Worktree(path, planned.base, planned.prefix, filled.mechanisms, filled.baseline)


def build_on(vcs: Vcs, worktree: Worktree, diff: Path, announce: Announce) -> Worktree:
    """``worktree`` with the performance's diff so far (the file ``diff``) applied inside it, all
    or nothing, so a flow's step starts from the work before it (actor-sequences design D3)."""
    with announced(
        "building the step on the work so far", announce, defaults.WORKSPACE_ANNOUNCE_AFTER_SECONDS
    ):
        built = vcs.apply_in_worktree(worktree.path, diff)
    return replace(worktree, own_baseline=built)


def _uncommitted(dirty: tuple[str, ...], base: str) -> Notice:
    shown = list(dirty[: defaults.UNCOMMITTED_NOTICE_PATHS])
    return Notice(
        "workspace.uncommitted-unseen",
        problem=f"{len(dirty)} path(s) differ from HEAD ({base[:12]}), and the run won't see "
        "them: it works in its own worktree, made from HEAD. Accepting its changes may conflict "
        "with yours.",
        fix="Commit or stash your changes first if the run needs them. Otherwise, nothing to do.",
        details={"count": len(dirty), "paths": shown, "base": base},
    )


def shared_changed(changes: SharedChanges) -> Notice:
    """workspace.shared-git-changed, naming hooks first: a hook runs in the person's own
    repository on their next commit, push or checkout."""
    named = [
        *(f"hook {change.name} {change.change}" for change in changes.hooks),
        *(f"{change.name} {change.change}" for change in changes.refs),
        *(f"config file {change.name} {change.change}" for change in changes.config),
    ]
    hook_warning = (
        " A hook runs in your own repository the next time git uses it." if changes.hooks else ""
    )
    return Notice(
        "workspace.shared-git-changed",
        problem="While the run worked, the state every worktree of this repository shares "
        f"changed: {', '.join(named)}. Discarding the run won't undo it.{hook_warning}",
        fix="Look at each one before you go on: git branch, git tag, git stash list, git config "
        "--list --show-origin, and the hooks directory (git rev-parse --git-path hooks).",
        details=shared_data(changes),
    )


def shared_data(changes: SharedChanges) -> dict[str, Any]:
    """The shared changes as the run's end records them: each list that has something in it."""
    data: dict[str, Any] = {}
    for kind in ("refs", "config", "hooks"):
        entries = getattr(changes, kind)
        if entries:
            data[kind] = [{"name": entry.name, "change": entry.change} for entry in entries]
    return data


def shared_from_data(data: Mapping[str, Any]) -> SharedChanges:
    """``shared_data``'s record read back."""
    entries = {kind: data.get(kind, []) for kind in ("refs", "config", "hooks")}
    return SharedChanges(
        **{
            kind: tuple(SharedChange(entry["name"], entry["change"]) for entry in found)
            for kind, found in entries.items()
        }
    )


def composed(parts: Sequence[SharedChanges]) -> SharedChanges:
    """The shared changes of a run in parts, each part's in order, as one (runner-resume design
    D10). A name is added when it wasn't there before the first part that changed it and is after
    the last, removed when the reverse, changed when it was there both times, and left out when it
    was there neither time. The parts' windows needn't meet: what changed while the run waited
    isn't the run's, so a name the run made, the person removed and the run made again is added."""
    kinds: dict[str, dict[str, tuple[bool, bool]]] = {"refs": {}, "config": {}, "hooks": {}}
    for part in parts:
        for kind, found in kinds.items():
            for entry in getattr(part, kind):
                existed = found[entry.name][0] if entry.name in found else entry.change != "added"
                found[entry.name] = (existed, entry.change != "removed")
    return SharedChanges(
        **{
            kind: tuple(
                SharedChange(name, "changed" if before else "added")
                if after
                else SharedChange(name, "removed")
                for name, (before, after) in sorted(found.items())
                if before or after
            )
            for kind, found in kinds.items()
        }
    )


def run_changes(
    vcs: Vcs,
    worktree: Worktree,
    artifacts: ArtifactStore,
    before: SharedState,
    earlier: Sequence[Mapping[str, Any]],
    announce: Announce,
) -> dict[str, Any]:
    """A worktree run's changes, for its end: what changed in the repository's shared state,
    announced, and the worktree's diff. ``before``: the shared state when the run's last part
    started, or its latest pause, and ``earlier`` the shared changes its earlier parts recorded,
    composed with the last part's so the end's cover the whole run (runner-resume design D10). A
    failure to read either is recorded, never raised: the run's end must still be recorded, and
    the worktree is kept."""
    try:
        last = before.compare(snapshot(vcs, announce))
    except TroupeError as error:
        return {"error": error.to_data()}
    shared = composed([*(shared_from_data(part) for part in earlier), last])
    if not shared.empty:
        announce(shared_changed(shared))
    return capture(vcs, worktree, artifacts, shared, announce)


def snapshot(vcs: Vcs, announce: Announce) -> SharedState:
    with announced(
        "reading the repository's shared state", announce, defaults.WORKSPACE_ANNOUNCE_AFTER_SECONDS
    ):
        return vcs.shared_state()


def capture(
    vcs: Vcs,
    worktree: Worktree,
    artifacts: ArtifactStore,
    shared: SharedChanges,
    announce: Announce,
) -> dict[str, Any]:
    """The run's changes as its end records them: the diff stored as an artifact, with its
    counts, or the error that stopped the capture. The worktree is kept either way. A flow's step
    built on the work before it diffs only its own changes, and records the performance's diff so
    far beside them as ``sofar`` (actor-sequences design D4)."""
    out = worktree.path.parent / f"{worktree.path.name}.diff"
    leave_out = (f"{worktree.prefix}.troupe",)
    data: dict[str, Any]
    try:
        with announced(
            "capturing the run's changes", announce, defaults.WORKSPACE_ANNOUNCE_AFTER_SECONDS
        ):
            own = worktree.own_baseline if worktree.own_baseline is not None else worktree.base
            captured = vcs.capture(worktree.path, own, leave_out, out)
            data = _counts(captured, worktree.prefix)
            if not captured.empty:
                data["diff"] = _store(out, artifacts)
            if worktree.own_baseline is not None:
                sofar = vcs.capture(worktree.path, worktree.base, leave_out, out)
                if not sofar.empty:
                    data["sofar"] = _store(out, artifacts)
    except TroupeError as error:
        data = {"error": error.to_data()}
    finally:
        with contextlib.suppress(FileNotFoundError):
            out.unlink()
    if not shared.empty:
        data["shared"] = shared_data(shared)
    return data


def _counts(captured: Captured, prefix: str) -> dict[str, Any]:
    # The earlier steps' history troupe wrote into a flow's step's worktree isn't the step's
    # doing, so it isn't counted as left out (actor-sequences design D6).
    history = f"{prefix}{HISTORY}/"
    return {
        "added": len(captured.added),
        "modified": len(captured.modified),
        "deleted": len(captured.deleted),
        "leftOut": len([path for path in captured.left_out if not path.startswith(history)]),
    }


def _store(path: Path, artifacts: ArtifactStore) -> str:
    with artifacts.open_writer() as writer, path.open("rb") as reader:
        while chunk := reader.read(_COPY_CHUNK_BYTES):
            writer.write(chunk)
        return writer.finish()


def remove_worktree(vcs: Vcs, theatre: Path, run_id: str, announce: Announce) -> None:
    with announced(
        "removing the run's worktree", announce, defaults.WORKSPACE_ANNOUNCE_AFTER_SECONDS
    ):
        vcs.remove_worktree(worktree_path(theatre, run_id))
