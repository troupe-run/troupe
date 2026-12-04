# /// script
# dependencies = []
# ///
"""Refuse a release of the bundle at pins that lag its components (spec: releases;
bundle-stale-pins design D2).

Usage: uv run scripts/bundle_gate.py [--base REV] [--root DIR]

The work releases troupe-run when the bundle's CHANGELOG.md has a release heading the base's
doesn't: a release pull request always writes one, and nothing else may (contributing/releasing.md).
It's stale when it does that while the bundle names a workspace member bare, or pins one below the
version the work's .release-please-manifest.json gives it. #552 was: it released troupe-run 0.5.0
with every component bumped and every pin at the release before.

Exits 0 when the work isn't stale, 1 when it is, naming each lagging pin and both versions, and 2
when it can't judge: a base that isn't a commit, or a file it can't read. The release workflow runs
it on the release pull request it just built, with --base HEAD^1, and rebuilds the pull request
without the bundle on 1 (design D1). scripts/check.py runs it as a gate, as the safety net (D2).
Without --base it judges against where the work left origin/main, as the complexity gate does.

The header above makes `uv run` treat this as a standalone script. Standard library only, like
check.py.
"""

import argparse
import json
import re
import subprocess
import sys
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from release_config import (
    BUNDLE,
    CONFIG,
    DEFERRED_CONFIG,
    MANIFEST,
    distinct_requirements,
    normalise,
    read_pin,
    requirement_name,
    version_key,
)

ROOT = Path(__file__).resolve().parent.parent
STALE = 1
CANT_JUDGE = 2
_HEADING = re.compile(r"^## \[?(\d+\.\d+\.\d+)\b", re.MULTILINE)
"""A release's heading as release-please writes it, as pin_bundle.py reads them."""


class GateError(Exception):
    """The gate can't judge: the message names what and the fix."""


@dataclass(frozen=True)
class Lag:
    """A component the bundle ships at a pin below its manifest version, or bare (pin None)."""

    name: str
    pin: str | None
    released: str

    def __str__(self) -> str:
        held = "named bare" if self.pin is None else f"pinned at {self.pin}"
        return f"{self.name} {held}, but {MANIFEST} gives it {self.released}"


@dataclass(frozen=True)
class Verdict:
    """What the work does to the bundle: the versions it releases, and each pin that lags."""

    releases: list[str]
    lags: list[Lag]

    @property
    def stale(self) -> bool:
        return bool(self.releases) and bool(self.lags)


def judge(root: Path, base_changelog: str | None) -> Verdict:
    """The verdict on the tree at root, whose bundle's changelog was base_changelog at the base
    (None when the base had none)."""
    config = _json(root, CONFIG)
    bundle, paths = _paths(config)
    changelog = _read(root, f"{bundle}/CHANGELOG.md")
    before = set(_HEADING.findall(base_changelog or ""))
    releases = [version for version in _HEADING.findall(changelog) if version not in before]
    return Verdict(releases, lags(root, bundle, paths))


def lags(root: Path, bundle: str, paths: dict[str, str]) -> list[Lag]:
    """Each workspace member the bundle ships, in file order, that it names bare or pins below the
    manifest's version. Not a member (a third-party library), or pinned at or above, isn't one."""
    manifest = _json(root, MANIFEST)
    pyproject = f"{bundle}/pyproject.toml"
    try:
        project = tomllib.loads(_read(root, pyproject))["project"]
    except (tomllib.TOMLDecodeError, KeyError) as error:
        raise GateError(f"{pyproject} has no [project] table tomllib can read: {error}") from None
    found: list[Lag] = []
    for _, requirement in distinct_requirements(project):
        name = requirement_name(requirement)
        path = paths.get(name)
        if path is None:
            continue
        released = manifest.get(path)
        if not isinstance(released, str):
            raise GateError(f"{MANIFEST} has no version for {path}: add it ({CONFIG} lists it).")
        pinned = read_pin(requirement)
        if pinned is None and normalise(requirement.strip()) != name:
            raise GateError(
                f"{pyproject} names {name} as {requirement!r}, which is neither bare nor a pin "
                "at a release tag: scripts/check.py names the form to use."
            )
        version = pinned[1] if pinned is not None else None
        try:
            behind = version is None or version_key(version) < version_key(released)
        except ValueError:
            raise GateError(
                f"{MANIFEST} gives {path} {released!r}, which isn't a release version x.y.z."
            ) from None
        if behind:
            found.append(Lag(requirement.split("@")[0].strip(), version, released))
    return found


def base_changelog(root: Path, base: str | None) -> str | None:
    """The bundle's changelog at the base, or None when the base had none."""
    commit = _resolve(root, base)
    bundle, _ = _paths(_json(root, CONFIG))
    shown = _git(root, "show", f"{commit}:{bundle}/CHANGELOG.md")
    return shown.stdout if shown.returncode == 0 else None


def report(verdict: Verdict) -> str:
    """What the gate says: why it's stale and what to do, or what it passed."""
    if not verdict.releases:
        return f"bundle_gate: the work releases no {BUNDLE}, so its pins can't be stale."
    versions = " and ".join(verdict.releases)
    if not verdict.stale:
        return f"bundle_gate: {BUNDLE} {versions} releases at pins that match {MANIFEST}."
    lines = [
        f"bundle_gate: this releases {BUNDLE} {versions} while its pins lag the components it "
        "ships:",
        *(f"  - {lag}" for lag in verdict.lags),
        f"The release workflow rebuilds such a release pull request without {BUNDLE}, with "
        f"{DEFERRED_CONFIG}; it releases once the pinning pull request has merged. If this is a "
        "release pull request, re-run the release workflow on main (contributing/releasing.md, "
        '"The bundle follows its components").',
    ]
    return "\n".join(lines)


def _paths(config: dict[str, Any]) -> tuple[str, dict[str, str]]:
    """The bundle's path, and every other workspace member's path by normalised name, from the
    config's package-name entries (the protocol has none)."""
    entries: dict[str, dict[str, Any]] = config.get("packages", {})
    named = {
        normalise(entry["package-name"]): path
        for path, entry in entries.items()
        if isinstance(entry.get("package-name"), str)
    }
    bundle = named.pop(normalise(BUNDLE), None)
    if bundle is None:
        raise GateError(f"{CONFIG} has no entry with 'package-name': '{BUNDLE}'.")
    return bundle, named


def _resolve(root: Path, base: str | None) -> str:
    if base is not None:
        found = _git(root, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}")
        if found.returncode != 0:
            raise GateError(
                f"the base {base!r} isn't a commit here. Fix: fetch it (`git fetch origin "
                f"{base}`), or pass a commit this clone has."
            )
        return found.stdout.strip()
    merged = _git(root, "merge-base", "HEAD", "origin/main")
    if merged.returncode != 0:
        raise GateError(
            "without --base the gate compares with origin/main, which this clone doesn't have. "
            "Fix: run `git fetch origin main`, or pass --base."
        )
    return merged.stdout.strip()


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8", check=False
    )


def _read(root: Path, name: str) -> str:
    try:
        return (root / name).read_text(encoding="utf-8")
    except OSError as error:
        raise GateError(f"{name} can't be read: {error.strerror}.") from None


def _json(root: Path, name: str) -> dict[str, Any]:
    try:
        loaded = json.loads(_read(root, name))
    except ValueError as error:
        raise GateError(f"{name} isn't JSON: {error}.") from None
    if not isinstance(loaded, dict):
        raise GateError(f"{name} isn't a JSON object.")
    return loaded


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--base", help="the commit to judge against (default: origin/main's)")
    parser.add_argument("--root", type=Path, default=ROOT, help="the repository (default: this)")
    arguments = parser.parse_args(argv)
    root: Path = arguments.root
    try:
        verdict = judge(root, base_changelog(root, arguments.base))
    except GateError as error:
        print(f"bundle_gate: {error}", file=sys.stderr)
        return CANT_JUDGE
    print(report(verdict), file=sys.stderr if verdict.stale else sys.stdout)
    return STALE if verdict.stale else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
