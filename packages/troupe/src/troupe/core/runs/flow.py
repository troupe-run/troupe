"""The flow engine's decider: a performance and its runs, folded from their recorded events, and
what each command a person gives it may do (spec: flows, commands; actor-sequences design D12;
Decision troupe#562).

``fold`` reads the performance (its steps and its outcome) and its runs' views, which are folds of
their recorded events with lineage, plus ``Local``: the few facts only this clone can see. It gives
a ``FlowState``: the flow's phase, the run that holds its work so far, and what kind of work that
is. ``decide`` is pure: given a state and a command (approve, reject, accept, discard, diff), it
gives the events to record and the effects around them (``Allowed``), or the refusal, with a fix
that names only a command the same state allows. The handlers in gate, carry_on and changes run
it through the decider primitive (``troupe.core.events.decider``).

A flow's state is written over one position for a sequence: the step it's at and that step's
phase. Later flow kinds (fork/join, loops, swarms) add positions and phases, not checks.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import UUID

from troupe.core import gates
from troupe.core.client import messages as m
from troupe.core.events.decider import (
    Allowed,
    Continue,
    Effect,
    EffectResult,
    Emit,
    Refusal,
)
from troupe.core.runs.projections import RunView

SETTLED = ("approved", "accepted", "discarded", "rejected")
FINAL = ("accepted", "discarded", "rejected")
"""Settled for good. A run ``approved`` is settled only once a later step took its work on: one
whose work never landed (its flow stopped before the next step, or a branch's line ends there)
is work left (#553 review r8, R8-1)."""
WENT_ON = ("approved", "none")
"""A step's states that let the flow go on: let go on (approved), or changing nothing (none)."""

Phase = Literal[
    "in-step",
    "waiting",
    "gone-on",
    "pending-last",
    "ended-unsettled",
    "nothing-kept",
    "settled",
    "split",
]
"""Where a flow is, from its recorded events: a step started with no end; a step waiting at its
gate; a step that let its work go on with the next not started; the last step pending with
troupe's turn never recorded; ended failed or cancelled with its work unsettled; ended completed
with nothing to keep, its worktrees kept for discard; settled, so nothing more can happen; ended
across branches whose histories were merged (split), so nothing more can happen but
discarding the work every branch left."""

Kind = Literal["work", "nothing-undid", "nothing-changed", "uncaptured", "no-end", "no-worktree"]
"""What the run holding a flow's work so far holds."""

RefKind = Literal["performance", "run"]


@dataclass(frozen=True)
class Local:
    """What only this clone can see, read by the handler (R5 [52]):

    - ``home``: this clone is the performance's home, where its step 1 ran (step 1's run lease
      holds the pid perform wrote before recording its start);
    - ``fault``: in the home, an open flow holds progress this clone didn't make (a step started,
      or the latest step let go on by a person, elsewhere): D12's owner decision 7 says nothing
      outside the home records any, so it's a fault, and only discard and diff are let through
      (E3);
    - ``driven``: something drives the performance here (its lease held by a live process);
    - ``run_states``: each run with no recorded end, running, interrupted or
      unfinished-elsewhere;
    - ``worktrees_here``: the runs whose worktrees exist in this theatre."""

    home: bool = True
    fault: bool = False
    driven: bool = False
    run_states: Mapping[str, str] = field(default_factory=dict)
    worktrees_here: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Ref:
    """What a command names: a performance, or one of its runs."""

    kind: RefKind
    performance: str
    run: str | None = None


@dataclass(frozen=True)
class Approve:
    ref: Ref


@dataclass(frozen=True)
class Reject:
    ref: Ref


@dataclass(frozen=True)
class Accept:
    ref: Ref


@dataclass(frozen=True)
class Discard:
    ref: Ref


@dataclass(frozen=True)
class Diff:
    ref: Ref


Command = Approve | Reject | Accept | Discard | Diff


@dataclass(frozen=True)
class FlowState:
    """A performance folded with its runs."""

    performance: str
    steps: int
    outcome: str | None
    runs: tuple[RunView, ...]
    local: Local
    phase: Phase
    holder: RunView | None
    later: tuple[str, ...]
    kind: Kind | None
    ends: tuple[Mapping[str, Any], ...] = ()
    """Every end of a performance ended differently on more than one branch, as status shows
    them (outcome, at, branch, file)."""
    lines: tuple[FlowState, ...] = ()
    """A split performance's branches, each folded alone from its line of the chain (#553
    review r8): what each left, read as that branch alone reads it."""
    forked: frozenset[str] = frozenset()
    """Its runs whose own streams forked: each reads forked, with every end (#572), and the
    store refuses to record on one (#553 review r9)."""

    @property
    def open_runs(self) -> tuple[RunView, ...]:
        return open_runs(self.runs)

    @property
    def multi(self) -> bool:
        """A flow of more than one step: settled whole, through its performance."""
        return self.steps > 1

    @property
    def latest(self) -> RunView:
        return self.runs[-1]

    @property
    def short(self) -> str:
        return self.performance[:8]

    def run(self, run_id: str) -> RunView:
        return next(view for view in self.runs if view.run_id == run_id)

    def index(self, run_id: str) -> int:
        return next(i for i, view in enumerate(self.runs) if view.run_id == run_id)


# Folding


def step_of(view: RunView) -> int:
    return int((view.started or {}).get("step", 1))


def outcome_of_run(view: RunView) -> str | None:
    found = ((view.ended or {}).get("outcome") or {}).get("outcome")
    return str(found) if found is not None else None


def built_on_earlier(view: RunView) -> bool:
    return bool(view.workspace.get("builtOn"))


def landing(changes: Mapping[str, Any], *, built: bool) -> str | None:
    """The diff a run's work so far is: a built step's ``sofar``, any other run's own diff; None
    when it leaves nothing (actor-sequences design D4, D5)."""
    found = changes.get("sofar") if built else changes.get("diff")
    return str(found) if found is not None else None


def _state_of(view: RunView) -> str | None:
    changes = view.changes()
    return None if changes is None else str(changes["state"])


def _walked_past(view: RunView, local: Local) -> bool:
    """Whether a run never took on or changed the work before it: it couldn't start, its perform
    stopped with no end (interrupted here), or it succeeded holding none of its own diff, the work
    so far, or a capture error. The walk reads the captured keys, never the changes' state, so an
    undo step is never walked past (#553 deep review pass 2 P2-1, pass 3 P3-1)."""
    outcome = outcome_of_run(view)
    if outcome == "could-not-start":
        return True
    if view.ended is None:
        return local.run_states.get(view.run_id) == "interrupted"
    captured = view.captured or {}
    return outcome == "succeeded" and not ({"diff", "sofar", "error"} & captured.keys())


def _holding(runs: tuple[RunView, ...], local: Local) -> tuple[RunView | None, tuple[str, ...]]:
    """The run holding the work so far, walking back from the latest past every run that's walked
    past, and the runs after it; no holder while the latest run is still going."""
    latest = runs[-1]
    if latest.ended is None and local.run_states.get(latest.run_id) != "interrupted":
        return None, ()
    index = len(runs) - 1
    while index > 0 and _walked_past(runs[index], local):
        index -= 1
    return runs[index], tuple(view.run_id for view in runs[index + 1 :])


def _kind(holder: RunView) -> Kind:
    changes = holder.changes()
    if changes is None:
        return "no-worktree"
    if holder.ended is None:
        return "no-end"
    if changes["state"] == "uncaptured":
        return "uncaptured"
    if landing(changes, built=built_on_earlier(holder)) is not None:
        return "work"
    if built_on_earlier(holder) and "diff" in (holder.captured or {}):
        return "nothing-undid"
    return "nothing-changed"


SPLIT = m.SPLIT


def open_runs(runs: Sequence[RunView]) -> tuple[RunView, ...]:
    """The runs whose changes aren't settled: work a branch left, waiting at a gate, pending,
    changing nothing, uncaptured, or with no end. Not a run whose own history forked: its ends
    say what each branch left, and each branch's line reads it alone (#572)."""
    return tuple(
        view
        for view in runs
        if view.changes() is not None
        and (view.changes() or {}).get("state") not in (*SETTLED, "forked")
    )


def _phase(
    steps: int,
    outcome: str | None,
    runs: tuple[RunView, ...],
    holder: RunView | None,
    *,
    split: bool,
) -> Phase:
    if split or outcome == SPLIT:
        # Its events' chain forked: branches each carried it on (owner, 2026-11-30, "B: exact
        # chain"). The store says so; nothing here infers it.
        return "split"
    states = [_state_of(view) for view in runs]
    held = _state_of(holder) if holder is not None else None
    if outcome == "rejected":
        return "settled"  # only a reject, or a discard, in its home ends it rejected
    if outcome == "completed":
        if "accepted" in states or held in ("discarded", None) or holder is None:
            return "settled"
        return "nothing-kept"
    if outcome is not None:
        return "settled" if held in ("accepted", "discarded") else "ended-unsettled"
    latest = runs[-1]
    state = _state_of(latest)
    if latest.ended is None:
        return "in-step"
    if state == "waiting":
        return "waiting"
    if state == "pending" and len(runs) >= steps:
        return "pending-last"
    if state in ("accepted", "discarded", "rejected"):
        return "settled"
    return "gone-on"


def fold(
    performance: str,
    steps: int,
    outcome: str | None,
    runs: list[RunView],
    local: Local,
    *,
    ends: tuple[Mapping[str, Any], ...] = (),
    split: bool = False,
    lines: tuple[FlowState, ...] = (),
    forked: frozenset[str] = frozenset(),
) -> FlowState:
    """A performance's state, from its planned steps, its outcome, its runs in step order and what
    this clone can see; ``ends``: every end of one ended differently on more than one branch."""
    ordered = tuple(sorted(runs, key=step_of))
    holder, later = _holding(ordered, local)
    return FlowState(
        performance=performance,
        steps=steps,
        outcome=outcome,
        runs=ordered,
        local=local,
        phase=_phase(steps, outcome, ordered, holder, split=split),
        holder=holder,
        later=later,
        kind=_kind(holder) if holder is not None else None,
        ends=ends,
        lines=lines,
        forked=forked,
    )


# Messages


def _cause(state: FlowState) -> str:
    """How a stopped flow stopped, from its latest run."""
    latest = state.latest
    step = step_of(latest)
    if state.phase == "nothing-kept":
        return "Its flow ended completed with nothing to keep"
    if state.phase == "pending-last":
        return (
            f"Run {latest.run_id[:8]}'s changes are pending: troupe never got to keep them "
            "(its perform stopped)"
        )
    if latest.ended is None:
        return f"The flow stopped at step {step} (its perform stopped in it)"
    outcome = outcome_of_run(latest)
    if state.phase == "gone-on":
        return f"The flow stopped after step {step} (its perform stopped between steps)"
    why = {
        "could-not-start": "it couldn't start",
        "cancelled": "it was cancelled",
        "failed": "it failed",
    }.get(outcome or "", "it ended")
    return f"The flow stopped at step {step} ({why})"


def holder_fix(state: FlowState) -> str:
    """What settles a stopped flow, naming only the commands its holder's kind allows."""
    short = state.short
    holder = state.holder
    step = step_of(holder) if holder is not None else 1
    discard = f"troupe discard {short} removes its worktrees."
    match state.kind:
        case "work":
            if state.phase == "pending-last":
                return (
                    f"troupe accept {short} keeps the flow's work, troupe discard {short} "
                    "removes it."
                )
            return (
                f"Its work so far waits: troupe accept {short} keeps it, troupe discard {short} "
                "removes it."
            )
        case "nothing-undid":
            return f"Step {step} undid the work before it, so there's nothing to keep: {discard}"
        case "uncaptured":
            return (
                f"Step {step}'s changes couldn't be captured, so there's nothing to keep: {discard}"
            )
        case "no-end":
            return f"Step {step}'s perform stopped in it, so nothing was captured: {discard}"
        case "no-worktree":
            return "It worked in the theatre, so there's nothing to keep or discard."
        case _:
            return f"Nothing was changed, so there's nothing to keep: {discard}"


def stopped_fix(state: FlowState) -> str:
    return f"{_cause(state)}. {holder_fix(state)}"


def settled_refusal(view: RunView, changes: Mapping[str, Any], fix: str | None = None) -> Refusal:
    details: dict[str, Any] = {"run": view.run_id, "settled": changes["state"]}
    if "settledAt" in changes:
        details["at"] = changes["settledAt"]
    return Refusal(
        "run.changes-settled",
        f"Run {view.run_id}'s changes were already {changes['state']}, at "
        f"{changes.get('settledAt', 'an earlier time')}.",
        fix or "Nothing more can be done with them: settling a run's changes is final.",
        details,
    )


def let_go_on_refusal(view: RunView, changes: Mapping[str, Any], fix: str) -> Refusal:
    return Refusal(
        "run.changes-settled",
        f"Run {view.run_id}'s work was let go on to its flow's next step, at "
        f"{changes['settledAt']}.",
        fix,
        {"run": view.run_id, "settled": changes["state"], "at": changes["settledAt"]},
    )


def no_cue_refusal(run_id: str, state: str, fix: str | None = None) -> Refusal:
    return (
        Refusal.of(gates.no_cue(run_id, state))
        if fix is None
        else Refusal(
            "gate.no-cue",
            f"Run {run_id} has no open cue to answer: its changes are {state}.",
            fix,
            {"run": run_id, "state": state},
        )
    )


def not_ended_refusal(view: RunView, run_state: str, fix: str | None = None) -> Refusal:
    return Refusal(
        "run.not-ended",
        f"Run {view.run_id} is {run_state}: it has no recorded end, so its changes aren't "
        "captured.",
        fix
        or f"Wait for it to end (troupe logs {view.run_id[:8]} --follow), or discard it if it was "
        "interrupted.",
        {"run": view.run_id, "state": run_state},
    )


def no_changes_refusal(
    view: RunView, changes: Mapping[str, Any], fix: str | None = None
) -> Refusal:
    details: dict[str, Any] = {"run": view.run_id}
    if "worktree" in changes:
        details["worktree"] = changes["worktree"]
    return Refusal(
        "run.no-changes",
        f"Run {view.run_id} changed nothing in its worktree, so there is nothing to accept.",
        fix or f"Discard it to remove its worktree: troupe discard {view.run_id[:8]}",
        details,
    )


def uncaptured_refusal(
    view: RunView, changes: Mapping[str, Any], fix: str | None = None
) -> Refusal:
    details: dict[str, Any] = {"run": view.run_id, "worktree": changes["worktree"]}
    if "error" in changes:
        details["error"] = changes["error"]
    return Refusal(
        "run.changes-uncaptured",
        f"Run {view.run_id}'s changes weren't captured, so they can't be accepted.",
        fix
        or f"Look at what it wrote in {changes['worktree']}, then discard it: troupe discard "
        f"{view.run_id[:8]}",
        details,
        path=str(changes["worktree"]),
    )


def not_a_worktree_refusal(view: RunView) -> Refusal:
    return Refusal(
        "run.not-a-worktree",
        f"Run {view.run_id} worked in the theatre, so its changes are already among your files: "
        "there is nothing to show, accept or discard.",
        "Use git to see what it changed: git status, git diff.",
        {"run": view.run_id},
    )


def waiting_refusal(
    state: FlowState, view: RunView, changes: Mapping[str, Any], *, discarding: bool
) -> Refusal:
    if not state.multi:
        return Refusal.of(
            gates.waiting_at_gate(view.run_id, changes["cue"]["role"], discarding=discarding)
        )
    role = changes["cue"]["role"]
    short = state.short
    return Refusal(
        "run.waiting-at-gate",
        f"Performance {state.performance} waits at step {step_of(view)}'s gate for {role}: its "
        "work is answered there, not accepted or discarded.",
        f"Answer it: troupe approve {short} or troupe reject {short}.",
        {"run": view.run_id, "role": role, "command": f"troupe approve {short}"},
    )


def settled_whole_refusal(state: FlowState, view: RunView, command: str) -> Refusal:
    """Naming one of a flow's runs to accept or discard: refused, naming the performance, with a
    fix for the flow's state (owner's 4b.3 rule)."""
    short = state.short
    if state.local.fault:
        shows = isinstance(_diff(state, Ref("performance", state.performance)), Allowed)
        fix = (
            f"It holds progress recorded in another clone: troupe discard {short} removes its "
            f"work and worktrees here"
            + (f"; troupe diff {short} shows its work so far first." if shows else ".")
        )
    elif state.local.driven:
        fix = (
            f"It's in use (a perform or approve is driving it, or an accept or discard is settling "
            f"it): check troupe status {short}, and name the performance once it stops."
        )
    elif state.phase == "waiting":
        fix = f"It waits at its gate: troupe approve {short} or troupe reject {short}."
    elif state.phase == "settled":
        fix = "Its work was settled: nothing more can be done with it."
    elif state.phase == "split":
        fix = split_refusal(state).fix
    elif state.phase in ("in-step",) and state.holder is None:
        fix = f"Its step is still going: follow it with troupe logs {short} --follow."
    else:
        fix = holder_fix(state)
    return Refusal(
        "performance.settled-whole",
        f"Run {view.run_id} is step {step_of(view)} of performance {state.performance}, a flow of "
        f"{state.steps} steps: a flow's work is settled whole, through its performance.",
        fix,
        {
            "performance": state.performance,
            "run": view.run_id,
            "runs": [v.run_id for v in state.runs],
        },
    )


def _holding_work(state: FlowState) -> tuple[RunView, ...]:
    """The runs a split performance's branches left that hold work a diff would show."""
    return tuple(
        view
        for view in split_left(state)
        if view.ended is not None
        and landing(view.changes() or {}, built=built_on_earlier(view)) is not None
    )


def open_state(view: RunView, local: str | None) -> str:
    """How an open run of a split performance reads: its changes' state, or, when it has no end,
    this clone's reading of it (``local``: running, interrupted or unfinished-elsewhere; #553
    review r5, R5-3)."""
    if view.ended is None:
        return local or "interrupted"
    return str((view.changes() or {}).get("state"))


def line_of(line: FlowState) -> tuple[str, int, str | None]:
    """One branch's line as status says it: its phase, its latest step, its outcome."""
    return line.phase, step_of(line.latest), line.outcome


def _split_said(state: FlowState) -> str:
    if state.lines:
        # Each branch from its own line (#553 review r8).
        return m.lines_said([line_of(line) for line in state.lines])
    return m.split_said(
        state.outcome if state.outcome != SPLIT else None,
        [str(end["outcome"]) for end in state.ends],
        [
            (step_of(view), open_state(view, state.local.run_states.get(view.run_id)))
            for view in state.open_runs
        ],
    )


def split_details(state: FlowState) -> dict[str, Any]:
    details: dict[str, Any] = {
        "performance": state.performance,
        "open": [
            {
                "run": view.run_id,
                "step": step_of(view),
                "state": open_state(view, state.local.run_states.get(view.run_id)),
            }
            for view in state.open_runs
        ],
    }
    if state.ends:
        details["ends"] = [dict(end) for end in state.ends]
    elif state.outcome is not None:
        details["outcome"] = state.outcome
    return details


def split_refusal(state: FlowState) -> Refusal:
    """A performance split across branches (owner, 2026-11-30, "One idea: 'split'"): no command
    picks between what its branches left; only discard of all of it, and diff, go through."""
    # Named from discard's own answer, so it names only what would go through (#553 review r5,
    # R5-3).
    discarding = _discard_split(state) if split_left(state) else None
    if isinstance(discarding, Refusal):
        fix = discarding.fix
    elif discarding is not None:
        shows = "; ".join(
            f"troupe diff {view.run_id[:8]} shows step {step_of(view)}'s"
            for view in _holding_work(state)
        )
        fix = f"troupe discard {state.short} discards the work every branch left" + (
            f" ({shows})." if shows else "."
        )
    else:
        fix = "Nothing more can be done with it: your files hold whatever your merge kept."
    return Refusal(
        "performance.split",
        f"Performance {state.performance} is split across branches whose histories were merged: "
        f"{_split_said(state)}. troupe picks none of them.",
        fix,
        split_details(state),
    )


# Deciding


def _named(state: FlowState, ref: Ref) -> RunView:
    """The run a command names: the run, or the performance's latest run, where its work so far
    waits (actor-sequences design D9)."""
    return state.run(ref.run) if ref.kind == "run" and ref.run is not None else state.latest


def decide(state: FlowState, command: Command) -> Allowed | Refusal:
    """What ``command`` may do to the flow ``state`` folds, or why not."""
    if state.phase == "split":
        return _split(state, command)
    match command:
        case Approve(ref) | Reject(ref):
            return _answer(state, ref, approve=isinstance(command, Approve))
        case Accept(ref):
            return _settle(state, ref, accept=True)
        case Discard(ref):
            return _settle(state, ref, accept=False)
        case Diff(ref):
            return _diff(state, ref)
    raise TypeError(f"no such command: {command!r}")


def _split(state: FlowState, command: Command) -> Allowed | Refusal:
    """A split performance: approve, reject and accept are refused; diff shows a run, or the
    performance's work when only one run holds any; discard settles every open run, one event
    each, and ends it rejected when nothing had ended it."""
    match command:
        case Diff(ref) if ref.kind == "run":
            return _diff(state, ref)
        case Diff(_):
            holding = _holding_work(state)
            if len(holding) != 1:
                return split_refusal(state)
            [view] = holding
            changes = view.changes() or {}
            return Allowed(
                result={"run": view.run_id, "diff": landing(changes, built=built_on_earlier(view))}
            )
        case Discard(ref) if ref.kind == "performance" and split_left(state):
            return _discard_split(state)
    return split_refusal(state)


def split_left(state: FlowState) -> tuple[RunView, ...]:
    """What a split performance's branches left: every line's ``left``, and every run still
    open in the merge, but a run settled for good on any line, or in the merge (#553 reviews r8,
    r9): exactly the union of what each branch alone would discard. Settled for good on a line
    is order-free, where the merge reads a forked run stream as forked (#572); in the merge
    covers what a split discard recorded after the lines' first join."""
    final = {
        view.run_id
        for line in state.lines
        for view in line.runs
        if (view.changes() or {}).get("state") in FINAL
    }
    wanted = {view.run_id for line in state.lines for view in left(line)}
    wanted |= {view.run_id for view in open_runs(state.runs)}
    return tuple(
        view
        for view in state.runs
        if view.run_id in wanted
        and view.run_id not in final
        and view.changes() is not None
        and (view.changes() or {}).get("state") not in FINAL
    )


def _forked_refusal(state: FlowState, view: RunView) -> Refusal:
    return Refusal(
        "performance.split",
        f"Performance {state.performance} is split across branches whose histories were merged, "
        f"and run {view.run_id}'s own history forked between them with neither side settled.",
        "troupe records nothing on a run whose own history forked; your files "
        "hold whatever your merge kept.",
        split_details(state),
    )


def _discard_split(state: FlowState) -> Allowed | Refusal:
    runs = split_left(state)  # never empty: its callers ask split_left first
    forked = [view for view in runs if view.run_id in state.forked]
    if forked:
        # Neither side of its fork settled: no record on it can go through (#553 review r9). Not
        # reached by any history we know of; R10-1 was one, closed by the store's version and
        # chain checks. Kept as defence in depth.
        return _forked_refusal(state, forked[0])
    for view in runs:
        # A run going here is never discarded from under it; one started elsewhere with no end
        # is, as the one-line fault's discard does (R2-5): a later end from there is still taken.
        if view.ended is None and state.local.run_states.get(view.run_id) == "running":
            return not_ended_refusal(
                view,
                "running",
                f"Follow it with troupe logs {state.short} --follow, and discard the performance "
                "once it stops.",
            )
    emits = [
        Emit(
            UUID(view.run_id),
            "discard_changes",
            {
                "whole": (view.changes() or {}).get("state") == "approved",
                "unanswered": (view.changes() or {}).get("state") == "waiting",
            },
        )
        for view in runs
    ]
    if state.outcome is None:
        # Nothing ended it: discarding ends it rejected, as any discard does (owner, 2026-11-30).
        emits.append(Emit(UUID(state.performance), "end", {"outcome": "rejected"}))
    ids = tuple(view.run_id for view in runs)
    return Allowed(
        emits=tuple(emits),
        effects=(
            *(
                Effect("remove", {"run": run_id}, "before", name=f"removed:{run_id}")
                for run_id in ids
            ),
            Effect("sweep", {"skip": ids}, "after"),
        ),
        result={"run": ids[-1], "runs": ids},
    )


def _answer(state: FlowState, ref: Ref, *, approve: bool) -> Allowed | Refusal:
    view = _named(state, ref)
    changes = view.changes()
    if not state.multi:
        return _answer_single(state, view, changes, approve=approve)
    own = _state_of(view)
    if state.phase == "waiting" and view.run_id == state.latest.run_id:
        return _answered(state, view, changes or {}, approve=approve)
    if state.phase == "settled":
        if changes is not None and own in SETTLED:
            return settled_refusal(view, changes)
        return no_cue_refusal(view.run_id, own or "none")
    holder = state.holder
    taken_on = holder is not None and state.index(view.run_id) < state.index(holder.run_id)
    if state.phase == "waiting" or taken_on:
        waits = state.latest
        if state.phase == "waiting":
            at = step_of(waits)
            keeps = "keeps the flow's work" if at >= state.steps else "lets its work go on"
            then = (
                f"The flow waits at step {at}'s gate: troupe approve {state.short} {keeps}, "
                f"troupe reject {state.short} ends it."
            )
        else:
            then = f"Settle the flow instead: {stopped_fix(state)}"
        went = (
            f"Run {view.run_id[:8]}'s work went on to step {step_of(view) + 1}, which took it on."
        )
        fix = f"{went} {then}"
        if changes is not None and own in SETTLED:
            return (
                settled_refusal(view, changes, fix)
                if own != "approved"
                else let_go_on_refusal(view, changes, fix)
            )
        return no_cue_refusal(view.run_id, own or "none", fix)
    if holder is None:
        # The latest step is still going: the driven and elsewhere checks have refused it, so
        # this is a run going on with nothing to say beyond its own state.
        return no_cue_refusal(
            view.run_id, own or "uncaptured", f"Follow it with troupe logs {state.short} --follow."
        )
    fix = stopped_fix(state)
    held = holder.changes()
    if held is not None and held["state"] == "approved":
        return let_go_on_refusal(holder, held, fix)
    return no_cue_refusal(view.run_id, own or "uncaptured", fix)


def _answer_single(
    state: FlowState, view: RunView, changes: Mapping[str, Any] | None, *, approve: bool
) -> Allowed | Refusal:
    if changes is None:
        return no_cue_refusal(view.run_id, "none")
    if changes["state"] in SETTLED:
        return settled_refusal(view, changes)
    if changes["state"] != "waiting":
        return no_cue_refusal(view.run_id, str(changes["state"]))
    return _answered(state, view, changes, approve=approve)


def _answered(
    state: FlowState, view: RunView, changes: Mapping[str, Any], *, approve: bool
) -> Allowed:
    role = str(changes["cue"]["role"])
    run = UUID(view.run_id)
    perf = UUID(state.performance)
    last = step_of(view) >= state.steps
    if not approve:
        return Allowed(
            emits=(
                Emit(run, "reject_changes", {"role": role}),
                Emit(perf, "end", {"outcome": "rejected"}),
            ),
            effects=(
                Effect("remove", {"run": view.run_id}, "before"),
                Effect("sweep", {"skip": (view.run_id,)}, "after"),
            ),
            result={"run": view.run_id, "worktree": changes["worktree"], "role": role},
        )
    if not last:
        return Allowed(
            emits=(Emit(run, "approve_changes", {"role": role}, approved_as=role),),
            effects=(Effect("went-on", {"run": view.run_id}, "at-record"),),
            then=Continue("carry-on", {"run": view.run_id}),
            result={"run": view.run_id, "role": role},
        )
    work = landing(changes, built=built_on_earlier(view))
    return Allowed(
        emits=(
            Emit(
                run,
                "accept_changes",
                {"diff": work, "files": EffectResult("apply"), "approved_as": role, "whole": False},
                approved_as=role,
            ),
            Emit(perf, "end", {"outcome": "completed"}),
        ),
        effects=(
            Effect("apply", {"run": view.run_id, "diff": work}, "before", name="apply"),
            Effect("remove", {"run": view.run_id}, "after"),
            Effect("sweep", {"skip": (view.run_id,)}, "after"),
        ),
        result={"run": view.run_id, "role": role},
    )


def _settle(state: FlowState, ref: Ref, *, accept: bool) -> Allowed | Refusal:
    command = "accept" if accept else "discard"
    if ref.kind == "run" and state.multi:
        return settled_whole_refusal(state, _named(state, ref), command)
    if ref.kind == "run" or not state.multi:
        view = _named(state, ref) if ref.kind == "run" else state.latest
        if ref.kind == "performance":
            if state.holder is None:
                return not_ended_refusal(view, state.local.run_states.get(view.run_id, "running"))
            view = state.holder
        return _settle_single(state, view, accept=accept)
    return _settle_flow(state, accept=accept)


def _settle_flow(state: FlowState, *, accept: bool) -> Allowed | Refusal:
    """accept or discard naming a flow's performance: settled whole, through its holder."""
    holder = state.holder
    latest = state.latest
    if state.local.fault and not accept and holder is None:
        # Progress recorded elsewhere, its step with no end and no lease here: discard takes
        # the latest run as the holder, which its home can remove; a later end from the other
        # clone is still accepted (#553 review r2, R2-5).
        holder = latest
    if state.local.fault and not accept and holder is not None and holder.changes() is not None:
        # Progress recorded elsewhere: discard is let through in every phase, a cue still open
        # included, since it lands nothing (E3; #553 review r1, R1-6's matrix).
        return _discard(
            state,
            holder,
            holder.changes() or {},
            ends="rejected" if state.outcome is None else None,
        )
    if holder is None:
        run_state = state.local.run_states.get(latest.run_id, "running")
        return not_ended_refusal(
            latest, run_state, f"Follow it with troupe logs {state.short} --follow."
        )
    held = holder.changes()
    refused = _flow_refusal(state, holder, held, accept=accept)
    if refused is not None:
        return refused
    if held is None:
        return not_a_worktree_refusal(holder)
    if not accept:
        return _discard(state, holder, held, ends="rejected" if state.outcome is None else None)
    fix = stopped_fix(state)
    match state.kind:
        case "uncaptured":
            return uncaptured_refusal(holder, held, fix)
        case "no-end":
            return not_ended_refusal(holder, "interrupted", fix)
        case "nothing-undid" | "nothing-changed":
            return no_changes_refusal(holder, held, fix)
    return _accept(state, holder, held, ends="completed" if state.outcome is None else None)


def _flow_refusal(
    state: FlowState, holder: RunView, held: Mapping[str, Any] | None, *, accept: bool
) -> Allowed | Refusal | None:
    """What a flow's phase says before its holder's kind does: settled,
    waiting at a gate, or a later run that the walk to the holder shouldn't have passed."""
    latest = state.latest
    if state.phase == "settled":
        # Only from a settled run: a settled flow has one, or it would read split (#553 review
        # r4, r5).
        settled = next(
            (
                view
                for view in (holder, latest, *reversed(state.runs))
                if (view.changes() or {}).get("state") in SETTLED
            ),
            None,
        )
        if settled is None:
            raise RuntimeError(f"performance {state.performance} reads settled with no settled run")
        return settled_refusal(settled, settled.changes() or {})
    if state.phase == "waiting":
        return waiting_refusal(state, latest, latest.changes() or {}, discarding=not accept)
    for later in state.later:
        view = state.run(later)
        later_changes = view.changes() or {}
        if later_changes.get("state") in SETTLED:
            return settled_refusal(view, later_changes)
        if later_changes.get("state") == "waiting":
            return waiting_refusal(state, view, later_changes, discarding=not accept)
    return None


def _settle_single(state: FlowState, view: RunView, *, accept: bool) -> Allowed | Refusal:
    """A one-step performance's run, accepted or discarded as it always has been."""
    changes = view.changes()
    if changes is None:
        return not_a_worktree_refusal(view)
    run_state = (
        "ended" if view.ended is not None else state.local.run_states.get(view.run_id, "running")
    )
    if accept:
        if run_state != "ended":
            return not_ended_refusal(view, run_state)
        if changes["state"] in SETTLED:
            return settled_refusal(view, changes)
        if changes["state"] == "waiting":
            return waiting_refusal(state, view, changes, discarding=False)
        if changes["state"] == "none":
            return no_changes_refusal(view, changes)
        if changes["state"] == "uncaptured":
            return uncaptured_refusal(view, changes)
        return _accept(state, view, changes, ends="completed" if state.outcome is None else None)
    if run_state in ("running", "unfinished-elsewhere"):
        return not_ended_refusal(view, run_state)
    if changes["state"] in SETTLED:
        return settled_refusal(view, changes)
    if changes["state"] == "waiting":
        return waiting_refusal(state, view, changes, discarding=True)
    return _discard(state, view, changes, ends="rejected" if state.outcome is None else None)


def _accept(
    state: FlowState, holder: RunView, changes: Mapping[str, Any], *, ends: str | None
) -> Allowed:
    stranded = changes.get("state") == "approved"
    work = landing(changes, built=built_on_earlier(holder))
    emits = [
        Emit(
            UUID(holder.run_id),
            "accept_changes",
            {"diff": work, "files": EffectResult("apply"), "approved_as": None, "whole": stranded},
        ),
        *(Emit(UUID(later), "discard_changes", {"whole": False}) for later in state.later),
    ]
    if ends is not None:
        emits.append(Emit(UUID(state.performance), "end", {"outcome": ends}))
    return Allowed(
        emits=tuple(emits),
        effects=(
            Effect("apply", {"run": holder.run_id, "diff": work}, "before", name="apply"),
            Effect("remove", {"run": holder.run_id}, "after"),
            *(Effect("remove", {"run": later}, "after") for later in state.later),
            Effect("sweep", {"skip": (holder.run_id, *state.later)}, "after"),
        ),
        result={"run": holder.run_id},
    )


def left(state: FlowState) -> tuple[RunView, ...]:
    """The work a line leaves for discard: its holder, unless settled for good, and the runs
    after it, as ``_discard`` settles them on one line (#553 review r8, R8-1)."""
    holder = state.holder
    if holder is None or (holder.changes() or {}).get("state") in FINAL:
        return ()
    return (holder, *(state.run(later) for later in state.later))


def _discard(
    state: FlowState, holder: RunView, changes: Mapping[str, Any], *, ends: str | None
) -> Allowed:
    stranded = changes.get("state") == "approved"
    # Progress recorded elsewhere: its home discards it, a cue still open included (E3).
    gone = state.local.fault
    emits = [
        Emit(UUID(holder.run_id), "discard_changes", {"whole": stranded, "unanswered": gone}),
        *(Emit(UUID(later), "discard_changes", {"whole": False}) for later in state.later),
    ]
    if ends is not None:
        emits.append(Emit(UUID(state.performance), "end", {"outcome": ends}))
    return Allowed(
        emits=tuple(emits),
        effects=(
            *(
                Effect("remove", {"run": later}, "before", name=f"removed:{later}")
                for later in state.later
            ),
            Effect("remove", {"run": holder.run_id}, "before", name=f"removed:{holder.run_id}"),
            Effect("sweep", {"skip": (holder.run_id, *state.later)}, "after"),
        ),
        result={"run": holder.run_id, "runs": (holder.run_id, *state.later)},
    )


def _diff(state: FlowState, ref: Ref) -> Allowed | Refusal:
    """What diff shows: a run's own diff, or a performance's work so far, as accept would keep
    it (actor-sequences design D9)."""
    if ref.kind == "run":
        view = _named(state, ref)
        changes = view.changes()
        if changes is None:
            return not_a_worktree_refusal(view)
        if view.ended is None and changes["state"] != "discarded":
            run_state = state.local.run_states.get(view.run_id, "running")
            fix = None
            if state.multi:
                fix = (
                    f"troupe discard {state.short} removes the flow's worktrees."
                    if run_state == "interrupted"
                    else f"Follow it with troupe logs {state.short} --follow."
                )
            return not_ended_refusal(view, run_state, fix)
        if changes["state"] == "uncaptured":
            fix = (
                f"troupe discard {state.short} removes the flow's worktrees."
                if state.multi
                else None
            )
            return uncaptured_refusal(view, changes, fix)
        return Allowed(result={"run": view.run_id, "diff": changes.get("diff")})
    holder = state.holder
    if holder is None:
        latest = state.latest
        run_state = state.local.run_states.get(latest.run_id, "running")
        fix = f"Follow it with troupe logs {state.short} --follow." if state.multi else None
        return not_ended_refusal(latest, run_state, fix)
    changes = holder.changes()
    if changes is None:
        return not_a_worktree_refusal(holder)
    fix = stopped_fix(state) if state.multi else None
    if holder.ended is None and changes["state"] != "discarded":
        return not_ended_refusal(holder, "interrupted", fix)
    if changes["state"] == "uncaptured":
        return uncaptured_refusal(holder, changes, fix)
    return Allowed(
        result={"run": holder.run_id, "diff": landing(changes, built=built_on_earlier(holder))}
    )


# troupe's own turns: the flow engine's moves, decided like any command


@dataclass(frozen=True)
class StepEnded:
    """A step's run ended: what perform's recorder asks the engine to record with its end.
    ``changes`` is the end's own changes as recorded (a middle step's work so far trimmed);
    ``cue_patch`` is the work so far at a last step whose cue a person answers, read for the
    brief's counts."""

    performance: str
    run: str
    actor: str
    outcome: Mapping[str, Any]
    recording: Mapping[str, Any] | None
    changes: Mapping[str, Any] | None
    first: bool
    last: bool
    approvers: tuple[str, ...] | None
    cue_patch: bytes | None = None


def decide_step_end(step: StepEnded) -> Allowed:
    """What a step's end records, in one batch, as the engine decides it (spec: gates, flows):

    - no gate reached: the end alone, and the performance's end when nothing more will happen
      in it (the last step, or a step that didn't succeed, or succeeded uncaptured);
    - troupe first before the last step: troupe lets the work go on in the end's batch;
    - troupe first at the last step: the end alone, then troupe's turn (``decide_troupes_turn``);
    - a person first: the cue, with the end.
    """
    from troupe.core.runs import gate
    from troupe.core.runs.performance import outcome_of

    run, perf = UUID(step.run), UUID(step.performance)
    changes = dict(step.changes) if step.changes is not None else None
    result = step.outcome.get("outcome")
    ended = Emit(
        run,
        "end",
        {
            "outcome": dict(step.outcome),
            "recording": dict(step.recording) if step.recording is not None else None,
            "changes": changes,
        },
        lineage="agent",
    )
    gated = (
        step.approvers is not None
        and changes is not None
        and gate.reaches_gate(result, changes, last=step.last, built=not step.first)
    )
    if not gated:
        goes_on = result == "succeeded" and (changes is None or "error" not in changes)
        if step.last or not goes_on:
            over = Emit(perf, "end", {"outcome": outcome_of(result, changes)}, lineage="command")
            return Allowed(emits=(ended, over))
        return Allowed(emits=(ended,))
    approvers = step.approvers or ()
    if changes is None or not gate.first_is_a_person(approvers):
        if step.last:
            return Allowed(emits=(ended,))
        approve = Emit(
            run,
            "approve_changes",
            {"role": gates.TROUPE},
            lineage="troupe",
            approved_as=gates.TROUPE,
        )
        return Allowed(emits=(ended, approve))
    work = landing(changes, built=not step.first) if step.last else None
    shown = gate.cue_changes(changes, work, step.cue_patch)
    cue = Emit(
        run,
        "raise_cue",
        {"role": approvers[0], "brief": gate.brief(step.actor, "succeeded", shown)},
        lineage="troupe",
    )
    return Allowed(emits=(ended, cue))


def decide_troupes_turn(
    view: RunView, *, performance_ended: bool, split: bool = False
) -> Allowed | None:
    """troupe's turn at a last step's gate, after its end: keep the work, applying it, ending
    the performance completed; nothing when the work was settled meanwhile, the performance
    ended (#553 deep review F2), or it reads split, as when a merge lands while it's performed:
    keeping this line's work would pick a winner (#553 review r5). A conflict passes the gate
    (``decide_troupes_pass``)."""
    changes = view.changes() or {}
    if changes.get("state") != "pending" or performance_ended or split:
        return None
    if view.performance is None:
        return None
    work = landing(changes, built=built_on_earlier(view))
    return Allowed(
        emits=(
            Emit(
                UUID(view.run_id),
                "accept_changes",
                {
                    "diff": work,
                    "files": EffectResult("apply"),
                    "approved_as": gates.TROUPE,
                    "whole": False,
                },
                lineage="troupe",
                approved_as=gates.TROUPE,
            ),
            Emit(UUID(view.performance), "end", {"outcome": "completed"}, lineage="troupe"),
        ),
        effects=(
            Effect("apply", {"run": view.run_id, "diff": work}, "before", name="apply"),
            Effect("remove", {"run": view.run_id}, "after"),
            Effect("sweep", {"skip": (view.run_id,)}, "after"),
        ),
        result={"run": view.run_id},
    )


def decide_troupes_pass(view: RunView, files: list[str], to: str, patch: bytes | None) -> Allowed:
    """troupe couldn't keep the work (``files`` conflict with the person's): the gate passes to
    ``to``, whose cue's brief names the work keeping it lands (#553 deep review F1)."""
    from troupe.core.runs import gate

    changes = view.changes() or {}
    started = view.started or {}
    outcome = outcome_of_run(view) or "succeeded"
    after = {"approver": gates.TROUPE, "reason": "conflict", "files": files}
    shown = gate.cue_changes(changes, landing(changes, built=built_on_earlier(view)), patch)
    run = UUID(view.run_id)
    return Allowed(
        emits=(
            Emit(
                run,
                "pass_gate",
                {"approver": gates.TROUPE, "to": to, "files": files},
                lineage="troupe",
            ),
            Emit(
                run,
                "raise_cue",
                {"role": to, "brief": gate.brief(started["actor"], outcome, shown, after)},
                lineage="troupe",
            ),
        )
    )


@dataclass(frozen=True)
class Advance:
    """perform, or approve carrying a flow on, asking for the flow's next move after a step:
    how that step ended, whether it was the last, whether Ctrl-C was pressed, and whether the
    performance has ended."""

    performance: str
    outcome: str | None
    state: str | None
    last: bool
    cancelled: bool
    ended: bool


def decide_advance(move: Advance) -> Allowed:
    """The flow's next move (``result["move"]``): ``start`` the next step on the work so far;
    ``stop`` at a gate that waits, an end, or a step that didn't go on; or, on Ctrl-C between two
    steps, ``stop`` having ended the performance ``cancelled``: the next step never starts, and
    the work so far waits to be settled whole (#553 deep review, Ctrl-C between steps)."""
    goes_on = move.outcome == "succeeded" and move.state in WENT_ON
    if move.last or not goes_on:
        return Allowed(result={"move": "stop"})
    if move.cancelled:
        end = Emit(UUID(move.performance), "end", {"outcome": "cancelled"})
        return Allowed(emits=() if move.ended else (end,), result={"move": "stop"})
    return Allowed(result={"move": "start"})
