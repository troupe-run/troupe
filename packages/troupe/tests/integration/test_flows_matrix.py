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
    home: bool = True
    """False once this clone is no longer its home: open, it reads unfinished elsewhere."""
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


def _pending_last(
    repo: Repo,
    monkeypatch: pytest.MonkeyPatch,
    *,
    steps: int = 2,
    actors: tuple[str, ...] = ("writer", "reviewer"),
) -> Built:
    made = Harness(repo)
    _flow(made, *[{"actor": name} for name in actors][:steps])
    real = handling.record

    def fails(store: Any, emits: Any, results: Any, commands: Any, **kw: Any) -> None:  # noqa: ANN401
        if any(e.method == "accept_changes" and e.lineage == "troupe" for e in emits):
            raise TroupeError(
                "vcs.failed",
                problem="disk full",
                fix="f",
                details={"command": "x", "exitStatus": 1},
            )
        real(store, emits, results, commands, **kw)

    monkeypatch.setattr(handling, "record", fails)
    with pytest.raises(TroupeError):
        run_flow(made, "f")
    monkeypatch.undo()
    repo.git("checkout", "--", ".")  # troupe's keep applied the files before its record failed
    return Built(made, _performance_of(made), "pending-last")


def _then(built: Built, command: str, phase: str) -> Built:
    """``built``, then ``command`` naming its performance, for real, in its home."""
    run(built.made, command, built.performance[:8], rehearse=False)
    built.phase = phase
    return built


def _not_home(built: Built) -> Built:
    first = runs_of(built.made, built.performance)[0]
    shutil.rmtree(lease_dir(built.made.repo.path, first))
    built.home = False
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

    def fails(store: Any, emits: Any, results: Any, commands: Any, **kw: Any) -> None:  # noqa: ANN401
        if any(e.method == "accept_changes" and e.lineage == "troupe" for e in emits):
            raise TroupeError(
                "vcs.failed",
                problem="disk full",
                fix="f",
                details={"command": "x", "exitStatus": 1},
            )
        real(store, emits, results, commands, **kw)

    monkeypatch.setattr(handling, "record", fails)
    with pytest.raises(TroupeError):
        run_flow(made, "solo")
    monkeypatch.undo()
    repo.git("checkout", "--", ".")
    return Built(made, _performance_of(made), "pending-last")


Branch = str | Callable[[Harness, str], object]
"""What one branch does to a performance: a command, or anything else done in its home."""


def _split(built: Built, *ends: Branch) -> Built:
    """Carried on along one branch per command in ``ends``, each in its home, then all merged:
    a split performance (#553 review r4; owner, 2026-11-30, "One idea: 'split'")."""
    repo = built.made.repo
    repo.commit_all("before the branches")
    branch = repo.git("branch", "--show-current").strip()
    others = [f"other{n}" for n in range(1, len(ends))]
    for other in others:
        repo.git("branch", other)
    for name, command in zip([branch, *others], ends, strict=True):
        repo.git("switch", "-q", name)
        if isinstance(command, str):
            run(built.made, command, built.performance[:8], rehearse=False)
        else:
            command(built.made, built.performance)
        repo.commit_all(f"a branch's end on {name}")
    repo.git("switch", "-q", branch)
    for other in others:
        repo.git("merge", "-q", "--no-edit", other)
    built.phase = "split"
    return built


def _left_pending(monkeypatch: pytest.MonkeyPatch) -> Branch:
    """approve carries the flow to its last step, whose work troupe never keeps (its record of
    the keep fails): pending after the last step, on this branch."""

    def branch(made: Harness, perf: str) -> None:
        real = handling.record

        def fails(store: Any, emits: Any, results: Any, commands: Any, **kw: Any) -> None:  # noqa: ANN401
            if any(e.method == "accept_changes" and e.lineage == "troupe" for e in emits):
                _vcs_fails()
            real(store, emits, results, commands, **kw)

        monkeypatch.setattr(handling, "record", fails)
        with pytest.raises(TroupeError):
            run(made, "approve", perf[:8], rehearse=False)
        monkeypatch.undo()
        made.repo.git("checkout", "--", ".")

    return branch


def _gone_on_then(command: str, monkeypatch: pytest.MonkeyPatch) -> Branch:
    """approve lets step 1's work go on, its perform dies before step 2 starts, then
    ``command`` settles what's left, on this branch."""

    def branch(made: Harness, perf: str) -> None:
        async def dies(*args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
            raise _Killed()

        # approve records the approval, then carries the flow on: dying there leaves step 1
        # gone on, step 2 not started.
        monkeypatch.setattr(carry_on, "_drive", dies)
        with pytest.raises(_Killed):
            run(made, "approve", perf[:8], rehearse=False)
        monkeypatch.undo()
        run(made, command, perf[:8], rehearse=False)

    return branch


def _unfinished_elsewhere(made: Harness, perf: str) -> None:
    """approve starts step 2, whose perform dies in it, and its lease is gone: its run has no
    end and reads unfinished elsewhere, on this branch."""
    killer = _vcs_wrapped(made.repo, "capture", _nth(1, _kill))
    with pytest.raises(_Killed):
        settle(killer, carry_on.approve, m.ApproveRequest.from_data({"run": perf[:8]}))
    store = made.backends().event_store(made.session())
    state, _ = handling.read_state(store, made.repo.path, perf)
    shutil.rmtree(lease_dir(made.repo.path, state.latest.run_id))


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
    "pending after the last step, outside its home": lambda r, m: _not_home(_pending_last(r, m)),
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
    # A step that changed nothing, walked past unsettled, below a reject or a discard: one line,
    # never split (#553 review r6, R6-1).
    "a step changed nothing, then a gate rejected": lambda r, _: _then(
        _waiting(r, {"actor": "idle"}, {"actor": "writer", **DIRECTOR}), "reject", "settled"
    ),
    "a middle step changed nothing, then the last gate rejected": lambda r, _: _then(
        _waiting(r, {"actor": "writer"}, {"actor": "idle"}, {"actor": "reviewer", **DIRECTOR}),
        "reject",
        "settled",
    ),
    "a step changed nothing, then pending work discarded": lambda r, m: _then(
        _pending_last(r, m, actors=("idle", "writer")), "discard", "settled"
    ),
    "split, rejected and completed": lambda r, _: _split(
        _waiting(r, {"actor": "writer", **DIRECTOR}, {"actor": "reviewer"}), "reject", "approve"
    ),
    "split, rejected and a later gate waiting": lambda r, _: _split(
        _waiting(r, {"actor": "writer", **DIRECTOR}, {"actor": "reviewer", **DIRECTOR}),
        "reject",
        "approve",
    ),
    "split, failed with its work pending and rejected": lambda r, _: _split(
        _waiting(r, {"actor": "writer", **DIRECTOR}, {"actor": "breaker"}), "approve", "reject"
    ),
    "split, two steps failed with their work pending": lambda r, _: _split(
        _waiting(r, {"actor": "writer", **DIRECTOR}, {"actor": "breaker"}), "approve", "approve"
    ),
    "split three ways, two pending and rejected": lambda r, _: _split(
        _waiting(r, {"actor": "writer", **DIRECTOR}, {"actor": "breaker"}),
        "approve",
        "approve",
        "reject",
    ),
    "split and open, two later gates waiting": lambda r, _: _split(
        _waiting(
            r,
            {"actor": "writer", **DIRECTOR},
            {"actor": "reviewer", **DIRECTOR},
            {"actor": "tester"},
        ),
        "approve",
        "approve",
    ),
    "split, pending after the last step and rejected": lambda r, m: _split(
        _waiting(r, {"actor": "writer", **DIRECTOR}, {"actor": "reviewer"}),
        _left_pending(m),
        "reject",
    ),
    "split, pending after the last step and gone on then discarded": lambda r, m: _split(
        _waiting(r, {"actor": "writer", **DIRECTOR}, {"actor": "reviewer"}),
        _left_pending(m),
        _gone_on_then("discard", m),
    ),
    "split, pending after the last step and gone on then accepted": lambda r, m: _split(
        _waiting(r, {"actor": "writer", **DIRECTOR}, {"actor": "reviewer"}),
        _left_pending(m),
        _gone_on_then("accept", m),
    ),
    "split, its step 2 unfinished elsewhere and rejected": lambda r, _: _split(
        _waiting(r, {"actor": "writer", **DIRECTOR}, {"actor": "reviewer"}),
        _unfinished_elsewhere,
        "reject",
    ),
    "split, one step accepted and discarded": lambda r, m: _split(
        _one_step_pending(r, m), "accept", "discard"
    ),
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


def _fingerprint(repo: Repo) -> tuple[str, frozenset[tuple[str, bytes]], frozenset[str]]:
    """What a command could change: the working tree's state in git, every recorded event, this
    clone's .troupe/local (leases, went-on, but not settle locks or worktrees' contents; #553
    review r5, R5-2), and the worktrees there are."""
    troupe = repo.path / ".troupe"
    local = troupe / "local"
    events = frozenset(
        (str(path.relative_to(troupe)), path.read_bytes())
        for path in [*(troupe / "events").rglob("*"), *local.rglob("*")]
        if path.is_file()
        and not path.is_relative_to(local / "worktrees")
        and not path.is_relative_to(local / "settle")
    ) | frozenset(
        (str(path.relative_to(troupe)), b"<dir>")
        for path in local.rglob("*")
        if path.is_dir()
        and not path.is_relative_to(local / "worktrees")
        and not path.is_relative_to(local / "settle")
    )
    worktrees = troupe / "local" / "worktrees"
    present = frozenset(p.name for p in worktrees.iterdir()) if worktrees.exists() else frozenset()
    return repo.git("status", "--porcelain=v1", "--untracked-files=all"), events, present


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _follow(made: Harness, whys: list[str], waits: bool, following: str, short: str) -> str | None:
    """None when following succeeds, or waits as the first refusal said (``waits``); else what
    went wrong, naming every message in ``whys`` that suggested it."""
    then = judge(made, following, short)
    label = f"{' and '.join(whys)} suggest{'s' if len(whys) == 1 else ''} {following} {short}"
    if isinstance(then, Refusal):
        if waits and then.code in WAIT:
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
    before = _fingerprint(repo)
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
        status = made.status()
        notices = [n.fix for n in status.notices if n.code.startswith("performance.")]
        for message in [*built.messages, _settle_line(built), *notices]:
            for following, short in suggestions(message):
                followed.append((f"the message {message!r}", "", following, short))
        # A follow-up's outcome depends only on the command, the ref and whether the first refusal
        # said to wait, and judging and rehearsing change nothing (the fingerprint below), so each
        # is followed once, naming every message that suggested it (#587, suite-speed design D1).
        groups: dict[tuple[str, str, bool], list[str]] = {}
        for why, code, following, short in followed:
            groups.setdefault((following, short, code in WAIT), []).append(why)
        for (following, short, waits), whys in groups.items():
            wrong = _follow(made, whys, waits, following, short)
            if wrong is not None:
                unpredicted.append(wrong)
            elif not isinstance(judge(made, following, short), Refusal):
                allowed.append(following)
    finally:
        if hold is not None:
            hold.__exit__(None, None, None)
    for cue in made.status().cues if built.hold is None else []:
        # Every cue status lists can be answered (#553 review r4, R4-3).
        if isinstance(judge(made, "approve", cue.run[:8]), Refusal):
            unpredicted.append(f"status lists a cue for {cue.run[:8]} nobody can answer")
    assert not unpredicted, "\n".join(unpredicted)
    # What the summary says settles it is what the decider allows (#553 review r2, R2-4).
    store = made.backends().event_store(made.session())
    summary = queries.summarise_performance(store, perf, repo.path)
    if not built.home and summary.outcome is None:
        # Open outside its home: unfinished there, its cue not offered here (#553 review r3, R3-2).
        assert summary.state == "unfinished-elsewhere", summary.state
        assert not [c for c in made.status().cues if c.run in summary.runs]
    listed = list(summary.settle or [])
    allows = [v for v in ("accept", "discard") if isinstance(judge(made, v, perf), Allowed)]
    assert listed == allows, (listed, allows)
    if allowed and built.hold is None:
        # One allowed follow-up, for real, on the state as built: judging and rehearsing record
        # and change nothing, as the fingerprint shows, so it needn't be built again.
        assert _fingerprint(repo) == before, "judging or rehearsing changed the state"
        run(made, allowed[0], perf[:8], rehearse=False)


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


# Review r5's findings, each on the state the matrix builds for it


def _summary(built: Built) -> m.PerformanceSummary:
    store = built.made.backends().event_store(built.made.session())
    return queries.summarise_performance(store, built.performance, built.made.repo.path)


def test_pending_work_beside_a_reject_on_another_branch_is_split_and_discarded(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    # R5-1: it read settled, and accept and discard broke the schema with settled "pending".
    built = STATES["split, pending after the last step and rejected"](repo, monkeypatch)
    summary = _summary(built)
    assert (summary.state, summary.outcome) == ("split", "rejected")
    assert [(part.step, part.state) for part in summary.open or []] == [(2, "pending")]
    for command in ("accept", "approve"):
        with pytest.raises(TroupeError) as refused:
            run(built.made, command, built.performance[:8], rehearse=False)
        assert refused.value.code == "performance.split"
    run(built.made, "discard", built.performance[:8], rehearse=False)
    # Every run settled, nothing open; still split, as its chain forked (owner, 2026-11-30,
    # "B: exact chain"): a history that wasn't one line never becomes one.
    after = _summary(built)
    assert (after.state, after.outcome, after.open) == ("split", "rejected", [])


def test_a_rehearsed_discard_changes_nothing_this_clone_reads(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    # R5-2: the settle lock was made in the run's lease directory, so a rehearsal turned a run
    # unfinished elsewhere into an interrupted one.
    built = STATES["progress elsewhere, its step unfinished there"](repo, monkeypatch)
    store = built.made.backends().event_store(built.made.session())
    before = handling.read_state(store, repo.path, built.performance)[1]
    rehearsed = run(built.made, "discard", built.performance[:8], rehearse=True)
    assert handling.read_state(store, repo.path, built.performance)[1] == before
    discarded = run(built.made, "discard", built.performance[:8], rehearse=False)
    assert rehearsed.worktree == discarded.worktree
    assert discarded.worktree != "None"


def test_discarding_a_flow_gone_on_names_the_worktree_it_removed(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    # R5-2: its holder's changes, settled as approved, carry no worktree, so the result said
    # "removed None"; it names what was removed, and nothing once nothing is left.
    built = STATES["gone on, stopped here between steps"](repo, monkeypatch)
    holder = runs_of(built.made, built.performance)[0]
    discarded = run(built.made, "discard", built.performance[:8], rehearse=False)
    assert discarded.worktree == f".troupe/local/worktrees/{holder}"
    assert not (repo.path / discarded.worktree).exists()


def test_a_split_performances_run_unfinished_elsewhere_is_named_and_discarded(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    # R5-3: discard refused it, while the refusal and the notice named discard or nothing.
    built = STATES["split, its step 2 unfinished elsewhere and rejected"](repo, monkeypatch)
    summary = _summary(built)
    assert [part.state for part in summary.open or []] == ["unfinished-elsewhere"]
    assert summary.settle == ["discard"]
    run(built.made, "discard", built.performance[:8], rehearse=False)
    # Every run settled, nothing open; still split, as its chain forked (owner, 2026-11-30,
    # "B: exact chain"): a history that wasn't one line never becomes one.
    after = _summary(built)
    assert (after.state, after.outcome, after.open) == ("split", "rejected", [])


def test_an_open_split_performance_outside_its_home_names_discard_there(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    # R5-4: it said to answer it in the clone that ran it, where only discard works.
    built = _not_home(STATES["split and open, two later gates waiting"](repo, monkeypatch))
    with pytest.raises(TroupeError) as refused:
        run(built.made, "approve", built.performance[:8], rehearse=False)
    assert refused.value.code == "performance.elsewhere"
    assert f"troupe discard {built.performance[:8]} there" in refused.value.fix
    assert "Answer it" not in refused.value.fix


def test_a_merge_landing_while_performed_keeps_nothing_and_names_only_discard(
    repo: Repo,
) -> None:
    # R6-2 and the live-perform guard (#553 review r5, r6): a merged branch brings in another
    # run of step 1 while the step's work is captured; troupe's turn keeps nothing, perform
    # exits 1, and every command it names would go through. The other branch parted just after
    # the performance started and recorded its run there, so the chain forks (owner,
    # 2026-11-30, "B: exact chain").
    import asyncio
    from uuid import uuid4

    from gitrepo import Repo as GitRepo
    from runtesting import STAGE
    from storetesting import git_service

    # The other branch: this repository as it is while the step runs, after the performance
    # started (a branch's history can only part from it after that).
    elsewhere = GitRepo(repo.path.parent / "elsewhere", repo.env)
    events = repo.path / ".troupe" / "events"
    from troupe.core.runs.aggregate import Run
    from troupe.core.runs.perform import perform

    holder: dict[str, Any] = {}

    def merged_meanwhile(real: Callable[..., Any], *args: Any) -> Any:  # noqa: ANN401
        captured = real(*args)
        # The other branch parted just after the performance started: its copy of this step's
        # segment holds only the start batch (the header, then Performance and Run Started).
        shutil.copytree(repo.path, elsewhere.path)
        for segment in (elsewhere.path / ".troupe" / "events").glob("*.jsonl"):
            lines = segment.read_text().splitlines(keepends=True)
            if any("Performance.Started" in line for line in lines):
                segment.write_text("".join(lines[:3]))
        store = git_service(elsewhere)
        perf = _performance_of(holder["made"])
        other = str(uuid4())
        run_ = Run(
            run_id=other,
            actor="solo",
            runner_requested="scripted",
            stage=STAGE,
            effect_check={"kind": "none"},
            direction="sha256:" + "a" * 64,
            config=["sha256:" + "b" * 64],
            workspace={
                "kind": "worktree",
                "path": f".troupe/local/worktrees/{other}",
                "base": "c0ffee" + "0" * 34,
                "dirty": False,
            },
            on_context_full={"value": "fail", "source": "default"},
            step=1,
            approvers={"value": ["troupe", "director"], "source": "default"},
        )
        store.command(via="cli", performance=perf).record(list(run_.collect_events()))
        for segment in (elsewhere.path / ".troupe" / "events").glob("*.jsonl"):
            if not (events / segment.name).exists():
                shutil.copyfile(segment, events / segment.name)  # the merge brings it in
        return captured

    made = _vcs_wrapped(repo, "capture", merged_meanwhile)
    holder["made"] = made
    actor(made, "solo", INIT, write("src/a.txt", "written\n"), OK)
    request = m.PerformRequest.from_data({"actor": "solo"})
    result = asyncio.run(perform(request, made.session(), made.send, backends=made.backends()))
    assert result.performance is not None
    assert result.performance.state == "split"
    assert (repo.path / "src" / "a.txt").read_text() != "written\n"  # troupe kept nothing
    err = io.StringIO()
    code = cli._performed(result.to_data(), io.StringIO(), err, flow=False)
    assert int(code) == 1
    named = suggestions(err.getvalue())
    assert [verb for verb, _ in named] == ["discard"]
    for verb, short in named:
        assert isinstance(judge(made, verb, short), Allowed)
