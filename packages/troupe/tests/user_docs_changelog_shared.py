"""The changelog page's checks that the unit and integration tests share (spec: user-docs,
"A released part's changelog is linked"; docs-audit-fixes design D4)."""

import json
import re
from collections.abc import Sequence

PAGE = "docs/backstage/changelog.md"
CONFIG = "release-please-config.json"
LINK = re.compile(r"\]\(https://github\.com/troupe-run/troupe/blob/main/([^)#\s]+/CHANGELOG\.md)\)")


def changelog_path(path: str, package: dict[str, object]) -> str:
    """The changelog release-please writes for the package at ``path``."""
    return f"{path}/{package.get('changelog-path', 'CHANGELOG.md')}".removeprefix("./")


RELEASE_TAG = re.compile(r"^(?P<component>.+)-v\d+\.\d+\.\d+")


def unlinked_releases(page: str, config: str, tags: Sequence[str]) -> list[str]:
    """Each part with a release tag that the page names without linking its changelog (spec:
    user-docs, "A released part's changelog is linked"; docs-audit-fixes design D4). A first release
    pull request writes the changelog before its tag exists, so it passes."""
    released: dict[str, str] = {}
    for tag in sorted(tags):
        match = RELEASE_TAG.match(tag)
        if match:
            released.setdefault(match.group("component"), tag)
    if not released:
        return [
            f"{PAGE}: the repository has no release tags, so which parts have released can't be "
            "told: fetch them with `git fetch --tags`"
        ]
    packages: dict[str, dict[str, object]] = json.loads(config)["packages"]
    linked = set(LINK.findall(page))
    found = []
    for directory, package in sorted(packages.items()):
        component = package.get("component")
        changelog = changelog_path(directory, package)
        if isinstance(component, str) and component in released and changelog not in linked:
            found.append(
                f"{PAGE} names {component} without linking its changelog, but it has released "
                f"({released[component]}): link {changelog}"
            )
    return found
