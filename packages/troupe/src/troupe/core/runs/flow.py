"""The flow engine's decider: a performance and its runs, folded from their recorded events, and
what each command a person gives it may do (spec: flows, commands; actor-sequences design D12;
Decision troupe#562).

``fold`` reads the performance (its steps and its outcome) and its runs' views, which are folds of
their recorded events with lineage, plus ``Local``: the few facts only this clone can see. It gives
a ``FlowState``: the flow's phase, the run that holds its work so far, and what kind of work that
is. ``decide`` is pure: given a state and a command (accept, discard, diff, resume, answer), it
gives the events to record and the effects around them (``Allowed``), or the refusal, with a fix
that names only a command the same state allows. The handlers in handling, carry_on and changes
run it through the decider primitive (``troupe.core.events.decider``). A flow's landing check is
troupe's own turn (``flow_turns.decide_landing``), not a person's command (remove-gates design
D2).

A flow's state is written over one position for a sequence: the step it's at and that step's
phase. Later flow kinds (fork/join, loops, swarms) add positions and phases, not checks.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal
from uuid import UUID

from troupe.core import roles
from troupe.core.client import messages as m
from troupe.core.events.decider import (
    HOLDER,
    Allowed,
    Effect,
    EffectResult,
    Emit,
    Refusal,
)
from troupe.core.runs import old_records, visits
from troupe.core.runs.flow_refusals import (
    no_changes_refusal,
    not_ended_refusal,
    settled_refusal,
    uncaptured_refusal,
)
from troupe.core.runs.path_approvals import landing_approvals
from troupe.core.runs.projections import RunView
from troupe.core.runs.routes import Routes
from troupe_plugin_sdk import values

if TYPE_CHECKING:
    from troupe.core.identity import Identity

SETTLED = ("went-on", "accepted", "discarded")
FINAL = ("accepted", "discarded")
"""Settled for good. A run whose work ``went-on`` is settled only while a later step holds its
work: one whose work never landed (the step it went on to was walked past, or a branch's line
ends there) is work left (#553 review r8, R8-1; remove-gates design D7)."""
WENT_ON = ("went-on", "none")
"""A step's states once the flow went on past it: its work taken on by the step its exit routed
to (went-on), or changing nothing (none)."""

Phase = Literal[
    "in-step",
    "waiting",
    "paused",
    "asking",
    "gone-on",
    "pending-last",
    "ended-unsettled",
    "nothing-kept",
    "settled",
    "split",
]
"""Where a flow is, from its recorded events: a step started with no end; its landing waiting
on a conflict (remove-gates design D3); a tool's step paused on its cue, a time (pause-and-resume
D8) or a question's answer (asking: questions D9); a step ended with its work to go on and the
next not started; the flow at its end with troupe's landing check never recorded; ended failed or
cancelled with its work unsettled; ended completed with nothing to keep, its worktrees kept for
discard; settled, so nothing more can happen; ended across branches whose histories were merged
(split), so nothing more can happen but discarding the work every branch left."""

Kind = Literal["work", "nothing-undid", "nothing-changed", "uncaptured", "no-end", "no-worktree"]
"""What the run holding a flow's work so far holds."""

RefKind = Literal["performance", "run"]


@dataclass(frozen=True)
class Local:
    """What only this clone can see, read by the handler (R5 [52]):

    - ``home``: this clone is the performance's home, where its step 1 ran (step 1's run lease
      holds the pid perform wrote before recording its start);
    - ``fault``: in the home, an open flow holds progress this clone didn't make (a step started
      elsewhere): D12's owner decision 7 says nothing outside the home records any, so it's a
      fault, and only discard and diff are let through (E3);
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
class Accept:
    ref: Ref


@dataclass(frozen=True)
class Discard:
    ref: Ref


@dataclass(frozen=True)
class Diff:
    ref: Ref


@dataclass(frozen=True)
class Resume:
    """Carry a paused performance on: when its cue is due, or ``now`` (cut short). ``at``: the
    instant it's decided at (aware), passed in so deciding stays pure (pause-and-resume D8)."""

    ref: Ref
    at: datetime
    now: bool = False
    recording: Callable[[], values.Recording] | None = None
    changes: Mapping[str, Any] | None = None
    """An agent's worktree run's changes, captured before deciding when its question's limit
    fails the step, for its failed end (mid-step-ask design D9). None: not captured."""
    observed: Any = None
    """What a wait-for's source answered, asked once before deciding (wait-for design D3): a
    ``sources.observe.Observation`` or ``CheckFailed``. None for any other cue, or with ``now``,
    which never asks."""


@dataclass(frozen=True)
class Answer:
    """Answer a performance's question (questions D9, D10): ``given`` is None with
    ``recommended``, and ``recording`` brings the clock and zone, so deciding stays pure.
    ``config``: the config tree as it stood when the command found who answers, which says who
    holds the question's role; ``override``: answer though they don't (role-holders design D2,
    D3)."""

    ref: Ref
    given: values.Given | None
    recommended: bool
    holder: Identity
    recording: values.Recording
    reason: str
    config: Mapping[str, Any]
    override: bool


@dataclass(frozen=True)
class Work:
    """What ``troupe done`` read of a person's step's branch and worktree before deciding
    (person-steps design D3, D10), so deciding stays pure. ``named``: the ``--commit`` as given;
    ``commit``: the commit it names, None when it names none (or with no ``--commit``);
    ``descends``: whether that commit descends from the branch's first commit; ``tip``: the
    branch's commit now, None when the branch is gone, and ``ahead`` how many commits it has
    past its first; ``uncommitted``: the worktree's uncommitted files, None when the worktree is
    gone; ``changes``: the step's changes as its end records them, captured once the rest
    allows it."""

    named: str | None
    commit: str | None
    descends: bool
    tip: str | None
    ahead: int
    uncommitted: tuple[str, ...] | None
    changes: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class Done:
    """Do a person's step (person-steps design D1, D2, D10): ``holder`` is who runs it, with
    ``config`` as it stood when they were found, which says who holds the step's role;
    ``exit_`` the exit chosen (None: the step's one exit); ``message`` what they did, the exit's
    reason; ``override``: do it though they don't hold the role; ``work``: what was read of the
    branch and worktree, None before the performance was found waiting at a person's step."""

    ref: Ref
    holder: Identity
    config: Mapping[str, Any]
    exit_: str | None
    message: str
    override: bool
    work: Work | None


Command = Accept | Discard | Diff | Resume | Answer | Done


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
    routes: Routes | None = None
    """Where each step's exits go, as its start recorded them (step-exits design D2); None for an
    older troupe's record, which reads as history."""
    old: bool = False
    """An older troupe recorded it: it reads as history, and only discard settles it while it's
    open (flow-steps-map design D8)."""

    @property
    def open_runs(self) -> tuple[RunView, ...]:
        return open_runs(self.runs)

    @property
    def multi(self) -> bool:
        """A flow of more than one step, or of one that has run more than once round a loop:
        settled whole, through its performance (step-loops; #931 review)."""
        return self.steps > 1 or len(self.runs) > 1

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
    """The run's place on its flow's path, its ``seq`` (flow-steps-map design D5)."""
    return visits.seq_of(view.started)


def step_at(view: RunView) -> dict[str, Any]:
    """The run's step as messages name it: its id and its ``seq`` (flow-steps-map design D5)."""
    return visits.step_at(view.started)


def step_name(view: RunView) -> str:
    """The run's step id; for a run an older troupe recorded, which has none, its actor's or
    tool's name (design D8)."""
    return visits.step_name(view.started)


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
    if view.tool is not None:
        return True  # a tool's step holds no work: it passes the work before it on (D5)
    outcome = outcome_of_run(view)
    if outcome == "could-not-start":
        return True
    if view.ended is None:
        return local.run_states.get(view.run_id) == "interrupted"
    captured = view.captured or {}
    return outcome == "succeeded" and not ({"diff", "sofar", "error"} & captured.keys())


def _holding(runs: tuple[RunView, ...], local: Local) -> tuple[RunView | None, tuple[str, ...]]:
    """The run holding the work so far, walking back from the latest past every run that's walked
    past, and the runs after it that hold changes; no holder while the latest run is still going
    (but paused: D8), nor when the walk ends at a tool's run, which holds no work."""
    latest = runs[-1]
    going = latest.ended is None and not latest.paused
    if going and local.run_states.get(latest.run_id) != "interrupted":
        return None, ()
    index = _walk_end(runs, local)
    if runs[index].tool is not None:
        return None, ()
    later = tuple(view.run_id for view in runs[index + 1 :] if view.tool is None)
    return runs[index], later


def holder_before(state: FlowState, run_id: str) -> RunView | None:
    """The run holding the work so far before ``run_id``'s step, walked as if ``run_id`` hadn't
    started: what an actor's run paused mid-step was built on, and what its step passes on when
    it changes nothing itself (runner-resume D10). None for a flow's first step, or when the walk
    ends at a tool's run."""
    index = next(i for i, view in enumerate(state.runs) if view.run_id == run_id)
    if index == 0:
        return None
    holder, _ = _holding(state.runs[:index], state.local)
    return holder


def holder_through(state: FlowState, run_id: str) -> RunView | None:
    """The run holding the work so far once ``run_id``'s step has ended, walked back from it as
    if nothing after it had started: a person's step done holds its own work, or passes on the
    work before it when it changed nothing (person-steps design D10)."""
    index = next(i for i, view in enumerate(state.runs) if view.run_id == run_id)
    holder, _ = _holding(state.runs[: index + 1], state.local)
    return holder


def _walk_end(runs: tuple[RunView, ...], local: Local) -> int:
    """Where the walk back from the latest run stops: past every run that's walked past."""
    index = len(runs) - 1
    while index > 0 and _walked_past(runs[index], local):
        index -= 1
    return index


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
    """The runs whose changes aren't settled: work a branch left, a conflicted landing, pending,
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
    routes: Routes | None,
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
        return "settled"  # only a discard in its home ends it rejected
    if outcome == "completed":
        if "accepted" in states or held in ("discarded", None) or holder is None:
            return "settled"
        return "nothing-kept"
    if outcome is not None:
        # No holder: the walk back ended at a tool's run, which holds no work (D5).
        settled = holder is None or held in ("accepted", "discarded")
        return "settled" if settled else "ended-unsettled"
    latest = runs[-1]
    if latest.paused:
        return _waiting_on(latest)
    if latest.ended is None:
        return "in-step"
    if held == "conflicted":
        return "waiting"  # its landing conflicts: accept or discard settles it (D3, D5)
    if held in FINAL:
        return "settled"
    if _at_end(latest, routes, steps, len(runs)):
        # At the flow's end with its work unlanded: troupe's landing check was never recorded.
        return "pending-last"
    return "gone-on"


def _at_end(latest: RunView, routes: Routes | None, steps: int, ran: int) -> bool:
    """Whether the flow's latest run, ended, left it at its end: its recorded exit routes to no
    step, by ``routes`` with each step's runs so far, so a loop stopped part-way reads gone on
    (step-loops design D3; #931 review). An older troupe's record, or a run that took no exit,
    is at its end once it has had a run for each of its ``steps``."""
    exit_ = (latest.exited or {}).get("exit")
    step = visits.step_id_of(latest.started)
    if routes is None or not exit_ or step is None:
        return ran >= steps
    return routes.goes_on(step, str(exit_)) is None


def _waiting_on(paused: RunView) -> Phase:
    """A tool step paused on its cue: asking, for an answer (questions D9), else paused."""
    cue = (paused.pause or {}).get("cue") or {}
    return "asking" if cue.get("kind") == "answer" else "paused"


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
    routes: Routes | None = None,
) -> FlowState:
    """A performance's state, from its planned steps, its outcome, its runs in step order and what
    this clone can see; ``ends``: every end of one ended differently on more than one branch."""
    ordered = tuple(sorted(runs, key=step_of))
    holder, later = _holding(ordered, local)
    # Each step's runs so far, so a route to a step at its visit limit reads as unrouted
    # (step-loops design D2, D3).
    had = (
        routes.having(visits.visits_had(view.started for view in ordered))
        if routes is not None
        else None
    )
    return FlowState(
        performance=performance,
        steps=steps,
        outcome=outcome,
        runs=ordered,
        local=local,
        phase=_phase(steps, outcome, ordered, holder, had, split=split),
        holder=holder,
        later=later,
        kind=_kind(holder) if holder is not None else None,
        ends=ends,
        lines=lines,
        forked=forked,
        routes=had,
        old=old_records.is_old(ordered, routes),
    )


# Messages


def not_a_worktree_refusal(view: RunView) -> Refusal:
    tool = view.tool
    if tool is not None:
        return Refusal(
            "run.not-a-worktree",
            f"Run {view.run_id} is step {step_name(view)}'s tool, {tool['name']}: it changes no "
            "files, so there is nothing to show, accept or discard.",
            f"troupe logs {view.run_id[:8]} shows what it did.",
            {"run": view.run_id},
        )
    return Refusal(
        "run.not-a-worktree",
        f"Run {view.run_id} worked in the theatre, so its changes are already among your files: "
        "there is nothing to show, accept or discard.",
        "Use git to see what it changed: git status, git diff.",
        {"run": view.run_id},
    )


def conflict_fix(state: FlowState) -> str:
    """What settles a landing conflict, by anyone (remove-gates design D3, D5)."""
    short = state.short
    return f"troupe accept {short} once it applies, or troupe discard {short}."


def conflict_said(state: FlowState) -> str:
    """A landing conflict as a line says it: ``the landing conflicts in NOTES.md``."""
    conflict = (state.holder.changes() or {}).get("conflict") if state.holder else None
    files = ", ".join((conflict or {}).get("files") or ())
    return f"the landing conflicts in {files}"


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
            f"It's in use (a perform, resume or answer is driving it, or an accept or discard is "
            f"settling it): check troupe status {short}, and name the performance once it stops."
        )
    elif state.phase == "waiting":
        fix = conflict_fix(state)
    elif state.phase == "paused":
        from troupe.core.runs.flow_paused import paused_fix

        fix = paused_fix(state)
    elif state.phase == "asking":
        from troupe.core.runs.flow_asking import asking_fix

        fix = asking_fix(state)
    elif state.phase == "settled":
        fix = "Its work was settled: nothing more can be done with it."
    elif state.phase == "split":
        fix = split_refusal(state).fix
    elif state.phase in ("in-step",) and state.holder is None:
        fix = f"Its step is still going: follow it with troupe logs {short} --follow."
    else:
        from troupe.core.runs import flow_stopped  # builds on this module

        fix = flow_stopped.holder_fix(state)
    return Refusal(
        "performance.settled-whole",
        f"Run {view.run_id} is step {step_name(view)} of performance {state.performance}, a "
        f"flow of {state.steps} steps: a flow's work is settled whole, through its performance.",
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


def line_data(line: FlowState) -> dict[str, Any]:
    """One branch's line as status's message holds it: its phase, its latest step and its seq,
    and its outcome when it has one."""
    outcome = {"outcome": line.outcome} if line.outcome else {}
    return {"phase": line.phase, **step_at(line.latest), **outcome}


def line_of(line: FlowState) -> tuple[str, str, str | None]:
    """One branch's line as status says it: its phase, its latest step, its outcome."""
    return line.phase, step_name(line.latest), line.outcome


def _split_said(state: FlowState) -> str:
    if state.lines:
        # Each branch from its own line (#553 review r8).
        return m.lines_said([line_of(line) for line in state.lines])
    return m.split_said(
        state.outcome if state.outcome != SPLIT else None,
        [str(end["outcome"]) for end in state.ends],
        [
            (
                step_of(view),
                step_name(view),
                open_state(view, state.local.run_states.get(view.run_id)),
            )
            for view in state.open_runs
        ],
    )


def split_details(state: FlowState) -> dict[str, Any]:
    details: dict[str, Any] = {
        "performance": state.performance,
        "open": [
            {
                "run": view.run_id,
                **step_at(view),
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
            f"troupe diff {view.run_id[:8]} shows step {step_name(view)}'s"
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
    """What ``command`` may do to the flow ``state`` folds, or why not. An open performance an
    older troupe recorded is refused, before anything else is decided, to every command but
    discard (flow-steps-map design D8)."""
    if state.old and state.outcome is None and not isinstance(command, Discard):
        return old_records.refusal(state.performance)
    if isinstance(command, Done):
        from troupe.core.runs import flow_person  # builds on this module (person-steps D10)

        return flow_person.done(state, command)
    if state.phase == "asking" or isinstance(command, Answer):
        from troupe.core.runs import flow_asking  # builds on this module (questions D9)

        if state.phase == "asking":
            return flow_asking.asking(state, command)
        return flow_asking.not_asking_refusal(state)
    if state.phase == "split":
        return _split(state, command)
    if state.phase == "paused" or isinstance(command, Resume):
        # Its own module, imported here: it builds on this one (pause-and-resume D8).
        from troupe.core.runs import flow_paused

        if state.phase == "paused":
            return flow_paused.paused(state, command)
        return flow_paused.not_paused_refusal(state)
    match command:
        case Accept(ref):
            return _settle(state, ref, accept=True)
        case Discard(ref):
            return _settle(state, ref, accept=False)
        case Diff(ref):
            return _diff(state, ref)
    raise TypeError(f"no such command: {command!r}")


def _split(state: FlowState, command: Command) -> Allowed | Refusal:
    """A split performance: accept is refused; diff shows a run, or the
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
            {"unanswered": (view.changes() or {}).get("state") == "conflicted"},
        )
        for view in runs
    ]
    # A tool's run still paused holds no changes, so it isn't among what's discarded: it ends
    # cancelled, as a discard while paused ends it (#676 review).
    emits += [
        Emit(UUID(view.run_id), "end_tool", {"outcome": {"outcome": "cancelled"}, "output": None})
        for view in state.runs
        if view.tool is not None
        and view.paused
        and view.ended is None
        and view.run_id not in state.forked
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
    if holder is None and state.outcome is not None:
        return _nothing_held_refusal(state)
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
    from troupe.core.runs import flow_stopped  # builds on this module

    fix = flow_stopped.stopped_fix(state)
    match state.kind:
        case "uncaptured":
            return uncaptured_refusal(holder, held, fix)
        case "no-end":
            return not_ended_refusal(holder, "interrupted", fix)
        case "nothing-undid" | "nothing-changed":
            return no_changes_refusal(holder, held, fix)
    return _accept(state, holder, held, ends="completed" if state.outcome is None else None)


def _nothing_held_refusal(state: FlowState) -> Refusal:
    """A flow that ended with no run holding work: the walk back ended at a tool's run (D5)."""
    tool = state.runs[_walk_end(state.runs, state.local)]
    name = (tool.tool or {}).get("name", "a tool")
    return Refusal(
        "run.not-a-worktree",
        f"Performance {state.short} ended {state.outcome} with no work to settle: run "
        f"{tool.run_id[:8]}, step {step_name(tool)}'s tool, {name}, changes no files, and no step "
        "after it left any.",
        f"troupe logs {state.short} shows what each step did.",
        {"run": tool.run_id},
    )


def _flow_refusal(
    state: FlowState, holder: RunView, held: Mapping[str, Any] | None, *, accept: bool
) -> Allowed | Refusal | None:
    """What a flow's phase says before its holder's kind does: settled, or a later run that the
    walk to the holder shouldn't have passed. A landing conflict is settled by either (D5)."""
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
    for later in state.later:
        view = state.run(later)
        later_changes = view.changes() or {}
        if later_changes.get("state") in FINAL:
            return settled_refusal(view, later_changes)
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
        if changes["state"] == "none":
            return no_changes_refusal(view, changes)
        if changes["state"] == "uncaptured":
            return uncaptured_refusal(view, changes)
        return _accept(state, view, changes, ends="completed" if state.outcome is None else None)
    if run_state in ("running", "unfinished-elsewhere"):
        return not_ended_refusal(view, run_state)
    if changes["state"] in SETTLED:
        return settled_refusal(view, changes)
    return _discard(state, view, changes, ends="rejected" if state.outcome is None else None)


def _conflict(changes: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """The landing conflict the changes wait on, settled by whoever accepts or discards them."""
    return changes.get("conflict") if changes.get("state") == "conflicted" else None


def _accept(
    state: FlowState, holder: RunView, changes: Mapping[str, Any], *, ends: str | None
) -> Allowed:
    """Accept the work so far. After a landing conflict, the acceptance names the cue's role and
    whether its actor holds it, and lists the path's exits, then troupe's landing entry,
    ``conflict`` with its files (remove-gates design D5, D6)."""
    work = landing(changes, built=built_on_earlier(holder))
    conflict = _conflict(changes)
    arguments: dict[str, Any] = {"diff": work, "files": EffectResult("apply")}
    approval: dict[str, Any] = {}
    if conflict is not None:
        arguments |= {"role": conflict["role"], "holder": HOLDER}
        approval = {
            "approved_as": roles.TROUPE,
            "approval_landing": {"outcome": "conflict", "files": list(conflict["files"])},
            # The path's exits come first, as at a clean landing (step-exits design D12).
            "exits": landing_approvals(state.runs),
        }
    emits = [
        Emit(UUID(holder.run_id), "accept_changes", arguments, **approval),
        *(Emit(UUID(later), "discard_changes", {}) for later in state.later),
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
    """Discard the work so far. After a landing conflict, the discard names the cue's role and
    whether its actor holds it (remove-gates design D5); progress recorded elsewhere is discarded
    by its home with its conflict unsettled (E3)."""
    conflict = _conflict(changes)
    gone = state.local.fault
    own: dict[str, Any] = {"unanswered": True} if gone and conflict is not None else {}
    if conflict is not None and not gone:
        own = {"role": conflict["role"], "holder": HOLDER}
    emits = [
        Emit(UUID(holder.run_id), "discard_changes", own),
        *(Emit(UUID(later), "discard_changes", {}) for later in state.later),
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
    from troupe.core.runs import flow_stopped  # builds on this module

    fix = flow_stopped.stopped_fix(state) if state.multi else None
    if holder.ended is None and changes["state"] != "discarded":
        return not_ended_refusal(holder, "interrupted", fix)
    if changes["state"] == "uncaptured":
        return uncaptured_refusal(holder, changes, fix)
    return Allowed(
        result={"run": holder.run_id, "diff": landing(changes, built=built_on_earlier(holder))}
    )
