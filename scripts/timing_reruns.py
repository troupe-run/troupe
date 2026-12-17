"""The record of timing-sensitive tests a local check re-ran and passed, and a reader for it (spec:
quality-check; rerun-timing-flakes design D5).

Usage: uv run scripts/timing_reruns.py [--since DAYS]

scripts/check.py appends a line here each time a test marked `timing_sensitive` failed once in a
local check and passed when re-run (scripts/timing_pytest.py declares the marker). The record is
`troupe-check/timing-reruns.jsonl` in the clone's shared git directory (`git rev-parse
--git-common-dir`), so every worktree of the clone writes to the same file. It's outside every
working tree, so it's never committed and never makes a tree dirty, and it outlives a removed
worktree. It's JSON lines, one per re-run test, appended and never rewritten. Deleting it is safe.

Run on its own, this prints the record grouped by test, the most re-runs first: each test's count,
last time, issue, the branches it held, and its last failure's first line. A line that isn't a
record stops it, naming the file and the line.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RECORD = Path("troupe-check") / "timing-reruns.jsonl"
"""Where the record is, under the clone's shared git directory."""


class RecordError(Exception):
    """The record can't be found, written or read; the message names the file and the fix."""


@dataclass(frozen=True)
class Entry:
    """One re-run test that passed: a line of the record."""

    time: str
    """When the re-run passed, in UTC, ISO 8601 to the second."""
    branch: str
    commit: str
    """HEAD's SHA when the check ran: at commit time, the parent of the commit being made."""
    worktree: str
    test: str
    """The test's node id."""
    issue: int | None
    """The issue its marker names."""
    failure: str
    """The first lines of its first failure."""
    scopes: tuple[str, ...]
    """The scopes the check ran with; empty for the full check."""

    def line(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False) + "\n"


FIELDS = frozenset(Entry.__dataclass_fields__)


def parse(text: str) -> Entry:
    """A line of the record as an Entry; raises ValueError saying what's wrong with it."""
    data = json.loads(text)
    if not isinstance(data, dict) or set(data) != FIELDS:
        raise ValueError(f"a record needs exactly {', '.join(sorted(FIELDS))}")
    texts = ("time", "branch", "commit", "worktree", "test", "failure")
    if not all(isinstance(data[name], str) for name in texts):
        raise ValueError(f"{', '.join(texts)} must be text")
    issue, scopes = data["issue"], data["scopes"]
    if not (issue is None or type(issue) is int):
        raise ValueError("issue must be a number or null")
    if not isinstance(scopes, list) or not all(isinstance(name, str) for name in scopes):
        raise ValueError("scopes must be a list of names")
    if datetime.fromisoformat(data["time"]).tzinfo is None:
        raise ValueError("time must name its offset from UTC")
    return Entry(**{**data, "scopes": tuple(scopes)})


def _git(root: Path, *args: str) -> str:
    command = ["git", *args]
    try:
        result = subprocess.run(command, cwd=root, capture_output=True, text=True, check=False)
    except OSError as error:
        raise RecordError(f"`git {args[0]}` couldn't run ({error})") from None
    if result.returncode != 0:
        why = result.stderr.strip().splitlines()[-1:] or [f"exit {result.returncode}"]
        raise RecordError(f"`{' '.join(command)}` failed in {root} ({why[0]})")
    return result.stdout.strip()


def record_path(root: Path) -> Path:
    """The record of the clone that root is a working tree of."""
    common = Path(_git(root, "rev-parse", "--git-common-dir"))
    return (common if common.is_absolute() else root / common).resolve() / RECORD


def where(root: Path) -> tuple[str, str]:
    """The branch and commit root has checked out."""
    return _git(root, "rev-parse", "--abbrev-ref", "HEAD"), _git(root, "rev-parse", "HEAD")


def append(path: Path, entries: Sequence[Entry]) -> None:
    """Add the entries' lines to the record in one write, so lines from worktrees committing at
    the same moment don't interleave; raises RecordError naming the file and the error."""
    data = "".join(entry.line() for entry in entries).encode("utf-8")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
        try:
            written = os.write(descriptor, data)
        finally:
            os.close(descriptor)
    except OSError as error:
        raise RecordError(f"couldn't add to {path}: {error}") from None
    if written != len(data):
        raise RecordError(f"couldn't add to {path}: wrote {written} of {len(data)} bytes")


def read(path: Path) -> list[Entry]:
    """Every entry in the record, oldest first; none when there's no record yet. Raises
    RecordError naming the file and the line for a line that isn't a record."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    except (OSError, UnicodeDecodeError) as error:
        raise RecordError(f"couldn't read {path}: {error}") from None
    entries = []
    # Split on "\n" alone: a line is JSON, which escapes only "\n" and "\r" among the characters
    # str.splitlines also breaks at (\x0b, \x85, \u2028 and the rest).
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    for number, line in enumerate(lines, start=1):
        try:
            entries.append(parse(line))
        except (ValueError, TypeError) as error:
            raise RecordError(
                f"{path}:{number} isn't a re-run record: {error}. Fix: delete that line; "
                "scripts/check.py writes the record, never by hand."
            ) from None
    return entries


@dataclass(frozen=True)
class Summary:
    """One test's re-runs in the record."""

    test: str
    count: int
    last: str
    issue: int | None
    """The issue its latest re-run's marker named."""
    branches: tuple[str, ...]
    failure: str
    """The first line of its latest failure."""


def summarise(entries: Iterable[Entry]) -> list[Summary]:
    """The entries grouped by test, the most re-runs first, then the latest."""
    groups: dict[str, list[Entry]] = {}
    for entry in entries:
        groups.setdefault(entry.test, []).append(entry)
    summaries = []
    for test, group in groups.items():
        latest = max(group, key=lambda entry: datetime.fromisoformat(entry.time))
        summaries.append(
            Summary(
                test,
                len(group),
                latest.time,
                latest.issue,
                tuple(sorted({entry.branch for entry in group})),
                (latest.failure.splitlines() or [""])[0],
            )
        )
    summaries.sort(key=lambda s: datetime.fromisoformat(s.last), reverse=True)
    summaries.sort(key=lambda s: s.count, reverse=True)
    return summaries


def since(entries: Iterable[Entry], days: int, now: datetime) -> list[Entry]:
    """The entries from the last `days` days before now."""
    start = now - timedelta(days=days)
    return [entry for entry in entries if datetime.fromisoformat(entry.time) >= start]


def render(path: Path, summaries: Sequence[Summary], days: int | None) -> str:
    span = "" if days is None else f" in the last {days} day{'s' if days != 1 else ''}"
    if not summaries:
        return f"No timing-sensitive re-runs recorded{span} in {path}.\n"
    total = sum(summary.count for summary in summaries)
    lines = [
        f"{total} timing-sensitive re-run{'s' if total != 1 else ''} of {len(summaries)} "
        f"test{'s' if len(summaries) != 1 else ''}{span}, recorded in {path}:",
    ]
    for summary in summaries:
        issue = f"#{summary.issue}" if summary.issue is not None else "no issue"
        lines += [
            "",
            f"{summary.count:>4}  {summary.test}",
            f"      last {summary.last}, {issue}; branches: {', '.join(summary.branches)}",
            f"      {summary.failure}",
        ]
    return "\n".join(lines) + "\n"


def whole_days(text: str) -> int:
    """`--since`'s value: a positive whole number of days."""
    if not text.isascii() or not text.isdigit() or int(text) < 1:
        raise argparse.ArgumentTypeError(f"{text!r} isn't a positive whole number of days")
    return int(text)


def main(argv: Sequence[str] | None = None, root: Path = ROOT, now: datetime | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--since", type=whole_days, metavar="DAYS", help="only the last DAYS days")
    args = parser.parse_args(argv)
    try:
        path = record_path(root)
        entries = read(path)
    except RecordError as error:
        print(f"timing_reruns: {error}", file=sys.stderr)
        return 1
    if args.since is not None:
        entries = since(entries, args.since, now or datetime.now(UTC))
    sys.stdout.write(render(path, summarise(entries), args.since))
    return 0


if __name__ == "__main__":
    sys.exit(main())
