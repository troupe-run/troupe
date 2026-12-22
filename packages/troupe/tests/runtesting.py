"""Helpers for runs' tests: a git theatre, a session that may run on the local stage, and perform
called in process with the scripted runner (perform-status-logs)."""

import asyncio
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID

from configrecording import record_change
from flowmaps import recorded
from gitrepo import Repo, from_template, make_repo
from recorded_limits import DEFAULT_LIMITS
from storetesting import git_service
from troupe.core.artifacts import load_store
from troupe.core.client import messages as m
from troupe.core.client.session import CancelSignal, Session
from troupe.core.config.changes import change
from troupe.core.config.stream import read as read_config
from troupe.core.errors import TroupeError
from troupe.core.events import Approval, Command, EventStore
from troupe.core.events.lineage import timestamp
from troupe.core.runners.limits import RunLimits
from troupe.core.runs.aggregate import Run
from troupe.core.runs.perform import Backends, perform
from troupe.core.runs.queries import logs, status
from troupe_plugin_sdk.messages import Message

ALLOW = {"TROUPE_POLICY_ALLOW_UNENFORCED_LOCAL_STAGE": "true"}
ADA = {"TROUPE_ACTOR": "human:ada@example.com"}
LIMITS = RunLimits(start_timeout=10.0, cancel_grace=2.0, run_timeout=20.0, silence_announce=10.0)
REAL_RUNNER_LIMITS = RunLimits(
    start_timeout=60.0, cancel_grace=2.0, run_timeout=120.0, silence_announce=10.0
)
"""For a test that starts a real runner process (an interpreter, the runner, its stand-in engine)
and checks what's recorded, not how fast: limits that catch a hang without asking for speed. On a
loaded machine, LIMITS' 10 s start ran out before the Claude Code runner had started, and the run
ended could-not-start (#355). Tests of the limits themselves set their own."""
INIT = {"event": {"type": "init", "runner": {"name": "scripted", "version": "0.1.0"}, "tools": []}}
OK = {"event": {"type": "result", "status": "ok", "message": "done"}}


def turn(text: str) -> dict[str, Any]:
    return {"event": {"type": "turn", "role": "assistant", "text": text}}


def script(*steps: dict[str, Any], on_cancel: str = "honour") -> dict[str, Any]:
    return {"script": {"onCancel": on_cancel, "steps": list(steps)}}


def theatre(root: Path, name: str = "theatre") -> Repo:
    repo = make_repo(root, name)
    (repo.path / ".troupe").mkdir()
    return repo


def committed(root: Path) -> Repo:
    """A theatre whose HEAD has src/a.txt (one) and src/b.txt (bee), and ignores build/: a copy of
    the one this test process built (theatre-template-and-guard-xdist design D1)."""
    return from_template(root, "theatre", ("committed",), build_committed)


def build_committed(root: Path, name: str) -> Repo:
    """``committed()``'s theatre, built from scratch at ``root / name``."""
    repo = theatre(root, name)
    for file, text in (("src/a.txt", "one\n"), ("src/b.txt", "bee\n"), (".gitignore", "build/\n")):
        (repo.path / file).parent.mkdir(parents=True, exist_ok=True)
        (repo.path / file).write_bytes(text.encode("utf-8"))  # LF on every OS, as committed
    repo.commit_all("base")
    return repo


@dataclass(frozen=True)
class Performed:
    """A perform's run, for tests that ran one (not a rehearsal)."""

    run: m.RunSummary


_ASKED = ("actor", "direction", "rehearse", "timeout")
"""What a perform request takes from a test's request; the rest configures the actor."""


@dataclass
class Harness:
    """perform, run in process against a real git theatre."""

    repo: Repo
    env: dict[str, str] = field(default_factory=lambda: {**ADA, **ALLOW})
    limits: RunLimits = LIMITS
    store_wrapper: Callable[[EventStore], EventStore] | None = None
    store_options: dict[str, Any] = field(default_factory=dict)
    identity_chain: tuple[str, ...] | None = None
    cancel: CancelSignal = field(default_factory=CancelSignal)
    updates: list[dict[str, Any]] = field(default_factory=list)
    stores: list[EventStore] = field(default_factory=list)

    def session(self) -> Session:
        return Session(theatre=self.repo.path, env=self.env, cancel=self.cancel)

    def event_store(self, _: Session) -> EventStore:
        store = git_service(self.repo, env=self.env, **self.store_options)
        if self.identity_chain is not None:
            store.identity_chain = self.identity_chain
        store = self.store_wrapper(store) if self.store_wrapper else store
        self.stores.append(store)
        return store

    def backends(self) -> Backends:
        return Backends(
            event_store=self.event_store,
            artifact_store=lambda s: load_store(
                "local", s.theatre / ".troupe" / "local" / "artifacts"
            ),
            limits=self.limits,
        )

    def send(self, update: Message) -> None:
        self.updates.append(update.to_data())

    def configure(self, request: dict[str, Any]) -> None:
        """Define the actor ``request`` names in config, as the old perform request described
        it: its runner, options and effect check (config-model design D14). It works in the
        theatre unless the request names a ``workspace``: these tests are about running and
        recording, and test_run_workspaces.py covers worktrees."""
        check = request.get("effectCheck", {"kind": "none"})
        actor: dict[str, Any] = {
            "runner": request.get("runner", "scripted"),
            "options": request.get("options", {}),
            "expect": list(check.get("paths", [])),
        }
        # It may write what it's expected to, and whatever the request declares on top, unless
        # the request is an actor recorded before expect had to be declared.
        declared = request.get("effects", {})
        expected = actor["expect"] if request.get("declareExpected", True) else []
        write = [*declared.get("write", []), *expected]
        effects = {**declared, **({"write": write} if write else {})}
        if effects:
            actor["effects"] = effects
        if "character" in request:
            actor["character"] = request["character"]
        for field_ in (
            "runtime",
            "model",
            "onContextFull",
            "approvers",
            "outputs",
            "tools",
            "questions",
            "env",
            "waitFor",
            "runs",
        ):
            if field_ in request:
                actor[field_] = request[field_]
        actor["workspace"] = request.get("workspace", "theatre")
        store = git_service(self.repo, env={**ADA, **self.env})
        merged = read_config(store)
        operations: list[tuple[list[str], Any]] = [
            (["runtimes", name], runtime) for name, runtime in request.get("runtimes", {}).items()
        ]
        operations += [(["roles", name], role) for name, role in request.get("roles", {}).items()]
        if "theatreEnv" in request:
            operations.append((["theatre", "env"], request["theatreEnv"]))
        operations += [(["people", handle], p) for handle, p in request.get("people", {}).items()]
        entries = change(merged.config, [*operations, (["actors", request["actor"]], actor)])
        if entries:
            record_change(store, [*operations, (["actors", request["actor"]], actor)])
            # And its files, as config set writes them: config recorded without its files would
            # read as a person putting back older files (hand-edit-sweep: the file wins).
            from troupe.core.config.projection import flush

            flush(self.repo.path, read_config(store).config, {})

    def perform(self, request: dict[str, Any]) -> Performed:
        """Configure the actor, then perform it: the run, as perform's result names it."""
        self.configure(request)
        asked = {k: request[k] for k in _ASKED if k in request}
        parsed = m.PerformRequest.from_data(asked)
        result = asyncio.run(perform(parsed, self.session(), self.send, backends=self.backends()))
        assert result.run is not None, "a rehearsal: use perform_result"
        return Performed(result.run)

    def perform_result(self, request: dict[str, Any]) -> m.PerformResult:
        """Configure the actor, then perform it, returning perform's whole result."""
        self.configure(request)
        asked = {k: request[k] for k in _ASKED if k in request}
        parsed = m.PerformRequest.from_data(asked)
        return asyncio.run(perform(parsed, self.session(), self.send, backends=self.backends()))

    def status(self, **fields: Any) -> m.StatusResult:  # noqa: ANN401
        parsed = m.StatusRequest.from_data(fields)
        return asyncio.run(status(parsed, self.session(), self.send, backends=self.backends()))

    def logs(self, **fields: Any) -> m.LogsResult:  # noqa: ANN401
        parsed = m.LogsRequest.from_data(fields)
        return asyncio.run(logs(parsed, self.session(), self.send, backends=self.backends()))


def request(
    options: dict[str, Any],
    *,
    effect: dict[str, Any] | None = None,
    **fields: Any,  # noqa: ANN401
) -> dict[str, Any]:
    return {
        "actor": "tester",
        "runner": "scripted",
        "options": options,
        "effectCheck": effect or {"kind": "none"},
        **fields,
    }


def failing_at(reported: int, *, end_too: bool = False) -> Any:  # noqa: ANN401
    """A store wrapper whose write of the given run event (by seq), and of the end if asked,
    fails as a full disk would."""

    def wrap(store: Any) -> Any:  # noqa: ANN401
        # Every write goes through record_with_lineages, including a run's end batched with its
        # performance's (performances design D3).
        original = store.record_with_lineages

        def record(events: Any, lineage: Any, **kwargs: Any) -> Any:  # noqa: ANN401
            for event in events:
                name = type(event).__qualname__
                if (name == "Run.Reported" and event.seq == reported) or (
                    end_too and name == "Run.Ended"
                ):
                    raise TroupeError(
                        "artifact.write-failed",
                        problem="No space left on device.",
                        fix="Free some.",
                    )
            return original(events, lineage, **kwargs)

        store.record_with_lineages = record
        return store

    return wrap


def outcome(name: str) -> dict[str, Any]:
    """An outcome as the run host derives it (Run.Ended's schema), for a run that ended ``name``."""
    return {
        "outcome": name,
        "exitCode": 0,
        "ending": "exited",
        "transcript": "sha256:" + "a" * 64,
        "transcriptFormat": "native",
        "stderr": "sha256:" + "b" * 64,
        "audit": {"outside": []},
        "limits": DEFAULT_LIMITS,
    }


def mid_step(
    call_id: str = "c7", seq: int = 1, run_id: str = "5e1c2a3b-0000-4000-8000-00000000000c"
) -> dict[str, Any]:
    """Run.Paused's actor form, as perform records it for a ``wait`` of 15m (runner-resume design
    D8): the call, the conversation's reference, and the paused part."""
    part = outcome("succeeded")
    del part["outcome"]
    part["result"] = {
        "runId": run_id,
        "seq": seq,
        "type": "result",
        "status": "paused",
        "message": "waiting",
        "pause": {"callId": call_id, "tool": "wait", "input": {"for": "15m"}},
    }
    part["activeMs"] = 1200
    return {
        "call": {
            "callId": call_id,
            "tool": "wait",
            "input": {"for": {"type": "duration", "value": 900}},
        },
        "conversation": "sha256:" + "c" * 64,
        "part": part,
        "scratch": "/scratch/troupe-test",
    }


STAGE = {
    "name": "local",
    "effects": "unenforced",
    "allowedBy": {"setting": "allow_unenforced_local_stage", "source": "env"},
}

PERFORMANCE = "7a1c0d2e-0000-4000-8000-00000000000a"
"""A performance id for tests that record a run's events by hand: every run event names its
performance in its lineage (spec: lineage, "Lineage names an event's performance")."""


def ensure_performance(store: EventStore, performance: str = PERFORMANCE) -> None:
    """``performance`` started in ``store``, as perform records it before any of its runs, unless
    it already is: a run's events continue its performance's chain, which starts only with that
    (spec: event-store, "Each performance's events form one chain")."""
    from troupe.core.runs.performance import Performance

    if store.load(UUID(performance)) is not None:
        return
    started = Performance(
        performance_id=performance,
        performed={"kind": "actor", "name": "tester"},
        **recorded([{"actor": "tester"}]),
        direction="sha256:" + "a" * 64,
        config=["sha256:" + "b" * 64],
        inputs={},
    )
    store.command(via="cli", performance=performance).record(list(started.collect_events()))


def performance_store(theatre: Path, performance: str = PERFORMANCE) -> EventStore:
    """A store over ``theatre`` with ``performance`` started (``ensure_performance``)."""
    from storetesting import files_service

    store = files_service(theatre)
    ensure_performance(store, performance)
    return store


_PERFORMED = re.compile(
    r"performance ([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}): "
    r"run ([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}) succeeded\n"
)


def succeeded_run(out: str) -> str:
    """The run id in a succeeded perform's standard output, checking the output is exactly that
    one line: the performance, then the run (spec: cli)."""
    match = _PERFORMED.fullmatch(out)
    assert match is not None, f"not a succeeded perform's output: {out!r}"
    return match.group(2)


def record_settling(
    store: EventStore,
    run_id: str,
    reason: str | None,
    settle: Callable[[Run], None],
    *,
    performance: str,
    command: Command | None = None,
    approved_as: str | None = None,
    also: Sequence[tuple[str, Callable[[Run], None]]] = (),
) -> None:
    """A test's settling, recorded straight to the store, past the decider and the pre-effect
    record check: production settles only through the flow decider's handlers (#553 review r13,
    moved here from troupe.core.runs.changes so nothing new can bypass them). Records what
    ``settle`` does to the run, as ``command`` (a person's command, through
    cli, by default), naming the run's ``performance`` in its lineage. With ``approved_as``, the
    run's events carry one landing entry, ``clean``, in that role, by the command's own actor
    (spec: lineage, "Approvals come only from exits and the landing check"). ``also``: other runs
    of the performance settled in the same batch, by the same command, with no approval. It never
    ends a
    performance: only the flow decider's emits do, so every way of ending one is checked against
    what one line leaves open (#553 review r6, R6-4)."""
    run = store.load(UUID(run_id))
    if not isinstance(run, Run):
        raise TypeError(f"run {run_id}'s stream doesn't hold a run")
    settle(run)
    command = (
        command or store.command(via="cli", actor=store.identify(), reason=reason)
    ).in_performance(performance)
    approvals = (
        [
            Approval(
                command.actor,
                approved_as,
                at=timestamp(store.clock()),
                landing={"outcome": "clean"},
            )
        ]
        if approved_as is not None
        else []
    )
    settled = run.collect_events()
    others: list[Any] = []
    for other_id, other_settle in also:
        other = store.load(UUID(other_id))
        if not isinstance(other, Run):
            raise TypeError(f"run {other_id}'s stream doesn't hold a run")
        other_settle(other)
        others.extend(other.collect_events())
    store.record_with_lineages(
        [*settled, *others],
        [command.lineage(approvals=approvals)] * len(settled) + [command.lineage()] * len(others),
    )
