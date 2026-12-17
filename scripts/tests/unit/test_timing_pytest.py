"""The timing plugin's pure parts: checking the timing_sensitive marker, and reading its failure
report (spec: quality-check; rerun-timing-flakes design D1, D2). The plugin in real pytest runs is
in integration/test_timing_pytest_runs.py."""

import json
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

import timing_pytest

TEST = "suite/test_a.py::test_waits"


def mark(*args: object, **kwargs: object) -> pytest.Mark:
    return pytest.mark.timing_sensitive(*args, **kwargs).mark


def test_the_marker_is_found_after_other_marks() -> None:
    assert timing_pytest.marked([pytest.mark.docs.mark, mark(issue=3)], TEST) == (
        timing_pytest.Marked(3)
    )


def test_a_test_without_the_marker_isnt_marked() -> None:
    assert timing_pytest.marked([pytest.mark.docs.mark], TEST) is None


def test_the_marker_alone_names_no_issue() -> None:
    assert timing_pytest.marked([mark()], TEST) == timing_pytest.Marked(None)


@given(issue=st.integers(min_value=1, max_value=10**9))
def test_the_marker_names_any_positive_whole_number_as_its_issue(issue: int) -> None:
    assert timing_pytest.marked([mark(issue=issue)], TEST) == timing_pytest.Marked(issue)


def test_a_module_mark_and_a_test_mark_naming_the_same_issue_are_one_issue() -> None:
    assert timing_pytest.marked([mark(issue=830), mark(), mark(issue=830)], TEST) == (
        timing_pytest.Marked(830)
    )


@pytest.mark.parametrize(
    ("given", "shown"),
    [
        ({"issue": "830"}, "issue='830'"),
        ({"issue": 0}, "issue=0"),
        ({"issue": -3}, "issue=-3"),
        ({"issue": True}, "issue=True"),
        ({"issue": 830.0}, "issue=830.0"),
        ({"issue": None}, "issue=None"),
    ],
)
def test_an_issue_that_isnt_a_positive_whole_number_is_refused_naming_it_and_the_form(
    given: dict[str, object], shown: str
) -> None:
    with pytest.raises(timing_pytest.MarkerError) as refused:
        timing_pytest.marked([mark(**given)], TEST)

    assert str(refused.value).startswith(f"{TEST}: ")
    assert shown in str(refused.value)
    assert "issue=<positive whole number>" in str(refused.value)


def test_a_positional_argument_is_refused_naming_it() -> None:
    with pytest.raises(timing_pytest.MarkerError) as refused:
        timing_pytest.marked([mark(830)], TEST)

    assert str(refused.value).startswith(f"{TEST}: ")
    assert "no positional argument, but was given 830" in str(refused.value)
    assert "issue=<positive whole number>" in str(refused.value)


def test_every_positional_argument_is_named() -> None:
    with pytest.raises(timing_pytest.MarkerError, match=r"was given 830, 'x'\. Fix"):
        timing_pytest.marked([mark(830, "x")], TEST)


def test_another_keyword_is_refused_naming_it() -> None:
    with pytest.raises(timing_pytest.MarkerError) as refused:
        timing_pytest.marked([mark(issue=830, reason="load")], TEST)

    assert "takes only `issue`, not reason='load'" in str(refused.value)


def test_every_other_keyword_is_named() -> None:
    with pytest.raises(timing_pytest.MarkerError, match=r"not reason='load', when=1\. Fix"):
        timing_pytest.marked([mark(when=1, reason="load")], TEST)


def test_two_marks_naming_different_issues_are_refused_naming_both() -> None:
    with pytest.raises(timing_pytest.MarkerError) as refused:
        timing_pytest.marked([mark(issue=830), mark(issue=799)], TEST)

    assert str(refused.value) == (
        f"{TEST}: its timing_sensitive markers name #799 and #830. Fix: name one issue, on the "
        "test's own marker."
    )


def test_a_malformed_mark_is_refused_even_beside_a_good_one() -> None:
    with pytest.raises(timing_pytest.MarkerError):
        timing_pytest.marked([mark(issue=830), mark("x")], TEST)


def test_a_reports_properties_say_whether_its_test_is_marked_and_its_issue() -> None:
    assert timing_pytest.issue_property([]) is None
    assert timing_pytest.issue_property([("other", 3)]) is None
    assert timing_pytest.issue_property([(timing_pytest.PROPERTY, None)]) == (
        timing_pytest.Marked(None)
    )
    assert timing_pytest.issue_property([("other", 1), (timing_pytest.PROPERTY, 830)]) == (
        timing_pytest.Marked(830)
    )
    assert timing_pytest.issue_property([(timing_pytest.PROPERTY, "830")]) == (
        timing_pytest.Marked(None)
    )


REPORT = timing_pytest.Report(
    1,
    (
        timing_pytest.Failure(TEST, "call", True, 830, "AssertionError: late"),
        timing_pytest.Failure("suite/test_b.py::test_x", "setup", False, None, "boom"),
    ),
    ("suite/test_c.py",),
)


def test_a_report_reads_back_as_it_was_written(tmp_path: Path) -> None:
    path = tmp_path / "report.json"
    path.write_text(REPORT.to_json(), encoding="utf-8")

    assert timing_pytest.read_report(path) == REPORT


def test_a_missing_report_is_an_error_naming_its_path(tmp_path: Path) -> None:
    path = tmp_path / "none.json"
    with pytest.raises(timing_pytest.ReportError) as refused:
        timing_pytest.read_report(path)

    assert str(refused.value).startswith(f"{path} couldn't be read")


def written(**changes: object) -> dict[str, object]:
    data: dict[str, object] = json.loads(REPORT.to_json())
    data.update(changes)
    return data


def failure(**changes: object) -> dict[str, object]:
    data = {"test": TEST, "phase": "call", "marked": True, "issue": 830, "failure": "late"}
    data.update(changes)
    return data


@pytest.mark.parametrize(
    "data",
    [
        [],
        {},
        written(extra=1),
        written(exitstatus="1"),
        written(exitstatus=True),
        written(failures={}),
        written(unattributed="a"),
        written(unattributed=[1]),
        written(failures=[failure(marked="yes")]),
        written(failures=[failure(issue="830")]),
        written(failures=[failure(test=3)]),
        written(failures=[failure(extra=1)]),
        written(failures=["x"]),
    ],
)
def test_a_file_that_isnt_a_report_is_an_error_naming_its_path(
    tmp_path: Path, data: object
) -> None:
    path = tmp_path / "report.json"
    path.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(timing_pytest.ReportError) as refused:
        timing_pytest.read_report(path)

    assert str(refused.value).startswith(f"{path} isn't a timing report")


@pytest.mark.parametrize(
    ("data", "why"),
    [
        ([], "it needs exactly exitstatus, failures and unattributed"),
        (written(exitstatus="1"), "exitstatus must be a whole number, and failures a list"),
        (written(unattributed=[1]), "unattributed must be a list of names"),
        (
            written(failures=["x"]),
            "a failure needs exactly failure, issue, marked, phase, test",
        ),
        (written(failures=[failure(test=3)]), "a failure's test, phase and failure must be text"),
        (
            written(failures=[failure(marked=1)]),
            "a failure's marked must be true or false, and its issue a number or null",
        ),
    ],
)
def test_a_file_that_isnt_a_report_says_whats_wrong(tmp_path: Path, data: object, why: str) -> None:
    path = tmp_path / "report.json"
    path.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(timing_pytest.ReportError) as refused:
        timing_pytest.read_report(path)

    assert str(refused.value) == f"{path} isn't a timing report: {why}"


def test_a_report_that_isnt_json_is_an_error(tmp_path: Path) -> None:
    path = tmp_path / "report.json"
    path.write_text("{", encoding="utf-8")

    with pytest.raises(timing_pytest.ReportError, match="couldn't be read"):
        timing_pytest.read_report(path)
