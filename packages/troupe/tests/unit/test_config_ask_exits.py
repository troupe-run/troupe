"""An ask step's choices as its exits, as config checks them when a flow is set or swept (spec:
questions, "An ask step's choices are its exits"; step-exits design D5)."""

import random
from typing import Any

from hypothesis import given
from hypothesis import strategies as st

from troupe.core.config.kinds import problems
from troupe.core.config.names import RESERVED_NAMES

CHOICE: dict[str, Any] = {"type": "choice", "options": [{"label": "keep"}, {"label": "throw-away"}]}
CONFIRM = ("flows", "post", "steps", "confirm")


def _ask(answer: dict[str, Any], next_: object) -> dict[str, Any]:
    question = {"headline": "Keep it?", "synopsis": "s", "answer": answer}
    step = {"tool": "ask", "next": next_, "with": question}
    return {"flows": {"post": {"steps": {"confirm": step}}}}


def _found(answer: dict[str, Any], next_: object) -> list[tuple[Any, ...]]:
    return [(p.path, p.rule, p.fix) for p in problems(_ask(answer, next_), touched=())]


def test_choices_as_exits_are_valid() -> None:
    assert _found(CHOICE, {"keep": "land", "throw-away": "discard"}) == []


def test_exits_written_in_another_order_than_the_options_are_valid() -> None:
    assert _found(CHOICE, {"throw-away": "discard", "keep": "land"}) == []


def test_exits_that_arent_the_options_are_refused_naming_both() -> None:
    assert _found(CHOICE, {"keep": "land", "drop": "discard"}) == [
        (
            (*CONFIRM, "next"),
            "step confirm (ask)'s exits are keep and drop, but its options are keep and "
            "throw-away: an ask step's exits are exactly its answer's options",
            "Set flows.post.steps.confirm.next's exits to keep and throw-away, or the options to "
            "keep and drop.",
        )
    ]


def test_an_exit_short_of_the_options_is_refused() -> None:
    [(path, rule, _)] = _found(CHOICE, {"keep": "land"})
    assert path == (*CONFIRM, "next")
    assert rule.startswith("step confirm (ask)'s exits are keep, but its options are keep and")


def test_yes_or_no_as_exits_is_valid() -> None:
    assert _found({"type": "yes-no"}, {"yes": "land", "no": "discard"}) == []


def test_yes_no_with_other_exits_is_refused_naming_yes_and_no() -> None:
    [(_, rule, _)] = _found({"type": "yes-no"}, {"ship": "land", "no": "discard"})
    assert "exits are ship and no, but its options are yes and no" in rule


def test_a_text_answer_with_named_exits_is_refused_saying_what_exits_need() -> None:
    [(path, rule, fix)] = _found({"type": "text"}, {"keep": "land", "drop": "discard"})
    assert path == (*CONFIRM, "next")
    assert rule == (
        "step confirm (ask)'s exits are keep and drop, but its answer is text: an ask step's "
        "exits need a choice of one option or a yes-no answer, whose choice is the exit it takes"
    )
    assert "flows.post.steps.confirm.with.answer" in fix


def test_a_choice_of_several_with_named_exits_is_refused() -> None:
    [(_, rule, _)] = _found({**CHOICE, "several": True}, {"keep": "land", "throw-away": "discard"})
    assert "but its answer is a choice of several" in rule


def test_a_choice_that_allows_other_with_named_exits_is_refused() -> None:
    [(_, rule, _)] = _found({**CHOICE, "other": "allowed"}, {"keep": "land", "throw-away": "land"})
    assert "but its answer is a choice that allows other" in rule


def test_a_plain_next_takes_any_answer() -> None:
    assert _found({"type": "text"}, "land") == []
    assert _found({**CHOICE, "several": True}, "land") == []


def test_only_troupes_exits_take_any_answer() -> None:
    assert _found({"type": "text"}, {"timeout": "discard", "failed": "stop"}) == []


def test_choices_beside_a_routed_timeout_are_valid() -> None:
    routes = {"keep": "land", "throw-away": "discard", "timeout": "discard"}
    assert _found(CHOICE, routes) == []


def test_a_malformed_answer_is_refused_once_by_the_questions_own_check() -> None:
    found = _found({"type": "choice", "options": []}, {"keep": "land", "drop": "discard"})
    assert found
    assert all(path == CONFIRM for path, _, _ in found)


_LABEL = st.from_regex(r"[a-z][a-z0-9]{0,6}(-[a-z0-9]{1,4})?", fullmatch=True).filter(
    lambda name: name not in RESERVED_NAMES and name not in ("failed", "timeout")
)


@given(st.lists(_LABEL, min_size=2, max_size=5, unique=True), st.randoms(use_true_random=False))
def test_any_options_with_matching_exits_are_valid(
    labels: list[str], shuffle: random.Random
) -> None:
    answer = {"type": "choice", "options": [{"label": label} for label in labels]}
    exits = list(labels)
    shuffle.shuffle(exits)
    assert _found(answer, dict.fromkeys(exits, "land")) == []


@given(
    st.lists(_LABEL, min_size=2, max_size=5, unique=True),
    st.lists(_LABEL, min_size=1, max_size=5, unique=True),
)
def test_mismatched_exits_are_refused_naming_both(labels: list[str], exits: list[str]) -> None:
    if set(exits) == set(labels):
        exits = [*exits, "extra"] if "extra" not in exits else exits[1:] or ["extra"]
    answer = {"type": "choice", "options": [{"label": label} for label in labels]}
    [(path, rule, _)] = _found(answer, dict.fromkeys(exits, "land"))
    assert path == (*CONFIRM, "next")
    said, options = rule.split(", but its options are ")
    for exit_ in exits:
        assert exit_ in said
    for label in labels:
        assert label in options
