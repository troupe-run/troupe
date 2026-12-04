"""The bundle doesn't release at pins that lag its components (spec: releases; bundle-stale-pins
design D2), judged on the real files of two release pull requests: #552, which released troupe-run
0.5.0 pinning every component at its previous release, and #637 as built after the pinning pull
request #635, which released only troupe-run, at the pins #635 moved."""

import json
import re
from pathlib import Path
from typing import Any

import yaml
from conftest import REPO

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
