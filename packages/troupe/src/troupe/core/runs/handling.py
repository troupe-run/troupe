"""The handlers of a person's commands on a performance: approve, reject, accept, discard and
diff, each run through the decider primitive over the flow decider (spec: commands, flows;
actor-sequences design D10; Decision troupe#562).

Each reads the performance and its runs (``read_state``), runs the checks only this clone can make
(``checks``: something drives it here; it's going on in another clone), decides with
``flow.decide``, takes the claim and the run's settle lock, reads, checks and decides again inside
them, then runs the decision's effects around one batch that records its events through the
aggregates, whose own guards stay the last line.
"""

import base64
import contextlib
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any
from uuid import UUID

from eventsourcing.domain import Aggregate

from troupe.core.client import messages as m
from troupe.core.client.session import Session
from troupe.core.errors import TroupeError
from troupe.core.events import Approval, Command, EventStore
from troupe.core.events.decider import (
    Allowed,
    Check,
    Effect,
    Emit,
    Handler,
    Refusal,
    resolve,
    run_effects,
)
from troupe.core.events.lineage import timestamp
from troupe.core.files import directory_lock
from troupe.core.notices import Notice
from troupe.core.runs import flow
from troupe.core.runs.backends import Backends
from troupe.core.runs.changes import conflict_error, not_removed, settle_lock, sweep_worktrees
from troupe.core.runs.flow import FlowState, Local, Ref
from troupe.core.runs.performance import Performance
from troupe.core.runs.projections import RunView
from troupe.core.runs.queries import (
    claim_performance,
    going_on_elsewhere,
    performance_driven,
    performance_running,
    performance_running_elsewhere,
    performance_runs,
    read_performances,
    read_runs,
    record_went_on,
    resolve_ref,
    run_state,
)
from troupe.core.workspaces import remove_worktree, worktree_path

Announce = Callable[[Notice], None]


# Reading


def resolve_command_ref(store: EventStore, ref: str) -> Ref:
    """What ``ref`` names: a performance, or one of its runs."""
    runs = read_runs(store)
    kind, named = resolve_ref(ref, runs)
    if kind == "performance":
        return Ref("performance", named)
    performance = runs[named].performance
    if performance is None:
        raise TypeError(f"run {named} names no performance")
    return Ref("run", performance, named)


def read_state(store: EventStore, theatre: Path, performance: str) -> tuple[FlowState, Local]:
    """The performance and its runs, folded, with what this clone can see of them."""
    runs = read_runs(store)
    mine = [runs[run_id] for run_id in performance_runs(performance, runs)]
    loaded = store.load(UUID(performance))
    if not isinstance(loaded, Performance):
        # Its runs are here and its start isn't: refused, never read as something it may not be
        # (owner: a missing input is an error, not a fall-through).
        raise _start_missing(performance, [view.run_id for view in mine])
    steps, outcome = len(loaded.steps), loaded.outcome
    latest = max(mine, key=flow.step_of)
    recorded = read_performances(store).get(performance)
    elsewhere = (recorded is not None and going_on_elsewhere(recorded, latest, theatre)) or (
        latest.ended is None and run_state(latest, theatre) == "unfinished-elsewhere"
    )
    local = Local(
        driven=performance_driven(theatre, performance),
        elsewhere=elsewhere,
        run_states={view.run_id: run_state(view, theatre) for view in mine if view.ended is None},
    )
    state = flow.fold(performance, steps, outcome, mine, local)
    return state, local


def _start_missing(performance: str, runs: list[str]) -> TroupeError:
    return TroupeError(
        "performance.out-of-sequence",
        problem=f"Performance {performance}: its runs ({', '.join(r[:8] for r in runs)}) are "
        "recorded here, but its start isn't, so what it performed and how many steps it has "
        "can't be known.",
        fix="Its start was recorded in the same batch as its first run's start, so an event "
        "file is missing or not yet pulled: pull or restore the commit that holds it (git log "
        "-- .troupe/events), then try again.",
        details={"performance": performance},
    )


# Checks: what only this clone can see, which can only refuse


def driven_check(ref: Ref, command: str) -> Check[FlowState, Local]:
    """Something drives the performance in this clone: accept, discard and diff naming the
    performance are refused, for any number of steps; approve, reject and anything naming a run,
    only for a flow. An answer at a waiting gate isn't: a concurrent approve and reject race on
    the settle lock, and the loser gets the table's refusal. The caller's own claim isn't counted
    (#553 deep review pass 10, P10-3)."""

    def check(state: FlowState, local: Local, *, held: bool) -> Refusal | None:
        if held or not local.driven:
            return None
        answering = command in ("approve", "reject")
        if answering and state.phase == "waiting":
            return None
        whole = ref.kind == "performance" and not answering
        if whole or state.multi:
            return Refusal.of(performance_running(state.performance))
        return None

    return check


def elsewhere_check(state: FlowState, local: Local, *, held: bool) -> Refusal | None:
    """A flow going on in another clone is refused here, whatever is asked of it."""
    if local.elsewhere and state.multi:
        return Refusal.of(performance_running_elsewhere(state.performance))
    return None


def checks_for(ref: Ref, command: str) -> list[Check[FlowState, Local]]:
    return [driven_check(ref, command), elsewhere_check]


# Recording and effects


def record(
    store: EventStore,
    emits: Sequence[Emit],
    results: Mapping[str, Any],
    commands: Command | Mapping[str, Command],
) -> None:
    """Record ``emits``, in one batch, through their aggregates (whose guards stay the last line),
    each with the lineage of its role's command (``command``, ``troupe`` or ``agent``), and an
    emit's ``approved_as`` as one approval, by that command's actor, in its own events' lineage."""
    by_role = {"command": commands} if isinstance(commands, Command) else dict(commands)
    loaded: dict[UUID, Aggregate] = {}
    events: list[Any] = []
    lineages = []
    for emit in emits:
        aggregate = loaded.get(emit.stream) or store.load(emit.stream)
        if aggregate is None:
            raise TypeError(f"stream {emit.stream} holds nothing to record on")
        loaded[emit.stream] = aggregate
        getattr(aggregate, emit.method)(**resolve(emit.arguments, results))
        command = by_role[emit.lineage]
        approvals = (
            [Approval(actor=command.actor, role=emit.approved_as, at=timestamp(store.clock()))]
            if emit.approved_as is not None
            else []
        )
        collected = list(aggregate.collect_events())
        events.extend(collected)
        lineages.extend([command.lineage(approvals=approvals)] * len(collected))
    store.record_with_lineages(events, lineages)


class Effects:
    """The effects a decision names, run against this theatre."""

    def __init__(
        self,
        store: EventStore,
        theatre: Path,
        session: Session | None,
        backends: Backends | None,
        state: FlowState,
        announce: Announce,
        command: Command | None = None,
        *,
        work: Mapping[str, bytes] | None = None,
    ) -> None:
        self.store, self.theatre, self.session = store, theatre, session
        self.backends, self.state, self.announce, self.command = backends, state, announce, command
        self.work = dict(work or {})
        """The bytes of a diff the caller has already read, by its artifact reference."""
        self.notices: list[m.NoticeData] = []

    def _read(self, diff: str) -> bytes:
        if diff in self.work:
            return self.work[diff]
        if self.backends is None or self.session is None:
            raise TypeError(f"no artifact store to read {diff} from")
        return self.backends.artifact_store(self.session).read(diff)

    def do(self, effect: Effect) -> Any:  # noqa: ANN401
        arguments = effect.arguments
        match effect.kind:
            case "apply":
                return list(self.apply(str(arguments["run"]), str(arguments["diff"])))
            case "remove":
                remove_worktree(self.store.vcs, self.theatre, str(arguments["run"]), self.announce)
                return None
            case "sweep":
                sweep_worktrees(
                    self.store,
                    self.theatre,
                    self.state.performance,
                    self.announce,
                    skip=set(arguments.get("skip", ())),
                )
                return None
            case "went-on":
                if self.command is None:
                    raise TypeError("went-on needs the command's change")
                record_went_on(
                    self.theatre, self.state.performance, str(arguments["run"]), self.command.change
                )
                return None
        raise TypeError(f"no such effect: {effect.kind}")

    def apply(self, run_id: str, diff: str, *, rehearse: bool = False) -> tuple[str, ...]:
        """Apply ``run_id``'s work (``diff``) to the working tree, all or nothing: refused with
        run.changes-conflict, changing nothing, when it doesn't apply."""
        vcs = self.store.vcs
        data = self._read(diff)
        patch = worktree_path(self.theatre, run_id).with_name(f"{run_id}.accept.diff")
        patch.write_bytes(data)
        try:
            applicability = vcs.check_apply(patch)
            if not applicability.applies and vcs.already_applied(patch):
                # Already in the working tree (troupe's keep applied it, then failed to record, or
                # it was applied by hand): recorded as kept, never applied twice (R5 [51]).
                return applicability.files
            if not applicability.applies:
                view = self.state.run(run_id)
                raise conflict_error(
                    view, view.changes() or {}, list(applicability.failing), self.state
                )
            if rehearse:
                return applicability.files
            return vcs.apply(patch)
        finally:
            with contextlib.suppress(FileNotFoundError):
                patch.unlink()

    def notice(self, effect: Effect, error: TroupeError) -> None:
        if effect.kind == "remove":
            run_id = str(effect.arguments["run"])
            where = worktree_path(self.theatre, run_id).relative_to(self.theatre).as_posix()
            notice = not_removed(self.theatre, run_id, where)
            self.announce(notice)
            self.notices.append(m.NoticeData.of(notice))
            return
        raise error


# The handlers


def _settle_lock(
    theatre: Path,
) -> Callable[[FlowState, Allowed], contextlib.AbstractContextManager[None]]:
    def lock(state: FlowState, decided: Allowed) -> contextlib.AbstractContextManager[None]:
        run_id = str((decided.result or {}).get("run") or state.latest.run_id)
        return _locked(settle_lock(theatre, run_id))

    return lock


def _claim(
    theatre: Path, ref: Ref
) -> Callable[[FlowState, Allowed], contextlib.AbstractContextManager[None]] | None:
    """accept and discard claim the performance only when they name it (#553 deep review pass 2,
    P2-3)."""
    if ref.kind != "performance":
        return None

    def claim(state: FlowState, decided: Allowed) -> contextlib.AbstractContextManager[None]:
        return claim_performance(theatre, state.performance)

    return claim


def settle(
    request: m.AcceptRequest | m.DiscardRequest,
    session: Session,
    backends: Backends,
    announce: Announce,
    *,
    accept: bool,
) -> m.AcceptResult | m.DiscardResult:
    """accept or discard: the work a run, or a performance's run that holds its work so far,
    left in its worktree, kept in the working tree or removed."""
    theatre = session.theatre
    store = backends.event_store(session)
    store.identify()  # who is settling: refused before anything changes when no one answers
    ref = resolve_command_ref(store, request.run)
    command_name = "accept" if accept else "discard"
    decide_with = flow.Accept(ref) if accept else flow.Discard(ref)
    rehearse = bool(request.rehearse)

    def execute(state: FlowState, decided: Allowed) -> m.AcceptResult | m.DiscardResult:
        command = store.command(via="cli", actor=store.identify(), reason=request.reason)
        command = command.in_performance(state.performance)
        effects = Effects(store, theatre, session, backends, state, announce, command)
        results = run_effects(
            decided,
            effects.do,
            lambda results: record(store, decided.emits, results, command),
            effects.notice,
        )
        result = decided.result or {}
        if accept:
            return m.AcceptResult(
                run=str(result["run"]),
                files=list(results.get("apply", [])),
                rehearsed=False,
                notices=effects.notices,
            )
        return m.DiscardResult(
            run=str(result["run"]),
            worktree=str(result["worktree"]),
            rehearsed=False,
            notices=effects.notices,
        )

    def rehearsed(state: FlowState, decided: Allowed) -> m.AcceptResult | m.DiscardResult:
        result = decided.result or {}
        if accept:
            apply = next(effect for effect in decided.effects if effect.kind == "apply")
            effects = Effects(store, theatre, session, backends, state, announce)
            files = effects.apply(
                str(apply.arguments["run"]), str(apply.arguments["diff"]), rehearse=True
            )
            return m.AcceptResult(
                run=str(result["run"]), files=list(files), rehearsed=True, notices=[]
            )
        return m.DiscardResult(
            run=str(result["run"]), worktree=str(result["worktree"]), rehearsed=True, notices=[]
        )

    handler: Handler[FlowState, Local, m.AcceptResult | m.DiscardResult] = Handler(
        read=lambda: read_state(store, theatre, ref.performance),
        decide=lambda state: flow.decide(state, decide_with),
        execute=execute,
        checks=checks_for(ref, command_name),
        claim=_claim(theatre, ref),
        lock=_settle_lock(theatre),
    )
    return handler.handle(rehearse=rehearsed if rehearse else None)


def answer(
    request: m.ApproveRequest | m.RejectRequest,
    session: Session,
    backends: Backends,
    announce: Announce,
    *,
    approve: bool,
    holder: Callable[[EventStore, str], Any],
) -> m.AcceptResult | m.DiscardResult:
    """approve at a run's last gate (keeping its work), or reject at any gate: a person's answer
    to an open cue. approve at a flow's step before its last carries the flow on (carry_on)."""
    theatre = session.theatre
    store = backends.event_store(session)
    ref = resolve_command_ref(store, request.run)
    decide_with = flow.Approve(ref) if approve else flow.Reject(ref)
    rehearse = bool(request.rehearse)
    answering: dict[str, Any] = {}

    def who(state: FlowState, decided: Allowed) -> None:
        # Only a person answers for director: checked over the decision's cue role, so a refusal
        # of the step's state comes first, as it always has.
        answering["identity"] = holder(store, str((decided.result or {})["role"]))

    def execute(state: FlowState, decided: Allowed) -> m.AcceptResult | m.DiscardResult:
        command = store.command(via="cli", actor=answering["identity"], reason=request.reason)
        command = command.in_performance(state.performance)
        effects = Effects(store, theatre, session, backends, state, announce, command)
        results = run_effects(
            decided,
            effects.do,
            lambda results: record(store, decided.emits, results, command),
            effects.notice,
        )
        result = decided.result or {}
        if approve:
            return m.AcceptResult(
                run=str(result["run"]),
                files=list(results.get("apply", [])),
                rehearsed=False,
                notices=effects.notices,
            )
        return m.DiscardResult(
            run=str(result["run"]), worktree=str(result["worktree"]), rehearsed=False, notices=[]
        )

    def rehearsed(state: FlowState, decided: Allowed) -> m.AcceptResult | m.DiscardResult:
        result = decided.result or {}
        if approve:
            apply = next(effect for effect in decided.effects if effect.kind == "apply")
            effects = Effects(store, theatre, session, backends, state, announce)
            files = effects.apply(
                str(apply.arguments["run"]), str(apply.arguments["diff"]), rehearse=True
            )
            return m.AcceptResult(
                run=str(result["run"]), files=list(files), rehearsed=True, notices=[]
            )
        return m.DiscardResult(
            run=str(result["run"]), worktree=str(result["worktree"]), rehearsed=True, notices=[]
        )

    handler: Handler[FlowState, Local, m.AcceptResult | m.DiscardResult] = Handler(
        read=lambda: read_state(store, theatre, ref.performance),
        decide=lambda state: flow.decide(state, decide_with),
        execute=execute,
        checks=checks_for(ref, "approve" if approve else "reject"),
        after_decide=[who],
        lock=_settle_lock(theatre),
    )
    return handler.handle(rehearse=rehearsed if rehearse else None)


def diff(request: m.DiffRequest, session: Session, backends: Backends) -> m.DiffResult:
    """A run's own diff, or a performance's work so far, as accept would keep it."""
    theatre = session.theatre
    store = backends.event_store(session)
    ref = resolve_command_ref(store, request.run)
    state, local = read_state(store, theatre, ref.performance)
    for check in checks_for(ref, "diff"):
        refused = check(state, local, held=False)
        if refused is not None:
            raise refused.error()
    decided = flow.decide(state, flow.Diff(ref))
    if isinstance(decided, Refusal):
        raise decided.error()
    result = decided.result
    view: RunView = state.run(str(result["run"]))
    recorded = view.changes() or {}
    base = view.workspace["base"]
    shown = result.get("diff")
    if shown is None:
        return m.DiffResult(run=view.run_id, base=base, changes=m.ChangesData.from_data(recorded))
    data = backends.artifact_store(session).read(str(shown))
    try:
        patch, encoding = data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        patch, encoding = base64.b64encode(data).decode("ascii"), "base64"
    return m.DiffResult(
        run=view.run_id,
        base=base,
        changes=m.ChangesData.from_data(recorded),
        patch=patch,
        encoding=encoding,  # type: ignore[arg-type]
    )


@contextlib.contextmanager
def _locked(path: Path) -> Iterator[None]:
    with directory_lock(path):
        yield
