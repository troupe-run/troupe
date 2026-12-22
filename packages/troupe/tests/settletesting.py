"""A theatre with recorded runs and no version control, for settling a worktree run's changes in
this process: runs recorded into a text store on a plain directory, diffs in an in-memory artifact
store, and a stand-in for the git work (checking and applying a diff, removing a worktree) that
records what it's asked (spec: run-workspaces; worktree-stage design D6, D7; #587's test layers).

Used by unit/test_run_settling_unit.py and unit/test_gate_answers_unit.py."""

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from flowmaps import recorded
from recorded_limits import DEFAULT_LIMITS
from runtesting import STAGE, outcome
from storetesting import ADA
from troupe.core.artifacts import MemoryArtifactStore
from troupe.core.client.session import Session
from troupe.core.errors import TroupeError
from troupe.core.events import EventStore
from troupe.core.runs.aggregate import Run
from troupe.core.runs.backends import Backends, lease_dir
from troupe.core.runs.performance import Performance
from troupe.core.vcs import Applicability
from troupe.core.workspaces import worktree_path
from troupe_plugin_sdk.messages import Message
from troupe_store_text.store import TextStore
from troupe_vcs_files import FilesAdapter

BASE = "c0ffee" + "0" * 34
PATCH = b"--- a/a.txt\n+++ b/a.txt\n@@ -1 +1 @@\n-old\n+new\n"
WORKTREE = ".troupe/local/worktrees/"
BRIEF = {
    "actor": "tester",
    "outcome": "succeeded",
    "diff": "sha256:" + "d" * 64,
    "added": 1,
    "modified": 0,
    "deleted": 0,
}


class Git(FilesAdapter):
    """The files adapter, with git's diff and worktree work stood in for: each call is recorded,
    and what it answers is set by the test."""

    def __init__(self, theatre: Path) -> None:
        super().__init__(theatre)
        self.calls: list[tuple[str, Any]] = []
        self.failing: tuple[str, ...] = ()
        self.applied: tuple[str, ...] = ("a.txt",)
        self.remove_error: TroupeError | None = None
        self.already = False
        """The diff is already in the working tree (git apply --reverse --check passes)."""
        self.consume = False
        """Remove the diff file while applying it, as nothing troupe runs does, but might."""

    def check_apply(self, diff: Path) -> Applicability:
        self.calls.append(("check_apply", diff.read_bytes()))
        return Applicability(files=("a.txt", "b.txt"), failing=self.failing)

    def already_applied(self, diff: Path) -> bool:
        self.calls.append(("already_applied", diff.read_bytes()))
        return self.already

    def apply(self, diff: Path, checked: Applicability) -> tuple[str, ...]:
        assert checked.applies  # handling never applies a diff its check refused
        self.calls.append(("apply", diff.read_bytes()))
        if self.consume:
            diff.unlink()
        return self.applied

    def remove_worktree(self, path: Path) -> None:
        self.calls.append(("remove_worktree", path))
        if self.remove_error is not None:
            raise self.remove_error


class Theatre:
    """A theatre with recorded runs, its artifact store and the updates a command sent."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.git = Git(path)
        self.store = EventStore(
            path,
            vcs=self.git,
            recorder=TextStore(path, self.git),
            env=ADA,
        )
        self.artifacts = MemoryArtifactStore()
        self.sent: list[Any] = []
        self.performances: dict[str, str] = {}
        """Each run's performance, recorded with its start as perform records it."""
        self.backends = Backends(event_store=self._event_store, artifact_store=self._artifact_store)

    def _event_store(self, session: Session) -> EventStore:
        """The theatre's store, as whoever the session's environment names: Ada's is ``store``."""
        assert session.theatre == self.path
        if dict(session.env) == dict(ADA):
            return self.store
        return EventStore(
            self.path, vcs=self.git, recorder=TextStore(self.path, self.git), env=dict(session.env)
        )

    def _artifact_store(self, session: Session) -> MemoryArtifactStore:
        assert session.theatre == self.path
        return self.artifacts

    def run(
        self,
        captured: dict[str, Any] | None = None,
        *,
        kind: str = "worktree",
        ended: bool = True,
        patch: bytes = PATCH,
        here: bool = True,
        orphaned: bool = False,
        cue: bool = False,
    ) -> Run:
        """A run as perform records it. ``here``: performed in this clone, which wrote its pid
        into the run's lease before the start, as perform does; otherwise pulled from another.
        ``orphaned``: its performance's start, recorded in its own segment, is then gone (an
        event file not pulled). ``cue``: it waits at its gate, director first."""
        workspace: dict[str, Any] = {"kind": kind}
        run_id = str(uuid4())
        if here:
            lease = lease_dir(self.path, run_id)
            lease.mkdir(parents=True)
            (lease / "perform.pid").write_bytes(b"1\nended\n")
        if kind == "worktree":
            workspace |= {"path": WORKTREE + run_id, "base": BASE, "dirty": False}
            worktree_path(self.path, run_id).mkdir(parents=True)  # as perform made it
        made = Run(
            run_id=run_id,
            actor="tester",
            runner_requested="scripted",
            stage=STAGE,
            effect_check={"kind": "none"},
            direction="sha256:" + "a" * 64,
            config=["sha256:" + "b" * 64],
            workspace=workspace,
            on_context_full={"value": "fail", "source": "default"},
            limits=DEFAULT_LIMITS,
            step="tester",
            seq=1,
            approvers=(
                {"value": ["troupe", "director"], "source": "default"}
                if kind == "worktree"
                else None
            ),
        )
        if ended:
            if captured is None and kind == "worktree":
                captured = {
                    "diff": self.artifacts.put(patch),
                    "added": 1,
                    "modified": 1,
                    "deleted": 0,
                    "leftOut": 0,
                }
            made.end(outcome("succeeded"), None, captured)
            if cue:
                made.raise_cue("director", BRIEF)
        if orphaned:
            events = self.path / ".troupe" / "events"
            before = set(events.glob("*")) if events.is_dir() else set()
            self.performances[run_id] = self._start_performance(self._fresh_store())
            [start] = set(events.glob("*")) - before
            self.record(made, self._fresh_store())
            start.unlink()
            return made
        self.record(made)
        return made

    def _fresh_store(self) -> EventStore:
        """Another store on this theatre, as another process opens it: it writes its own segment."""
        return EventStore(
            self.path, vcs=self.git, recorder=TextStore(self.path, self.git), env=dict(ADA)
        )

    def _start_performance(self, store: EventStore) -> str:
        performance = str(uuid4())
        started = Performance(
            performance_id=performance,
            performed={"kind": "actor", "name": "tester"},
            **recorded([{"actor": "tester"}]),
            direction="sha256:" + "a" * 64,
            config=["sha256:" + "b" * 64],
            inputs={},
        )
        command = store.command(via="cli", performance=performance)
        command.record(list(started.collect_events()))
        return performance

    def record(self, run: Run, store: EventStore | None = None) -> None:
        events = list(run.collect_events())
        performance = self.performances.get(run.run_id)
        if performance is None:
            performance = self.performances[run.run_id] = str(uuid4())
            started = Performance(
                performance_id=performance,
                performed={"kind": "actor", "name": "tester"},
                **recorded([{"actor": "tester"}]),
                direction="sha256:" + "a" * 64,
                config=["sha256:" + "b" * 64],
                inputs={},
            )
            events = [*started.collect_events(), *events]
        (store or self.store).command(via="cli", performance=performance).record(events)

    def call(
        self,
        command: Callable[..., Any],
        request: Message,
        env: dict[str, str] | None = None,
    ) -> Any:  # noqa: ANN401
        """``command`` answering ``request`` here, as Ada unless ``env`` names another."""
        session = Session(theatre=self.path, env=dict(env or ADA))
        return asyncio.run(command(request, session, self.sent.append, backends=self.backends))

    def topics(self, run: Run) -> list[str]:
        return [e.topic.split(":")[1] for e in self.store.history(UUID(run.run_id))]

    def last(self, run: Run) -> Any:  # noqa: ANN401
        return self.store.history(UUID(run.run_id))[-1]


def refusal(
    theatre: Theatre,
    command: Callable[..., Any],
    request: Message,
    env: dict[str, str] | None = None,
) -> TroupeError:
    with pytest.raises(TroupeError) as caught:
        theatre.call(command, request, env)
    return caught.value


def ref(run: Run) -> str:
    return run.run_id[:8]


def worktree(run: Run) -> str:
    return WORKTREE + run.run_id
