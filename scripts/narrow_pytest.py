"""pytest plugin: narrow a scope's own tests to the test modules a change touches (spec:
check-scopes, "A core test scope runs only the changed test files"; core-test-scopes design D3).

Load it from the repository's pytest configuration, with scripts/ on pytest's pythonpath:

    addopts = ["-p", "narrow_pytest"]

scripts/check.py passes it, for each scope it narrows (troupe_unit, troupe_integration):

- `--narrow-within SCOPE=ENTRY` for each path the scope declares, such as
  `troupe_unit=packages/troupe/tests/unit/**`;
- `--narrow SCOPE=PATH` for each test module to run there, repository-relative;

and `--narrow-beside SCOPE` for each other scope the run selects, which runs whole.

A test that carries a narrowed scope's tag is kept when, for one of its tags, it belongs to that
scope's run: the tag is a beside scope; or the tag is a narrowed scope and the test's file is
outside that scope's entries (a test elsewhere, tagged by hand because it reads the scope's files)
or is one of its modules. Every other test is left to `-m`. With `--scope store_text --scope
troupe_unit`, every core test carries `store_text` (its `tests` name core's suite), so every core
test runs.

It runs after guard_pytest has added each test's directory tags (guard_pytest's hook is `tryfirst`).
Every xdist worker gets the same options and collects the same files, so each one deselects the
same tests. Without `--narrow`, it does nothing.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

import pytest

OPTION = "--narrow"
WITHIN = "--narrow-within"
BESIDE = "--narrow-beside"


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("narrow", "narrowing a scope to the changed test modules")
    group.addoption(
        OPTION,
        action="append",
        default=[],
        metavar="SCOPE=PATH",
        help="a changed test module a narrowed scope runs",
    )
    group.addoption(
        WITHIN,
        action="append",
        default=[],
        metavar="SCOPE=ENTRY",
        help="a narrowed scope's declared path, exact or dir/**",
    )
    group.addoption(
        BESIDE,
        action="append",
        default=[],
        metavar="SCOPE",
        help="another selected scope, whose tests all run",
    )


@dataclass
class Narrowed:
    """One narrowed scope: the paths it declares and the test modules it runs there."""

    entries: list[str] = field(default_factory=list)
    modules: set[str] = field(default_factory=set)


def within(entry: str, path: str) -> bool:
    """Whether a repository-relative POSIX path is under a declared entry (guard's two forms)."""
    return path.startswith(entry[:-2]) if entry.endswith("/**") else path == entry


def plan(modules: Iterable[str], entries: Iterable[str]) -> dict[str, Narrowed]:
    """The narrowed scopes from `--narrow` and `--narrow-within`; a value without `SCOPE=`, or a
    scope given modules but no entries or entries but no modules, stops the run."""
    scopes: dict[str, Narrowed] = {}
    for option, values in ((OPTION, modules), (WITHIN, entries)):
        for value in values:
            scope, sep, path = value.partition("=")
            if not sep or not scope or not path:
                raise pytest.UsageError(
                    f"narrow_pytest: {option} {value!r} isn't SCOPE=PATH. Fix: run "
                    "scripts/check.py --scope, which passes it."
                )
            narrowed = scopes.setdefault(scope, Narrowed())
            if option == OPTION:
                narrowed.modules.add(path)
            else:
                narrowed.entries.append(path)
    for scope, narrowed in sorted(scopes.items()):
        if not narrowed.modules or not narrowed.entries:
            given, missing = (OPTION, WITHIN) if narrowed.modules else (WITHIN, OPTION)
            raise pytest.UsageError(
                f"narrow_pytest: scope `{scope}` has {given} but no {missing}. Fix: run "
                "scripts/check.py --scope, which passes both."
            )
    return scopes


def kept(
    path: str | None, tags: set[str], scopes: Mapping[str, Narrowed], beside: set[str]
) -> bool:
    """Whether a test with this file and these tags survives the narrowing."""
    if path is None or not tags & scopes.keys() or tags & beside:
        return True
    for name in tags & scopes.keys():
        narrowed = scopes[name]
        if path in narrowed.modules or not any(within(e, path) for e in narrowed.entries):
            return True
    return False


def _relative(root: Path, path: Path) -> str | None:
    try:
        return path.resolve().relative_to(root).as_posix()
    except ValueError:
        return None


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    scopes = plan(config.getoption(OPTION), config.getoption(WITHIN))
    if not scopes:
        return
    beside = set(config.getoption(BESIDE))
    root = config.rootpath.resolve()
    keep: list[pytest.Item] = []
    drop: list[pytest.Item] = []
    for item in items:
        tags = {mark.name for mark in item.iter_markers()}
        (keep if kept(_relative(root, item.path), tags, scopes, beside) else drop).append(item)
    if drop:
        config.hook.pytest_deselected(items=drop)
        items[:] = keep
