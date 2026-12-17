# Source: troupe-run/infrastructure. Change it there; copies in other repositories are delivered.
"""The checks that run only on GitHub: every skill's link (openspec-2-4-1 D9), skillsScope
(skill-links-strict), strict OpenSpec validation (guard-strict-openspec), a troupe spec's
Capability: line (guard-capability-label-at-proposal), and blocked-by (#275).

Part of the guard, split from scripts/guard.py to keep each file short enough to review in one read
(#350; split-guard-modules design D1). scripts/guard.py is the entry point the hooks and workflows
run; it imports this module and re-exports what other scripts read. Standard library only, like the
rest of the guard."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from guard_facts import (
    ALLOW,
    BLOCKED_RULE,
    CAPABILITY_LABELS_PATH,
    CAPABILITY_RULE,
    CLOSING,
    GUARD_MODULES,
    OPENSPEC_RULE,
    SKILL_LINKS_RULE,
    SKILLS_SCOPE_RULE,
    SOURCE_REPOSITORY,
    Decision,
    git,
)
from guard_range import _show, reserved_release_branch

OPENSPEC_ALL_PATHS = frozenset({"scripts/guard.py", ".github/workflows/guard.yml", *GUARD_MODULES})
"""Paths whose change puts every spec and active change in openspec-strict's scope: they decide how
the validation runs and which OpenSpec version runs it (guard-strict-openspec design D3)."""
OPENSPEC_TIMEOUT_SECONDS = 60.0
"""How long OpenSpec's validation may run before openspec-strict fails, well inside the guard
job's 5 minutes (guard-strict-openspec design D2)."""
OPENSPEC_PIN = ".github/workflows/guard.yml"
"""Where the OpenSpec version the check installs is pinned, as OPENSPEC_VERSION (design D6)."""
CAPABILITY_REPOSITORIES = frozenset({"troupe-run/troupe"})
"""Where capability-label applies: the repositories whose specs name capability labels, judged by
the repository the run is in, so a fork's pull request is judged against troupe's labels
(guard-capability-label-at-proposal design D1)."""
CAPABILITY_LABELS_URL = (
    f"https://api.github.com/repos/{SOURCE_REPOSITORY}/contents/{CAPABILITY_LABELS_PATH}?ref=main"
)
CAPABILITY_LABELS_TIMEOUT_SECONDS = 30.0
"""How long reading the declared labels may take before capability-label fails (design D3)."""
GITHUB_API = "https://api.github.com"
BLOCKED_TIMEOUT_SECONDS = 30.0
"""How long each read of an issue's blockers may take before blocked-by fails (auto-merge D7)."""
ISSUE_REFERENCE = re.compile(
    r"(?:#(?P<number>\d+)"
    r"|(?P<repository>[\w.-]+/[\w.-]+)#(?P<cross>\d+)"
    r"|https://github\.com/(?P<url_repository>[\w.-]+/[\w.-]+)/issues/(?P<url_number>\d+))\Z"
)
"""The issue a CLOSING match names: the reference after its keyword, in one of CLOSING's forms."""
QUEUE_REF = re.compile(r"refs/heads/gh-readonly-queue/.+/pr-(?P<number>\d+)-[0-9a-f]{40}")
"""A merge group's head_ref, which names the pull request the group was built for (auto-merge D7,
probed on a throwaway repository: refs/heads/gh-readonly-queue/main/pr-3-<sha>)."""
CAPABILITY_STANDARD_CHANGE = (
    f"https://github.com/{SOURCE_REPOSITORY}/blob/main/docs/standard-changes.md#a-capability-label"
)
"""The standard change that adds a capability label, which an undeclared label's fix links (#152;
design D5)."""


# --- every skill has its link from .claude/skills (openspec-2-4-1 D9, D10) ----------------------

SKILLS_DIR = ".agents/skills"
SKILL_LINKS_DIR = ".claude/skills"
SYMLINK_MODE = "120000"
# Skills whose link may be missing, until each governed repository adds it: a new skill that a
# move of the OpenSpec pin delivers before each repository's follow-up adds its link
# (openspec-2-4-1 design D10). A wrong link fails all the same. Empty since every repository
# links the /openspec router (skill-links-strict design D1).
SKILL_LINKS_PENDING: frozenset[str] = frozenset()


def skill_links(
    root: Path,
    head: str,
    pending: frozenset[str] = SKILL_LINKS_PENDING,
    notes: list[str] | None = None,
) -> Decision:
    """Refuse a head whose skills in .agents/skills/ lack their .claude/skills/<name> symlink to
    ../../.agents/skills/<name>. Read from git's tree, so every OS judges alike (design D9)."""
    listing = git(
        root, "ls-tree", "-r", "-z", "--full-tree", head, "--", SKILLS_DIR, SKILL_LINKS_DIR
    )
    entries: dict[str, tuple[str, str]] = {}
    for record in listing.split("\0"):
        if not record:
            continue
        meta, path = record.split("\t", 1)
        mode, _, sha = meta.split(" ")
        entries[path] = (mode, sha)
    skills = sorted(
        parts[2]
        for path in entries
        if len(parts := path.split("/")) == 4 and f"{parts[0]}/{parts[1]}" == SKILLS_DIR
        and parts[3] == "SKILL.md"
    )  # fmt: skip
    faults: list[str] = []
    for name in skills:
        path = f"{SKILL_LINKS_DIR}/{name}"
        expected = f"../../{SKILLS_DIR}/{name}"
        found = entries.get(path)
        if found is None and any(other.startswith(f"{path}/") for other in entries):
            faults.append(f"{name}: {path} isn't a symlink")
        elif found is None:
            if name in pending:
                if notes is not None:
                    notes.append(
                        f"guard: {SKILL_LINKS_RULE}: {path} is pending: it isn't there yet, and is "
                        "accepted until it is (SKILL_LINKS_PENDING)."
                    )
                continue
            faults.append(f"{name}: {path} is missing")
        elif found[0] != SYMLINK_MODE:
            faults.append(f"{name}: {path} isn't a symlink")
        elif (target := git(root, "cat-file", "blob", found[1])) != expected:
            faults.append(f"{name}: {path} links to {target!r}, not {expected!r}")
    if not faults:
        return Decision()
    names = [fault.split(":", 1)[0] for fault in faults]
    fixes = "; ".join(f"ln -s ../../{SKILLS_DIR}/{name} {SKILL_LINKS_DIR}/{name}" for name in names)
    return Decision(
        SKILL_LINKS_RULE,
        f"each skill in {SKILLS_DIR}/ needs a symlink from {SKILL_LINKS_DIR}/, or Claude can't "
        f"find it: {'; '.join(faults)}.",
        f"Replace each with a symlink, from the repository's root (after `git rm` of anything in "
        f"the way): {fixes}. Then commit the links; git stores them as symlinks on every OS.",
    )


# --- OpenSpec keeps its skills in the repository (skill-links-strict D2-D4) --------------------

OPENSPEC_CONFIG = "openspec/config.yaml"
SKILLS_SCOPE = "project"
# A top-level `skillsScope:` line: the key at column 0, then a colon that ends the line or is
# followed by a space, as YAML reads a mapping key (design D3).
SKILLS_SCOPE_LINE = re.compile(r"skillsScope[ \t]*:(?:[ \t]+(.*))?")
YAML_COMMENT = re.compile(r"[ \t]+#.*")


def _skills_scope_value(raw: str | None) -> str:
    """The value as YAML reads a plain or quoted scalar: no trailing comment, no outer quotes."""
    value = YAML_COMMENT.sub("", raw or "").strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        return value[1:-1]
    return value


def skills_scope(root: Path, head: str) -> Decision:
    """Refuse a head with an openspec/ folder whose openspec/config.yaml doesn't set the top-level
    skillsScope exactly once, to project. Read from git's tree, like skill-links (design D2-D4)."""
    if not git(root, "ls-tree", "--full-tree", head, "--", "openspec"):
        return ALLOW
    fix = (
        f"Put `skillsScope: {SKILLS_SCOPE}` on a line of its own, unindented, in "
        f"{OPENSPEC_CONFIG}, once, and commit it. It keeps OpenSpec's skills in the repository."
    )
    text = _show(root, head, OPENSPEC_CONFIG)
    if text is None:
        problem = f"{OPENSPEC_CONFIG} is missing, so nothing says where OpenSpec keeps its skills."
        return Decision(SKILLS_SCOPE_RULE, problem, fix)
    values = [
        _skills_scope_value(match.group(1))
        for line in text.splitlines()
        if (match := SKILLS_SCOPE_LINE.fullmatch(line.rstrip()))
    ]
    if not values:
        problem = (
            f"{OPENSPEC_CONFIG} has no top-level skillsScope, so OpenSpec asks where its skills go."
        )
    elif len(values) > 1:
        problem = (
            f"{OPENSPEC_CONFIG} sets skillsScope {len(values)} times; YAML keeps only the last, "
            "so set it once."
        )
    elif values[0] != SKILLS_SCOPE:
        problem = f"{OPENSPEC_CONFIG} sets skillsScope to {values[0]!r}, not {SKILLS_SCOPE!r}."
    else:
        return ALLOW
    return Decision(SKILLS_SCOPE_RULE, problem, fix)


# --- strict OpenSpec validation on GitHub (guard-strict-openspec) -----------------------------


@dataclass(frozen=True)
class OpenSpecScope:
    """What openspec-strict judges: everything, or the main specs and active changes named."""

    everything: bool = False
    specs: frozenset[str] = frozenset()
    changes: frozenset[str] = frozenset()

    @property
    def empty(self) -> bool:
        return not (self.everything or self.specs or self.changes)

    def covers(self, kind: str, name: str) -> bool:
        if self.everything:
            return True
        return name in (self.specs if kind == "spec" else self.changes)


def openspec_scope(
    paths: Iterable[str], branch: str | None, pull_request: bool, exists: Callable[[str], bool]
) -> OpenSpecScope:
    """A push to main is judged in full, and so is a range that changes the guard; anything else
    on what it touches: the main specs it changes, and the active changes it changes that still
    exist (design D3). ``exists`` says whether a repository path is a directory at the head."""
    paths = list(paths)
    if (branch == "main" and not pull_request) or any(p in OPENSPEC_ALL_PATHS for p in paths):
        return OpenSpecScope(everything=True)
    specs: set[str] = set()
    changes: set[str] = set()
    for path in paths:
        parts = path.split("/")
        if len(parts) < 4 or parts[0] != "openspec":
            continue
        if parts[1] == "specs":
            specs.add(parts[2])
        elif parts[1] == "changes" and parts[2] != "archive":
            changes.add(parts[2])
    return OpenSpecScope(
        specs=frozenset(s for s in specs if exists(f"openspec/specs/{s}")),
        changes=frozenset(c for c in changes if exists(f"openspec/changes/{c}")),
    )


@dataclass(frozen=True)
class OpenSpecRun:
    """What one run of OpenSpec's strict validation printed, and the version that printed it."""

    status: int
    stdout: str
    stderr: str
    version: str


class OpenSpecUnavailableError(Exception):
    """OpenSpec's validation couldn't be run at all: the CLI is missing, or it ran too long."""

    def __init__(self, problem: str, fix: str) -> None:
        super().__init__(problem)
        self.problem = problem
        self.fix = fix


class UnreadableOpenSpecReportError(Exception):
    """OpenSpec ran, but what it printed isn't a report the guard can read (design D2)."""


@dataclass(frozen=True)
class OpenSpecIssue:
    level: str
    path: str
    message: str


@dataclass(frozen=True)
class OpenSpecItem:
    kind: str
    name: str
    valid: bool
    issues: tuple[OpenSpecIssue, ...]


def _report_item(entry: object) -> OpenSpecItem:
    if not isinstance(entry, dict):
        raise UnreadableOpenSpecReportError("an item isn't an object")
    name, kind, valid, issues = (entry.get(k) for k in ("id", "type", "valid", "issues"))
    if not isinstance(name, str) or kind not in ("spec", "change") or not isinstance(valid, bool):
        raise UnreadableOpenSpecReportError(
            f"an item has no string id, a type of 'spec' or 'change', and a boolean valid: {entry}"
        )
    if not isinstance(issues, list):
        raise UnreadableOpenSpecReportError(f"item {name} has no issues list")
    read: list[OpenSpecIssue] = []
    for issue in issues:
        fields = (
            [issue.get(k) for k in ("level", "path", "message")] if isinstance(issue, dict) else []
        )
        if len(fields) != 3 or not all(isinstance(f, str) for f in fields):
            raise UnreadableOpenSpecReportError(
                f"an issue of item {name} has no string level, path and message: {issue}"
            )
        read.append(OpenSpecIssue(*(str(f) for f in fields)))
    return OpenSpecItem(str(kind), name, valid, tuple(read))


def read_openspec_report(run: OpenSpecRun) -> list[OpenSpecItem]:
    """The items of a run's JSON report. Its exit status is only cross-checked: a failure with
    no failing item, or success with one, is unreadable, not a pass (design D2)."""
    try:
        report = json.loads(run.stdout)
    except json.JSONDecodeError as error:
        raise UnreadableOpenSpecReportError(f"its output isn't JSON ({error})") from None
    entries = report.get("items") if isinstance(report, dict) else None
    if not isinstance(entries, list):
        raise UnreadableOpenSpecReportError("its output has no items list")
    items = [_report_item(entry) for entry in entries]
    failing = any(not item.valid for item in items)
    if failing != (run.status != 0):
        raise UnreadableOpenSpecReportError(
            f"it exited {run.status} but reported "
            f"{'a failing item' if failing else 'no failing item'}"
        )
    return items


REQUIREMENT_INDEX = re.compile(r"^requirements\[(\d+)\]$")
REQUIREMENT_HEADING = re.compile(r"^### Requirement:\s*(.+?)\s*$", re.MULTILINE)


def requirement_name(root: Path, spec: str, index: int) -> str | None:
    """The name of a main spec's requirement OpenSpec counts as ``index``: the index-th
    '### Requirement:' heading, from 0 (design D4). None when there's no such file or heading."""
    try:
        text = (root / "openspec" / "specs" / spec / "spec.md").read_text(encoding="utf-8")
    except OSError:
        return None
    names = REQUIREMENT_HEADING.findall(text)
    return names[index] if index < len(names) else None


def _issue_text(root: Path, item: OpenSpecItem, issue: OpenSpecIssue) -> str:
    where = issue.path
    match = REQUIREMENT_INDEX.match(issue.path)
    if item.kind == "spec" and match:
        name = requirement_name(root, item.name, int(match.group(1)))
        if name is not None:
            where = f'requirement "{name}" ({issue.path})'
    elif item.kind == "change" and issue.path.endswith(".md"):
        where = f"openspec/changes/{item.name}/specs/{issue.path}"
    return f"{where}: [{issue.level.lower()}] {issue.message}"


def openspec_refusal(root: Path, items: Iterable[OpenSpecItem], version: str) -> Decision:
    """One refusal listing every failing item, each issue naming its requirement (design D5)."""
    failing = [item for item in items if not item.valid]
    if not failing:
        return ALLOW
    listed = "; ".join(
        f"{item.kind} {item.name}: "
        + ("; ".join(_issue_text(root, item, i) for i in item.issues) or "no issue given")
        for item in failing
    )
    target = f"{failing[0].name} --type {failing[0].kind}" if len(failing) == 1 else "--all"
    return Decision(
        OPENSPEC_RULE,
        f"{len(failing)} item(s) fail OpenSpec's strict validation: {listed}.",
        f"Run `openspec validate {target} --strict` with OpenSpec {version} and fix what it "
        "reports. For a long requirement, move examples into scenarios, or split it.",
    )


def run_openspec(root: Path) -> OpenSpecRun:
    """OpenSpec's strict validation of every main spec and active change, with its telemetry
    off. shutil.which finds npm's openspec.cmd on Windows too (design D1, D2)."""
    executable = shutil.which("openspec")
    if executable is None:
        raise OpenSpecUnavailableError(
            "the OpenSpec CLI wasn't found on PATH.",
            f"Install it before the guard runs, at the version {OPENSPEC_PIN} pins "
            "(OPENSPEC_VERSION).",
        )
    # Without the run's token, which only capability-label's read of the labels needs
    # (guard-capability-label-at-proposal design D3).
    env = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
    env |= {"OPENSPEC_TELEMETRY": "0", "DO_NOT_TRACK": "1"}

    def call(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [executable, *args],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            env=env,
            timeout=OPENSPEC_TIMEOUT_SECONDS,
        )

    try:
        version = call("--version")
        result = call("validate", "--all", "--strict", "--json", "--no-interactive")
    except subprocess.TimeoutExpired:
        raise OpenSpecUnavailableError(
            f"OpenSpec's validation ran for more than {OPENSPEC_TIMEOUT_SECONDS:g} seconds.",
            "Re-run the check. If it times out again, run the validation locally to see why.",
        ) from None
    shown = version.stdout.strip() if version.returncode == 0 else ""
    return OpenSpecRun(result.returncode, result.stdout, result.stderr, shown or "(unknown)")


def openspec_strict(
    root: Path,
    scope: OpenSpecScope,
    run: Callable[[Path], OpenSpecRun] = run_openspec,
    notes: list[str] | None = None,
) -> Decision:
    """The openspec-strict rule. With no openspec/ root or nothing in scope, OpenSpec isn't run;
    otherwise a run that can't be had or read fails, and never passes (design D2). ``notes``
    gets one line saying what was judged, so a passing run's log shows it."""
    said = notes if notes is not None else []
    if not (root / "openspec").is_dir():
        said.append("guard: openspec-strict: no openspec/ root, so OpenSpec wasn't run.")
        return ALLOW
    if scope.empty:
        said.append(
            "guard: openspec-strict: no spec or active change in scope, so OpenSpec wasn't run."
        )
        return ALLOW
    try:
        result = run(root)
    except OpenSpecUnavailableError as error:
        return Decision(OPENSPEC_RULE, error.problem, error.fix)
    try:
        items = read_openspec_report(result)
    except UnreadableOpenSpecReportError as error:
        stderr = result.stderr.strip()[-500:] or "(empty)"
        return Decision(
            OPENSPEC_RULE,
            f"couldn't read OpenSpec {result.version}'s result: {error}. It exited "
            f"{result.status}; its error output ends: {stderr}",
            "Re-run the check. If it fails again, run the same validation locally with that "
            "version; if OpenSpec's report has changed shape, the guard's reading of it needs "
            "changing in troupe-run/infrastructure.",
        )
    judged = [item for item in items if scope.covers(item.kind, item.name)]
    which = "every spec and active change" if scope.everything else "what the range touches"
    said.append(
        f"guard: openspec-strict: OpenSpec {result.version} validated {len(judged)} of "
        f"{len(items)} item(s), {which}."
    )
    return openspec_refusal(root, judged, result.version)


# --- a troupe spec's Capability: line (spec-capability-label-check, guard-capability-label-at-
# proposal) ------------------------------------------------------------------------------------
# The first non-blank line of a spec's Purpose names its capability labels (troupe#170 design D2).
# Read here, in the delivered guard, and imported by scripts/oob.py, so the line's shape lives in
# one place (guard-capability-label-at-proposal design D6).

CAPABILITY_SHAPE = "Capability: `cap:<name>`, `cap:<name>`"
CAPABILITY_LINE = re.compile(r"Capability: (`[^`\s]+`(?:, `[^`\s]+`)*)")


def purpose_lines(spec_md: str) -> list[str]:
    """The lines of a spec's `## Purpose` section; [] when there is none."""
    lines: list[str] = []
    inside = False
    for line in spec_md.splitlines():
        if line.startswith("## "):
            if inside:
                break
            inside = line.strip() == "## Purpose"
        elif inside:
            lines.append(line)
    return lines


def capability_line(spec_md: str) -> str | None:
    """The Purpose's first non-blank line when it's meant as the Capability: line, else None.
    Any spelling of capability or capabilities, in any case, is meant as the line, so a misspelt
    one is malformed rather than "no label" (spec-capability-label-check design D2)."""
    first = next((line.strip() for line in purpose_lines(spec_md) if line.strip()), "")
    return first if first.lower().startswith("capabilit") else None


class MalformedCapabilityLineError(Exception):
    """A Capability: line that isn't in the agreed shape: never read as naming no label, or as
    naming the labels it seems to (spec-capability-label-check design D2)."""


def capability_labels(spec_md: str) -> list[str]:
    """The labels a spec names in its Capability: line; [] when it has none."""
    line = capability_line(spec_md)
    if line is None:
        return []
    match = CAPABILITY_LINE.fullmatch(line)
    labels = [label.strip("`") for label in match.group(1).split(", ")] if match else []
    if not labels or len(set(labels)) != len(labels):
        raise MalformedCapabilityLineError(line)
    return labels


@dataclass(frozen=True)
class CapabilitySpec:
    """A spec capability-label judges: a main spec, or one an active change proposes."""

    name: str
    change: str | None
    text: str

    @property
    def where(self) -> str:
        spec = f"spec `{self.name}`"
        return f"change `{self.change}`: {spec}" if self.change else spec


def capability_specs(root: Path, scope: OpenSpecScope) -> list[CapabilitySpec]:
    """The main specs in scope, and each delta in an active change in scope whose main spec doesn't
    exist yet, whose Purpose becomes the new spec's. A delta for a spec that exists isn't judged:
    OpenSpec ignores its Purpose (design D2; troupe#170 design D1, D3)."""
    openspec = root / "openspec"
    if scope.everything:
        specs = sorted(p.name for p in (openspec / "specs").glob("*") if p.is_dir())
        changes = sorted(
            p.name for p in (openspec / "changes").glob("*") if p.is_dir() and p.name != "archive"
        )
    else:
        specs, changes = sorted(scope.specs), sorted(scope.changes)
    found: list[CapabilitySpec] = []
    for name in specs:
        path = openspec / "specs" / name / "spec.md"
        if path.is_file():
            found.append(CapabilitySpec(name, None, path.read_text(encoding="utf-8")))
    for change in changes:
        for path in sorted((openspec / "changes" / change / "specs").glob("*/spec.md")):
            if not (openspec / "specs" / path.parent.name).exists():
                found.append(
                    CapabilitySpec(path.parent.name, change, path.read_text(encoding="utf-8"))
                )
    return sorted(found, key=lambda spec: (spec.name, spec.change or ""))


class UnreadableLabelsError(Exception):
    """The declared labels couldn't be had, or aren't a list of labels: never "no labels"
    (design D3)."""


def _send(request: urllib.request.Request, timeout: float) -> bytes:
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (fixed https URL)
        body: bytes = response.read()
        return body


def declared_labels(
    send: Callable[[urllib.request.Request, float], bytes] = _send,
) -> frozenset[str]:
    """The label names CAPABILITY_LABELS_PATH declares on SOURCE_REPOSITORY's main, read through
    GitHub's contents API, with the run's token when there is one (design D3)."""
    request = urllib.request.Request(
        CAPABILITY_LABELS_URL, headers={"Accept": "application/vnd.github.raw+json"}
    )
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        # Unredirected: urllib doesn't carry it to a redirect's request, wherever it points (#206).
        request.add_unredirected_header("Authorization", f"Bearer {token}")
    try:
        body = send(request, CAPABILITY_LABELS_TIMEOUT_SECONDS)
    except urllib.error.HTTPError as error:
        raise UnreadableLabelsError(f"GitHub answered {error.code} {error.reason}") from error
    except OSError as error:  # a timeout or a failed connection, URLError included
        raise UnreadableLabelsError(f"the request failed: {error}") from error
    try:
        labels = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise UnreadableLabelsError(f"it isn't JSON: {error}") from error
    if not isinstance(labels, list) or not all(
        isinstance(label, dict) and isinstance(label.get("name"), str) for label in labels
    ):
        raise UnreadableLabelsError("it isn't a list of labels, each with a string name")
    return frozenset(label["name"] for label in labels)


def capability_label(
    root: Path,
    scope: OpenSpecScope,
    repository: str | None,
    read_labels: Callable[[], frozenset[str]] = declared_labels,
    notes: list[str] | None = None,
) -> Decision:
    """The capability-label rule. Outside CAPABILITY_REPOSITORIES, or with no spec in scope, the
    labels aren't read; otherwise a read that fails fails the rule, and never passes (design D1-D5).
    ``notes`` gets one line saying what was judged."""
    said = notes if notes is not None else []
    if repository not in CAPABILITY_REPOSITORIES:
        said.append(
            f"guard: {CAPABILITY_RULE}: {repository or 'this repository'} names no capability "
            "labels, so it wasn't checked."
        )
        return ALLOW
    specs = capability_specs(root, scope) if (root / "openspec").is_dir() else []
    if not specs:
        said.append(f"guard: {CAPABILITY_RULE}: no spec in scope, so the labels weren't read.")
        return ALLOW
    try:
        declared = read_labels()
    except UnreadableLabelsError as error:
        return Decision(
            CAPABILITY_RULE,
            f"couldn't read the declared labels, {CAPABILITY_LABELS_PATH} on "
            f"{SOURCE_REPOSITORY}'s main: {error}.",
            "Re-run the check. If it fails again, tell the owner, with the run's URL.",
        )
    which = "every spec" if scope.everything else "what the range touches"
    said.append(
        f"guard: {CAPABILITY_RULE}: judged {len(specs)} spec(s), {which}, against "
        f"{len(declared)} declared label(s)."
    )
    findings: list[str] = []
    undeclared = no_line = proposed_line = False
    for spec in specs:
        try:
            named = capability_labels(spec.text)
        except MalformedCapabilityLineError as error:
            findings.append(f"{spec.where}: its Capability: line is malformed: {str(error)!r}")
            no_line, proposed_line = True, proposed_line or spec.change is not None
            continue
        if not named:
            findings.append(
                f"{spec.where} names no capability label: its Purpose doesn't start with a "
                "Capability: line"
            )
            no_line, proposed_line = True, proposed_line or spec.change is not None
        for label in named:
            if label not in declared:
                findings.append(
                    f"{spec.where} names `{label}`, which {SOURCE_REPOSITORY} doesn't declare "
                    "on main"
                )
                undeclared = True
    if not findings:
        return ALLOW
    fixes: list[str] = []
    if undeclared:
        fixes.append(
            "For a label that isn't declared, add it as a standard change: open the label's "
            f"sub-issue from {CAPABILITY_STANDARD_CHANGE} under the needing issue's Epic, so it "
            "blocks that issue, and re-run this check once the label's pull request has merged. "
            "Or name a declared label."
        )
    if no_line:
        fixes.append(
            f"Make the first line of the spec's Purpose {CAPABILITY_SHAPE}"
            + (
                "; for a proposed spec, at the top of the delta's `## Purpose`, which OpenSpec "
                "carries into the new spec"
                if proposed_line
                else ""
            )
            + "."
        )
    return Decision(
        CAPABILITY_RULE,
        f"{len(findings)} problem(s) with the capability labels specs name: "
        + "; ".join(findings)
        + ".",
        " ".join(fixes),
    )


# --- blocked-by (#275; auto-merge design D7) -------------------------------------------------


class UnreadableGitHubError(Exception):
    """A read from GitHub's API that failed or returned something unexpected: never "no data"."""


def github_get(path: str, send: Callable[[urllib.request.Request, float], bytes] = _send) -> object:
    """GET a path of GitHub's REST API, with the run's token when there is one, sent only to the API
    (unredirected, as declared_labels sends it, #206)."""
    request = urllib.request.Request(  # noqa: S310 (a fixed https URL)
        f"{GITHUB_API}/{path}", headers={"Accept": "application/vnd.github+json"}
    )
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        request.add_unredirected_header("Authorization", f"Bearer {token}")
    try:
        body = send(request, BLOCKED_TIMEOUT_SECONDS)
    except urllib.error.HTTPError as error:
        raise UnreadableGitHubError(f"GitHub answered {error.code} {error.reason}") from error
    except OSError as error:  # a timeout or a failed connection, URLError included
        raise UnreadableGitHubError(f"the request failed: {error}") from error
    try:
        result: object = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise UnreadableGitHubError(f"it isn't JSON: {error}") from error
    return result


def closed_issues(description: str, repository: str) -> list[tuple[str, int]]:
    """The issues a description closes, read with CLOSING as pr-closes-issue reads them, each as
    (owner/name, number); a bare #n is in ``repository``. In order, without repeats."""
    found: list[tuple[str, int]] = []
    for match in CLOSING.finditer(description):
        reference = match.group(0).split()[-1]
        parsed = ISSUE_REFERENCE.match(reference)
        if parsed is None:  # CLOSING's forms are ISSUE_REFERENCE's, so this can't happen
            continue
        if parsed.group("number"):
            issue = (repository, int(parsed.group("number")))
        elif parsed.group("cross"):
            issue = (parsed.group("repository"), int(parsed.group("cross")))
        else:
            issue = (parsed.group("url_repository"), int(parsed.group("url_number")))
        if issue not in found:
            found.append(issue)
    return found


def _repository_of(blocker: Mapping[str, object]) -> str | None:
    url = blocker.get("repository_url")
    prefix = f"{GITHUB_API}/repos/"
    if isinstance(url, str) and url.startswith(prefix):
        return url.removeprefix(prefix)
    return None


def open_blockers(
    repository: str, number: int, read: Callable[[str], object] = github_get
) -> list[str]:
    """The issues still open that block repository#number, as owner/name#n. Every page is read; a
    blocker of any type counts (owner, 2026-11-19), and anything unreadable raises."""
    found: list[str] = []
    page = 1
    while True:
        listing = read(
            f"repos/{repository}/issues/{number}/dependencies/blocked_by?per_page=100&page={page}"
        )
        if not isinstance(listing, list):
            raise UnreadableGitHubError("its blocked-by list isn't a list")
        for blocker in listing:
            if not isinstance(blocker, dict):
                raise UnreadableGitHubError("a blocker in its list isn't an object")
            state, blocker_number = blocker.get("state"), blocker.get("number")
            blocker_repository = _repository_of(blocker)
            if (
                state not in ("open", "closed")
                or not isinstance(blocker_number, int)
                or blocker_repository is None
            ):
                raise UnreadableGitHubError("a blocker has no state, number or repository")
            if state == "open":
                found.append(f"{blocker_repository}#{blocker_number}")
        if len(listing) < 100:
            return found
        page += 1


def blocked_by(
    description: str, repository: str, read: Callable[[str], object] = github_get
) -> Decision:
    """The blocked-by rule over a pull request's description: every issue it closes, judged by
    its blockers' state now (#275; auto-merge design D7)."""
    blocked: list[str] = []
    for issue_repository, number in closed_issues(description, repository):
        issue = f"{issue_repository}#{number}"
        try:
            blockers = open_blockers(issue_repository, number, read)
        except UnreadableGitHubError as error:
            return Decision(
                BLOCKED_RULE,
                f"couldn't read what blocks {issue}, which the pull request closes: {error}.",
                "Re-run the check. If it fails again, check the issue exists, and tell the owner, "
                "with the run's URL.",
            )
        for blocker in blockers:
            blocked.append(f"{issue} is blocked by {blocker}, which is still open")
    if not blocked:
        return ALLOW
    return Decision(
        BLOCKED_RULE,
        "; ".join(blocked) + ".",
        "Merge what blocks it first (or remove the blocked-by link, if it was set wrongly), "
        "then re-run this check.",
    )


def queued_pull_request(payload: Mapping[str, object]) -> int:
    """The pull request a merge group was built for, from its head_ref (auto-merge design D7)."""
    group = payload.get("merge_group")
    head_ref = group.get("head_ref") if isinstance(group, dict) else None
    match = QUEUE_REF.fullmatch(head_ref) if isinstance(head_ref, str) else None
    if match is None:
        raise UnreadableGitHubError(
            f"the merge group's head_ref {head_ref!r} doesn't name a pull request"
        )
    return int(match.group("number"))


def blocked_by_on_github(
    event: str,
    payload: Mapping[str, object],
    description: str | None,
    repository: str | None,
    read: Callable[[str], object] = github_get,
) -> Decision:
    """blocked-by for this run: a pull request's description, or the description of the pull
    request a merge group was built for, read now. A push closes nothing, so isn't judged."""
    if event not in ("pull_request", "merge_group") or repository is None:
        return ALLOW
    if event == "merge_group":
        try:
            number = queued_pull_request(payload)
            pull = read(f"repos/{repository}/pulls/{number}")
        except UnreadableGitHubError as error:
            return Decision(
                BLOCKED_RULE,
                f"couldn't tell which pull request this merge group is for, or read it: {error}.",
                "Re-run the check. If it fails again, tell the owner, with the run's URL.",
            )
        if not isinstance(pull, dict):
            return Decision(
                BLOCKED_RULE,
                f"the merge group's pull request #{number} isn't an object.",
                "Re-run the check. If it fails again, tell the owner, with the run's URL.",
            )
        # A release pull request is exempt in the queue as it was as a pull request (#359's
        # review): its own branch, not the queue's, says whether it's one.
        head = pull.get("head")
        head = head if isinstance(head, dict) else {}
        head_repo = head.get("repo")
        head_name = head_repo.get("full_name") if isinstance(head_repo, dict) else None
        ref = head.get("ref")
        if reserved_release_branch(
            ref if isinstance(ref, str) else None, head_name if isinstance(head_name, str) else None
        ):
            return ALLOW
        body = pull.get("body")
        description = body if isinstance(body, str) else ""
    return blocked_by(description or "", repository, read)
