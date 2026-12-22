"""The handlers of a person's commands on a performance: approve, reject, accept, discard and
diff, each run through the decider primitive over the flow decider (spec: commands, flows;
actor-sequences design D12; Decision troupe#562).

Each reads the performance and its runs (``read_state``), runs the checks only this clone can make
(``checks``: something drives it here; it's going on in another clone), decides with
``flow.decide``, takes the claim and the run's settle lock, reads, checks and decides again inside
them, then runs the decision's effects around one batch that records its events through the
aggregates, whose own guards stay the last line.
"""

import base64
import contextlib
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

from eventsourcing.domain import Aggregate

from troupe.core.client import messages as m
from troupe.core.client.session import Session
from troupe.core.errors import TroupeError
from troupe.core.events import Approval, Command, EventStore
from troupe.core.events.decider import (
    HOLDER,
    Allowed,
    Check,
    Effect,
    Emit,
    Handler,
    Refusal,
    resolve,
    run_effects,
)
from troupe.core.events.lineage import ExitApproval, Lineage, timestamp
from troupe.core.events.port import BatchPlan
from troupe.core.files import directory_lock
from troupe.core.identity import Identity
from troupe.core.notices import Notice
from troupe.core.runs import flow
from troupe.core.runs.backends import PERFORM_PID_FILE, Backends, lease_dir
from troupe.core.runs.changes import conflict_error, not_removed, settle_lock, sweep_worktrees
from troupe.core.runs.flow import FlowState, Local, Ref
from troupe.core.runs.forks import load_stream
from troupe.core.runs.projections import RunView
from troupe.core.runs.queries import (
    _went_on_here,
    claim_performance,
    performance_driven,
    performance_running,
    performance_runs,
    read_lines,
    read_performance,
    read_runs,
    record_went_on,
    resolve_ref,
    run_state,
)
from troupe.core.workspaces import remove_worktree, worktree_path

Announce = Callable[[Notice], None]


# Reading


@dataclass(frozen=True)
class Resolved:
    """What a command's reference names, and its performance's runs as read to resolve it: the
    runs its first read of state uses, so the command reads them once before its locks
    (git-once-per-command design D2)."""

    ref: Ref
    runs: list[RunView]
    """The performance's runs, in step order."""


def resolve_command(store: EventStore, ref: str) -> Resolved:
    """What ``ref`` names, a performance or one of its runs, with the performance's runs."""
    every = read_runs(store)
    kind, named = resolve_ref(ref, every)
    if kind == "performance":
        resolved = Ref("performance", named)
    else:
        performance = every[named].performance
        if performance is None:
            raise TypeError(f"run {named} names no performance")
        resolved = Ref("run", performance, named)
    mine = [every[run_id] for run_id in performance_runs(resolved.performance, every)]
    return Resolved(resolved, mine)


def resolve_command_ref(store: EventStore, ref: str) -> Ref:
    """What ``ref`` names: a performance, or one of its runs."""
    return resolve_command(store, ref).ref


def first_then_fresh[T](first: T, fresh: Callable[[], T]) -> Callable[[], T]:
    """A read that gives ``first``, already read, the first time and reads with ``fresh`` every
    later time: a ``Handler``'s read outside its locks uses what the command read to resolve its
    reference, and its read inside them reads again, so a race gives a refusal (design D2)."""
    given = [first]

    def read() -> T:
        return given.pop() if given else fresh()

    return read


def read_state(
    store: EventStore, theatre: Path, performance: str, *, runs: list[RunView] | None = None
) -> tuple[FlowState, Local]:
    """The performance and its runs, folded, with what this clone can see of them. ``runs``:
    its runs, already read (status reads every run once)."""
    if runs is None:
        every = read_runs(store)
        mine = [every[run_id] for run_id in performance_runs(performance, every)]
    else:
        mine = list(runs)
    first = min(mine, key=flow.step_of)
    # Read as status reads it: one ended differently on more than one branch is split, holding
    # every end (#553 review r3, R3-1; owner, 2026-11-30).
    view = read_performance(store, performance)
    if view is None:
        # Its runs are here and its start isn't: refused, never read as something it may not be
        # (owner: a missing input is an error, not a fall-through).
        raise _start_missing(performance, [run.run_id for run in mine])
    steps, outcome = view.steps, view.outcome
    latest = max(mine, key=flow.step_of)
    pids = frozenset(
        view.run_id
        for view in mine
        if (lease_dir(theatre, view.run_id) / PERFORM_PID_FILE).exists()
    )
    home = first.run_id in pids
    local = Local(
        home=home,
        fault=home
        and steps > 1
        and outcome is None
        and _made_elsewhere(performance, mine, latest, pids, theatre),
        driven=performance_driven(theatre, performance),
        run_states={view.run_id: run_state(view, theatre) for view in mine if view.ended is None},
        worktrees_here=frozenset(
            view.run_id for view in mine if worktree_path(theatre, view.run_id).exists()
        ),
    )
    ends = tuple(end.to_data(theatre) for end in view.ends)
    lines = (
        tuple(
            flow.fold(
                performance,
                steps,
                line_outcome,
                line_runs,
                local,
                landing=view.landing,
                routes=view.routes,
            )
            for line_outcome, line_runs in read_lines(store, performance, mine)
        )
        if view.split
        else ()
    )
    forked = frozenset(str(stream) for stream in store.forks()) if view.split else frozenset()
    state = flow.fold(
        performance,
        steps,
        outcome,
        mine,
        local,
        ends=ends,
        split=view.split,
        lines=lines,
        forked=forked & {run.run_id for run in mine},
        landing=view.landing,
        routes=view.routes,
    )
    return state, local


def _made_elsewhere(
    performance: str, mine: list[RunView], latest: RunView, pids: frozenset[str], theatre: Path
) -> bool:
    """Whether a flow holds progress its home didn't make: a step whose start this clone has no
    pid for, or a latest step let go on by a person whose approval went-on doesn't name. Each
    earlier approval is followed by a step start, which has its own pid (R5 [43])."""
    if any(view.run_id not in pids for view in mine):
        return True
    state = (latest.changes() or {}).get("state")
    gone_on = latest.ended is not None and state == "approved"
    return gone_on and not _went_on_here(performance, latest, theatre)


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
    only for a flow. An answer at a waiting gate, or to an open question, isn't: a concurrent
    approve and reject race on the settle lock, two answers on the claim, and the loser gets the
    table's refusal. The caller's own claim isn't counted
    (#553 deep review pass 10, P10-3)."""

    def check(state: FlowState, local: Local, *, held: bool) -> Refusal | None:
        if held or not local.driven:
            return None
        answering = command in ("approve", "reject")
        if answering and state.phase == "waiting":
            return None
        if command == "answer" and state.phase == "asking":
            # Two answers race on the claim, and the loser is refused with the decider's
            # performance.not-asking once the winner's is recorded (questions D11).
            return None
        whole = ref.kind == "performance" and not answering
        if whole or state.multi:
            return Refusal.of(performance_running(state.performance))
        return None

    return check


def performance_elsewhere(
    performance: str,
    *,
    fault: bool = False,
    ended: str | None = None,
    diff: bool = True,
    split: bool = False,
) -> TroupeError:
    short = performance[:8]
    if fault:
        return TroupeError(
            "performance.elsewhere",
            problem=f"Performance {performance} holds progress recorded in another clone: a step "
            "started there (this clone has no pid for it), or a step let go on there (its "
            "went-on, in .troupe/local/performances, doesn't name that approval). Only the clone "
            "that ran it answers or settles it; answers from elsewhere are #12's.",
            fix=f"troupe discard {short} removes its work and worktrees here"
            + (f"; troupe diff {short} shows its work so far first." if diff else "."),
            details={"performance": performance},
        )
    if ended is not None:
        fix = (
            f"It has ended ({ended}): nothing more is done with it here. If the clone that ran "
            f"it still exists, troupe discard {short} there removes any worktrees it left."
        )
    elif split:
        # Open but split: its home can only discard it (#553 review r5, R5-4).
        fix = (
            f"It's split across branches: troupe discard {short} there, in the clone that ran "
            "it, is all that can be done with it. If that clone is gone, nothing needs doing: it "
            "stays unfinished elsewhere (troupe#571)."
        )
    else:
        # A clone that's gone needs nothing done: its performance stays unfinished elsewhere,
        # a known gap (owner, 2026-11-30; troupe#571).
        fix = (
            "Answer it in the clone that ran it. If that clone is gone, nothing needs doing: it "
            "stays unfinished elsewhere (troupe#571)."
        )
    return TroupeError(
        "performance.elsewhere",
        problem=f"Performance {performance} was run in another clone or worktree (or this "
        "clone's .troupe/local, which marks it, was removed): it's answered and settled there.",
        fix=fix,
        details={"performance": performance},
    )


def home_check(command: str) -> Check[FlowState, Local]:
    """Only a performance's home answers or settles it (D12, owner decision 7): anywhere else,
    every command is refused before the decider."""

    def check(state: FlowState, local: Local, *, held: bool) -> Refusal | None:
        if local.home:
            return None
        return Refusal.of(
            performance_elsewhere(
                state.performance, ended=state.outcome, split=state.phase == "split"
            )
        )

    return check


def fault_check(command: str) -> Check[FlowState, Local]:
    """In the home, an open flow holding progress recorded elsewhere: refused but for discard,
    which lands nothing (E3)."""

    def check(state: FlowState, local: Local, *, held: bool) -> Refusal | None:
        if not local.fault or command in ("discard", "diff"):
            # diff records nothing, and the fault's own fix names it (#553 review r1, R1-5).
            return None
        # Name diff only where it would show something (#553 review r2, R2-5).
        shows = isinstance(
            flow.decide(state, flow.Diff(Ref("performance", state.performance))), Allowed
        )
        return Refusal.of(performance_elsewhere(state.performance, fault=True, diff=shows))

    return check


def checks_for(ref: Ref, command: str) -> list[Check[FlowState, Local]]:
    return [home_check(command), driven_check(ref, command), fault_check(command)]


# Recording and effects


def plan_for(
    store: EventStore,
    emits: Sequence[Emit],
    chain: Callable[[Emit], str | None],
    requires: Sequence[str] = (),
) -> BatchPlan:
    """The plan of the batch ``emits`` record (#553 review r12): each stream, loaded (a fork or a
    missing one refuses), its next version, and the chain ``chain`` says its events join. A
    stream an emit starts (``Emit.new``) begins at version 1, and a performance it starts is a
    chain the batch starts (#591)."""
    entries: dict[tuple[UUID, str | None], tuple[UUID, int, str | None]] = {}
    starts: set[str] = set()
    for emit in emits:
        key = (emit.stream, chain(emit))
        if key in entries:
            continue
        if emit.new is not None:
            entries[key] = (emit.stream, 1, key[1])
            if key[1] == str(emit.stream):
                starts.add(key[1])
            continue
        aggregate = load_stream(store, emit.stream)
        if aggregate is None:
            raise TypeError(f"stream {emit.stream} holds nothing to record on")
        entries[key] = (emit.stream, aggregate.version + 1, key[1])
    return BatchPlan(tuple(entries.values()), frozenset(starts), tuple(requires))


def recordable(
    store: EventStore,
    emits: Sequence[Emit],
    commands: Command | Mapping[str, Command],
    requires: Sequence[str] = (),
) -> BatchPlan:
    """Refuse, before any effect runs, what recording ``emits`` through ``commands`` (as
    ``record`` is given them) would refuse, and return the plan checked: the batch's plan, by the
    store's own rules for insert, so a performance with events hidden on another branch, or a
    chain parent that isn't here, refuses before a diff is applied or a worktree removed, not
    after (#553 reviews r9, r12). A rehearsal runs it too (review r13, R13-1). ``requires``: the
    events the batch requires (``Allowed.requires``)."""
    by_role = {"command": commands} if isinstance(commands, Command) else dict(commands)
    plan = plan_for(store, emits, lambda emit: by_role[emit.lineage].performance, requires)
    roles = dict.fromkeys(emit.lineage for emit in emits)
    store.check_record(plan, [by_role[role].lineage() for role in roles])
    return plan


def checked_record(
    store: EventStore,
    emits: Sequence[Emit],
    commands: Command | Mapping[str, Command],
    given: Mapping[str, Any] | None = None,
) -> tuple[Callable[[], None], Callable[[Mapping[str, Any]], None]]:
    """``run_effects``' ready and record for ``emits``: ready checks the batch's plan before any
    effect (recordable), and record hands the store the plan it checked, which refuses a batch
    the plan doesn't cover, a caller's bug (#553 review r13, R13-2). ``given``: values the emits
    resolve beside the effects' results, known before the record (``HOLDER``; role-holders design
    D5)."""
    checked: list[BatchPlan] = []

    def ready() -> None:
        checked.append(recordable(store, emits, commands))

    def write(results: Mapping[str, Any]) -> None:
        record(store, emits, {**results, **(given or {})}, commands, checked=checked[-1])

    return ready, write


def store_allows(store: EventStore, decided: Allowed, performance: str) -> bool:
    """Whether the store would take what ``decided`` records for ``performance``, by its own
    rules for insert: status names only commands that would go through (#553 review r13)."""
    try:
        store.check_record(plan_for(store, decided.emits, lambda _: performance), ())
    except TroupeError:
        return False
    return True


def record(
    store: EventStore,
    emits: Sequence[Emit],
    results: Mapping[str, Any],
    commands: Command | Mapping[str, Command],
    *,
    checked: BatchPlan | None = None,
    requires: Sequence[str] = (),
) -> None:
    """Record ``emits``, in one batch, through their aggregates (whose guards stay the last line),
    each with the lineage of its role's command (``command``, ``troupe`` or ``agent``), and an
    emit's ``approved_as`` as one approval, by that command's actor, in its own events' lineage,
    with whether the actor held its role. A ``Run.Exited`` an emit's end records takes its
    ``exited_as`` role's lineage, when it names one (step-exits design D4)."""
    by_role = {"command": commands} if isinstance(commands, Command) else dict(commands)
    loaded: dict[UUID, Aggregate] = {}
    events: list[Any] = []
    lineages: list[Lineage] = []
    for emit in emits:
        arguments = resolve(emit.arguments, results)
        if emit.new is not None:
            aggregate = emit.new(**arguments)
            if aggregate.id != emit.stream:
                raise TypeError(f"an emit starting stream {emit.stream} made {aggregate.id}")
            loaded[emit.stream] = aggregate
        else:
            aggregate = loaded.get(emit.stream) or load_stream(store, emit.stream)
            if aggregate is None:
                raise TypeError(f"stream {emit.stream} holds nothing to record on")
            loaded[emit.stream] = aggregate
            getattr(aggregate, emit.method)(**arguments)
        command = by_role[emit.lineage]
        gate_approval = (
            [_approval(emit, emit.approved_as, command, results, timestamp(store.clock()))]
            if emit.approved_as is not None
            else []
        )
        approvals: list[Approval | ExitApproval] = [*emit.exits, *gate_approval]
        collected = list(aggregate.collect_events())
        events.extend(collected)
        lineages.extend(
            by_role[emit.exited_as].lineage()
            if emit.exited_as is not None and type(event).__qualname__ == "Run.Exited"
            else command.lineage(approvals=approvals)
            for event in collected
        )
    store.record_with_lineages(events, lineages, checked=checked, requires=requires)


def _approval(
    emit: Emit, role: str, command: Command, results: Mapping[str, Any], at: str
) -> Approval:
    """The approval ``emit`` puts in its lineage: its role, its command's actor, and whether the
    actor held the role, resolved from ``results`` when the handler gives it (D5)."""
    held = resolve({"holder": emit.approval_holder}, results)["holder"]
    if not isinstance(held, bool):
        raise TypeError(f"an approval as {role} with no holder: {emit!r}")
    return Approval(actor=command.actor, role=role, holder=held, at=at)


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
            case "check":
                # Whether the work applies now, changing nothing (pause-and-resume D13).
                return list(
                    self.apply(str(arguments["run"]), str(arguments["diff"]), rehearse=True)
                )
            case "remove":
                # What was removed, relative to the theatre; None when nothing was left (#553
                # review r5, R5-2).
                path = worktree_path(self.theatre, str(arguments["run"]))
                there = path.exists()
                remove_worktree(self.store.vcs, self.theatre, str(arguments["run"]), self.announce)
                return path.relative_to(self.theatre).as_posix() if there else None
            case "sweep":
                sweep_worktrees(
                    self.store,
                    self.theatre,
                    self.state.performance,
                    self.announce,
                    skip=set(arguments.get("skip", ())),
                )
                return None
            case "remove-scratch":
                # An actor's run discarded while it waited mid-step: its kept scratch directory,
                # from the path its pause recorded (runner-resume D12).
                # Only one troupe makes is removed: the path is read from an event (review of
                # 4d7cbb0d).
                from troupe.core.runners.scratch import remove_recorded_scratch

                notice = remove_recorded_scratch(str(arguments["scratch"]))
                if notice is not None:
                    self.announce(notice)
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
            return vcs.apply(patch, applicability)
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


def _discarded(
    result: Mapping[str, Any],
    removed: Callable[[str], str | None],
    notices: list[m.NoticeData],
    *,
    rehearsed: bool = False,
) -> m.DiscardResult:
    """discard's result: the run it names, the worktree removed with it, and, when it settled
    more than one run, every run and the worktree removed with each (#553 review r6, R6-3)."""
    run = str(result["run"])
    runs = [str(other) for other in result.get("runs", (run,))]
    every = (
        [m.DiscardedRun(run=other, worktree=removed(other)) for other in runs]
        if len(runs) > 1
        else None
    )
    return m.DiscardResult(
        run=run, worktree=removed(run), rehearsed=rehearsed, notices=notices, discarded=every
    )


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
    resolved = resolve_command(store, request.run)
    ref = resolved.ref
    command_name = "accept" if accept else "discard"
    decide_with = flow.Accept(ref) if accept else flow.Discard(ref)
    rehearse = bool(request.rehearse)

    def command_for(state: FlowState) -> Command:
        # The one command the record and its check use, rehearsed or not (review r13, R13-1).
        command = store.command(via="cli", actor=store.identify(), reason=request.reason)
        return command.in_performance(state.performance)

    def execute(state: FlowState, decided: Allowed) -> m.AcceptResult | m.DiscardResult:
        command = command_for(state)
        effects = Effects(store, theatre, session, backends, state, announce, command)
        ready, write = checked_record(store, decided.emits, command)
        results = run_effects(decided, effects.do, write, effects.notice, ready=ready)
        result = decided.result or {}
        if accept:
            return m.AcceptResult(
                run=str(result["run"]),
                files=list(results.get("apply", [])),
                rehearsed=False,
                notices=effects.notices,
            )
        return _discarded(result, lambda run: results.get(f"removed:{run}"), effects.notices)

    def rehearsed(state: FlowState, decided: Allowed) -> m.AcceptResult | m.DiscardResult:
        recordable(store, decided.emits, command_for(state))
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

        def there(run: str) -> str | None:
            path = worktree_path(theatre, run)
            return path.relative_to(theatre).as_posix() if path.exists() else None

        return _discarded(result, there, [], rehearsed=True)

    handler: Handler[FlowState, Local, m.AcceptResult | m.DiscardResult] = Handler(
        read=first_then_fresh(
            read_state(store, theatre, ref.performance, runs=resolved.runs),
            lambda: read_state(store, theatre, ref.performance),
        ),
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
    holder: Callable[[EventStore, str, str], tuple[Identity, bool]],
    read: tuple[Resolved, tuple[FlowState, Local]] | None = None,
) -> m.AcceptResult | m.DiscardResult:
    """approve at a run's last gate (keeping its work), or reject at any gate: a person's answer
    to an open cue. approve at a flow's step before its last carries the flow on (carry_on).
    ``read``: the reference and the state its caller already read, outside any lock, used for
    the first read (git-once-per-command design D2)."""
    theatre = session.theatre
    store = backends.event_store(session)
    if read is None:
        resolved = resolve_command(store, request.run)
        first = read_state(store, theatre, resolved.ref.performance, runs=resolved.runs)
    else:
        resolved, first = read
    ref = resolved.ref
    decide_with = flow.Approve(ref) if approve else flow.Reject(ref)
    rehearse = bool(request.rehearse)
    answering: dict[str, Any] = {}

    def who(state: FlowState, decided: Allowed) -> None:
        # Only a person answers a cue, and one who doesn't hold its role only with --override:
        # checked over the decision's cue role, so a refusal of the step's state comes first, as
        # it always has (role-holders design D3).
        result = decided.result or {}
        answering["identity"], answering["held"] = holder(
            store, str(result["run"]), str(result["role"])
        )

    def command_for(state: FlowState) -> Command:
        # The one command the record and its check use, rehearsed or not (review r13, R13-1).
        command = store.command(via="cli", actor=answering["identity"], reason=request.reason)
        return command.in_performance(state.performance)

    def execute(state: FlowState, decided: Allowed) -> m.AcceptResult | m.DiscardResult:
        command = command_for(state)
        effects = Effects(store, theatre, session, backends, state, announce, command)
        held = {HOLDER.name: answering["held"]}
        ready, write = checked_record(store, decided.emits, command, held)
        results = run_effects(decided, effects.do, write, effects.notice, ready=ready)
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
        recordable(store, decided.emits, command_for(state))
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
        read=first_then_fresh(first, lambda: read_state(store, theatre, ref.performance)),
        decide=lambda state: flow.decide(state, decide_with),
        execute=execute,
        checks=checks_for(ref, "approve" if approve else "reject"),
        after_decide=[who],
        lock=_settle_lock(theatre),
        pin=lambda state, first: _pinned(state, first, approve=approve),
    )
    return handler.handle(rehearse=rehearsed if rehearse else None)


def pinned_ref(state: FlowState, first: Allowed) -> Ref:
    """The run the first decision was for, named outright: the decision inside the locks is for
    it, not for whichever run is latest by then (#553 review r1, R1-1)."""
    return Ref("run", state.performance, str((first.result or {})["run"]))


def _pinned(
    state: FlowState, first: Allowed, *, approve: bool
) -> Callable[[FlowState], Allowed | Refusal]:
    ref = pinned_ref(state, first)
    command = flow.Approve(ref) if approve else flow.Reject(ref)
    return lambda fresh: flow.decide(fresh, command)


def diff(request: m.DiffRequest, session: Session, backends: Backends) -> m.DiffResult:
    """A run's own diff, or a performance's work so far, as accept would keep it."""
    theatre = session.theatre
    store = backends.event_store(session)
    resolved = resolve_command(store, request.run)
    ref = resolved.ref
    state, local = read_state(store, theatre, ref.performance, runs=resolved.runs)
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
