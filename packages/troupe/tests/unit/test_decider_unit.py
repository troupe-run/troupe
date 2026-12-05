"""The decider primitive (spec: commands; Decision troupe#562): checks only refuse, a command is
decided again inside its claim and lock, effects run in their phases around one record, and what
a decision continues with runs after the lock is let go, still under the claim."""

import contextlib
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

import pytest

from troupe.core.errors import TroupeError
from troupe.core.events.decider import (
    Allowed,
    Continue,
    Effect,
    EffectResult,
    Emit,
    Handler,
    Refusal,
    resolve,
    run_effects,
)


def logged(log: list[str], entry: str, result: str) -> str:
    log.append(entry)
    return result


REFUSED = Refusal(
    "run.changes-settled",
    "It was settled.",
    "Nothing more can be done.",
    {"run": "r", "settled": "accepted", "at": "2026-11-29T00:00:00.000Z"},
)


@dataclass
class Box:
    """A boundary whose state the test changes between reads, recording what happens."""

    state: str = "open"
    log: list[str] = field(default_factory=list)

    def read(self) -> tuple[str, str]:
        self.log.append(f"read {self.state}")
        return self.state, "here"


def decide(state: str) -> Allowed | Refusal:
    return Allowed(emits=(Emit(uuid4(), "settle"),)) if state == "open" else REFUSED


def test_a_check_can_refuse_before_anything_is_decided() -> None:
    box = Box()

    def elsewhere(state: str, local: str, *, held: bool) -> Refusal | None:
        return Refusal("performance.running", "Not here.", "Answer it there.", {"performance": "p"})

    handler: Handler[str, str, str] = Handler(
        read=box.read, decide=decide, execute=lambda s, d: "done", checks=[elsewhere]
    )
    with pytest.raises(TroupeError) as refused:
        handler.handle()
    assert refused.value.code == "performance.running"
    assert box.log == ["read open"]


def test_a_check_that_passes_never_makes_a_refused_command_allowed() -> None:
    box = Box(state="settled")

    def passes(state: str, local: str, *, held: bool) -> Refusal | None:
        return None

    handler: Handler[str, str, str] = Handler(
        read=box.read, decide=decide, execute=lambda s, d: "done", checks=[passes]
    )
    with pytest.raises(TroupeError) as refused:
        handler.handle()
    assert refused.value.code == "run.changes-settled"


def test_a_command_is_decided_again_inside_its_lock() -> None:
    # Another command settled it while this one waited for the lock: the second decision, from
    # the same table, refuses it, and nothing runs.
    box = Box()
    ran: list[str] = []

    @contextlib.contextmanager
    def lock(state: str, decided: Allowed) -> Iterator[None]:
        box.state = "settled"
        yield

    handler: Handler[str, str, str] = Handler(
        read=box.read, decide=decide, execute=lambda s, d: logged(ran, "ran", "done"), lock=lock
    )
    with pytest.raises(TroupeError) as refused:
        handler.handle()
    assert refused.value.code == "run.changes-settled"
    assert ran == []
    assert box.log == ["read open", "read settled"]


def test_checks_inside_the_claim_know_the_caller_holds_it() -> None:
    box = Box()
    seen: list[bool] = []

    def driven(state: str, local: str, *, held: bool) -> Refusal | None:
        seen.append(held)
        return None

    @contextlib.contextmanager
    def claim(state: str, decided: Allowed) -> Iterator[None]:
        yield

    handler: Handler[str, str, str] = Handler(
        read=box.read, decide=decide, execute=lambda s, d: "done", checks=[driven], claim=claim
    )
    assert handler.handle() == "done"
    assert seen == [False, True]


def test_what_a_decision_continues_with_runs_after_the_lock_and_inside_the_claim() -> None:
    order: list[str] = []

    @contextlib.contextmanager
    def held(name: str) -> Iterator[None]:
        order.append(f"take {name}")
        yield
        order.append(f"let go {name}")

    def going_on(state: str) -> Allowed | Refusal:
        return Allowed(then=Continue("carry-on"))

    handler: Handler[str, str, str] = Handler(
        read=Box().read,
        decide=going_on,
        execute=lambda s, d: logged(order, "record", "recorded"),
        claim=lambda s, d: held("claim"),
        lock=lambda s, d: held("lock"),
        carry_on=lambda s, d, r: logged(order, "carry on", "carried"),
    )
    assert handler.handle() == "carried"
    assert order == ["take claim", "take lock", "record", "let go lock", "carry on", "let go claim"]


def test_a_rehearsal_decides_inside_the_locks_and_runs_nothing() -> None:
    ran: list[str] = []
    handler: Handler[str, str, str] = Handler(
        read=Box().read, decide=decide, execute=lambda s, d: logged(ran, "ran", "done")
    )
    assert handler.handle(rehearse=lambda s, d: "rehearsed") == "rehearsed"
    assert ran == []


def test_a_before_effect_that_fails_records_nothing() -> None:
    recorded: list[Mapping[str, Any]] = []

    def do(effect: Effect) -> Any:  # noqa: ANN401
        raise TroupeError(
            "vcs.failed", problem="p", fix="f", details={"command": "git", "exitStatus": 1}
        )

    decided = Allowed(effects=(Effect("remove", phase="before"),))
    with pytest.raises(TroupeError):
        run_effects(decided, do, recorded.append, lambda effect, error: None, ready=lambda: None)
    assert recorded == []


def test_an_after_effect_that_fails_is_a_notice_and_the_record_stands() -> None:
    recorded: list[Mapping[str, Any]] = []
    noticed: list[str] = []

    def do(effect: Effect) -> Any:  # noqa: ANN401
        raise TroupeError(
            "vcs.failed", problem="p", fix="f", details={"command": "git", "exitStatus": 1}
        )

    decided = Allowed(effects=(Effect("sweep", phase="after"),))
    run_effects(
        decided,
        do,
        recorded.append,
        lambda effect, error: noticed.append(effect.kind),
        ready=lambda: None,
    )
    assert recorded == [{}]
    assert noticed == ["sweep"]


def test_an_emit_can_use_what_an_effect_returned() -> None:
    recorded: list[Mapping[str, Any]] = []
    emit = Emit(uuid4(), "accept_changes", {"files": EffectResult("apply"), "diff": "d"})
    decided = Allowed(
        emits=(emit,),
        effects=(
            Effect("apply", phase="before", name="apply"),
            Effect("went-on", phase="at-record"),
        ),
    )
    order: list[str] = []

    def do(effect: Effect) -> Any:  # noqa: ANN401
        order.append(effect.kind)
        return ["src/a.txt"] if effect.kind == "apply" else None

    def record(results: Mapping[str, Any]) -> None:
        order.append("record")
        recorded.append(resolve(emit.arguments, results))

    run_effects(decided, do, record, lambda effect, error: None, ready=lambda: None)
    assert order == ["apply", "went-on", "record"]
    assert recorded == [{"files": ["src/a.txt"], "diff": "d"}]


def test_decisions_are_data_compared_whole() -> None:
    stream = uuid4()
    one = Allowed(
        emits=(Emit(stream, "approve_changes", {"role": "director"}, approved_as="director"),)
    )
    two = Allowed(
        emits=(Emit(stream, "approve_changes", {"role": "director"}, approved_as="director"),)
    )
    assert one == two
    assert REFUSED.error().to_data()["code"] == "run.changes-settled"
    assert Refusal.of(REFUSED.error()) == REFUSED


def test_the_decision_inside_the_locks_is_for_the_first_decisions_target() -> None:
    # #553 review r1, R1-1: decided again for what the first decision chose, not for whatever
    # the command's reference names by then.
    box = Box()
    seen: list[str] = []

    def first(state: str) -> Allowed | Refusal:
        return Allowed(result={"target": "step 1"})

    def pin(state: str, decided: Allowed) -> Any:  # noqa: ANN401
        target = decided.result["target"]

        def again(fresh: str) -> Allowed | Refusal:
            seen.append(target)
            return Allowed(result={"target": target})

        return again

    handler: Handler[str, str, str] = Handler(
        read=box.read, decide=first, execute=lambda s, d: str(d.result["target"]), pin=pin
    )
    assert handler.handle() == "step 1"
    assert seen == ["step 1"]


def test_effects_never_run_when_the_record_couldnt_go_through() -> None:
    # #553 review r9: a stream the record can't load (forked, or gone) refuses before any
    # effect, never after a worktree's removal.
    done: list[str] = []
    decided = Allowed(effects=(Effect("remove", {"run": "r"}, "before"),))

    def ready() -> None:
        raise TroupeError(
            "events.stream-forked", problem="p", fix="f", details={"stream": "r", "heads": []}
        )

    with pytest.raises(TroupeError):
        run_effects(
            decided,
            lambda effect: done.append(effect.kind),
            lambda results: done.append("record"),
            lambda effect, error: None,
            ready=ready,
        )
    assert done == []


def test_a_guarded_command_is_read_and_decided_once_inside_its_guard() -> None:
    # Config's files can only be read under their lock: the guard is taken before the first read,
    # and with no claim or lock the decision made inside it is the one acted on (design D3).
    box = Box()
    ran: list[str] = []

    @contextlib.contextmanager
    def guard() -> Iterator[None]:
        box.log.append("guard taken")
        yield
        box.log.append("guard let go")

    handler: Handler[str, str, str] = Handler(
        read=box.read,
        decide=decide,
        execute=lambda s, d: logged(ran, "ran", "done"),
        guard=guard,
    )
    assert handler.handle() == "done"
    assert box.log == ["guard taken", "read open", "guard let go"]
    assert ran == ["ran"]


def test_a_guarded_rehearsal_is_decided_inside_the_guard_and_runs_nothing() -> None:
    box = Box()
    ran: list[str] = []

    @contextlib.contextmanager
    def guard() -> Iterator[None]:
        box.log.append("guard taken")
        yield

    handler: Handler[str, str, str] = Handler(
        read=box.read, decide=decide, execute=lambda s, d: logged(ran, "ran", "done"), guard=guard
    )
    assert handler.handle(rehearse=lambda s, d: "rehearsed") == "rehearsed"
    assert box.log == ["guard taken", "read open"]
    assert ran == []


def test_a_guarded_command_refused_inside_its_guard_runs_nothing() -> None:
    box = Box(state="settled")
    ran: list[str] = []
    handler: Handler[str, str, str] = Handler(
        read=box.read,
        decide=decide,
        execute=lambda s, d: logged(ran, "ran", "done"),
        guard=contextlib.nullcontext,
    )
    with pytest.raises(TroupeError) as refused:
        handler.handle()
    assert refused.value.code == "run.changes-settled"
    assert ran == []


def test_a_guarded_command_with_a_lock_is_still_decided_again_inside_it() -> None:
    box = Box()

    @contextlib.contextmanager
    def lock(state: str, decided: Allowed) -> Iterator[None]:
        box.state = "settled"
        yield

    handler: Handler[str, str, str] = Handler(
        read=box.read,
        decide=decide,
        execute=lambda s, d: "done",
        lock=lock,
        guard=contextlib.nullcontext,
    )
    with pytest.raises(TroupeError):
        handler.handle()
    assert box.log == ["read open", "read settled"]


def test_an_unguarded_command_is_read_twice() -> None:
    box = Box()
    handler: Handler[str, str, str] = Handler(
        read=box.read, decide=decide, execute=lambda s, d: "done"
    )
    assert handler.handle() == "done"
    assert box.log == ["read open", "read open"]


def test_a_guarded_command_carries_on_with_its_decision_and_result_inside_its_guard() -> None:
    box = Box()
    carried: list[tuple[str, Allowed, str]] = []
    then = Allowed(then=Continue("carry-on"))

    @contextlib.contextmanager
    def guard() -> Iterator[None]:
        box.log.append("guard taken")
        yield
        box.log.append("guard let go")

    def carry_on(state: str, decided: Allowed, result: str) -> str:
        carried.append((state, decided, result))
        box.log.append("carried on")
        return "carried"

    handler: Handler[str, str, str] = Handler(
        read=box.read,
        decide=lambda state: then,
        execute=lambda s, d: "done",
        carry_on=carry_on,
        guard=guard,
    )
    assert handler.handle() == "carried"
    assert carried == [("open", then, "done")]
    assert box.log == ["guard taken", "read open", "carried on", "guard let go"]


def test_a_guarded_rehearsal_or_a_decision_with_nothing_to_carry_on_doesnt_carry_on() -> None:
    def carry_on(state: str, decided: Allowed, result: str) -> str:
        raise AssertionError("carried on")

    def handler(decision: Allowed, carry: Any = carry_on) -> Handler[str, str, str]:  # noqa: ANN401
        return Handler(
            read=Box().read,
            decide=lambda state: decision,
            execute=lambda s, d: "done",
            carry_on=carry,
            guard=contextlib.nullcontext,
        )

    then = Allowed(then=Continue("carry-on"))
    assert handler(then).handle(rehearse=lambda s, d: "rehearsed") == "rehearsed"
    assert handler(Allowed()).handle() == "done"
    assert handler(then, None).handle() == "done"
