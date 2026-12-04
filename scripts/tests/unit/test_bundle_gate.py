"""The bundle doesn't release at pins that lag its components (spec: releases; bundle-stale-pins
design D2), judged on the real files of two release pull requests: #552, which released troupe-run
0.5.0 pinning every component at its previous release, and #637 as built after the pinning pull
request #635, which released only troupe-run, at the pins #635 moved."""

import json
import re
import shutil
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import REPO

import bundle_gate
import release_config
from release_config import BUNDLE, CONFIG, MANIFEST

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "bundle-gate"
WORKFLOW = ".github/workflows/release.yml"
_HEADING = re.compile(r"^## \[?(\d+\.\d+\.\d+)\b", re.MULTILINE)


def tree(release: str, side: str) -> Path:
    return FIXTURES / release / side


def read_json(root: Path, name: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((root / name).read_text(encoding="utf-8"))
    return loaded


def bundle_path(root: Path) -> str:
    entries: dict[str, dict[str, Any]] = read_json(root, CONFIG)["packages"]
    [path] = [path for path, entry in entries.items() if entry.get("package-name") == BUNDLE]
    return path


def headings(root: Path) -> list[str]:
    text = (root / bundle_path(root) / "CHANGELOG.md").read_text(encoding="utf-8")
    return _HEADING.findall(text)


def base_changelog(release: str) -> str:
    root = tree(release, "base")
    return (root / bundle_path(root) / "CHANGELOG.md").read_text(encoding="utf-8")


def verdict(release: str) -> bundle_gate.Verdict:
    return bundle_gate.judge(tree(release, "head"), base_changelog(release))


def editable(tmp_path: Path, release: str) -> Path:
    """A copy of a release's head to change one thing in."""
    return Path(shutil.copytree(tree(release, "head"), tmp_path / release))


def first_release_please_step() -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load((REPO / WORKFLOW).read_text(encoding="utf-8"))
    steps: list[dict[str, Any]] = loaded["jobs"]["release-please"]["steps"]
    return next(s for s in steps if str(s.get("uses", "")).startswith("googleapis/release-please"))


def test_a_pinning_pull_request_still_releases_the_bundle_at_its_size() -> None:
    """The behaviour that must stay the same, written before the gate and passing on main without
    it: after #635's `feat(bundle)!` pinning commit, the release pull request release-please builds
    with the main config releases troupe-run at its next minor version, its section breaking."""
    head, base = tree("pr637", "head"), tree("pr637", "base")
    bundle = bundle_path(head)
    assert first_release_please_step()["with"]["config-file"] == CONFIG
    assert "exclude-paths" not in read_json(head, CONFIG)["packages"][bundle]
    assert read_json(base, MANIFEST)[bundle] == "0.5.0"
    assert read_json(head, MANIFEST)[bundle] == "0.6.0"
    [added] = [v for v in headings(head) if v not in headings(base)]
    assert added == "0.6.0"
    text = (head / bundle / "CHANGELOG.md").read_text(encoding="utf-8")
    section = text.split("## [0.6.0]", 1)[1].split("\n## ", 1)[0]
    assert "### ⚠ BREAKING CHANGES" in section
    assert "**bundle:** ship 14 component releases" in section
    # Since bundle-stale-pins: the gate lets it through, so the workflow doesn't defer it.
    assert not verdict("pr637").stale


def test_552_released_the_bundle_at_stale_pins_naming_all_14_with_both_versions() -> None:
    found = verdict("pr552")
    assert found.releases == ["0.5.0"]
    assert found.stale
    head, base = (
        read_json(tree("pr552", "head"), MANIFEST),
        read_json(tree("pr552", "base"), MANIFEST),
    )
    paths = {
        entry["package-name"]: path
        for path, entry in read_json(tree("pr552", "head"), CONFIG)["packages"].items()
        if "package-name" in entry and entry["package-name"] != BUNDLE
    }
    assert {lag.name: (lag.pin, lag.released) for lag in found.lags} == {
        name: (base[path], head[path]) for name, path in paths.items()
    }
    assert len(found.lags) == 14
    said = bundle_gate.report(found)
    assert f"this releases {BUNDLE} 0.5.0" in said
    assert "troupe pinned at 0.4.0, but .release-please-manifest.json gives it 0.5.0" in said
    assert release_config.DEFERRED_CONFIG in said


def test_637_after_the_pinning_pull_request_releases_the_bundle_at_matching_pins() -> None:
    found = verdict("pr637")
    assert (found.releases, found.lags, found.stale) == (["0.6.0"], [], False)
    assert "0.6.0 releases at pins that match" in bundle_gate.report(found)


def test_work_that_adds_no_release_section_passes_whatever_its_pins() -> None:
    """#552's lagging pins, judged as if the base's changelog already had 0.5.0: any pull request
    but a release pull request, between a component release and its pinning pull request."""
    head = tree("pr552", "head")
    found = bundle_gate.judge(head, (head / bundle_path(head) / "CHANGELOG.md").read_text("utf-8"))
    assert found.releases == []
    assert len(found.lags) == 14
    assert not found.stale
    assert "releases no troupe-run" in bundle_gate.report(found)


def test_a_bundle_never_released_before_releases_with_its_first_section() -> None:
    found = bundle_gate.judge(tree("pr637", "head"), None)
    assert "0.6.0" in found.releases
    assert not found.stale


def test_a_member_named_bare_counts_as_lagging(tmp_path: Path) -> None:
    root = editable(tmp_path, "pr637")
    pyproject = root / bundle_path(root) / "pyproject.toml"
    text = pyproject.read_text(encoding="utf-8")
    pinned = re.search(r'"(troupe-vcs-git @ [^"]+)"', text)
    assert pinned is not None
    pyproject.write_text(text.replace(pinned[0], '"troupe-vcs-git"'), encoding="utf-8")
    found = bundle_gate.judge(root, base_changelog("pr637"))
    assert found.stale
    assert [str(lag) for lag in found.lags] == [
        "troupe-vcs-git named bare, but .release-please-manifest.json gives it 0.3.0"
    ]


def an_extras_pin(root: Path) -> tuple[str, str]:
    """A runner the bundle pins in an extra, and that pin's version, read from the copy rather than
    named here: a member's path written in a scripts test would widen what the suite reaches."""
    project = tomllib.loads((root / bundle_path(root) / "pyproject.toml").read_text("utf-8"))
    for extra, requirements in project["project"]["optional-dependencies"].items():
        for requirement in requirements:
            pinned = release_config.read_pin(requirement)
            if extra != "all" and pinned is not None:
                return pinned
    raise AssertionError("the fixture's bundle pins nothing in an extra")


def test_a_pin_in_an_extra_that_lags_is_named(tmp_path: Path) -> None:
    root = editable(tmp_path, "pr637")
    name, version = an_extras_pin(root)
    pyproject = root / bundle_path(root) / "pyproject.toml"
    text = pyproject.read_text(encoding="utf-8")
    assert text.count(f"{name}-v{version}") == 2  # its extra, and 'all'
    pyproject.write_text(text.replace(f"{name}-v{version}", f"{name}-v0.0.1"), encoding="utf-8")
    found = bundle_gate.judge(root, base_changelog("pr637"))
    assert [(lag.name, lag.pin, lag.released) for lag in found.lags] == [(name, "0.0.1", version)]


def test_a_member_missing_from_the_manifest_is_named(tmp_path: Path) -> None:
    root = editable(tmp_path, "pr637")
    manifest = read_json(root, MANIFEST)
    packages = read_json(root, CONFIG)["packages"].items()
    path = next(p for p, e in packages if e.get("package-name") not in (None, BUNDLE))
    del manifest[path]
    (root / MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(bundle_gate.GateError, match=re.escape(f"has no version for {path}")):
        bundle_gate.judge(root, base_changelog("pr637"))


@pytest.mark.parametrize(
    ("change", "named"),
    [
        (lambda root: (root / MANIFEST).write_text("[]"), "isn't a JSON object"),
        (lambda root: (root / MANIFEST).write_text("{"), "isn't JSON"),
        (lambda root: (root / CONFIG).unlink(), f"{CONFIG} can't be read"),
        (
            lambda root: (root / MANIFEST).write_text(
                (root / MANIFEST).read_text().replace('"0.5.0"', '"five"', 1)
            ),
            "isn't a release version",
        ),
    ],
)
def test_a_file_it_cant_judge_is_named(
    tmp_path: Path, change: Callable[[Path], object], named: str
) -> None:
    root = editable(tmp_path, "pr637")
    change(root)
    with pytest.raises(bundle_gate.GateError, match=re.escape(named)):
        bundle_gate.judge(root, base_changelog("pr637"))


def test_a_dependency_neither_bare_nor_a_tag_pin_is_named(tmp_path: Path) -> None:
    root = editable(tmp_path, "pr637")
    pyproject = root / bundle_path(root) / "pyproject.toml"
    text = pyproject.read_text(encoding="utf-8")
    pinned = re.search(r'"(troupe-vcs-git @ [^"]+)"', text)
    assert pinned is not None
    pyproject.write_text(text.replace(pinned[0], '"troupe-vcs-git>=0.3"'), encoding="utf-8")
    with pytest.raises(bundle_gate.GateError, match="neither bare nor a pin"):
        bundle_gate.judge(root, base_changelog("pr637"))


def test_a_config_without_the_bundle_is_named(tmp_path: Path) -> None:
    root = editable(tmp_path, "pr637")
    config = read_json(root, CONFIG)
    bundle = bundle_path(root)
    del config["packages"][bundle]
    (root / CONFIG).write_text(json.dumps(config), encoding="utf-8")
    with pytest.raises(bundle_gate.GateError, match="no entry with 'package-name': 'troupe-run'"):
        bundle_gate.judge(root, None)
