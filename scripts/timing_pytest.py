"""pytest plugin: the `timing_sensitive` marker, and the failure report scripts/check.py re-runs
from (spec: quality-check; rerun-timing-flakes design D1, D2).

Load it from the repository's pytest configuration, with scripts/ on pytest's pythonpath:

    addopts = ["-p", "timing_pytest"]

A test earns `@pytest.mark.timing_sensitive` when its result can change with the machine's load
alone, with no change to the code: it waits for a filesystem event, depends on how fast another
process reaches a state, or asserts a time bound that a loaded machine can miss. It may name its
open flaky-test issue: `@pytest.mark.timing_sensitive(issue=830)`. contributing/testing.md, "Timing-
sensitive tests", says when a test does and doesn't earn it. This module is the one place the
marker is declared: a marker with a positional argument, another keyword, or an `issue` that isn't
a positive whole number fails
collection of its module, naming the test.

With `--timing-report PATH`, the run writes a JSON report of its failures to PATH when it ends: its
exit status, each failed test phase with whether the test is marked and its issue, and any failure
pytest doesn't attribute to a test (a collection error). Under pytest-xdist the controller writes
it, from the reports the workers send, each carrying the marker as one of its `user_properties`.
Without the option nothing is written, so pytest run directly, and the flake hunt, behave as
before. Only scripts/check.py asks for the report, and only off GitHub Actions.
"""

from __future__ import annotations

import json
from collections.abc import Generator, Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

import pytest

MARKER = "timing_sensitive"
OPTION = "--timing-report"
PROPERTY = "timing_sensitive_issue"
"""The `user_properties` entry a marked test's reports carry: the marker's issue, or None."""
FORM = (
    "@pytest.mark.timing_sensitive or @pytest.mark.timing_sensitive(issue=<positive whole number>)"
)
FAILURE_LINES = 5
"""How many lines of a failure's crash message the report keeps."""


class MarkerError(ValueError):
    """A `timing_sensitive` marker with arguments it doesn't take."""


@dataclass(frozen=True)
class Marked:
    """A test that carries the marker, and the issue it names."""

    issue: int | None


def marked(marks: Iterable[pytest.Mark], test: str) -> Marked | None:
    """Whether a test with these marks (closest first) is marked, and its issue; raises MarkerError
    naming the test, the bad argument and the form. Marks on the test, its class and its module
    may each name an issue, but not two different ones."""
    issues: set[int] = set()
    found = False
    for mark in marks:
        if mark.name != MARKER:
            continue
        found = True
        issue = _issue(mark, test)
        if issue is not None:
            issues.add(issue)
    if not found:
        return None
    if len(issues) > 1:
        listed = " and ".join(f"#{n}" for n in sorted(issues))
        raise MarkerError(
            f"{test}: its timing_sensitive markers name {listed}. Fix: name one issue, on the "
            "test's own marker."
        )
    return Marked(next(iter(issues), None))


def _issue(mark: pytest.Mark, test: str) -> int | None:
    if mark.args:
        given = ", ".join(repr(arg) for arg in mark.args)
        raise MarkerError(
            f"{test}: timing_sensitive takes no positional argument, but was given {given}. "
            f"Fix: write {FORM}."
        )
    others = sorted(set(mark.kwargs) - {"issue"})
    if others:
        given = ", ".join(f"{name}={mark.kwargs[name]!r}" for name in others)
        raise MarkerError(
            f"{test}: timing_sensitive takes only `issue`, not {given}. Fix: write {FORM}."
        )
    if "issue" not in mark.kwargs:
        return None
    issue = mark.kwargs["issue"]
    if type(issue) is not int or issue < 1:
        raise MarkerError(
            f"{test}: timing_sensitive's issue={issue!r} isn't a positive whole number. "
            f"Fix: write {FORM}."
        )
    return issue


@dataclass(frozen=True)
class Failure:
    """One failed phase of a test, as the report holds it."""

    test: str
    """The test's node id."""
    phase: str
    """setup, call or teardown."""
    marked: bool
    issue: int | None
    """The marker's issue; None when it names none or the test isn't marked."""
    failure: str
    """The first lines of its crash message."""


@dataclass(frozen=True)
class Report:
    """What a run with `--timing-report` writes."""

    exitstatus: int
    failures: tuple[Failure, ...]
    unattributed: tuple[str, ...]
    """Failures no test owns: a collection error names its module, or the run's root."""

    def to_json(self) -> str:
        return json.dumps(
            {
                "exitstatus": self.exitstatus,
                "failures": [asdict(failure) for failure in self.failures],
                "unattributed": list(self.unattributed),
            },
            indent=1,
        )


class ReportError(ValueError):
    """A report that can't be read, or isn't one."""


def read_report(path: Path) -> Report:
    """The report at path; raises ReportError naming the path and what's wrong with it."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ReportError(f"{path} couldn't be read: {error}") from None
    try:
        return _report(data)
    except (KeyError, TypeError, ValueError) as error:
        raise ReportError(f"{path} isn't a timing report: {error}") from None


def _report(data: object) -> Report:
    if not isinstance(data, dict) or set(data) != {"exitstatus", "failures", "unattributed"}:
        raise ValueError("it needs exactly exitstatus, failures and unattributed")
    exitstatus = data["exitstatus"]
    failures = data["failures"]
    unattributed = data["unattributed"]
    if type(exitstatus) is not int or not isinstance(failures, list):
        raise ValueError("exitstatus must be a whole number, and failures a list")
    if not isinstance(unattributed, list) or not all(isinstance(n, str) for n in unattributed):
        raise ValueError("unattributed must be a list of names")
    return Report(exitstatus, tuple(_failure(item) for item in failures), tuple(unattributed))


def _failure(item: object) -> Failure:
    fields = {"test", "phase", "marked", "issue", "failure"}
    if not isinstance(item, dict) or set(item) != fields:
        raise ValueError(f"a failure needs exactly {', '.join(sorted(fields))}")
    test, phase, is_marked, issue, failure = (
        item[name] for name in ("test", "phase", "marked", "issue", "failure")
    )
    if not all(isinstance(text, str) for text in (test, phase, failure)):
        raise ValueError("a failure's test, phase and failure must be text")
    if type(is_marked) is not bool or not (issue is None or type(issue) is int):
        raise ValueError("a failure's marked must be true or false, and its issue a number or null")
    return Failure(test, phase, is_marked, issue, failure)


def crash_lines(report: pytest.TestReport | pytest.CollectReport) -> str:
    """The first lines of a failed report's crash message, or of its text when it has none."""
    crash = getattr(report.longrepr, "reprcrash", None)
    text = getattr(crash, "message", None)
    if not isinstance(text, str) or not text:
        text = report.longreprtext
    lines = [line for line in text.splitlines() if line.strip()]
    return "\n".join(lines[:FAILURE_LINES])


def issue_property(properties: Iterable[tuple[str, object]]) -> Marked | None:
    """Whether a report's `user_properties` say its test is marked, and the issue they give."""
    for name, value in properties:
        if name == PROPERTY:
            return Marked(value if type(value) is int else None)
    return None


class Recorder:
    """Collects the run's failures and writes the report when the session ends (design D2)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.failures: list[Failure] = []
        self.unattributed: list[str] = []

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if not report.failed:
            return
        mark = issue_property(report.user_properties)
        self.failures.append(
            Failure(
                report.nodeid,
                report.when or "",
                mark is not None,
                None if mark is None else mark.issue,
                crash_lines(report),
            )
        )

    def pytest_collectreport(self, report: pytest.CollectReport) -> None:
        if report.failed:
            self.unattributed.append(report.nodeid or ".")

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self, session: pytest.Session) -> None:
        report = Report(int(session.exitstatus), tuple(self.failures), tuple(self.unattributed))
        self.path.write_text(report.to_json() + "\n", encoding="utf-8")


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        OPTION,
        dest="timing_report",
        default=None,
        metavar="PATH",
        help="write the run's failures, and which are marked timing_sensitive, to PATH as JSON",
    )


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        f"{MARKER}(issue=None): the test's result can change with the machine's load alone; "
        "scripts/check.py re-runs it once when it fails locally (contributing/testing.md)",
    )
    path = config.getoption("timing_report")
    if path is not None and not _is_worker(config):
        config.pluginmanager.register(Recorder(Path(path)), "timing_recorder")


def _is_worker(config: pytest.Config) -> bool:
    return hasattr(config, "workerinput")


@pytest.hookimpl(wrapper=True)
def pytest_make_collect_report(
    collector: pytest.Collector,
) -> Generator[None, pytest.CollectReport, pytest.CollectReport]:
    """Check the marker of each test a collector yields, and give each marked test's reports its
    issue. A malformed marker fails the collector, as an import error would, so the run stops in
    one process and fails under xdist, naming the test either way (design D1)."""
    report = yield
    if not report.passed:
        return report
    problems: list[str] = []
    for item in report.result:
        if not isinstance(item, pytest.Item):
            continue
        try:
            found = marked(item.iter_markers(), item.nodeid)
        except MarkerError as error:
            problems.append(str(error))
            continue
        if found is not None:
            item.user_properties.append((PROPERTY, found.issue))
    if problems:
        report.outcome = "failed"
        report.longrepr = "\n".join(problems)
        report.result = []
    return report
