"""The brief a step after a person's step is given: who did it, as which role, the exit, the
files their commit changed and their message (person-steps, flows spec)."""

from types import SimpleNamespace
from typing import Any

import pytest

from troupe.core.runs.briefs import Earlier, done_by, said_last


def _earlier(person: dict[str, Any] | None, message: str | None, files: tuple[str, ...]) -> Earlier:
    return Earlier(
        1,
        "editor",
        "succeeded",
        files,
        message,
        None,
        (),
        step_id="review",
        exit="amend",
        person=person,
    )


def test_a_holders_step_says_who_did_it_the_exit_the_files_and_their_message() -> None:
    brief = _earlier({"by": "sam", "holder": True}, "The intro is too long", ()).brief()
    assert brief == (
        "Step review (editor): done by sam, as editor, with the exit amend.\n"
        "Files sam's commit changed: nothing.\n"
        "What sam said: The intro is too long"
    )


def test_a_non_holders_step_says_they_dont_hold_the_role() -> None:
    brief = _earlier({"by": "bob", "holder": False}, "Fixed", ("post.md",)).brief()
    assert brief.splitlines()[:2] == [
        "Step review (editor): done by bob, as editor, though they don't hold editor, with the "
        "exit amend.",
        "Files bob's commit changed: post.md.",
    ]


def test_a_step_that_timed_out_says_nobody_did_it() -> None:
    brief = Earlier(
        1,
        "editor",
        "succeeded",
        (),
        None,
        None,
        (),
        step_id="review",
        exit="timeout",
        person={"by": None, "holder": True},
    ).brief()
    assert brief == (
        "Step review (editor): nobody did it by its deadline, so it took its exit timeout.\n"
        "Files it changed: nothing."
    )


def _view(**fields: object) -> SimpleNamespace:
    base: dict[str, object] = {"person": {"role": "editor"}, "exited": None, "exited_by": None}
    return SimpleNamespace(**(base | fields))


@pytest.mark.parametrize(
    ("view", "expected"),
    [
        (_view(person=None), None),
        (_view(), None),
        (
            _view(
                exited={"exit": "amend", "holder": True},
                exited_by={"kind": "human", "id": "i-1", "person": {"handle": "sam"}},
            ),
            {"by": "sam", "holder": True},
        ),
        (
            _view(
                exited={"exit": "amend", "holder": False}, exited_by={"kind": "human", "id": "i-2"}
            ),
            {"by": "i-2", "holder": False},
        ),
        (
            _view(exited={"exit": "timeout", "holder": True}, exited_by={"kind": "troupe"}),
            {"by": None, "holder": True},
        ),
    ],
)
def test_done_by_reads_who_did_a_persons_step(view: SimpleNamespace, expected: object) -> None:
    assert done_by(view) == expected


def test_a_persons_message_is_their_exits_reason() -> None:
    view = _view(exited={"exit": "amend", "reason": "Too long"}, ended={"result": "x"})
    assert said_last(view) == "Too long"
    assert said_last(_view(exited={"exit": "amend"}, ended=None)) is None


@pytest.mark.parametrize(
    ("person", "said"),
    [
        ({"by": "sam", "holder": True}, "review (editor, done by sam)"),
        ({"by": None, "holder": True}, "review (editor, nobody by its deadline)"),
    ],
)
def test_a_persons_step_line_in_a_later_direction_says_who_did_it(
    person: dict[str, Any], said: str
) -> None:
    line = _earlier(person, None, ("post.md",)).line()
    assert line == f"{said}, succeeded, 1 file: .troupe/performance/1-review/"
