# Source: troupe-run/infrastructure. Change it there; copies in other repositories are delivered.
"""Checking a range of commits, on pre-push and in CI: their messages, schema types, delivered
files changed by others, release-please's and Dependabot's branches, and the Dependabot exemption
(spec: dependency-updates).

Part of the guard, split from scripts/guard.py to keep each file short enough to review in one read
(#350; split-guard-modules design D1). scripts/guard.py is the entry point the hooks and workflows
run; it imports this module and re-exports what other scripts read. Standard library only, like the
rest of the guard."""

from __future__ import annotations

import json
import re
import subprocess
import tomllib
from collections.abc import Iterable, Sequence
from pathlib import Path

from guard_commits import (
    _conventional_subject,
    _delivered_refusal,
    _markup,
    commit_branch_change,
    commit_message,
    delivered_paths,
    pr_description,
    pr_title,
    schema_commit_type,
    schema_files,
    unticked_archived_tasks,
)
from guard_facts import (
    ALLOW,
    COMMIT_PATTERN,
    RELEASING_TYPES,
    SOURCE_REPOSITORY,
    Decision,
    _git_env,
    git,
)
from guard_wording import wording_in_range

DELIVERY_AUTHOR_EMAIL = "340938853+troupe-run-infrastructure[bot]@users.noreply.github.com"
"""The infrastructure App's bot account, which makes every delivery commit."""
RELEASE_BRANCH_PREFIX = "release-please--"
RELEASE_REPOSITORIES = frozenset({"troupe-run/troupe", "troupe-run/claude-plugins"})
"""Where a ruleset lets only the release App create or update release-please--* branches
(tofu/release.tf). There, GitHub enforces who writes such a branch, so its name is proof; anywhere
else, a fork included, anyone can use the name (open-release-exemption design D1;
drop-forgery-resistance design D1)."""
DEPENDABOT_BRANCH = re.compile(r"dependabot/[^/]+/.+")
"""The shape of Dependabot's branch names, dependabot/<ecosystem>/<name>, which the ruleset's
refs/heads/dependabot/**/* was shown to reserve. A name of another shape, such as dependabot/x,
isn't trusted even under the prefix: GitHub wasn't shown to reserve it (dependabot-exemption
task 1.3)."""
DEPENDABOT_REPOSITORIES = frozenset(
    {
        "troupe-run/troupe",
        "troupe-run/website",
        "troupe-run/infrastructure",
        "troupe-run/claude-plugins",
    }
)
"""Where a ruleset lets only Dependabot create or update dependabot/ branches
(tofu/dependabot.tf). There, as for release-please's, the name is proof of who wrote the branch;
anywhere else, a fork included, it proves nothing (dependabot-exemption design D2, D3)."""
DEPENDENCY_FILES = frozenset({"package.json", "package-lock.json", "pyproject.toml", "uv.lock"})
"""The files, by name in any directory, that an exempt Dependabot branch may change, for the npm
and uv ecosystems; a github-actions update may change a workflow's uses: lines (design D4). A new
ecosystem's files are added here."""
DEPENDABOT_MANIFESTS = frozenset({"package.json", "pyproject.toml"})
"""The dependency files whose changed lines give a requirement update's versions. The rest of
DEPENDENCY_FILES are lock files, which aren't read (guard-requirement-range design D3)."""
VERSION_NUMBER = re.compile(r"\d+(?:\.\d+)*")
PACKAGE_NAME_SEPARATORS = re.compile(r"[-_.]+")
WORKFLOWS_DIR = ".github/workflows/"
USES_LINE = re.compile(r"\s*(?:-\s+)?uses:\s")
DEPENDABOT_SUBJECT = re.compile(
    r"(?:[a-z]+(?:\([^)]*\))?!?:\s*)?(?:[Bb]ump|[Uu]pdate)\s+(?P<dependency>.+?)"
    r"(?:\s+requirement)?\s+from\s+(?P<old>\S+)\s+to\s+(?P<new>\S+)(?:\s+in\s+(?P<directory>\S+))?"
)
"""Dependabot's subject for one dependency's update: a copy of TITLE in
scripts/dependabot_issues.py, which the guard can't import (design D5). A test holds them equal."""
DEPENDABOT_REQUIREMENT = re.compile(
    r"(?:[a-z]+(?:\([^)]*\))?!?:\s*)?[Uu]pdate\s+(?P<dependency>.+?)\s+requirement"
    r"(?:\s+from\s+(?P<old>\S+)\s+to\s+(?P<new>\S+))?(?:\s+in\s+(?P<directory>\S+))?"
)
"""Dependabot's subject for a requirement update, which moves a range: a copy of REQUIREMENT in
scripts/dependabot_issues.py. A commit's subject stops at "requirement", so its versions are read
from its manifest lines (guard-requirement-range design D2, D3)."""
DEPENDABOT_SHORT_SUBJECT = re.compile(
    r"(?:[a-z]+(?:\([^)]*\))?!?:\s*)?[Bb]ump\s+(?P<dependency>\S+)(?:\s+in\s+(?P<directory>\S+))?"
)
"""Dependabot's subject for a bump whose versions it left out because they're long: "Bump X".
Read only when DEPENDABOT_REQUIREMENT and DEPENDABOT_SUBJECT don't match, so a subject that gives
its versions is read as before (guard-dependabot-short-subject design D1)."""
DEPENDABOT_BUMPS_LINE = re.compile(
    r"Bumps\s+(?:\[(?P<linked>[^\]]+)\]\([^)\s]*\)|(?P<plain>\S+))"
    r"\s+from\s+(?P<old>\S+)\s+to\s+(?P<new>\S+?)\.?"
)
"""The first line of a Dependabot bump's message body: "Bumps [X](<url>) from A to B."
(guard-dependabot-short-subject design D2)."""
DEPENDABOT_LOCKS = frozenset({"uv.lock", "package-lock.json"})
"""The lock files whose versions of a dependency are read for a short subject (design D2)."""
DEPENDABOT_SPECIFIER = re.compile(r"(?P<operator><=|>=|==|!=|~=|<|>|\^|~|=)?(?P<version>.+)")
"""One bound of a range: a copy of SPECIFIER in scripts/dependabot_issues.py (design D4)."""
DEPENDABOT_VERSION = re.compile(r"v?(\d+(?:\.\d+)*)")
UPDATE_TYPE = re.compile(r"^\s*update-type:\s*(.*?)\s*$", re.MULTILINE)
EXEMPT_UPDATE_TYPES = frozenset({"version-update:semver-minor", "version-update:semver-patch"})
DEPENDABOT_DOCS = (
    f"https://github.com/{SOURCE_REPOSITORY}/blob/main/docs/development-workflow.md"
    "#dependabot-pull-requests"
)


# --- checking a range of commits (pre-push and CI) -------------------------------------------


def _is_null(sha: str) -> bool:
    return set(sha) == {"0"}


def commits_in_range(root: Path, base: str | None, head: str) -> list[str]:
    """Commits reachable from ``head`` but not ``base``. With no usable base, everything not on
    any remote-tracking branch (a branch being pushed for the first time)."""
    if base and not _is_null(base):
        result = subprocess.run(
            ["git", "rev-list", f"{base}..{head}"],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
            env=_git_env(),
        )
        if result.returncode == 0:
            return result.stdout.split()
    return git(root, "rev-list", head, "--not", "--remotes").split()


def nonconforming_commits(root: Path, commits: Iterable[str]) -> Decision:
    """The commit-message rule over many commits, naming each one that fails."""
    bad: list[str] = []
    for sha in commits:
        message = git(root, "log", "-1", "--format=%B", sha)
        decision = commit_message(message)
        if decision.refused:
            first = next((line for line in message.split("\n") if line.strip()), "")
            conventional = COMMIT_PATTERN.match(_conventional_subject(message))
            markup = _markup(message) if conventional else ALLOW
            bad.append(f"{sha[:7]} " + (markup.problem if markup.refused else f"'{first}'"))
    if not bad:
        return ALLOW
    listed = "; ".join(bad[:5]) + (f"; and {len(bad) - 5} more" if len(bad) > 5 else "")
    return Decision(
        "commit-message",
        f"{len(bad)} commit(s) aren't Conventional Commits, or hold text release notes read as "
        f"HTML: {listed}.",
        "Reword them before they're shared: git commit --amend for the last commit, or git rebase "
        "with --exec / reword for earlier ones. Expected form: 'feat(cli): add --version', with "
        "no angle brackets or entities in the subject or a BREAKING CHANGE note (backticks don't "
        "help).",
    )


def schema_commit_types(root: Path, commits: Iterable[str]) -> Decision:
    """The schema-commit-type rule over many commits, each judged on its own changes, so a commit
    amended, reworded or made with --no-verify is still caught (design D5)."""
    bad: list[str] = []
    for sha in commits:
        message = git(root, "log", "-1", "--format=%B", sha)
        # --root so a repository's first commit lists its files; --no-renames so a move lists both.
        paths = git(
            root, "diff-tree", "--no-commit-id", "--name-only", "--no-renames", "-r", "--root", sha
        ).splitlines()
        if schema_commit_type(message, paths).refused:
            first = next((line for line in message.splitlines() if line.strip()), "")
            bad.append(f"{sha[:7]} '{first}' ({', '.join(schema_files(paths)[:5])})")
    if not bad:
        return ALLOW
    listed = "; ".join(bad[:5]) + (f"; and {len(bad) - 5} more" if len(bad) > 5 else "")
    return Decision(
        "schema-commit-type",
        f"{len(bad)} commit(s) change protocol schemas under a type that releases nothing: "
        f"{listed}.",
        f"Reword each to a type that releases ({', '.join(RELEASING_TYPES)}), or mark it "
        "breaking: git commit --amend for the last commit, or git rebase with reword for earlier "
        "ones. If the rest of a commit's work shouldn't release, split the schema change out.",
    )


def delivered_changes_by_others(
    root: Path, commits: Iterable[str], delivered: frozenset[str]
) -> Decision:
    """The delivered-file rule over many commits: only the App's deliveries may change them."""
    bad: list[str] = []
    for sha in commits:
        if git(root, "log", "-1", "--format=%ae", sha) == DELIVERY_AUTHOR_EMAIL:
            continue
        changed = git(root, "diff-tree", "--no-commit-id", "--name-only", "-r", sha).splitlines()
        touched = sorted(path for path in changed if path in delivered)
        if touched:
            bad.append(f"{sha[:7]} ({', '.join(touched)})")
    if not bad:
        return ALLOW
    return _delivered_refusal(bad, "commits not made by the delivery change delivered files")


def reserved_release_branch(branch: str | None, repository: str | None) -> bool:
    """A release-please branch in a repository where GitHub lets only the release App create or
    update it. The name is the whole test: who authored the commits isn't asked, because a pusher
    writes that, and GitHub sees the owner and their agents as one identity (#47;
    drop-forgery-resistance design D1). With no repository named, nothing is exempt."""
    return repository in RELEASE_REPOSITORIES and (branch or "").startswith(RELEASE_BRANCH_PREFIX)


def reserved_dependabot_branch(branch: str | None, repository: str | None) -> bool:
    """A Dependabot branch in a repository where GitHub lets only Dependabot create or update it.
    As for a release branch, the name is the proof, and no author is read (dependabot-exemption
    design D3). With no repository named, nothing is reserved."""
    return repository in DEPENDABOT_REPOSITORIES and bool(DEPENDABOT_BRANCH.fullmatch(branch or ""))


def dependabot_update_kind(old: str | None, new: str | None) -> str:
    """Dependabot's counting, as update_type in scripts/dependabot_issues.py counts: the first part
    that differs is major, the second minor, any later one patch. Anything that isn't a run of
    dotted digits is unknown (design D5)."""
    if old is None or new is None:
        return "unknown"
    a, b = DEPENDABOT_VERSION.fullmatch(old), DEPENDABOT_VERSION.fullmatch(new)
    if not a or not b:
        return "unknown"
    left = [int(part) for part in a.group(1).split(".")]
    right = [int(part) for part in b.group(1).split(".")]
    width = max(len(left), len(right))
    left += [0] * (width - len(left))
    right += [0] * (width - len(right))
    for index, (x, y) in enumerate(zip(left, right, strict=True)):
        if x != y:
            return ("major", "minor")[index] if index < 2 else "patch"
    return "unknown"


DEPENDABOT_KINDS = ("patch", "minor", "major")


def _dependabot_raised(old: str, new: str) -> bool:
    """Whether ``new`` is a later version than ``old``, both dotted digits, missing parts zero."""
    a, b = DEPENDABOT_VERSION.fullmatch(old), DEPENDABOT_VERSION.fullmatch(new)
    if not a or not b:
        return False
    left = [int(part) for part in a.group(1).split(".")]
    right = [int(part) for part in b.group(1).split(".")]
    width = max(len(left), len(right))
    return right + [0] * (width - len(right)) > left + [0] * (width - len(left))


def dependabot_pairs_kind(pairs: Iterable[tuple[str, str]]) -> str:
    """A copy of pairs_kind in scripts/dependabot_issues.py: each version that changes is counted
    by dependabot_update_kind and must go up, and the largest move is the kind. A version that goes
    down, or none changing, is unknown (guard-requirement-range design D3, D4)."""
    largest = -1
    for old, new in pairs:
        if old == new:
            continue
        kind = dependabot_update_kind(old, new)
        if kind == "unknown" or not _dependabot_raised(old, new):
            return "unknown"
        largest = max(largest, DEPENDABOT_KINDS.index(kind))
    return DEPENDABOT_KINDS[largest] if largest >= 0 else "unknown"


def _dependabot_specifiers(text: str) -> dict[str, str] | None:
    """A range's bounds by operator, or None when a bound isn't an operator and a version, or an
    operator comes twice."""
    found: dict[str, str] = {}
    for part in re.split(r"[,\s]+", text.strip()):
        match = DEPENDABOT_SPECIFIER.fullmatch(part)
        if not match or not DEPENDABOT_VERSION.fullmatch(match.group("version")):
            return None
        operator = match.group("operator") or ""
        if operator in found:
            return None
        found[operator] = match.group("version")
    return found


def dependabot_range_kind(old: str | None, new: str | None) -> str:
    """A copy of range_kind in scripts/dependabot_issues.py: the bounds of two ranges, paired by
    operator, counted by dependabot_pairs_kind. Ranges whose operators differ are unknown (design
    D4)."""
    if old is None or new is None:
        return "unknown"
    a, b = _dependabot_specifiers(old), _dependabot_specifiers(new)
    if a is None or b is None or a.keys() != b.keys():
        return "unknown"
    return dependabot_pairs_kind((a[operator], b[operator]) for operator in a)


def dependabot_subject_kind(subject: str) -> str:
    """The kind of update a Dependabot subject names: patch, minor, major, or unknown when it
    doesn't name one dependency moving between two versions, or a requirement moving between two
    ranges (guard-requirement-range design D3 step 6)."""
    requirement = DEPENDABOT_REQUIREMENT.fullmatch(subject.strip())
    if requirement:
        return dependabot_range_kind(requirement.group("old"), requirement.group("new"))
    match = DEPENDABOT_SUBJECT.fullmatch(subject.strip())
    if not match:
        return "unknown"
    return dependabot_update_kind(match.group("old"), match.group("new"))


def dependabot_short_subject(subject: str) -> str | None:
    """The dependency a "Bump X" subject names when it leaves out the versions, or None when it
    doesn't, including every subject DEPENDABOT_REQUIREMENT or DEPENDABOT_SUBJECT reads, which keep
    their reading (guard-dependabot-short-subject design D1)."""
    text = subject.strip()
    if DEPENDABOT_REQUIREMENT.fullmatch(text) or DEPENDABOT_SUBJECT.fullmatch(text):
        return None
    match = DEPENDABOT_SHORT_SUBJECT.fullmatch(text)
    return match.group("dependency") if match else None


def _only_uses_lines(root: Path, sha: str, path: str) -> bool:
    """Whether every line the commit adds or removes in ``path`` is a uses: line. Only lines inside
    a hunk count, so a file's ---/+++ headers are skipped by where they are, not by how they begin,
    and a changed line that begins with -- or ++ is judged like any other (#204)."""
    diff = git(root, "diff-tree", "-p", "-U0", "--no-commit-id", "--no-color", sha, "--", path)
    changed: list[str] = []
    in_hunk = False
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            in_hunk = False
        elif line.startswith("@@"):
            in_hunk = True
        elif in_hunk and line[:1] in ("+", "-"):
            changed.append(line[1:])
    return bool(changed) and all(USES_LINE.match(line) for line in changed)


def _package_name(text: str) -> str:
    """PEP 503's normal form: lower case, each run of -, _ and . as one -."""
    return PACKAGE_NAME_SEPARATORS.sub("-", text.lower())


def _shown(line: str) -> str:
    line = line.strip()
    return line if len(line) <= 120 else line[:117] + "..."


def dependabot_line_kind(dependency: str, removed: str, added: str) -> tuple[str, str | None]:
    """The kind of one manifest line's move under a requirement update, and None; or unknown, and
    why it can't be read. The lines must be the same but for version numbers, the removed one must
    name the dependency, and the k-th number of one pairs with the k-th of the other (design D3
    steps 3 to 5)."""
    if VERSION_NUMBER.sub("0", removed) != VERSION_NUMBER.sub("0", added):
        return "unknown", "changes more than version numbers"
    name = re.escape(_package_name(dependency))
    # A whole name: no name character, scope (@) or path (/) beside it, so neither @evil/zod nor
    # zod/extra names zod (review on #221).
    if not re.search(rf"(?<![a-z0-9@/-]){name}(?![a-z0-9/-])", _package_name(removed)):
        return "unknown", f"doesn't name {dependency}"
    pairs = list(zip(VERSION_NUMBER.findall(removed), VERSION_NUMBER.findall(added), strict=True))
    if any(old != new and _dependabot_raised(new, old) for old, new in pairs):
        return "unknown", "lowers a version"
    kind = dependabot_pairs_kind(pairs)
    return kind, None if kind != "unknown" else "doesn't move a version up"


def _changed_hunks(diff: str) -> list[tuple[list[str], list[str]]]:
    """Each hunk's removed and added lines, in order, from a -U0 diff of one file."""
    hunks: list[tuple[list[str], list[str]]] = []
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            continue
        if line.startswith("@@"):
            hunks.append(([], []))
        elif hunks and line[:1] == "-":
            hunks[-1][0].append(line[1:])
        elif hunks and line[:1] == "+":
            hunks[-1][1].append(line[1:])
    return hunks


def requirement_commit_kind(root: Path, sha: str, dependency: str) -> tuple[str, str | None]:
    """A requirement commit's kind, read from the manifest lines it changes, and None; or unknown,
    and why it can't be read. Its other paths may be only lock files, which aren't read. Removed
    and added lines pair in order within each hunk, and the largest line's kind is the commit's
    (design D3 steps 1 to 5)."""
    kinds: list[str] = []
    # Path by path, in diff-tree's order, so the first problem found is the one reported.
    for path in _commit_paths(root, sha):
        if path.rsplit("/", 1)[-1] not in DEPENDENCY_FILES:
            return "unknown", f"{path} isn't a manifest or lock file"
        found, why = _manifest_kinds(root, sha, dependency, [path])
        if why is not None:
            return "unknown", why
        kinds += found
    if not kinds:
        return "unknown", "it changes no manifest line"
    return max(kinds, key=DEPENDABOT_KINDS.index), None


def _commit_paths(root: Path, sha: str) -> list[str]:
    return git(
        root, "diff-tree", "--no-commit-id", "--name-only", "--no-renames", "-r", sha
    ).splitlines()


def _manifest_kinds(
    root: Path, sha: str, dependency: str, paths: Iterable[str]
) -> tuple[list[str], str | None]:
    """The kind of each manifest line pair the commit changes in ``paths``, and None; or why a
    pair can't be read. Paths that aren't manifests are skipped (design D3 steps 2 to 5)."""
    kinds: list[str] = []
    for path in paths:
        if path.rsplit("/", 1)[-1] not in DEPENDABOT_MANIFESTS:
            continue
        diff = git(root, "diff-tree", "-p", "-U0", "--no-commit-id", "--no-color", sha, "--", path)
        for removed, added in _changed_hunks(diff):
            if len(removed) != len(added):
                return kinds, f"{path} doesn't pair line for line"
            for old, new in zip(removed, added, strict=True):
                kind, why = dependabot_line_kind(dependency, old, new)
                if why is not None:
                    return kinds, f"{path} '{_shown(old)}' to '{_shown(new)}' {why}"
                kinds.append(kind)
    return kinds, None


def non_dependency_paths(root: Path, commits: Iterable[str]) -> list[str]:
    """The paths the commits change that an exempt Dependabot branch may not: anything but a
    modified dependency file, or a modified workflow whose every changed line is a uses: line
    (design D4). An added, deleted or renamed file is never a version bump."""
    bad: list[str] = []
    for sha in commits:
        listing = git(root, "diff-tree", "--no-commit-id", "-r", "-M", "--name-status", sha)
        for line in listing.splitlines():
            status, *paths = line.split("\t")
            path = paths[-1]
            if status == "M" and path.rsplit("/", 1)[-1] in DEPENDENCY_FILES:
                continue
            workflow = path.startswith(WORKFLOWS_DIR) and path.endswith((".yml", ".yaml"))
            if status == "M" and workflow and _only_uses_lines(root, sha, path):
                continue
            if path not in bad:
                bad.append(path)
    return bad


def requirement_reasons(
    root: Path, sha: str, subject: str, requirement: re.Match[str]
) -> list[str]:
    """Why a requirement commit isn't a minor or patch update, read from its manifest lines; and,
    when its subject gives ranges too, whether the two readings disagree (design D3 step 6, D5)."""
    kind, why = requirement_commit_kind(root, sha, requirement.group("dependency"))
    if why is not None:
        return [f"{sha[:7]}'s requirement versions can't be read as a minor or patch update: {why}"]
    reasons = [f"{sha[:7]} ('{subject}') is a major update"] if kind == "major" else []
    if requirement.group("old") is not None:
        stated = dependabot_subject_kind(subject)
        if stated != kind:
            reasons.append(
                f"{sha[:7]}'s subject and diff disagree: the subject's ranges are {stated}, "
                f"its diff {kind}"
            )
    return reasons


def _plain_version(version: str) -> str:
    return version[1:] if version[:1] == "v" else version


def bumps_line_versions(message: str, dependency: str) -> tuple[str, str] | str | None:
    """The versions the message's first body line gives for ``dependency``: (A, B); a string
    saying why that line can't be read; or None when the line isn't a Bumps line. Only the first
    line after the subject is read, so a changelog quoted further down isn't taken for it
    (guard-dependabot-short-subject design D2.1)."""
    body = [line.strip() for line in message.splitlines()[1:]]
    first = next((line for line in body if line), "")
    match = DEPENDABOT_BUMPS_LINE.fullmatch(first)
    if not match:
        return None
    named = match.group("linked") or match.group("plain")
    if _package_name(named) != _package_name(dependency):
        return f"its Bumps line names {named}, not {dependency}"
    return _plain_version(match.group("old")), _plain_version(match.group("new"))


def lock_versions(name: str, text: str, dependency: str) -> list[str] | str:
    """Every version of ``dependency`` a uv.lock or package-lock.json holds, or why it can't be
    read: uv.lock's [[package]] entries by PEP 503 name, package-lock.json's packages by their
    last node_modules/ segment (design D2.2)."""
    wanted = _package_name(dependency)
    found: list[str] = []
    try:
        if name == "uv.lock":
            packages = tomllib.loads(text).get("package", [])
            if not isinstance(packages, list):
                return "has no [[package]] list"
            for package in packages:
                if isinstance(package, dict) and _package_name(str(package.get("name"))) == wanted:
                    found.append(str(package.get("version")))
        else:
            entries = json.loads(text).get("packages")
            if not isinstance(entries, dict):
                return "has no packages"
            for key, entry in entries.items():
                if "node_modules/" not in key or not isinstance(entry, dict):
                    continue
                if key.rsplit("node_modules/", 1)[1].lower() == dependency.lower():
                    found.append(str(entry.get("version")))
    except (tomllib.TOMLDecodeError, json.JSONDecodeError, AttributeError) as error:
        return f"can't be parsed ({type(error).__name__})"
    return found


def lock_move(root: Path, sha: str, path: str, dependency: str) -> tuple[str, str] | str:
    """The one version of ``dependency`` that ``path`` moves from and the one it moves to, read
    from the file at the commit's parent and at the commit; or why it can't be read (design D2.2).
    Entries are compared as multisets, so one that stays the same doesn't count, and the versions
    that go and come are counted once each: copies of one version moving together are one move."""
    name = path.rsplit("/", 1)[-1]
    sides: list[list[str]] = []
    for revision in (f"{sha}^", sha):
        try:
            text = git(root, "show", f"{revision}:{path}")
        except RuntimeError:
            return f"{path} can't be read at {revision[:8]}"
        versions = lock_versions(name, text, dependency)
        if isinstance(versions, str):
            return f"{path} {versions}"
        sides.append(versions)
    before, after = sides
    # Distinct versions, so entries at one version that all move to another (hoisted and nested
    # copies) count as one move (review on #302).
    gone = sorted({v for v in before if before.count(v) > after.count(v)})
    came = sorted({v for v in after if after.count(v) > before.count(v)})
    if len(gone) != 1 or len(came) != 1:
        return (
            f"{path} doesn't move one version of {dependency} to one other "
            f"(from {', '.join(gone) or 'none'} to {', '.join(came) or 'none'})"
        )
    return gone[0], came[0]


def short_subject_reasons(
    root: Path, sha: str, subject: str, message: str, dependency: str
) -> list[str]:
    """Why a commit whose subject is "Bump X", with no versions, isn't a minor or patch update.
    Its versions are read from its message's Bumps line and each lock file it changes, and the
    step from each manifest line it changes. At least two readings must be found and agree; the
    updated-dependencies metadata is never one (design D2, D3, D5)."""
    short = sha[:7]
    readings: list[tuple[str, tuple[str, str]]] = []
    bumps = bumps_line_versions(message, dependency)
    if isinstance(bumps, str):
        return [f"{short}'s {bumps}"]
    if bumps is not None:
        readings.append(("its Bumps line", bumps))
    paths = _commit_paths(root, sha)
    for path in paths:
        if path.rsplit("/", 1)[-1] in DEPENDABOT_LOCKS:
            move = lock_move(root, sha, path, dependency)
            if isinstance(move, str):
                return [f"{short}'s {move}"]
            readings.append((path, move))
    kinds, why = _manifest_kinds(root, sha, dependency, paths)
    if why is not None:
        return [f"{short}'s manifest lines can't be read for {dependency}: {why}"]
    manifest = max(kinds, key=DEPENDABOT_KINDS.index) if kinds else None
    found = [source for source, _ in readings] + (["its manifest lines"] if manifest else [])
    if len(found) < 2:
        return [
            f"{short}'s subject '{subject}' gives no versions, and its message and diff give "
            f"{len(found)} reading(s) of {dependency}'s, where two must agree "
            f"(found: {', '.join(found) or 'none'})"
        ]
    if len({versions for _, versions in readings}) > 1:
        said = ", ".join(f"{source} says {old} to {new}" for source, (old, new) in readings)
        return [f"{short}'s readings of {dependency}'s versions disagree: {said}"]
    old, new = readings[0][1]
    kind = dependabot_update_kind(old, new)
    if kind == "unknown" or not _dependabot_raised(old, new):
        return [
            f"{short}'s versions of {dependency}, {old} to {new}, can't be read as a minor or "
            "patch update"
        ]
    if manifest is not None and manifest != kind:
        return [
            f"{short}'s manifest lines move {dependency} by a {manifest} step, but its versions "
            f"{old} to {new} are a {kind}"
        ]
    if kind == "major":
        return [f"{short} ('{subject}', {dependency} {old} to {new}) is a major update"]
    return []


def dependabot_ineligibility(root: Path, commits: Sequence[str]) -> str | None:
    """Why the commits aren't a minor or patch update of dependency files only, or None when they
    are. Each commit's message is read, not the pull request's title, which anyone with write
    access can edit; on a reserved branch only Dependabot writes the messages (design D3, D5)."""
    reasons: list[str] = []
    if not commits:
        reasons.append("it carries no commits")
    for sha in commits:
        # NUL, not a newline: git() strips, and a root commit's parents are empty.
        parents, _, message = git(root, "log", "-1", "--format=%P%x00%B", sha).partition("\0")
        if len(parents.split()) > 1:
            # diff-tree lists no paths for a merge, and Dependabot never makes one (#205).
            reasons.append(
                f"{sha[:7]} is a merge commit, and Dependabot doesn't make merge commits"
            )
        subject = message.splitlines()[0] if message else ""
        requirement = DEPENDABOT_REQUIREMENT.fullmatch(subject.strip())
        short = dependabot_short_subject(subject)
        if requirement:
            reasons += requirement_reasons(root, sha, subject, requirement)
        elif short is not None:
            reasons += short_subject_reasons(root, sha, subject, message, short)
        elif (kind := dependabot_subject_kind(subject)) == "unknown":
            reasons.append(
                f"{sha[:7]}'s subject '{subject}' doesn't give one dependency's versions, so its "
                "kind of update can't be read"
            )
        elif kind == "major":
            reasons.append(f"{sha[:7]} ('{subject}') is a major update")
        for stated in UPDATE_TYPE.findall(message):
            if stated not in EXEMPT_UPDATE_TYPES:
                reasons.append(f"{sha[:7]}'s message says update-type: {stated}")
    others = non_dependency_paths(root, commits)
    if others:
        reasons.append(f"it changes files that aren't dependency files: {', '.join(others)}")
    return "; ".join(reasons) or None


def dependabot_branch_change(
    root: Path, branch: str, repository: str | None, commits: Sequence[str]
) -> Decision:
    """The branch rule on GitHub. A branch matching no change is still refused, unless it's a
    reserved Dependabot branch that is a minor or patch update of dependency files only. A reserved
    one that isn't is told which condition failed (dependabot-exemption design D6)."""
    decision = commit_branch_change(root, branch)
    if not decision.refused or not reserved_dependabot_branch(branch, repository):
        return decision
    reason = dependabot_ineligibility(root, commits)
    if reason is None:
        return ALLOW
    return Decision(
        decision.rule,
        f"{decision.problem} A Dependabot branch is exempt only when it is a minor or patch update "
        f"of dependency files, and {reason}.",
        f"Take the update through an OpenSpec change for its issue ({DEPENDABOT_DOCS}).",
    )


def run_ci(
    root: Path,
    base: str | None,
    head: str,
    branch: str | None,
    title: str | None = None,
    repository: str | None = None,
    description: str | None = None,
) -> list[Decision]:
    """The git-level rules, re-checked on GitHub for a push or a pull request (design D11), and a
    pull request's title and description when there is one. The repository is the one the branch
    lives in, which decides whether a release branch's name exempts it from the branch rule and
    from closing an issue, and whether a Dependabot branch's can exempt it from the branch rule
    (open-release-exemption design D2; drop-forgery-resistance design D1, #47; guard-closes-issue
    design D4; dependabot-exemption design D6)."""
    commits = commits_in_range(root, base, head)
    decisions = [nonconforming_commits(root, commits), schema_commit_types(root, commits)]
    if title is not None:
        decisions.append(pr_title(title))
    release = reserved_release_branch(branch, repository)
    if description is not None and not release:
        decisions.append(pr_description(title or "", description))
    if branch and branch != "main" and not release:
        decisions.append(dependabot_branch_change(root, branch, repository, commits))
    changed = changed_paths(root, commits)

    def read_at_head(path: str) -> str | None:
        result = subprocess.run(
            ["git", "show", f"{head}:{path}"],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
            env=_git_env(),
        )
        return result.stdout if result.returncode == 0 else None

    decisions.append(unticked_archived_tasks(changed, read_at_head))

    def read_at_base(path: str) -> str | None:
        return read_at_head(path) if base is None else _show(root, base, path)

    # The list at the base as well as the head, so a range can't remove its own protection.
    delivered = delivered_paths(read_at_head) | delivered_paths(read_at_base)
    if delivered:
        decisions.append(delivered_changes_by_others(root, commits, delivered))
        decisions.append(wording_in_range(root, head, changed, read_at_head, delivered))
    return [decision for decision in decisions if decision.refused]


def _show(root: Path, revision: str, path: str) -> str | None:
    result = subprocess.run(
        ["git", "show", f"{revision}:{path}"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
        env=_git_env(),
    )
    return result.stdout if result.returncode == 0 else None


def changed_paths(root: Path, commits: Iterable[str]) -> list[str]:
    """Every path the commits change, in order, repeats included."""
    changed: list[str] = []
    for sha in commits:
        changed += git(root, "diff-tree", "--no-commit-id", "--name-only", "-r", sha).splitlines()
    return changed
