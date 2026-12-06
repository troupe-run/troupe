"""pytest plugin: `--shard K/N` runs only the collected tests in shard K of N (spec: quality-check;
windows-legs design D1, D2).

Load it from the repository's pytest configuration, with scripts/ on pytest's pythonpath:

    addopts = ["-p", "shard_pytest"]

A test's shard is the SHA-256 of its node id, modulo N, plus one. A node id is the same on every OS
(pytest writes it with `/`), so a shard selects the same tests on Windows CI and on a developer's
Mac, in every xdist worker, and a test keeps its shard when others are added or removed. Shards 1
to N together run every collected test exactly once. The rest are reported as deselected.

`parse_shard` is the one place the form lives: scripts/check.py validates its own `--shard` with it
before any gate runs.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

import pytest

OPTION = "--shard"
FORM = "K/N, two whole numbers with 1 ≤ K ≤ N (such as 1/2)"
_SHAPE = re.compile(r"([0-9]+)/([0-9]+)")


class ShardError(ValueError):
    """A `--shard` value that isn't K/N with 1 ≤ K ≤ N."""


@dataclass(frozen=True)
class Shard:
    index: int
    """K: which shard, from 1."""
    count: int
    """N: how many shards the tests are split into."""

    def __str__(self) -> str:
        return f"{self.index}/{self.count}"

    def holds(self, nodeid: str) -> bool:
        """Whether the test with this node id is in this shard."""
        return shard_of(nodeid, self.count) == self.index


def parse_shard(text: str) -> Shard:
    """`K/N` as a Shard; raises ShardError naming the value and the form for anything else."""
    match = _SHAPE.fullmatch(text)
    if match is not None:
        index, count = int(match[1]), int(match[2])
        if 1 <= index <= count:
            return Shard(index, count)
    raise ShardError(f"--shard {text!r} isn't a shard. Fix: give it as {FORM}.")


def shard_of(nodeid: str, count: int) -> int:
    """The shard, from 1 to count, that the test with this node id falls in."""
    digest = hashlib.sha256(nodeid.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % count + 1


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        OPTION,
        dest="shard",
        default=None,
        metavar="K/N",
        help="run only the tests in shard K of N, chosen by a hash of each test's node id",
    )


def requested(config: pytest.Config) -> Shard | None:
    """The shard this run asked for, or None for every test."""
    text = config.getoption("shard")
    if text is None:
        return None
    try:
        return parse_shard(str(text))
    except ShardError as error:
        raise pytest.UsageError(str(error)) from None


def pytest_configure(config: pytest.Config) -> None:
    requested(config)  # a malformed value stops the run before collection


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    shard = requested(config)
    if shard is None:
        return
    kept = [item for item in items if shard.holds(item.nodeid)]
    if len(kept) == len(items):
        return
    held = {id(item) for item in kept}
    config.hook.pytest_deselected(items=[item for item in items if id(item) not in held])
    items[:] = kept
