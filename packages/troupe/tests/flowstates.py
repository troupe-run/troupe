"""The states a performance can be in, built at the store layer with flowmodel.py (#587's test
layers): real decisions recorded into a store on a plain directory, this clone's leases written as
perform writes them, and splits made by merging branches' event files. Each state is a list of
draws replayed through the model, so it carries exactly what the deciders record;
integration/test_flows_matrix.py builds a few of the same states with real performs.

Used by unit/test_flows_matrix_unit.py and the flows tests at the store layer."""

import asyncio
import shutil
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from flowmodel import HASH, SOFAR, UNDO, Line, Scripted, begin, command, merge, perform_from
from runtesting import ALLOW
from settletesting import PATCH, Git
from storetesting import ADA
from troupe.core.artifacts import MemoryArtifactStore
from troupe.core.client import messages as m
from troupe.core.client.session import CancelSignal, Session
from troupe.core.errors import TroupeError
from troupe.core.events import EventStore
from troupe.core.events.decider import Allowed, Refusal
from troupe.core.runs import changes, flow, handling, queries
from troupe.core.runs.backends import PERFORM_PID_FILE, Backends, lease_dir
from troupe.core.runs.queries import claim_performance
from troupe_store_text.store import TextStore

COMMANDS = ("accept", "discard", "diff")
GO_ON = "go on"
"""A branch's first draw when its perform carries on from the step after the latest: a perform
that never stopped in that clone, which another clone saw stopped between steps."""
HANDLERS: dict[str, tuple[Any, Any]] = {
    "accept": (changes.accept, m.AcceptRequest),
    "discard": (changes.discard, m.DiscardRequest),
    "diff": (changes.diff, m.DiffRequest),
}

S, F, T = "succeeded", False, True
"""A step's outcome, and the draws' no and yes."""


@dataclass
class Built:
    """A performance in a theatre, as a state names it."""

    path: Path
    performance: str
    phase: str | None
    hold: Callable[[], Any] | None = None
    """Holds the performance's lease while it's judged: something drives it here."""
    home: bool = True
    """False once this clone is no longer its home: open, it reads unfinished elsewhere."""
    lines: list[Line] = field(default_factory=list)
    git: Git | None = None
    """The stand-in for git's work the handlers ask for (settletesting.py's): what it was asked."""
    sent: list[Any] = field(default_factory=list)
    cancel: CancelSignal = field(default_factory=CancelSignal)
    """What Ctrl-C would request of a command run here."""

    def store(self) -> EventStore:
        if self.git is None:
            self.git = Git(self.path)
        return EventStore(
            self.path, vcs=self.git, recorder=TextStore(self.path, self.git), env=dict(ADA)
        )

    def run(self, verb: str, ref_text: str, *, rehearse: bool) -> Any:  # noqa: ANN401
        """``verb`` naming ``ref_text`` through its real handler, in this clone, as Ada."""
        handler, request = HANDLERS[verb]
        fields: dict[str, Any] = {"run": ref_text}
        if rehearse:
            fields["rehearse"] = True
        session = Session(theatre=self.path, env={**ADA, **ALLOW}, cancel=self.cancel)
        asked = request.from_data(fields)
        return asyncio.run(handler(asked, session, self.sent.append, backends=self.backends()))

    def read(self) -> tuple[flow.FlowState, flow.Local]:
        return handling.read_state(self.store(), self.path, self.performance)

    def runs(self) -> list[str]:
        return [view.run_id for view in self.read()[0].runs]

    def backends(self) -> Backends:
        artifacts = MemoryArtifactStore()
        for ref in (HASH, SOFAR, UNDO):
            # The model's diffs, by the references it records: what accept and diff read.
            artifacts.artifacts[ref] = PATCH
        return Backends(event_store=lambda _: self.store(), artifact_store=lambda _: artifacts)

    def status(self, **fields: Any) -> m.StatusResult:  # noqa: ANN401
        session = Session(theatre=self.path, env=dict(ADA))
        request = m.StatusRequest(**fields)
        result = asyncio.run(
            queries.status(request, session, lambda _: None, backends=self.backends())
        )
        assert isinstance(result, m.StatusResult)
        return result

    def summary(self) -> m.PerformanceSummary:
        return queries.summarise_performance(self.store(), self.performance, self.path)


def judge(built: Built, verb: str, ref_text: str) -> Allowed | Refusal:
    """What ``verb`` naming ``ref_text`` would do: its checks, then the decider, as its handler
    judges it before anything changes."""
    store = built.store()
    try:
        ref = handling.resolve_command_ref(store, ref_text)
        state, local = handling.read_state(store, built.path, ref.performance)
    except TroupeError as error:
        return Refusal.of(error)
    for check in handling.checks_for(ref, verb):
        refused = check(state, local, held=False)
        if refused is not None:
            return refused
    commands: dict[str, flow.Command] = {
        "accept": flow.Accept(ref),
        "discard": flow.Discard(ref),
        "diff": flow.Diff(ref),
    }
    return flow.decide(state, commands[verb])


def line(path: Path, *draws: object, commands: tuple[tuple[object, ...], ...] = ()) -> Line:
    """A performance performed in its home at ``path`` as ``draws`` say (steps, then each step's
    end and, at the last, the landing check), then each of ``commands`` given in turn."""
    data = Scripted(*draws)
    made = begin(data, path, leases=True)  # type: ignore[arg-type]
    for given in commands:
        data.values.extend(given)
        command(made, data)  # type: ignore[arg-type]
    assert not data.values, f"draws left over: {data.values}"
    return made


def built(path: Path, phase: str | None, *draws: object, **commands: Any) -> Built:  # noqa: ANN401
    made = line(path, *draws, **commands)
    return Built(path, made.performance, phase, lines=[made])


def not_home(state: Built) -> Built:
    """Its first run's lease gone: this clone isn't its home."""
    shutil.rmtree(lease_dir(state.path, state.runs()[0]))
    state.home = False
    return state


def fault(state: Built) -> Built:
    """Its latest run's pid gone: that step was started elsewhere."""
    (lease_dir(state.path, state.runs()[-1]) / PERFORM_PID_FILE).unlink()
    return state


def unfinished_elsewhere(state: Built) -> Built:
    """Its latest run's lease gone: it has no end, and was started in another clone."""
    shutil.rmtree(lease_dir(state.path, state.runs()[-1]))
    return state


def driven(state: Built) -> Built:
    @contextmanager
    def holding() -> Iterator[None]:
        with claim_performance(state.path, state.performance):
            yield

    state.hold = holding
    return state


def split(
    root: Path,
    phase: str | None,
    prefix: list[object],
    *branches: list[object],
    elsewhere: int | None = None,
) -> Built:
    """``prefix`` performed, then each branch carried on in a copy of the theatre, in its home,
    by the commands its draws give (its perform first going on, when they start with ``GO_ON``),
    then all merged: a split performance. ``elsewhere``: the branch whose latest run, with no
    end, loses its lease (started in another clone)."""
    base = line(root / "prefix", *prefix)
    copies: list[Line] = []
    for n, draws in enumerate(branches):
        path = root / f"branch{n}"
        shutil.copytree(base.path, path)
        branch = Line(path, base.performance, base.steps, base.work, leases=True)
        data = Scripted(*draws)
        if data.values and data.values[0] == GO_ON:
            data.values.pop(0)
            latest = branch.fold().latest
            perform_from(branch, data, flow.step_of(latest) + 1, latest.run_id)  # type: ignore[arg-type]
        while data.values:
            command(branch, data)  # type: ignore[arg-type]
        if n == elsewhere:
            latest = branch.fold().latest
            assert latest.ended is None
            shutil.rmtree(lease_dir(path, latest.run_id))
        copies.append(branch)
    merged = root / "merged"
    shutil.copytree(copies[0].path, merged)
    for other in copies[1:]:
        merge(merged, other.path)
        # Every branch ran in the one clone: its local leases are this clone's.
        local = Path(".troupe") / "local"
        shutil.copytree(other.path / local, merged / local, dirs_exist_ok=True)
    for other in copies:
        other.checked = False
    return Built(merged, base.performance, phase, lines=copies)
