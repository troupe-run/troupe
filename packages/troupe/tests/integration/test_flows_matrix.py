"""The follow-the-suggestion matrix (spec: commands, flows; #553 decider, owner decision 13; review
r1, R1-6): build each state a performance can be in, ask every command of it, naming the
performance, its first run and its latest, and follow every command a message names: a refusal's
fix, perform's error exit, and what its summary says settles it. Each must succeed, unless the
first refusal said to wait and try again.

A command is judged as its handler judges it, before anything changes: the checks only this clone
makes, then the decider. Every follow-up the judge allows is also run through its real handler as
a rehearsal, and one allowed follow-up per state is run for real, on the state built again.
"""

import io
import re
import shutil
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from flowtesting import FAIL, actor, flow, run_flow, runs_of, settle, three_steps
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, committed
from troupe.cli import commands as cli
from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.events.decider import Allowed, Refusal
from troupe.core.runs import carry_on, changes, gate, handling, queries
from troupe.core.runs import flow as decider
from troupe.core.runs.backends import PERFORM_PID_FILE, lease_dir
from troupe.core.runs.queries import claim_performance

COMMANDS = ("approve", "reject", "accept", "discard", "diff")
SUGGESTED = re.compile(r"troupe (approve|reject|accept|discard|diff) ([0-9a-f]{8})(?! there)")
"""A command a message names for this clone; one it names for "there" (the clone that ran it)
isn't."""
WAIT = ("performance.running", "performance.lock-held")
"""Refusals whose fix says to wait and try again: what they name is refused alike meanwhile."""


@dataclass
class Built:
    made: Harness
    performance: str
    phase: str | None = None
    hold: Callable[[], Any] | None = None
    messages: list[str] = field(default_factory=list)
    """Other messages that name commands: perform's error exit."""


def judge(made: Harness, command: str, ref_text: str) -> Allowed | Refusal:
    """What ``command`` naming ``ref_text`` would do: its checks, then the decider."""
    store = made.backends().event_store(made.session())
    try:
        ref = handling.resolve_command_ref(store, ref_text)
        state, local = handling.read_state(store, made.repo.path, ref.performance)
    except TroupeError as error:
        return Refusal.of(error)
    for check in handling.checks_for(ref, command):
        refused = check(state, local, held=False)
        if refused is not None:
            return refused
    commands: dict[str, decider.Command] = {
        "approve": decider.Approve(ref),
        "reject": decider.Reject(ref),
        "accept": decider.Accept(ref),
        "discard": decider.Discard(ref),
        "diff": decider.Diff(ref),
    }
    return decider.decide(state, commands[command])


HANDLERS: dict[str, tuple[Any, Any]] = {
    "approve": (carry_on.approve, m.ApproveRequest),
    "reject": (gate.reject, m.RejectRequest),
    "accept": (changes.accept, m.AcceptRequest),
    "discard": (changes.discard, m.DiscardRequest),
    "diff": (changes.diff, m.DiffRequest),
}


def run(made: Harness, command: str, ref_text: str, *, rehearse: bool) -> Any:  # noqa: ANN401
    handler, request = HANDLERS[command]
    data: dict[str, Any] = {"run": ref_text}
    if rehearse and command != "diff":
        data["rehearse"] = True
    return settle(Harness(made.repo), handler, request.from_data(data))


def suggestions(text: str) -> list[tuple[str, str]]:
    return [(c, r) for c, r in SUGGESTED.findall(text)]


# Building the states


def _performance_of(made: Harness) -> str:
    started = (u for u in made.updates if u.get("kind") == "performance-started")
    return str(next(started)["performanceId"])


def _vcs_wrapped(made_repo: Repo, method: str, behave: Callable[..., Any]) -> Harness:
    def wrap(store: Any) -> Any:  # noqa: ANN401
        inner = store.vcs

        class _Vcs:
            def __getattr__(self, name: str) -> Any:  # noqa: ANN401
                if name == method:
                    return lambda *args: behave(getattr(inner, name), *args)
                return getattr(inner, name)

        store.vcs = _Vcs()
        return store

    return Harness(made_repo, store_wrapper=wrap)


class _Killed(BaseException):
    """perform dying (SIGKILL, power loss)."""


def _nth(call: int, then: Callable[[], Any]) -> Callable[..., Any]:
    seen = {"n": 0}

    def behave(real: Callable[..., Any], *args: Any) -> Any:  # noqa: ANN401
        seen["n"] += 1
        return then() if seen["n"] == call else real(*args)

    return behave


def _kill() -> None:
    raise _Killed()


def _vcs_fails() -> None:
    raise TroupeError(
        "vcs.failed",
        problem="git failed",
        fix="Check the disk.",
        details={"command": "git", "exitStatus": 128},
    )


def _flow(made: Harness, *steps: dict[str, Any]) -> None:
    three_steps(made)
    actor(made, "breaker", INIT, write("src/b.txt", "broken\n"), FAIL)
    actor(made, "undoer", INIT, write("src/a.txt", "one\n"), OK)
    actor(made, "idle", INIT, OK)
    flow(made, "f", list(steps))


def _gone_on(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> Built:
    # perform dies after step 1 let its work go on, before step 2 starts.
    real = decider.decide_advance

    def dies(move: decider.Advance) -> Allowed:
        decided = real(move)
        if (decided.result or {}).get("move") == "start":
            raise _Killed()
        return decided

    monkeypatch.setattr(decider, "decide_advance", dies)
    made = Harness(repo)
    _flow(made, {"actor": "writer"}, {"actor": "reviewer"}, {"actor": "tester"})
    with pytest.raises(_Killed):
        run_flow(made, "f")
    monkeypatch.undo()
    return Built(made, _performance_of(made), "gone-on")


def _killed_in(repo: Repo, method: str, call: int) -> Built:
    made = _vcs_wrapped(repo, method, _nth(call, _kill))
    _flow(made, {"actor": "writer"}, {"actor": "reviewer"}, {"actor": "tester"})
    with pytest.raises(_Killed):
        run_flow(made, "f")
    return Built(made, _performance_of(made), "in-step")


def _waiting(repo: Repo, *steps: dict[str, Any]) -> Built:
    made = Harness(repo)
    _flow(made, *steps)
    return Built(made, run_flow(made, "f").performance_id, "waiting")


def _ended(
    repo: Repo,
    phase: str,
    *steps: dict[str, Any],
    wrap: tuple[str, Callable[..., Any]] | None = None,
) -> Built:
    made = _vcs_wrapped(repo, *wrap) if wrap else Harness(repo)
    _flow(made, *steps)
    built = Built(made, "", phase)
    try:
        run_flow(made, "f")
    except TroupeError as error:
        built.messages.append(error.fix)
    built.performance = _performance_of(made)
    return built


def _pending_last(repo: Repo, monkeypatch: pytest.MonkeyPatch, *, steps: int = 2) -> Built:
    made = Harness(repo)
    _flow(made, *[{"actor": "writer"}, {"actor": "reviewer"}][:steps])
    real = handling.record

    def fails(store: Any, emits: Any, results: Any, commands: Any) -> None:  # noqa: ANN401
        if any(e.method == "accept_changes" and e.lineage == "troupe" for e in emits):
            raise TroupeError(
                "vcs.failed",
                problem="disk full",
                fix="f",
                details={"command": "x", "exitStatus": 1},
            )
        real(store, emits, results, commands)

    monkeypatch.setattr(handling, "record", fails)
    with pytest.raises(TroupeError):
        run_flow(made, "f")
    monkeypatch.undo()
    repo.git("checkout", "--", ".")  # troupe's keep applied the files before its record failed
    return Built(made, _performance_of(made), "pending-last")


def _not_home(built: Built) -> Built:
    first = runs_of(built.made, built.performance)[0]
    shutil.rmtree(lease_dir(built.made.repo.path, first))
    return built


def _driven(built: Built) -> Built:
    @contextmanager
    def holding() -> Iterator[None]:
        with claim_performance(built.made.repo.path, built.performance):
            yield

    built.hold = holding
    return built


def _fault(built: Built) -> Built:
    latest = runs_of(built.made, built.performance)[-1]
    (lease_dir(built.made.repo.path, latest) / PERFORM_PID_FILE).unlink()
    return built


def _fault_unfinished_elsewhere(repo: Repo) -> Built:
    """Its step 2 started elsewhere and has no end: no lease for it here at all."""
    built = _killed_in(repo, "capture", 2)
    latest = runs_of(built.made, built.performance)[-1]
    shutil.rmtree(lease_dir(repo.path, latest))
    return built


def _settled_rejected(repo: Repo) -> Built:
    built = _waiting(repo, {"actor": "writer", "approvers": ["director"]}, {"actor": "reviewer"})
    settle(
        Harness(repo),
        gate.reject,
        m.RejectRequest.from_data({"run": built.performance, "reason": "no"}),
    )
    built.phase = "settled"
    return built


def _one_step(repo: Repo, phase: str, *script: dict[str, Any], **fields: Any) -> Built:  # noqa: ANN401
    made = Harness(repo)
    actor(made, "solo", *script, **fields)
    built = Built(made, "", phase)
    try:
        run_flow(made, "solo")
    except TroupeError as error:
        built.messages.append(error.fix)
    built.performance = _performance_of(made)
    return built


def _one_step_pending(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> Built:
    made = Harness(repo)
    actor(made, "solo", INIT, write("src/a.txt", "written\n"), OK)
    real = handling.record

    def fails(store: Any, emits: Any, results: Any, commands: Any) -> None:  # noqa: ANN401
        if any(e.method == "accept_changes" and e.lineage == "troupe" for e in emits):
            raise TroupeError(
                "vcs.failed",
                problem="disk full",
                fix="f",
                details={"command": "x", "exitStatus": 1},
            )
        real(store, emits, results, commands)

    monkeypatch.setattr(handling, "record", fails)
    with pytest.raises(TroupeError):
        run_flow(made, "solo")
    monkeypatch.undo()
    repo.git("checkout", "--", ".")
    return Built(made, _performance_of(made), "pending-last")


def _one_step_interrupted(repo: Repo) -> Built:
    made = _vcs_wrapped(repo, "capture", _nth(1, _kill))
    actor(made, "solo", INIT, write("src/a.txt", "written\n"), OK)
    with pytest.raises(_Killed):
        run_flow(made, "solo")
    return Built(made, _performance_of(made), "in-step")


ONE_WAITING = (INIT, write("src/a.txt", "written\n"), OK)
DIRECTOR = {"approvers": ["director"]}
FIRST_WAITS = ({"actor": "writer", "approvers": ["director"]}, {"actor": "reviewer"})

Builder = Callable[[Repo, pytest.MonkeyPatch], Built]
STATES: dict[str, Builder] = {
    "gone on, stopped here between steps": _gone_on,
    "stopped in step 2 before its worktree": lambda r, _: _killed_in(r, "add_worktree", 2),
    "stopped in its first step": lambda r, _: _killed_in(r, "capture", 1),
    "waiting at a middle step": lambda r, _: _waiting(r, *FIRST_WAITS, {"actor": "tester"}),
    "waiting at the last step": lambda r, _: _waiting(
        r, {"actor": "writer"}, {"actor": "reviewer", **DIRECTOR}
    ),
    "failed, holding work": lambda r, _: _ended(
        r, "ended-unsettled", {"actor": "writer"}, {"actor": "breaker"}, {"actor": "tester"}
    ),
    "an undo then a step that couldn't start": lambda r, _: _ended(
        r,
        "ended-unsettled",
        {"actor": "writer"},
        {"actor": "undoer"},
        {"actor": "tester"},
        wrap=("add_worktree", _nth(3, _vcs_fails)),
    ),
    "a step that couldn't start, holding work": lambda r, _: _ended(
        r,
        "ended-unsettled",
        {"actor": "writer"},
        {"actor": "reviewer"},
        wrap=("add_worktree", _nth(2, _vcs_fails)),
    ),
    "failed, holding nothing changed": lambda r, _: _ended(
        r, "ended-unsettled", {"actor": "idle"}, {"actor": "breaker"}
    ),
    "uncaptured": lambda r, _: _ended(
        r,
        "ended-unsettled",
        {"actor": "writer"},
        {"actor": "reviewer"},
        wrap=("capture", _nth(2, _vcs_fails)),
    ),
    "completed with nothing kept": lambda r, _: _ended(
        r, "nothing-kept", {"actor": "writer"}, {"actor": "undoer"}
    ),
    "pending after the last step": _pending_last,
    "settled, completed": lambda r, _: _ended(
        r, "settled", {"actor": "writer"}, {"actor": "reviewer"}
    ),
    "settled, rejected": lambda r, _: _settled_rejected(r),
    "driven here": lambda r, _: _driven(
        _ended(r, "ended-unsettled", {"actor": "writer"}, {"actor": "breaker"})
    ),
    "progress recorded elsewhere": lambda r, _: _fault(
        _waiting(r, {"actor": "writer"}, {"actor": "reviewer", **DIRECTOR})
    ),
    "outside its home": lambda r, _: _not_home(_waiting(r, *FIRST_WAITS)),
    "failed, outside its home": lambda r, _: _not_home(
        _ended(r, "ended-unsettled", {"actor": "writer"}, {"actor": "breaker"})
    ),
    "progress elsewhere, its step unfinished there": lambda r, _: _fault_unfinished_elsewhere(r),
    "one step, waiting": lambda r, _: _one_step(r, "waiting", *ONE_WAITING, **DIRECTOR),
    "one step, failed": lambda r, _: _one_step(
        r, "ended-unsettled", INIT, write("src/b.txt", "broken\n"), FAIL
    ),
    "one step, pending": _one_step_pending,
    "one step, interrupted": lambda r, _: _one_step_interrupted(r),
    "one step, nothing changed": lambda r, _: _one_step(r, "nothing-kept", INIT, OK),
    "one step, in the theatre": lambda r, _: _one_step(
        r, "settled", INIT, write("src/c.txt", "here\n"), OK, workspace="theatre"
    ),
    "one step, outside its home": lambda r, _: _not_home(
        _one_step(r, "waiting", *ONE_WAITING, **DIRECTOR)
    ),
}


def _settle_line(built: Built) -> str:
    """What perform's cancelled line, and status, name from the summary's settle field."""
    store = built.made.backends().event_store(built.made.session())
    summary = queries.summarise_performance(store, built.performance, built.made.repo.path)
    short = built.performance[:8]
    return " ".join(f"troupe {verb} {short}" for verb in summary.settle or [])


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _follow(made: Harness, why: str, code: str, following: str, short: str) -> str | None:
    """None when following succeeds, or waits as the first refusal said; else what went wrong."""
    then = judge(made, following, short)
    label = f"{why} suggests {following} {short}"
    if isinstance(then, Refusal):
        if code in WAIT and then.code in WAIT:
            return None
        return f"{label}, refused {then.code}: {then.problem}"
    try:
        run(made, following, short, rehearse=True)
    except TroupeError as error:
        if error.code not in WAIT:
            return f"{label}, allowed, but its rehearsal is refused {error.code}: {error.problem}"
    return None


@pytest.mark.parametrize("name", list(STATES))
def test_every_suggestion_a_message_makes_would_succeed(
    repo: Repo, name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = STATES[name](repo, monkeypatch)
    made, perf = built.made, built.performance
    store = made.backends().event_store(made.session())
    state, _ = handling.read_state(store, repo.path, perf)
    if built.phase is not None:
        assert state.phase == built.phase, f"{name} reached {state.phase}"
    runs = [view.run_id for view in state.runs]
    refs = {"the performance": perf, "its first run": runs[0], "its latest run": runs[-1]}
    hold = built.hold() if built.hold is not None else None
    if hold is not None:
        hold.__enter__()
        assert handling.read_state(store, repo.path, perf)[1].driven
    unpredicted: list[str] = []
    allowed: list[str] = []
    try:
        followed: list[tuple[str, str, str, str]] = []
        for command in COMMANDS:
            for named, ref in refs.items():
                first = judge(made, command, ref)
                if isinstance(first, Refusal):
                    why = f"{command} {named}: {first.code} ({first.fix!r})"
                    for following, short in suggestions(first.fix):
                        followed.append((why, first.code, following, short))
        for message in [*built.messages, _settle_line(built)]:
            for following, short in suggestions(message):
                followed.append((f"the message {message!r}", "", following, short))
        for why, code, following, short in followed:
            wrong = _follow(made, why, code, following, short)
            if wrong is not None:
                unpredicted.append(wrong)
            elif not isinstance(judge(made, following, short), Refusal):
                allowed.append(following)
    finally:
        if hold is not None:
            hold.__exit__(None, None, None)
    assert not unpredicted, "\n".join(unpredicted)
    # What the summary says settles it is what the decider allows (#553 review r2, R2-4).
    store = made.backends().event_store(made.session())
    listed = list(queries.summarise_performance(store, perf, repo.path).settle or [])
    allows = [v for v in ("accept", "discard") if isinstance(judge(made, v, perf), Allowed)]
    assert listed == allows, (listed, allows)
    if allowed and built.hold is None:
        # One allowed follow-up, for real, on the state built again.
        following = allowed[0]
        again = STATES[name](committed(repo.path.parent / "again"), monkeypatch)
        run(again.made, following, again.performance[:8], rehearse=False)


def test_a_judged_refusal_is_what_the_handler_raises(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = STATES["failed, holding work"](repo, monkeypatch)
    judged = judge(built.made, "approve", built.performance)
    assert isinstance(judged, Refusal)
    with pytest.raises(TroupeError) as refused:
        run(built.made, "approve", built.performance, rehearse=False)
    assert (refused.value.code, refused.value.fix) == (judged.code, judged.fix)


def test_a_cancelled_flows_closing_line_names_what_its_summary_says() -> None:
    stderr = io.StringIO()
    perf = "9" * 8 + "-0000-4000-8000-000000000000"
    run_id = "0" * 8 + "-1111-4111-8111-111111111111"
    result: dict[str, Any] = {
        "run": {"runId": run_id, "performanceId": perf, "outcome": "succeeded", "step": 1},
        "performance": {"outcome": "cancelled", "settle": ["discard"]},
    }
    cli._performed(result, io.StringIO(), stderr, flow=True)
    assert [s[0] for s in suggestions(stderr.getvalue())] == ["discard"]
