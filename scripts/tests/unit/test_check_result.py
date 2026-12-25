"""The one required `check` passes only when the legs passed, or were skipped because nothing
needed checking (spec: ci-legs; ci-check-scope design D3).

Its tests that start a process, open a socket or use a git theatre are in
integration/test_check_result_integration.py."""

import pytest

import check_result
import runner_capacity


@pytest.mark.parametrize(("changes", "scope"), [("success", "full"), ("", ""), ("failure", "")])
def test_legs_that_all_passed_pass_whatever_changes_answered(changes: str, scope: str) -> None:
    assert check_result.judge("success", changes, scope) == (True, "every leg passed.")


def test_legs_skipped_because_changes_answered_none_pass() -> None:
    passed, reason = check_result.judge("skipped", "success", "none")
    assert passed
    assert "`changes` answered that nothing needs checking" in reason


@pytest.mark.parametrize(
    ("changes", "scope"),
    [
        ("success", "full"),
        ("success", "docs"),
        ("success", ""),
        ("failure", "none"),
        ("skipped", ""),
        ("cancelled", "none"),
    ],
)
def test_legs_skipped_without_a_none_answer_fail_naming_both(changes: str, scope: str) -> None:
    passed, reason = check_result.judge("skipped", changes, scope)
    assert not passed
    assert "skipped without a reason to skip them" in reason
    assert f"changes: `{changes}`" in reason
    assert f"scope: `{scope}`" in reason


@pytest.mark.parametrize("legs", ["abandoned", "cancelled"])
def test_legs_that_never_got_a_runner_fail_naming_no_runner_not_an_unknown_value(legs: str) -> None:
    passed, reason = check_result.judge(legs, "success", "none")
    assert not passed
    assert runner_capacity.result_problem("the legs'", legs) in reason
    assert runner_capacity.NO_RUNNER in reason


def test_abandoned_legs_say_what_github_means_by_it() -> None:
    _, reason = check_result.judge("abandoned", "success", "full")
    assert runner_capacity.ABANDONED in reason


def test_legs_that_failed_fail_pointing_at_their_own_checks() -> None:
    passed, reason = check_result.judge("failure", "success", "full")
    assert not passed
    assert runner_capacity.result_problem("the legs'", "failure") in reason
    assert runner_capacity.NO_RUNNER not in reason


@pytest.mark.parametrize("legs", ["timed_out", "neutral", "Success", "abandoned "])
def test_a_legs_result_github_isnt_known_to_report_fails_naming_it_and_the_known_ones(
    legs: str,
) -> None:
    passed, reason = check_result.judge(legs, "success", "none")
    assert not passed
    assert runner_capacity.result_problem("the legs'", legs) in reason
    assert f"`{legs}`" in reason
    assert ", ".join(runner_capacity.RESULTS) in reason
    assert "abandoned" in runner_capacity.RESULTS


def test_an_empty_legs_result_fails_saying_it_was_given_none() -> None:
    passed, reason = check_result.judge("", "success", "none")
    assert not passed
    assert runner_capacity.result_problem("the legs'", "") in reason


@pytest.mark.parametrize("legs", ["abandoned", "cancelled", "failure", "timed_out", ""])
def test_every_result_but_a_pass_fails_with_one_sentence(legs: str) -> None:
    _, reason = check_result.judge(legs, "success", "none")
    assert reason == runner_capacity.result_problem("the legs'", legs) + "."
