"""resume's helpers, each on its own, where a resumed flow doesn't show what they give: holding the
claim and deciding again when it can't be taken, who gives an answer, the base and the work the
remaining steps build on, and whether a decision re-enters a step (pause-and-resume D8, D9;
questions D11; runner-resume D10; #694, unit-tests-runs-resume design D3)."""

import asyncio
import contextlib
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from resumetesting import Theatre, files_theatre, wait
from settletesting import BASE
from settletesting import Theatre as Settling
from troupe.core.errors import TroupeError
from troupe.core.events.decider import Allowed, Continue, Refusal
from troupe.core.identity import Identity
from troupe.core.runs import queries
from troupe.core.runs import resume as resuming
from troupe.core.runs.changes import view_of
from troupe.core.runs.flow import FlowState
from troupe.core.runs.queries import claim_performance

ADA = Identity("human", "ada@example.com", "env")
REFUSED = Refusal(
    "performance.not-paused",
    problem="It has ended.",
    fix="Nothing to do.",
    details={"performance": "7a1c0d2e-0000-4000-8000-00000000000a"},
)


@pytest.fixture
def theatre(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Theatre:
    # A claim held here is refused at once, not after waiting out its holder.
    monkeypatch.setattr(queries, "CLAIM_WAIT_SECONDS", 0.05)
    return files_theatre(tmp_path, monkeypatch)


def _waiting(theatre: Theatre) -> str:
    """A flow waiting at its one wait: its performance."""
    theatre.flow("waits", [wait(10)])
    return theatre.perform("waits").performance_id


class _Decide:
    """A decision for ``_claim`` to take again: what it answers, and the states it was given."""

    def __init__(self, answer: Allowed | Refusal) -> None:
        self.answer = answer
        self.given: list[FlowState] = []

    def __call__(self, state: FlowState) -> Allowed | Refusal:
        self.given.append(state)
        return self.answer


# _claim


def test_the_claim_is_held_until_the_exit_stack_closes(theatre: Theatre) -> None:
    performance = _waiting(theatre)
    decide = _Decide(Allowed())
    with contextlib.ExitStack() as held:
        resuming._claim(held, theatre.store(), theatre.path, performance, decide)
        with pytest.raises(TroupeError) as taken, claim_performance(theatre.path, performance):
            pass
    assert taken.value.code == "performance.running"
    assert decide.given == []  # taken at once: nothing decided again
    with claim_performance(theatre.path, performance):
        pass  # let go with the stack


def test_a_claim_held_elsewhere_is_refused_as_running_when_deciding_again_allows(
    theatre: Theatre,
) -> None:
    performance = _waiting(theatre)
    decide = _Decide(Allowed())
    with (
        claim_performance(theatre.path, performance),
        contextlib.ExitStack() as held,
        pytest.raises(TroupeError) as refused,
    ):
        resuming._claim(held, theatre.store(), theatre.path, performance, decide)
    assert refused.value.code == "performance.running"
    [state] = decide.given
    assert state.performance == performance  # a fresh read of the performance named


def test_a_claim_held_elsewhere_is_refused_as_deciding_again_refuses(theatre: Theatre) -> None:
    performance = _waiting(theatre)
    decide = _Decide(REFUSED)
    with (
        claim_performance(theatre.path, performance),
        contextlib.ExitStack() as held,
        pytest.raises(TroupeError) as refused,
    ):
        resuming._claim(held, theatre.store(), theatre.path, performance, decide)
    assert (refused.value.code, refused.value.problem) == (
        "performance.not-paused",
        "It has ended.",
    )
    assert len(decide.given) == 1


def test_a_claim_that_fails_otherwise_is_raised_as_it_is_without_deciding_again(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    performance = _waiting(theatre)
    broken = queries.performance_lock_held(performance, theatre.path / "lease")

    @contextlib.contextmanager
    def failing(*_: object) -> Iterator[None]:
        raise broken
        yield

    monkeypatch.setattr(resuming, "claim_performance", failing)
    decide = _Decide(REFUSED)
    with contextlib.ExitStack() as held, pytest.raises(TroupeError) as refused:
        resuming._claim(held, theatre.store(), theatre.path, performance, decide)
    assert refused.value is broken
    assert decide.given == []


# _identity


def test_who_gives_the_command_is_the_identity_chains_answer() -> None:
    store = SimpleNamespace(identify=lambda: ADA)
    assert resuming._identity(cast("Any", store)) is ADA


def test_an_identity_chain_answering_with_anything_else_is_a_type_error() -> None:
    store = SimpleNamespace(identify=lambda: "human:ada")
    with pytest.raises(TypeError, match=r"^the identity chain answered with 'human:ada', not an"):
        resuming._identity(cast("Any", store))


# _base_of


class _Base:
    """perform's ``_base``, replaced: what it was given, answered with ``answer``."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.given: list[tuple[Any, Any]] = []
        self.answer = ("from-head", "")
        monkeypatch.setattr(resuming, "_base", self)

    async def __call__(self, prepared: Any, rest: Any) -> tuple[str, str]:  # noqa: ANN401
        self.given.append((prepared, rest))
        return self.answer


def _state(workspace: dict[str, Any] | None) -> FlowState:
    holder = None if workspace is None else SimpleNamespace(workspace=workspace)
    return cast("FlowState", SimpleNamespace(holder=holder))


def _base_of(state: FlowState, rest: list[Any]) -> Any:  # noqa: ANN401
    return asyncio.run(resuming._base_of(cast("Any", "prepared"), state, rest))


def test_the_rest_is_made_at_the_holders_base_and_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    base = _Base(monkeypatch)
    state = _state({"kind": "worktree", "base": BASE, "prefix": "app/"})
    assert _base_of(state, ["rest"]) == (BASE, "app/")
    assert base.given == []


def test_a_holders_base_with_no_prefix_is_made_at_the_top(monkeypatch: pytest.MonkeyPatch) -> None:
    _Base(monkeypatch)
    assert _base_of(_state({"kind": "worktree", "base": BASE}), []) == (BASE, "")


@pytest.mark.parametrize("workspace", [None, {"kind": "theatre"}])
def test_with_no_holder_or_none_with_a_base_the_rest_is_made_where_perform_makes_it(
    monkeypatch: pytest.MonkeyPatch, workspace: dict[str, Any] | None
) -> None:
    base = _Base(monkeypatch)
    assert _base_of(_state(workspace), ["rest"]) == ("from-head", "")
    assert base.given == [("prepared", ["rest"])]


# _built_on and _built_on_by


def test_with_no_holder_the_next_step_is_built_on_nothing() -> None:
    assert resuming._built_on_by(None) is None
    assert resuming._built_on(_state(None)) is None


def test_the_next_step_is_built_on_the_holders_run_and_the_work_it_holds(tmp_path: Path) -> None:
    settling = Settling(tmp_path)
    run = settling.run()
    holder = view_of(settling.store, run.run_id)
    built = resuming._built_on_by(holder)
    assert built is not None
    assert built.run_id == run.run_id
    assert built.patch == (holder.changes() or {})["diff"]
    assert resuming._built_on(cast("FlowState", SimpleNamespace(holder=holder))) == built


def test_a_holder_built_on_earlier_work_hands_on_the_work_so_far_not_its_own_diff() -> None:
    # A later step's run holds its own diff and the work so far it was built on (actor-sequences
    # design D4): the next step builds on the work so far.
    holder = SimpleNamespace(
        run_id="run-2",
        workspace={"kind": "worktree", "builtOn": "run-1"},
        changes=lambda: {"diff": "sha256:own", "sofar": "sha256:sofar"},
    )
    built = resuming._built_on_by(cast("Any", holder))
    assert built is not None
    assert (built.run_id, built.patch) == ("run-2", "sha256:sofar")


def test_a_holder_whose_run_changed_nothing_hands_on_no_patch(tmp_path: Path) -> None:
    settling = Settling(tmp_path)
    run = settling.run(kind="theatre")
    built = resuming._built_on_by(view_of(settling.store, run.run_id))
    assert built is not None
    assert (built.run_id, built.patch) == (run.run_id, None)


# _reentering


@pytest.mark.parametrize(
    ("then", "reenters"),
    [(Continue("re-enter"), True), (Continue("carry-on"), False), (None, False)],
)
def test_only_a_decision_to_re_enter_re_enters_the_step(
    then: Continue | None, reenters: bool
) -> None:
    assert resuming._reentering(Allowed(then=then)) is reenters
