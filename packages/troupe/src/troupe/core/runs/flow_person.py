"""The flow decider for a person's step (spec: person-steps; person-steps design D1 to D4, D10):
what ``troupe done`` may do, and resume at a person's step, whose deadline takes its ``timeout``
exit. ``flow.decide`` hands every ``Done`` here, and ``flow_paused`` a resume of a performance
waiting at a person's step; a module of its own, beside ``flow_asking``, to keep ``flow`` small.

Deciding stays pure: who runs ``done``, config as it stood when they were found, and what was
read of the step's branch and worktree come in on the command, as an answer's holder does.
"""

import shlex
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from troupe.core import defaults, people
from troupe.core.events.decider import Allowed, Continue, Emit, Refusal
from troupe.core.notices import Notice
from troupe.core.runs.flow import Done, FlowState, Resume, Work, _named, step_name
from troupe.core.runs.flow_asking import asking_fix, deadline_text
from troupe.core.runs.flow_paused import _utc, deadline_route, ends_with, paused_fix, state_said
from troupe.core.runs.projections import RunView
from troupe.core.runs.routes import DONE
from troupe.core.runs.visit_limits import FAILED, VISIT_LIMIT, VisitStop
from troupe_plugin_sdk import values

STEP_CUE = "step"
"""The kind of a person's step's cue (design D10)."""

UNCOMMITTED_LEFT_OUT = "step.uncommitted-left-out"

_SHOWN_FILES = 5
"""How many files a message names before it says how many more there are."""


def waits_for_person(view: RunView) -> bool:
    """Whether ``view`` is a person's step waiting for someone to do it."""
    cue = (view.pause or {}).get("cue") or {}
    return view.person is not None and view.ended is None and cue.get("kind") == STEP_CUE


def role_of(view: RunView) -> str:
    return str((view.person or {})["role"])


def exits_of(state: FlowState, view: RunView) -> list[str]:
    """The exits a person may choose at ``view``'s step, in the order its config gives them."""
    if state.routes is None:
        return [DONE]
    return state.routes.choosable(step_name(view)) or [DONE]


def done_command(state: FlowState, view: RunView, *, message: str = '"what you did"') -> str:
    """The command that finishes ``view``'s step, as a fix says it: ``--exit`` only when it has
    more than one exit."""
    exits = exits_of(state, view)
    chosen = f" --exit {'|'.join(exits)}" if len(exits) > 1 else ""
    return f"troupe done {state.short}{chosen} --message {message}"


def deadline_of(view: RunView) -> datetime | None:
    """``view``'s step's deadline, its cue's ``until``; None when it has none (D4)."""
    until = ((view.pause or {}).get("cue") or {}).get("until")
    if until is None:
        return None
    read = values.read_value({"type": "datetime", "value": until}, field="cue.until")
    if not isinstance(read, values.DateTimeValue):
        raise TypeError("a person's step's deadline is a datetime")
    return read.value


def waits_said(view: RunView) -> str:
    """What ``view``'s person's step waits for: ``waits for a person who holds editor to do step
    review, by <time>, its deadline``."""
    deadline = deadline_of(view)
    by = f", by {deadline_text(deadline)}, its deadline" if deadline is not None else ""
    return f"waits for a person who holds {role_of(view)} to do step {step_name(view)}{by}"


def waiting_said(state: FlowState, view: RunView) -> str:
    """A performance waiting at ``view``'s person's step, as a refusal of another command says
    it."""
    return f"Performance {state.performance} {waits_said(view)}"


def waiting_fix(state: FlowState, view: RunView) -> str:
    """What a performance waiting at ``view``'s person's step allows: done, resume only once a
    deadline it has passes, and discard (review of bc8b6adf)."""
    later = (
        f"; once its deadline has passed, troupe resume {state.short} takes its timeout exit"
        if deadline_of(view) is not None
        else ""
    )
    return (
        f"The person who does it finishes it: {done_command(state, view)}{later}; troupe "
        f"discard {state.short} ends it and removes its work."
    )


def branch_of(view: RunView) -> str:
    return str(view.workspace["branch"])


def files_said(files: Sequence[str]) -> str:
    """Files as a message lists them: the first few, then how many more."""
    shown = ", ".join(files[:_SHOWN_FILES])
    more = len(files) - _SHOWN_FILES
    return f"{shown} and {more} more" if more > 0 else shown


def _adding(files: Sequence[str]) -> str:
    """How to stage a step's uncommitted files: by name, so troupe's own ``.troupe/`` in the
    worktree (the earlier steps' briefs) isn't committed with them."""
    if len(files) > _SHOWN_FILES:
        return "git add the files git status lists, leaving out .troupe/, which is troupe's"
    return f"git add {shlex.join(files)}"


# troupe done


def done(state: FlowState, command: Done) -> Allowed | Refusal:
    """``troupe done``, checked in order: the step is one waiting for a person, not done yet;
    then who runs it (D2); then the exit, and the visit limit its route meets (D19); then what the
    branch and worktree hold (D3)."""
    view = _named(state, command.ref)
    if view.person is not None and view.ended is not None and view.exited is not None:
        return _already_done(state, view, command.config)
    if view is not state.latest or not waits_for_person(view):
        return _not_waiting(state)
    who = _who(state, view, command)
    if isinstance(who, Refusal):
        return who
    exits = exits_of(state, view)
    exit_ = _exit(state, view, exits, command.exit_)
    if isinstance(exit_, Refusal):
        return exit_
    work = command.work
    if work is None:
        raise TypeError("troupe done is decided once the step's branch and worktree are read")
    stop = state.routes.stop(step_name(view), exit_) if state.routes is not None else None
    if stop is not None and not command.override:
        return _past_limit(state, view, stop, exits, command, work)
    refused = _work_refusal(state, view, work, command.message)
    if refused is not None:
        return refused
    return _done(state, view, work, _Choice(exit_, exits, command.message, who, stop))


class _Choice:
    """The exit the person chose, the step's exits, their message, whether they held the role,
    and the visit limit the exit's route met, taken with ``--override`` (D19)."""

    def __init__(
        self,
        exit_: str,
        exits: list[str],
        message: str,
        holder: bool,
        stop: VisitStop | None = None,
    ) -> None:
        self.exit = exit_
        self.exits = exits
        self.message = message
        self.holder = holder
        self.stop = stop

    @property
    def taken(self) -> str:
        """The exit the step takes: ``failed`` when the one chosen met a visit limit."""
        return FAILED if self.stop is not None else self.exit


def _who(state: FlowState, view: RunView, command: Done) -> bool | Refusal:
    """Whether whoever runs it holds the step's role (D2): with no people configured, anyone
    does; an agent never may; someone who doesn't hold it, only with ``--override``."""
    role = role_of(view)
    step = step_name(view)
    holder = command.holder
    if holder.kind != "human":
        return Refusal(
            "step.not-a-person",
            f"Step {step} of performance {state.performance} is done by a person who holds "
            f"{role}, and you're running troupe as an {holder.kind} ({holder.kind}:{holder.id}), "
            "so troupe done can't finish it.",
            f"A person who holds {role} finishes it: {done_command(state, view)}",
            {"step": step, "role": role, "kind": holder.kind},
        )
    if not people.declared(command.config):
        return True
    if people.holds(command.config, holder.id, role):
        return True
    if command.override:
        return False
    holders = people.holders(command.config, role)
    ask = f"Ask {' or '.join(holders)} to finish it, or finish" if holders else "Finish"
    return Refusal(
        "step.not-held",
        f"Step {step} of performance {state.performance} is for the role {role}, "
        f"{people.holders_said(role, holders)}, and you ({holder.id}) don't hold {role}.",
        f"{ask} it yourself anyway, recorded as not holding the role: "
        f"{done_command(state, view)} --override",
        {"step": step, "role": role, "holders": list(holders)},
    )


def _exit(state: FlowState, view: RunView, exits: list[str], given: str | None) -> str | Refusal:
    step = step_name(view)
    details = {"step": step, "exits": exits}
    if given is None:
        if len(exits) == 1:
            return exits[0]
        return Refusal(
            "step.exit-needed",
            f"Step {step} of performance {state.performance} has more than one way out "
            f"({', '.join(exits)}), and troupe done didn't say which one it takes.",
            f"Choose one with --exit: {done_command(state, view)}",
            details,
        )
    if given in exits:
        return given
    return Refusal(
        "step.no-such-exit",
        f"Step {step} of performance {state.performance} has no exit {given}: its "
        f"{'exits are' if len(exits) > 1 else 'one exit is'} {', '.join(exits)}.",
        f"Choose one of them: {done_command(state, view)}",
        details | {"exit": given},
    )


def _past_limit(
    state: FlowState,
    view: RunView,
    stop: VisitStop,
    exits: list[str],
    command: Done,
    work: Work,
) -> Refusal:
    """D19: the exit chosen goes to a step that has had its visit limit's runs. Refused, naming
    the limit and the exits still open, with both ways on: another exit, or this one with
    ``--override``, which fails the step (reason ``visit-limit``) and takes its failed exit."""
    step, routes = step_name(view), state.routes
    open_ = [
        e for e in exits if e != stop.chose and routes is not None and not routes.stop(step, e)
    ]
    times = "time" if stop.limit.limit == 1 else "times"
    committed = f" --commit {work.named}" if work.named is not None else ""
    quoted = _quoted(command.message)

    def again(exit_: str) -> str:
        return f"troupe done {state.short} --exit {exit_}{committed} --message {quoted}"

    if not open_:
        still = "No other exit is open."
        other = "No other exit is open, so"
    elif len(open_) == 1:
        still = f"The exit still open is {open_[0]}."
        other = f"Choose it: {again(open_[0])}; or"
    else:
        still = f"The exits still open are {', '.join(open_)}."
        other = f"Choose one of them: {again('|'.join(open_))}; or"
    return Refusal(
        "step.visit-limit",
        f"Step {step} of performance {state.performance} chose its exit {stop.chose}, which goes "
        f"to step {stop.step}, but {stop.step} has already run {stop.limit.limit} {times} in this "
        f"performance, its visit limit ({_set_by(stop)}). {still}",
        f"{other} take {stop.chose} anyway, which ends {step} {FAILED} (reason {VISIT_LIMIT}) "
        f"and takes its {FAILED} exit: {again(stop.chose)} --override",
        {"step": step, "visitLimit": stop.to_data(), "exits": open_},
    )


def _set_by(stop: VisitStop) -> str:
    """What set the limit ``stop`` met, said plainly."""
    if stop.limit.source == "step":
        return f"set by {stop.step}'s visits"
    if stop.limit.source == "env":
        return "set by TROUPE_SETTING_STEP_VISITS"
    return f"troupe's default, {defaults.STEP_VISITS}"


def _work_refusal(state: FlowState, view: RunView, work: Work, message: str) -> Refusal | None:
    """What the branch and worktree say against it (D3): a ``--commit`` that names no commit or
    doesn't build on the step's branch; with no ``--commit``, which says the step changed
    nothing, commits on the branch or uncommitted changes in its worktree."""
    step, branch, base = step_name(view), branch_of(view), str(view.branch_base)
    again = f"troupe done {state.short}{_exit_flag(state, view)} --message {_quoted(message)}"
    if work.named is not None:
        if work.commit is None:
            return Refusal(
                "step.no-commit",
                f"--commit {work.named} names no commit in this repository, so troupe can't tell "
                f"what step {step} of performance {state.performance} changed.",
                f"Name a commit or a branch the repository has (git log {branch} lists the "
                f"step's), then: {again} --commit <commit or branch>",
                {"step": step, "commit": work.named},
            )
        if not work.descends:
            return Refusal(
                "step.not-descended",
                f"Commit {work.named} ({work.commit[:7]}) isn't built on step {step}'s branch "
                f"{branch}: it doesn't have the commit the step started from ({base[:7]}), so "
                "it isn't work done on this step.",
                f"Commit your work on {branch} (in {view.workspace['path']}), or on a branch "
                f"of your own from it (git switch -c {step} {branch}), then: {again} --commit "
                "<that branch>",
                {"step": step, "commit": work.named, "branch": branch},
            )
        return None
    if work.tip is not None and work.ahead > 0:
        commits = "a commit" if work.ahead == 1 else f"{work.ahead} commits"
        return Refusal(
            "step.branch-moved",
            f"Step {step}'s branch {branch} has {commits} since the step started, and troupe "
            "done without --commit says the step changed nothing.",
            f"To take {'it' if work.ahead == 1 else 'them'} as the step's work: "
            f"{again} --commit {branch}",
            {"step": step, "branch": branch, "commits": work.ahead},
        )
    if work.uncommitted:
        path = str(view.workspace["path"])
        return Refusal(
            "step.uncommitted",
            f"Step {step}'s worktree has changes that aren't committed "
            f"({files_said(work.uncommitted)}), and troupe done without --commit says the step "
            "changed nothing.",
            f"Commit them on {branch} (in {path}: {_adding(work.uncommitted)}, then git "
            f"commit), then: {again} --commit {branch}",
            {"step": step, "files": list(work.uncommitted)},
        )
    return None


def _exit_flag(state: FlowState, view: RunView) -> str:
    exits = exits_of(state, view)
    return f" --exit {'|'.join(exits)}" if len(exits) > 1 else ""


def _quoted(message: str) -> str:
    return '"' + message.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _left_out(view: RunView, work: Work) -> Notice | None:
    """The notice that the worktree's uncommitted changes aren't in the commit taken, or that
    the worktree was gone, so troupe couldn't look (D3)."""
    step, path = step_name(view), str(view.workspace["path"])
    if work.uncommitted is None:
        return Notice(
            UNCOMMITTED_LEFT_OUT,
            problem=f"Step {step}'s worktree, {path}, was gone, so troupe couldn't check it for "
            "changes that weren't committed: the step's work is what its commits hold.",
            fix="Nothing to do, unless the work you meant to finish was only in that worktree: "
            "then discard the performance (troupe discard) and perform it again.",
            details={"step": step},
        )
    if not work.uncommitted or work.named is None:
        return None
    return Notice(
        UNCOMMITTED_LEFT_OUT,
        problem=f"Step {step}'s worktree had changes that weren't committed "
        f"({files_said(work.uncommitted)}): the step's work is commit {work.named} without them.",
        fix=f"If they belong to the work, they're still in {path} until the performance's work "
        "is kept or thrown away: commit them, and carry them over by hand.",
        details={"step": step, "files": list(work.uncommitted)},
    )


def _done(state: FlowState, view: RunView, work: Work, choice: _Choice) -> Allowed:
    """The step done (D10): its end with the step's changes, its exit chosen with the person's
    message as the reason, the role and whether they held it, all in the person's lineage; then
    the performance's end when that exit ends it, or the route on."""
    if work.changes is None:
        raise TypeError("a person's step is done with its changes captured")
    run = UUID(view.run_id)
    emits: list[Emit] = []
    notice = _left_out(view, work)
    if notice is not None:
        emits.append(Emit(run, "notice", {"notice": notice.to_data()}, lineage="troupe"))
    emits.append(
        Emit(
            run,
            "end_person",
            {
                "outcome": {"outcome": "succeeded"},
                "changes": dict(work.changes),
                "choosable": choice.exits,
                "chosen": {"exit": choice.exit, "reason": choice.message},
                "holder": choice.holder,
                **({"commit": work.commit} if work.named is not None else {}),
                **({"stop": choice.stop.to_data()} if choice.stop is not None else {}),
            },
        )
    )
    emits += _ends(state, view, choice.taken, work.changes)
    result: dict[str, Any] = {
        "run": view.run_id,
        "exit": choice.taken,
        "role": role_of(view),
        "holder": choice.holder,
    }
    if choice.stop is not None:
        result["visitLimit"] = choice.stop.to_data()
    if work.commit is not None:
        result["commit"] = work.commit
    if notice is not None:
        result["notice"] = notice.to_data()
    return Allowed(
        emits=tuple(emits), then=Continue("carry-on", {"run": view.run_id}), result=result
    )


def _ends(state: FlowState, view: RunView, exit_: str, changes: Mapping[str, Any]) -> list[Emit]:
    """The performance's end, when the exit chosen ends it: an exit routed to ``land`` with work
    the step's run now holds leaves it open for the landing check, which ends it (remove-gates
    design D2); otherwise as a tool step's exit ends it, the work before it passed on."""
    from troupe.core.config.names import LAND

    routes, step = state.routes, step_name(view)
    held = bool({"diff", "sofar"} & changes.keys())
    lands = routes is not None and routes.goes_on(step, exit_) is None
    if held and lands and routes is not None and routes.route(step, exit_) == LAND:
        return []
    return ends_with(state, view, exit_)


def _already_done(state: FlowState, view: RunView, config: Mapping[str, Any]) -> Refusal:
    """D1: a later ``done`` for a step someone's already done, naming who, when and the exit."""
    step = step_name(view)
    exited = view.exited or {}
    exit_ = str(exited.get("exit"))
    at = f" at {_utc(view.exited_at)}" if view.exited_at else ""
    by = view.exited_by or {}
    if by.get("kind") == "human":
        handle = people.person_for(config, str(by.get("id"))) if people.declared(config) else None
        said = f"was already done by {handle or by.get('id')}{at} (exit {exit_})"
    elif exit_ == "timeout":
        said = f"already took its timeout exit{at}, its deadline having passed"
    else:
        said = f"already ended{at} (exit {exit_})"
    return Refusal(
        "step.already-done",
        f"Step {step} of performance {state.performance} {said}, so there's nothing left to "
        "finish.",
        f"See where the performance is now: troupe status {state.short}",
        {"step": step, "run": view.run_id, "exit": exit_},
    )


def _not_waiting(state: FlowState) -> Refusal:
    """``done`` naming a performance that isn't waiting at a person's step, with a fix for the
    state it's in."""
    latest = state.latest
    if state.phase == "paused":
        said = f"it's paused at step {step_name(latest)}, {latest.name}, on a time or an event"
        fix = paused_fix(state)
    elif state.phase == "asking":
        said = f"it asks a question at step {step_name(latest)}"
        fix = asking_fix(state)
    else:
        said, fix = state_said(state)
    return Refusal(
        "step.not-waiting",
        f"Performance {state.performance} isn't waiting for a person to do a step: {said}.",
        fix,
        {"performance": state.performance},
    )


# Resume at a person's step (D4)


def resume(state: FlowState, view: RunView, command: Resume) -> Allowed | Refusal:
    """Resume at a person's step: refused before its deadline, or with none; after it, troupe's
    ``timeout`` exit, as the role's holder, then its route (D4). ``--now`` can't cut a person's
    step short: only ``done`` or the deadline ends it."""
    step, role = step_name(view), role_of(view)
    until = ((view.pause or {}).get("cue") or {}).get("until")
    finish = f"The person who does it finishes it: {done_command(state, view)}"
    details: dict[str, Any] = {"performance": state.performance, "run": view.run_id}
    deadline = deadline_of(view)
    if deadline is None:
        return Refusal(
            "performance.not-due",
            f"Performance {state.performance} waits for a person who holds {role} to do step "
            f"{step}, which has no deadline, so troupe resume has nothing to carry it on with.",
            f"{finish}; or end it: troupe discard {state.short}",
            details,
        )
    recorded, until = str(until), deadline_text(deadline)
    passed = _passed(deadline, command.at)
    if command.now and passed:
        return Refusal(
            "performance.cannot-cut-short",
            f"Performance {state.performance} waits for a person who holds {role} to do step "
            f"{step}, and its deadline, {until}, has passed: there's nothing for --now to cut "
            "short.",
            f"Take its timeout exit: troupe resume {state.short}; or finish it: "
            f"{done_command(state, view)}",
            details,
        )
    if command.now or not passed:
        cut = "--now can't cut it short: only" if command.now else "Only"
        return Refusal(
            "performance.not-due" if not command.now else "performance.cannot-cut-short",
            f"Performance {state.performance} waits for a person who holds {role} to do step "
            f"{step}, by {until}, its deadline, which hasn't passed. {cut} troupe done, or the "
            "deadline, ends the step.",
            f"{finish}; once the deadline has passed, troupe resume {state.short} takes its "
            "timeout exit.",
            details if command.now else details | {"until": recorded},
        )
    route = deadline_route(state, view)
    run = UUID(view.run_id)
    ended = Emit(
        run,
        "end_person",
        {
            "outcome": {"outcome": "failed"},
            "changes": dict(command.changes) if command.changes is not None else None,
            "timed_out": True,
            **({"stop": route.stop} if route.stop is not None else {}),
        },
        exited_as="troupe",
    )
    return Allowed(
        emits=(ended, *route.ends),
        then=Continue("carry-on", {"run": view.run_id}),
        result={
            "run": view.run_id,
            "exit": "timeout",
            "personTimeout": True,
            "troupeReason": f"nobody did step {step} by {until}, its deadline; the step exited "
            "timeout",
        },
    )


def _passed(deadline: datetime, at: datetime) -> bool:
    return at >= deadline
