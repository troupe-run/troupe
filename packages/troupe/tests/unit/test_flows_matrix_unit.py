"""The follow-the-suggestion matrix at the store layer (spec: commands, flows; #553 decider, owner
decision 13; review r1, R1-6; #587's test layers): build each state a performance can be in, with
no git and no process, ask every command of it, naming the performance, its first run and its
latest, and follow every command a message names: a refusal's fix, and what its summary and
status say settle it. Each must be allowed, unless the first refusal said to wait and try again.

A command is judged as its handler judges it, before anything changes: the checks only this clone
makes, then the decider. The states are flowstates.py's: real decisions recorded through the
model, this clone's leases and went-on written as perform and approve write them. What only real
performs show (each handler's rehearsal of an allowed follow-up, that judging changes nothing in
git, one follow-up for real, perform's own error exits) is in integration/test_flows_matrix.py,
on a few states built end to end."""

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from flowmodel import capture_disagrees
from flowstates import (
    COMMANDS,
    Built,
    F,
    S,
    T,
    built,
    driven,
    fault,
    judge,
    not_home,
    split,
    unfinished_elsewhere,
)
from troupe.core.errors import TroupeError
from troupe.core.events.decider import Allowed, Refusal
from troupe.core.runs import flow

SUGGESTED = re.compile(r"troupe (approve|reject|accept|discard|diff) ([0-9a-f]{8})(?! there)")
"""A command a message names for this clone; one it names for "there" (the clone that ran it)
isn't."""
WAIT = ("performance.running", "performance.lock-held")
"""Refusals whose fix says to wait and try again: what they name is refused alike meanwhile."""

REJECT = ("reject", "performance")
DISCARD = ("discard", "performance")
ACCEPT = ("accept", "performance", F)
"""accept naming the performance, its apply not failing."""
APPROVE = ("approve", "performance", F)
"""approve naming the performance, perform not dying before it carries the flow on."""
APPROVE_DIES = ("approve", "performance", T)
"""approve naming the performance, perform dying before it carries the flow on."""

FIRST_WAITS = [2, T, F, S, "work", F]
"""Two steps, a role first at step 1, which works and waits at its gate."""
BOTH_WAIT = [2, T, T, S, "work", F]
THREE_FIRST_TWO_WAIT = [3, T, T, F, S, "work", F]
FAILS_HOLDING_WORK = [2, F, F, S, "work", F, F, "failed", "work", F]
WAITS_AT_LAST = [2, F, T, S, "work", F, F, S, "work", F]
PENDING_LAST = [2, F, F, S, "work", F, F, S, "work", "crash", F]
"""troupe's keep at the last step never recorded (its record failed): pending after it."""

Builder = Callable[[Path], Built]
STATES: dict[str, Builder] = {
    "gone on, stopped here between steps": lambda p: built(
        p, "gone-on", 3, F, F, F, S, "work", F, T
    ),
    "stopped in step 2 before its worktree": lambda p: built(
        p, "in-step", 3, F, F, F, S, "work", F, F, "crash"
    ),
    "stopped in its first step": lambda p: built(p, "in-step", 3, F, F, F, "crash"),
    "waiting at a middle step": lambda p: built(p, "waiting", 3, T, F, F, S, "work", F),
    "waiting at the last step": lambda p: built(p, "waiting", *WAITS_AT_LAST),
    "failed, holding work": lambda p: built(
        p, "ended-unsettled", 3, F, F, F, S, "work", F, F, "failed", "work", F
    ),
    "an undo then a step that couldn't start": lambda p: built(
        p,
        "ended-unsettled",
        *(3, F, F, F, S, "work", F, F, S, "undo", F, F, "could-not-start", "nothing", F),
    ),
    "a step that couldn't start, holding work": lambda p: built(
        p, "ended-unsettled", 2, F, F, S, "work", F, F, "could-not-start", "nothing", F
    ),
    "failed, holding nothing changed": lambda p: built(
        p, "ended-unsettled", 2, F, F, S, "nothing", F, F, "failed", "work", F
    ),
    "uncaptured": lambda p: built(p, "ended-unsettled", 2, F, F, S, "work", F, F, S, "error", F),
    "completed with nothing kept": lambda p: built(
        p, "nothing-kept", 2, F, F, S, "work", F, F, S, "undo", F
    ),
    "pending after the last step": lambda p: built(p, "pending-last", *PENDING_LAST),
    "pending after the last step, outside its home": lambda p: not_home(
        built(p, "pending-last", *PENDING_LAST)
    ),
    "settled, completed": lambda p: built(
        p, "settled", 2, F, F, S, "work", F, F, S, "work", "keep", F
    ),
    "settled, rejected": lambda p: built(p, "settled", *FIRST_WAITS, commands=(REJECT,)),
    "driven here": lambda p: driven(built(p, "ended-unsettled", *FAILS_HOLDING_WORK)),
    "progress recorded elsewhere": lambda p: fault(built(p, None, *WAITS_AT_LAST)),
    "outside its home": lambda p: not_home(built(p, None, *FIRST_WAITS)),
    "failed, outside its home": lambda p: not_home(built(p, None, *FAILS_HOLDING_WORK)),
    "progress elsewhere, its step unfinished there": lambda p: unfinished_elsewhere(
        built(p, None, 3, F, F, F, S, "work", F, F, "crash")
    ),
    # A step that changed nothing, walked past unsettled, below a reject or a discard: one line,
    # never split (#553 review r6, R6-1).
    "a step changed nothing, then a gate rejected": lambda p: built(
        p, "settled", 2, F, T, S, "nothing", F, F, S, "work", F, commands=(REJECT,)
    ),
    "a middle step changed nothing, then the last gate rejected": lambda p: built(
        p,
        "settled",
        *(3, F, F, T, S, "work", F, F, S, "nothing", F, F, S, "work", F),
        commands=(REJECT,),
    ),
    "a step changed nothing, then pending work discarded": lambda p: built(
        p,
        "settled",
        *(2, F, F, S, "nothing", F, F, S, "work", "crash", F),
        commands=(DISCARD,),
    ),
    "split, rejected and completed": lambda p: split(
        p, "split", FIRST_WAITS, [*REJECT], [*APPROVE, S, "work", "keep", F]
    ),
    "split, rejected and a later gate waiting": lambda p: split(
        p, "split", BOTH_WAIT, [*REJECT], [*APPROVE, S, "work", F]
    ),
    "split, failed with its work pending and rejected": lambda p: split(
        p, "split", FIRST_WAITS, [*APPROVE, "failed", "work", F], [*REJECT]
    ),
    "split, two steps failed with their work pending": lambda p: split(
        p,
        "split",
        FIRST_WAITS,
        [*APPROVE, "failed", "work", F],
        [*APPROVE, "failed", "work", F],
    ),
    "split three ways, two pending and rejected": lambda p: split(
        p,
        "split",
        FIRST_WAITS,
        [*APPROVE, "failed", "work", F],
        [*APPROVE, "failed", "work", F],
        [*REJECT],
    ),
    "split and open, two later gates waiting": lambda p: split(
        p,
        "split",
        THREE_FIRST_TWO_WAIT,
        [*APPROVE, S, "work", F],
        [*APPROVE, S, "work", F],
    ),
    "split, pending after the last step and rejected": lambda p: split(
        p, "split", FIRST_WAITS, [*APPROVE, S, "work", "crash", F], [*REJECT]
    ),
    "split, pending after the last step and gone on then discarded": lambda p: split(
        p,
        "split",
        FIRST_WAITS,
        [*APPROVE, S, "work", "crash", F],
        [*APPROVE_DIES, *DISCARD],
    ),
    "split, pending after the last step and gone on then accepted": lambda p: split(
        p,
        "split",
        FIRST_WAITS,
        [*APPROVE, S, "work", "crash", F],
        [*APPROVE_DIES, *ACCEPT],
    ),
    "split, its step 2 unfinished elsewhere and rejected": lambda p: split(
        p, "split", FIRST_WAITS, [*APPROVE, "crash"], [*REJECT], elsewhere=0
    ),
    "split, one step accepted and discarded": lambda p: split(
        p, "split", [1, F, S, "work", "crash", F], [*ACCEPT], [*DISCARD]
    ),
    "one step, waiting": lambda p: built(p, "waiting", 1, T, S, "work", F),
    "one step, failed": lambda p: built(p, "ended-unsettled", 1, F, "failed", "work", F),
    "one step, pending": lambda p: built(p, "pending-last", 1, F, S, "work", "crash", F),
    "one step, interrupted": lambda p: built(p, "in-step", 1, F, "crash"),
    "one step, nothing changed": lambda p: built(p, "nothing-kept", 1, F, S, "nothing", F),
    "one step, outside its home": lambda p: not_home(built(p, "waiting", 1, T, S, "work", F)),
}
"""Every state integration/test_flows_matrix.py builds with real performs, but one: "one step, in
the theatre", a run that worked in the theatre, which the model doesn't draw (its changes are
never captured); the end-to-end matrix keeps it."""


def suggestions(text: str) -> list[tuple[str, str]]:
    return SUGGESTED.findall(text)


def _follow(state: Built, why: str, code: str, following: str, short: str) -> str | None:
    """None when following is allowed, or waits as the first refusal said; else what's wrong."""
    then = judge(state, following, short)
    if isinstance(then, Refusal) and not (code in WAIT and then.code in WAIT):
        return f"{why} suggests {following} {short}, refused {then.code}: {then.problem}"
    return None


def unpredicted(state: Built) -> list[str]:
    """Every command a message names, followed, and what went wrong: the refusals' fixes for
    every command naming the performance, its first run and its latest, then status's
    performance notices and the summary's settle line."""
    perf = state.performance
    runs = state.runs()
    refs = {"the performance": perf, "its first run": runs[0], "its latest run": runs[-1]}
    followed: list[tuple[str, str, str, str]] = []
    for verb in COMMANDS:
        for named, ref in refs.items():
            first = judge(state, verb, ref)
            if isinstance(first, Refusal):
                why = f"{verb} {named}: {first.code} ({first.fix!r})"
                followed += [(why, first.code, *s) for s in suggestions(first.fix)]
    status = state.status()
    notices = [n.fix for n in status.notices if n.code.startswith("performance.")]
    settle = " ".join(f"troupe {verb} {perf[:8]}" for verb in state.summary().settle or [])
    for message in [settle, *notices]:
        followed += [(f"the message {message!r}", "", *s) for s in suggestions(message)]
    wrong = [_follow(state, *each) for each in followed]
    return [w for w in wrong if w is not None]


def unanswerable_cues(state: Built) -> list[str]:
    """Every cue status lists can be answered (#553 review r4, R4-3)."""
    return [
        f"status lists a cue for {cue.run[:8]} nobody can answer"
        for cue in state.status().cues
        if isinstance(judge(state, "approve", cue.run[:8]), Refusal)
    ]


def settle_disagrees(state: Built) -> str | None:
    """What the summary says settles it is what the decider allows (#553 review r2, R2-4)."""
    listed = list(state.summary().settle or [])
    allows = [
        v for v in ("accept", "discard") if isinstance(judge(state, v, state.performance), Allowed)
    ]
    return None if listed == allows else f"settle lists {listed}, the decider allows {allows}"


def check(state: Built) -> None:
    """The matrix's claims, on one state."""
    read, _ = state.read()
    if state.phase is not None:
        assert read.phase == state.phase, f"reached {read.phase}"
    hold = state.hold() if state.hold is not None else None
    if hold is not None:
        hold.__enter__()
        assert state.read()[1].driven
    try:
        wrong = unpredicted(state)
    finally:
        if hold is not None:
            hold.__exit__(None, None, None)
    if state.hold is None:
        wrong += unanswerable_cues(state)
    assert not wrong, "\n".join(wrong)
    summary = state.summary()
    if not state.home and summary.outcome is None:
        # Open outside its home: unfinished there, its cue not offered here (#553 review r3, R3-2).
        assert summary.state == "unfinished-elsewhere", summary.state
        assert not [c for c in state.status().cues if c.run in summary.runs]
    disagrees = settle_disagrees(state)
    assert disagrees is None, disagrees


@pytest.mark.parametrize("name", list(STATES))
def test_every_suggestion_a_message_makes_is_allowed(tmp_path: Path, name: str) -> None:
    check(STATES[name](tmp_path))


# Planted wrong decisions (#587 design D1): each makes the matrix's check fail on a state it
# covers, so the check above can catch what it's for.


def test_the_matrix_fails_when_the_decider_refuses_what_a_fix_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = flow.decide

    def wrong(state: flow.FlowState, command: flow.Command) -> Allowed | Refusal:
        if isinstance(command, flow.Discard):
            return Refusal("run.changes-settled", "planted", "Nothing more can be done.")
        return real(state, command)

    monkeypatch.setattr(flow, "decide", wrong)
    with pytest.raises(AssertionError):
        check(STATES["failed, holding work"](tmp_path))


def test_the_matrix_fails_when_the_summarys_settle_line_disagrees_with_the_decider(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from troupe.core.runs import queries

    real = queries.summarise_performance

    def wrong(*args: object, **kwargs: object) -> object:
        summary = real(*args, **kwargs)  # type: ignore[arg-type]
        return type(summary).from_data({**summary.to_data(), "settle": ["accept"]})

    monkeypatch.setattr(queries, "summarise_performance", wrong)
    with pytest.raises(AssertionError):
        check(STATES["completed with nothing kept"](tmp_path))


def test_the_matrix_fails_when_status_lists_a_cue_nobody_here_can_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from troupe.core.runs import queries

    monkeypatch.setattr(queries, "_answerable_here", lambda *_: True)
    with pytest.raises(AssertionError):
        check(STATES["outside its home"](tmp_path))


# Review r5's findings, each on the state the matrix builds for it (moved here from
# integration/test_flows_matrix.py, #587's test layers)


def test_pending_work_beside_a_reject_on_another_branch_is_split_and_discarded(
    tmp_path: Path,
) -> None:
    # R5-1: it read settled, and accept and discard broke the schema with settled "pending".
    state = STATES["split, pending after the last step and rejected"](tmp_path)
    summary = state.summary()
    assert (summary.state, summary.outcome) == ("split", "rejected")
    assert [(part.step, part.seq, part.state) for part in summary.open or []] == [
        ("actor2", 2, "pending")
    ]
    for verb in ("accept", "approve"):
        with pytest.raises(TroupeError) as refused:
            state.run(verb, state.performance[:8], rehearse=False)
        assert refused.value.code == "performance.split"
    state.run("discard", state.performance[:8], rehearse=False)
    # Every run settled, nothing open; still split, as its chain forked (owner, 2026-11-30,
    # "B: exact chain"): a history that wasn't one line never becomes one.
    after = state.summary()
    assert (after.state, after.outcome, after.open) == ("split", "rejected", [])


def test_a_rehearsed_discard_changes_nothing_this_clone_reads(tmp_path: Path) -> None:
    # R5-2: the settle lock was made in the run's lease directory, so a rehearsal turned a run
    # unfinished elsewhere into an interrupted one.
    state = STATES["progress elsewhere, its step unfinished there"](tmp_path)
    before = state.read()[1]
    rehearsed = state.run("discard", state.performance[:8], rehearse=True)
    assert state.read()[1] == before
    discarded = state.run("discard", state.performance[:8], rehearse=False)
    assert rehearsed.worktree == discarded.worktree
    assert discarded.worktree != "None"


def test_discarding_a_flow_gone_on_names_the_worktree_it_removes(tmp_path: Path) -> None:
    # R5-2: its holder's changes, settled as approved, carry no worktree, so the result said
    # "removed None"; it names what it removes. That git really removes it is
    # integration/test_flows_matrix.py's, on the same state.
    state = STATES["gone on, stopped here between steps"](tmp_path)
    holder = state.runs()[0]
    discarded = state.run("discard", state.performance[:8], rehearse=False)
    assert discarded.worktree == f".troupe/local/worktrees/{holder}"
    assert state.git is not None
    assert ("remove_worktree", tmp_path / discarded.worktree) in state.git.calls


def test_a_split_performances_run_unfinished_elsewhere_is_named_and_discarded(
    tmp_path: Path,
) -> None:
    # R5-3: discard refused it, while the refusal and the notice named discard or nothing.
    state = STATES["split, its step 2 unfinished elsewhere and rejected"](tmp_path)
    summary = state.summary()
    assert [part.state for part in summary.open or []] == ["unfinished-elsewhere"]
    assert summary.settle == ["discard"]
    state.run("discard", state.performance[:8], rehearse=False)
    after = state.summary()
    assert (after.state, after.outcome, after.open) == ("split", "rejected", [])


def test_an_open_split_performance_outside_its_home_names_discard_there(tmp_path: Path) -> None:
    # R5-4: it said to answer it in the clone that ran it, where only discard works.
    state = not_home(STATES["split and open, two later gates waiting"](tmp_path))
    with pytest.raises(TroupeError) as refused:
        state.run("approve", state.performance[:8], rehearse=False)
    assert refused.value.code == "performance.elsewhere"
    assert f"troupe discard {state.performance[:8]} there" in refused.value.fix
    assert "Answer it" not in refused.value.fix


JUDGED = (
    "failed, holding work",
    "waiting at a middle step",
    "settled, rejected",
    "outside its home",
    "split, pending after the last step and rejected",
)


@pytest.mark.parametrize("name", JUDGED)
def test_a_judged_refusal_is_what_the_handler_raises(tmp_path: Path, name: str) -> None:
    # The matrix's judge (checks, then the decider) refuses exactly as each real handler does,
    # for every command naming the performance (moved from integration/test_flows_matrix.py,
    # where it was one command on one state; #587's test layers).
    state = STATES[name](tmp_path)
    refused = 0
    for verb in COMMANDS:
        judged = judge(state, verb, state.performance)
        if not isinstance(judged, Refusal):
            continue
        refused += 1
        with pytest.raises(TroupeError) as raised:
            state.run(verb, state.performance, rehearse=False)
        assert (raised.value.code, raised.value.fix) == (judged.code, judged.fix), verb
    assert refused


def test_the_models_capture_check_catches_a_capture_that_drifted() -> None:
    # The states above are only as true as the model's capture; test_flows_perform.py ties it to
    # real performs with capture_disagrees. A planted drift (#587 design D1): a middle step that
    # changed nothing recorded with work so far, which the model says it never has.
    counts = {"added": 0, "modified": 0, "deleted": 0, "leftOut": 0}
    real: list[dict[str, Any] | None] = [
        {"diff": "d", **counts},
        {"sofar": "s", **counts},
        {"diff": "d", "sofar": "s"},
    ]
    assert capture_disagrees(real, ("work", "nothing", "work")) == [
        "step 2 (nothing): ['added', 'deleted', 'leftOut', 'modified', 'sofar']"
    ]
    real[1] = dict(counts)
    assert capture_disagrees(real, ("work", "nothing", "work")) == []
