"""Commands troupe no longer has, refused with what replaced them (spec: cli, "troupe approve and
troupe reject say what replaced them"; remove-gates design D4)."""

import pytest

from protocol_schemas import check_error
from troupe.cli import COMMANDS
from troupe.cli.parser import parse
from troupe.cli.removed import REMOVED, removed
from troupe.core.errors import TroupeError
from troupe.core.exit_codes import ExitCode


def test_the_removed_commands_are_exactly_approve_and_reject() -> None:
    assert REMOVED == ("approve", "reject")


def test_no_removed_command_is_one_troupe_still_offers() -> None:
    assert not {command.name for command in COMMANDS} & set(REMOVED)


def test_approve_is_refused_with_its_problem_fix_and_details() -> None:
    error = removed("approve")
    assert error.code == "cli.removed"
    assert error.exit_code == ExitCode.USAGE
    assert error.problem == "troupe approve went in 0.8.0: an approval is a flow's step now."
    assert error.fix == (
        "Answer its question with troupe answer, or settle held work with troupe accept or "
        "troupe discard."
    )
    assert error.details == {"command": "approve"}
    check_error(error.to_data())


def test_reject_names_reject_in_its_problem_and_details() -> None:
    error = removed("reject")
    assert error.problem.startswith("troupe reject went in 0.8.0")
    assert error.details == {"command": "reject"}
    check_error(error.to_data())


@pytest.mark.parametrize("command", REMOVED)
@pytest.mark.parametrize(
    "after", [[], ["p2"], ["--help"], ["p2", "--no-such-flag"], ["p2", "--", "x"]]
)
def test_the_parser_refuses_a_removed_command_whatever_follows_it(
    command: str, after: list[str]
) -> None:
    with pytest.raises(TroupeError) as refused:
        parse([command, *after], COMMANDS)
    assert refused.value.code == "cli.removed"
    assert refused.value.details == {"command": command}


@pytest.mark.parametrize("other", ["accept", "discard", "answer", "status"])
def test_no_other_command_is_refused_as_removed(other: str) -> None:
    codes = []
    try:
        parse([other], COMMANDS)
    except TroupeError as error:
        codes.append(error.code)
    assert "cli.removed" not in codes
