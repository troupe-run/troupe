"""The record of re-runs: its lines, reading it back, and printing it grouped by test (spec:
quality-check; rerun-timing-flakes design D5). Writing it from real checks, and the command on a
real repository, are in integration/test_check_rerun_integration.py."""

import argparse
import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

import timing_reruns

ENTRY = timing_reruns.Entry(
    "2026-12-17T11:05:09+00:00",
    "work",
    "abc",
    "/w/t",
    "suite/test_a.py::test_late",
    830,
    "AssertionError: late\nmore",
    ("troupe_unit",),
)


def entry(**changes: object) -> timing_reruns.Entry:
    return replace(ENTRY, **changes)  # type: ignore[arg-type]


texts = st.text(st.characters(exclude_categories=["Cs"]))


@given(
    branch=texts,
    test=texts,
    failure=texts,
    issue=st.none() | st.integers(min_value=1),
    scopes=st.lists(texts).map(tuple),
)
def test_every_entry_reads_back_from_its_line(
    branch: str, test: str, failure: str, issue: int | None, scopes: tuple[str, ...]
) -> None:
    written = entry(branch=branch, test=test, failure=failure, issue=issue, scopes=scopes)

    line = written.line()

    assert line.endswith("\n")
    assert "\n" not in line[:-1]
    assert timing_reruns.parse(line) == written


line_breaks = st.sampled_from(
    ["\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029", "\r"]
)


@given(
    worktree=st.lists(texts | line_breaks).map("".join),
    test=st.lists(texts | line_breaks).map("".join),
    branch=st.lists(texts | line_breaks).map("".join),
)
def test_every_entry_reads_back_from_the_record_whatever_its_text(
    tmp_path_factory: pytest.TempPathFactory, worktree: str, test: str, branch: str
) -> None:
    path = tmp_path_factory.mktemp("record") / "timing-reruns.jsonl"
    written = [entry(worktree=worktree, test=test, branch=branch), ENTRY]

    timing_reruns.append(path, written)

    assert timing_reruns.read(path) == written


def fields(**changes: object) -> str:
    data = json.loads(ENTRY.line())
    data.update(changes)
    return json.dumps({k: v for k, v in data.items() if v is not ...})


@pytest.mark.parametrize(
    "line",
    [
        "{",
        "[]",
        fields(extra=1),
        fields(test=...),
        fields(test=3),
        fields(issue="830"),
        fields(issue=True),
        fields(scopes="docs"),
        fields(scopes=[1]),
        fields(time="yesterday"),
        fields(time="2026-12-17T11:05:09"),
    ],
)
def test_a_line_that_isnt_a_record_is_an_error_naming_the_file_and_line(
    tmp_path: Path, line: str
) -> None:
    path = tmp_path / "record.jsonl"
    path.write_text(ENTRY.line() + line + "\n", encoding="utf-8")

    with pytest.raises(timing_reruns.RecordError) as refused:
        timing_reruns.read(path)

    assert str(refused.value).startswith(f"{path}:2 isn't a re-run record")
    assert "Fix: delete that line" in str(refused.value)


def test_no_record_yet_reads_as_no_entries(tmp_path: Path) -> None:
    assert timing_reruns.read(tmp_path / "none.jsonl") == []


def test_entries_read_back_oldest_first(tmp_path: Path) -> None:
    path = tmp_path / "record.jsonl"
    later = entry(time="2026-12-18T00:00:00+00:00")
    timing_reruns.append(path, [ENTRY])
    timing_reruns.append(path, [later, ENTRY])

    assert timing_reruns.read(path) == [ENTRY, later, ENTRY]


def test_an_unwritable_record_is_an_error_naming_it(tmp_path: Path) -> None:
    (tmp_path / "troupe-check").write_text("in the way", encoding="utf-8")
    path = tmp_path / "troupe-check" / "timing-reruns.jsonl"

    with pytest.raises(timing_reruns.RecordError) as refused:
        timing_reruns.append(path, [ENTRY])

    assert str(refused.value).startswith(f"couldn't add to {path}: ")


def test_the_record_groups_by_test_with_the_most_re_runs_first() -> None:
    other = entry(test="suite/test_b.py::test_watch", issue=None, time="2026-12-19T00:00:00+00:00")
    later = entry(time="2026-12-18T00:00:00+00:00", branch="b2", failure="Timeout\nx", issue=831)

    summaries = timing_reruns.summarise([ENTRY, other, later])

    assert summaries == [
        timing_reruns.Summary(ENTRY.test, 2, later.time, 831, ("b2", "work"), "Timeout"),
        timing_reruns.Summary(other.test, 1, other.time, None, ("work",), "AssertionError: late"),
    ]


def test_tests_with_as_many_re_runs_list_the_latest_first() -> None:
    other = entry(test="suite/test_b.py::test_watch", time="2026-12-19T00:00:00+00:00")

    summaries = timing_reruns.summarise([ENTRY, other])

    assert [summary.test for summary in summaries] == [other.test, ENTRY.test]


def test_times_in_other_offsets_compare_as_instants() -> None:
    earlier_but_later_text = entry(time="2026-12-17T20:00:00+10:00")
    later = entry(time="2026-12-17T11:00:00+00:00", branch="b2")

    [summary] = timing_reruns.summarise([earlier_but_later_text, later])

    assert summary.last == later.time


def test_since_keeps_only_the_last_days() -> None:
    now = datetime(2026, 12, 20, 12, tzinfo=UTC)
    old = entry(time="2026-12-17T11:59:59+00:00")
    edge = entry(time="2026-12-17T12:00:00+00:00")

    assert timing_reruns.since([old, edge], 3, now) == [edge]


def test_the_printout_names_the_file_each_test_its_count_issue_branches_and_failure() -> None:
    summaries = timing_reruns.summarise([ENTRY, ENTRY, entry(test="t2", issue=None)])

    text = timing_reruns.render(Path("/c/record.jsonl"), summaries, None)

    assert text.splitlines()[0] == (
        f"3 timing-sensitive re-runs of 2 tests, recorded in {Path('/c/record.jsonl')}:"
    )
    assert f"   2  {ENTRY.test}" in text
    assert f"      last {ENTRY.time}, #830; branches: work" in text
    assert "      AssertionError: late" in text
    assert "no issue" in text


def test_one_re_run_is_said_in_the_singular_with_its_span() -> None:
    text = timing_reruns.render(Path("r"), timing_reruns.summarise([ENTRY]), 1)

    assert text.startswith("1 timing-sensitive re-run of 1 test in the last 1 day, recorded in r:")


def test_an_empty_record_says_so() -> None:
    assert timing_reruns.render(Path("r"), [], 7) == (
        "No timing-sensitive re-runs recorded in the last 7 days in r.\n"
    )


@pytest.mark.parametrize("text", ["0", "-1", "1.5", "a", "", " 2", "٣"])
def test_since_takes_only_a_positive_whole_number_of_days(text: str) -> None:
    with pytest.raises(argparse.ArgumentTypeError, match="positive whole number of days"):
        timing_reruns.whole_days(text)


def test_since_reads_whole_days_from_one() -> None:
    assert timing_reruns.whole_days("1") == 1
    assert timing_reruns.whole_days("14") == 14


def test_the_first_line_makes_the_records_directories(tmp_path: Path) -> None:
    path = tmp_path / "common" / "troupe-check" / "timing-reruns.jsonl"

    timing_reruns.append(path, [ENTRY])

    assert timing_reruns.read(path) == [ENTRY]


def test_a_line_keeps_text_beyond_ascii_as_it_is() -> None:
    line = entry(failure="délai dépassé ⏱").line()

    assert "délai dépassé ⏱" in line


def test_a_record_that_cant_be_read_is_an_error_naming_it(tmp_path: Path) -> None:
    with pytest.raises(timing_reruns.RecordError) as refused:
        timing_reruns.read(tmp_path)

    assert str(refused.value).startswith(f"couldn't read {tmp_path}: ")


@pytest.mark.parametrize(
    ("line", "why"),
    [
        (
            "[]",
            "a record needs exactly branch, commit, failure, issue, scopes, test, time, worktree",
        ),
        (fields(test=3), "time, branch, commit, worktree, test, failure must be text"),
        (fields(issue="830"), "issue must be a number or null"),
        (fields(scopes="docs"), "scopes must be a list of names"),
        (fields(time="2026-12-17T11:05:09"), "time must name its offset from UTC"),
    ],
)
def test_a_line_that_isnt_a_record_says_whats_wrong(tmp_path: Path, line: str, why: str) -> None:
    path = tmp_path / "record.jsonl"
    path.write_text(line + "\n", encoding="utf-8")

    with pytest.raises(timing_reruns.RecordError) as refused:
        timing_reruns.read(path)

    assert str(refused.value) == (
        f"{path}:1 isn't a re-run record: {why}. Fix: delete that line; "
        "scripts/check.py writes the record, never by hand."
    )


def test_an_entry_with_no_failure_text_summarises_to_an_empty_line() -> None:
    [summary] = timing_reruns.summarise([entry(failure="")])

    assert summary.failure == ""


def test_the_printout_is_exactly_one_block_per_test() -> None:
    summaries = timing_reruns.summarise(
        [ENTRY, entry(branch="b2"), entry(test="t2", issue=None, time="2026-12-16T00:00:00+00:00")]
    )

    assert timing_reruns.render(Path("r"), summaries, None) == (
        "3 timing-sensitive re-runs of 2 tests, recorded in r:\n"
        "\n"
        f"   2  {ENTRY.test}\n"
        f"      last {ENTRY.time}, #830; branches: b2, work\n"
        "      AssertionError: late\n"
        "\n"
        "   1  t2\n"
        "      last 2026-12-16T00:00:00+00:00, no issue; branches: work\n"
        "      AssertionError: late\n"
    )
