# Source: troupe-run/infrastructure. Change it there; copies in other repositories are delivered.
"""The git-level rules (spec: development-workflow): commits on main or on another change's
branch, commit messages, pull request titles and descriptions, schema commit types, archived tasks,
delivered files, and the check a commit needs (scripts/check-paths.toml and commit-checks).

Part of the guard, split from scripts/guard.py to keep each file short enough to review in one read
(#350; split-guard-modules design D1). scripts/guard.py is the entry point the hooks and workflows
run; it imports this module and re-exports what other scripts read. Standard library only, like the
rest of the guard."""

from __future__ import annotations

import io
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import tokenize
import tomllib
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, TextIO

from guard_facts import (
    ALLOW,
    CLOSING,
    COMMIT_PATTERN,
    COMMIT_TYPES,
    RELEASING_TYPES,
    SOURCE_REPOSITORY,
    Decision,
    _committing_env,
    _git_env,
    committing_paths,
    git,
    matching_change,
)

DELIVERY_LIST = ".github/guard-delivery.json"
"""Present only in a repository that receives the guard: the files delivered to it."""
SCHEMA_PATHS = ("protocol/schemas/",)
"""Where a change must release: troupe's protocol schemas, which release on their own and whose
version troupe records (troupe-run/troupe#140). A repository without them is never refused for
this (protocol-schema-commit-types design D1, #122)."""
CHECK_TIMEOUT_SECONDS = 1800.0
"""How long the commit check may run before the commit is refused. The default lives here
only; pass a different value to commit_checks to override it. 30 minutes is over twice the longest
passing full check seen locally (troupe #650, 2026-12-07); the same for every repository, so no
branch can raise its own (override-worktree-check-limit-535 design D5)."""
BREAKING_FOOTER = re.compile(r"^BREAKING[ -]CHANGE:", re.MULTILINE)
AUTOSQUASH_PREFIXES = ("fixup! ", "squash! ", "amend! ")
MARKUP = re.compile(
    r"<!--|</?[A-Za-z][-.:0-9_A-Za-z]*(?:/?>|$|"
    r"[\t-\r \xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff])|&(?:lt|#|amp)",
    re.I | re.A,
)
"""Text release-please's notes parser (node-html-parser) reads as HTML once its round trip has
decoded the notes, or an entity that decodes to it (guard-markup-in-commit-messages design D2).
ASCII letters, and JavaScript's \\s spelled out: Python's \\s under re.A is ASCII only."""
UNTICKED = re.compile(r"^\s*- \[(?![xX]\])[^\]]*\]\s*(.*)$", re.MULTILINE)


# --- git-level rules -------------------------------------------------------------------------


def commit_on_main(branch: str | None) -> Decision:
    if branch == "main":
        return Decision(
            "commit-on-main",
            "commits aren't made on main; work reaches main through a pull request.",
            "Create a branch named after the OpenSpec change: git switch -c <change-name>",
        )
    return ALLOW


def commit_branch_change(root: Path, branch: str | None) -> Decision:
    if branch is None:
        return Decision(
            "commit-branch-change",
            "HEAD is detached, so this commit belongs to no change.",
            "Switch to the change's branch: git switch <change-name>",
        )
    if branch != "main" and matching_change(root, branch) is None:
        return Decision(
            "commit-branch-change",
            f"branch '{branch}' has no matching OpenSpec change "
            f"(openspec/changes/{branch}/, active or archived).",
            f"Propose the change (/openspec-propose {branch}), or switch to the branch of the "
            "change this work belongs to.",
        )
    return ALLOW


def commit_message(message: str) -> Decision:
    lines = [line for line in message.splitlines() if not line.startswith("#")]
    first = next((line for line in lines if line.strip()), "")
    if COMMIT_PATTERN.match(_conventional_subject(message)):
        return _markup(message)
    example = "feat(cli): add --version"
    if first.startswith('Revert "'):
        fix = "Write it as a Conventional Commit: revert: <what is reverted> (git revert --edit)."
    elif first.startswith("Merge "):
        fix = "History stays linear: rebase onto the target instead of merging (git rebase main)."
    else:
        fix = (
            f"Start the first line with a type, an optional (scope) and ': ', e.g. '{example}'. "
            f"Types: {', '.join(COMMIT_TYPES)}."
        )
    return Decision("commit-message", f"'{first}' isn't a Conventional Commit.", fix)


def _markup(message: str) -> Decision:
    """Refuse markup in what release-please writes into release notes: the subject line, and each
    BREAKING CHANGE note up to a blank line (troupe-run/troupe#484; design D3, D4). Lines end only
    at "\n", as in git, not at every separator str.splitlines() knows. A "#" line is judged inside
    a note: a stored or -m message keeps it, and release-please writes it."""
    lines = message.split("\n")
    subject = next((x for x in lines if x.strip() and not x.startswith("#")), "")
    noted, inside = [subject], False
    for line in lines:
        inside = bool(line.strip()) and (inside or BREAKING_FOOTER.match(line) is not None)
        noted += [line] if inside else []
    for line in noted:
        if found := MARKUP.search(line):
            return Decision(
                "commit-message",
                f"'{found.group().strip()}' in '{line}' is HTML to release-please's notes parser, "
                "which drops it or the release notes after it.",
                "Write it without angle brackets or entities, e.g. TROUPE_RUNTIME_{NAME}_MODEL or "
                "NAME. Backticks don't protect it: the parse is HTML, not Markdown.",
            )
    return ALLOW


def pr_title(title: str) -> Decision:
    """The commit-message rule over a pull request's title: if squash merging is ever turned on,
    the title becomes the commit message on main (release-please-prs design D3)."""
    decision = commit_message(title)
    if not decision.refused:
        return ALLOW
    if COMMIT_PATTERN.match(_conventional_subject(title)):
        fix = f"Edit the title (gh pr edit <n> --title '...', or on GitHub). {decision.fix}"
        return Decision("commit-message", f"pull request title: {decision.problem}", fix)
    return Decision(
        "commit-message",
        f"pull request title '{title}' isn't a Conventional Commit.",
        "Edit the title (gh pr edit <n> --title 'feat(cli): add --version', or on GitHub) to "
        f"start with a type, an optional (scope) and ': '. Types: {', '.join(COMMIT_TYPES)}.",
    )


def pr_description(title: str, description: str) -> Decision:
    """pr-closes-issue over a pull request's description on GitHub, read with the same CLOSING as
    the local rule reads gh pr create's --body, so the two can't disagree (guard-closes-issue
    design D1, D2). An empty description is "" here: None means no pull request."""
    if CLOSING.search(description):
        return ALLOW
    lacks = (
        "it has no description"
        if not description.strip()
        else "its description has no closing line"
    )
    return Decision(
        "pr-closes-issue",
        f"pull request '{title}' doesn't close an issue: {lacks}.",
        "Edit the description (gh pr edit <n> --body-file <file>, or on GitHub) to add a line like "
        "'Closes #22', or 'Closes owner/repo#22' for an issue in another repository. Editing it "
        "re-runs this check.",
    )


def _conventional_subject(message: str) -> str:
    """The first line a commit-message rule judges: comments dropped, and the subject a fixup,
    squash or amend names in place of the fixup's own."""
    lines = [line for line in message.splitlines() if not line.startswith("#")]
    target = next((line for line in lines if line.strip()), "")
    while target.startswith(AUTOSQUASH_PREFIXES):
        # git writes "fixup! <subject of the commit being fixed>": that subject must conform too.
        target = target.split(" ", 1)[1]
    return target


def schema_files(paths: Iterable[str]) -> list[str]:
    """The paths under SCHEMA_PATHS, sorted."""
    return sorted({path for path in paths if path.startswith(SCHEMA_PATHS)})


def schema_commit_type(message: str, paths: Iterable[str]) -> Decision:
    """Refuse a schema change under a type that releases nothing (#122; design D2, D6). A message
    that isn't a Conventional Commit has no type to judge: that is commit-message's refusal."""
    schemas = schema_files(paths)
    match = COMMIT_PATTERN.match(_conventional_subject(message))
    if not schemas or match is None:
        return ALLOW
    kind = match.group(1)
    # The match ends with the subject's first character, so the header is what comes before it.
    header = match.group(0)[:-1]
    breaking = header.endswith("!: ") or BREAKING_FOOTER.search(message) is not None
    if kind in RELEASING_TYPES or breaking:
        return ALLOW
    listed = ", ".join(schemas[:5]) + (f" and {len(schemas) - 5} more" if len(schemas) > 5 else "")
    return Decision(
        "schema-commit-type",
        f"this commit changes protocol schemas ({listed}) under type '{kind}', which releases "
        "nothing, so troupe would ship them under the old protocol version.",
        f"Use a type that releases: {', '.join(RELEASING_TYPES)}, e.g. 'fix(protocol): <what "
        "changed>'. A breaking change of any type is allowed too ('!' before the colon, or a "
        "BREAKING CHANGE: footer). If the rest of the work shouldn't release, commit the schema "
        "change on its own.",
    )


def unticked_archived_tasks(
    staged: Iterable[str], read_staged: Callable[[str], str | None]
) -> Decision:
    """Refuse when a staged archived change still has an unticked task (design D7)."""
    archived = re.compile(r"^openspec/changes/archive/([^/]+)/")
    seen: set[str] = set()
    for path in staged:
        match = archived.match(path)
        if match is None or match.group(1) in seen:
            continue
        name = match.group(1)
        seen.add(name)
        tasks = read_staged(f"openspec/changes/archive/{name}/tasks.md")
        if tasks is None:
            continue
        unticked = UNTICKED.search(tasks)
        if unticked is not None:
            return Decision(
                "archive-incomplete",
                f"archived change '{name}' has an unticked task: {unticked.group(1).strip()[:120]}",
                "Finish and tick every task before archiving, or move the change back out of "
                "openspec/changes/archive/.",
            )
    return ALLOW


def delivered_paths(read: Callable[[str], str | None]) -> frozenset[str]:
    """The files delivered to this repository, from its delivered list (empty in the source)."""
    text = read(DELIVERY_LIST)
    if text is None:
        return frozenset()
    try:
        files = json.loads(text).get("files", [])
    except ValueError, AttributeError:
        # A list that can't be read still protects itself.
        return frozenset({DELIVERY_LIST})
    return frozenset(str(path) for path in files if isinstance(path, str)) | {DELIVERY_LIST}


def _delivered_refusal(paths: Iterable[str], problem: str) -> Decision:
    listed = ", ".join(sorted(paths)[:5])
    return Decision(
        "delivered-file",
        f"{problem}: {listed}. Delivered files are changed only at their source.",
        f"Change the file in {SOURCE_REPOSITORY}, and deliver it from there.",
    )


def delivered_file_staged(staged: Iterable[str], delivered: frozenset[str]) -> Decision:
    """Refuse a commit that changes a delivered file (spec: guard-delivery)."""
    touched = [path for path in staged if path in delivered]
    if not touched:
        return ALLOW
    return _delivered_refusal(touched, "this commit changes delivered files")


CHECK_PATHS = "scripts/check-paths.toml"
"""Each repository's own declaration of what a change to its paths needs from scripts/check.py:
nothing (skip), named scopes, or, for a path it doesn't name, the full check. Not delivered
(commit-check-paths design D1)."""
SCOPE_NAME = re.compile(r"[a-z][a-z0-9_]*\Z")
"""A valid tag in any test runner: a Python attribute, a word in `pytest -m`, a JS identifier."""
RESERVED_SCOPES = frozenset({"none", "full"})
"""check-scope's other answers, so no scope may be called by them (design D6)."""
SCOPE_KEYS = frozenset({"paths", "tests"})
"""What a `[scopes.<name>]` table may hold; `[skip]` holds only `paths`."""
CHECK_PATHS_FIX = (
    f"Fix {CHECK_PATHS}: `version = 1`, then `[skip]` and `[scopes.<name>]` tables, each holding "
    "`paths`, a list of exact paths or `dir/**`, with no path both skipped and in a scope. A scope "
    "may also hold `tests`, a list of the test directories it runs, each `dir/**`. An optional "
    "`[comments]` table holds `scopes`, the declared scopes a comment-only Python change runs. Or "
    "delete it to run the full check on every commit."
)


class CheckPathsError(ValueError):
    """The declaration is present but malformed: an error, never treated as absent (design D5)."""

    def __init__(self, problem: str, fix: str = CHECK_PATHS_FIX) -> None:
        super().__init__(problem)
        self.problem = problem
        self.fix = fix

    def decision(self) -> Decision:
        return Decision("commit-checks", f"{CHECK_PATHS} is malformed: {self.problem}", self.fix)


@dataclass(frozen=True)
class CheckPaths:
    """A parsed declaration: the skipped entries, and each scope's entries, in file order."""

    skip: tuple[str, ...]
    scopes: tuple[tuple[str, tuple[str, ...]], ...]
    tests: tuple[tuple[str, tuple[str, ...]], ...] = ()
    """Each scope that declares `tests`, with its test directories, in file order. Kept apart from
    `scopes`, whose `(name, paths)` shape every check.py reads (scope-test-directories D3)."""
    comments: tuple[str, ...] = ()
    """The scopes a comment-only `.py` file runs, from `[comments]`; none means no file is judged
    comment-only (cheap-rules-and-comment-scope design D3)."""


@dataclass(frozen=True)
class Scope:
    """What a change needs: the full check, or the named scopes (none at all means skip)."""

    full: bool
    names: tuple[str, ...] = ()
    matched: tuple[str, ...] = ()
    """The declared entries the paths matched, as written, for the announcement."""

    @property
    def label(self) -> str:
        return "full" if self.full else ",".join(self.names) or "none"

    @property
    def args(self) -> tuple[str, ...]:
        return tuple(word for name in self.names for word in ("--scope", name))


FULL_CHECK = Scope(full=True)


def _check_paths_entry(entry: object, where: str) -> str:
    """An exact relative path, or a directory written `dir/**` (design D2)."""
    if not isinstance(entry, str):
        raise CheckPathsError(f"{where} is not a string.")
    base = entry.removesuffix("/**")
    problem = None
    if not base or base == "**":
        problem = "is empty" if not entry else "covers every path"
    elif "\\" in base:
        problem = "uses a backslash; write paths with `/`"
    elif any(char in base for char in "*?["):
        problem = "uses a wildcard other than a trailing `/**`"
    elif base.startswith("/"):
        problem = "is absolute; write it relative to the repository root"
    elif any(segment in ("", ".", "..") for segment in base.split("/")):
        problem = "has an empty, `.` or `..` segment"
    if problem is not None:
        raise CheckPathsError(f"{where} `{entry}` {problem}.")
    return entry


def _check_paths_group(
    table: object, where: str, keys: frozenset[str] = frozenset({"paths"})
) -> tuple[str, ...]:
    if not isinstance(table, dict):
        raise CheckPathsError(f"{where} is not a table.")
    unknown = sorted(set(table) - keys)
    if unknown:
        read = " and ".join(f"`{key}`" for key in sorted(keys))
        verb = "is" if len(keys) == 1 else "are"
        raise CheckPathsError(
            f"{where} has an unknown key `{unknown[0]}`; only {read} {verb} read."
        )
    if "paths" not in table:
        raise CheckPathsError(f"{where}.paths is missing.")
    paths = table["paths"]
    if not isinstance(paths, list):
        raise CheckPathsError(f"{where}.paths is not a list.")
    return tuple(
        _check_paths_entry(entry, f"{where}.paths[{index}]") for index, entry in enumerate(paths)
    )


def _check_paths_tests(table: dict[str, object], where: str) -> tuple[str, ...] | None:
    """A scope's test directories, each `dir/**` (scope-test-directories design D2), or None."""
    if "tests" not in table:
        return None
    tests = table["tests"]
    if not isinstance(tests, list):
        raise CheckPathsError(f"{where}.tests is not a list.")
    if not tests:
        raise CheckPathsError(f"{where}.tests is empty; leave `tests` out instead.")
    entries = []
    for index, entry in enumerate(tests):
        place = f"{where}.tests[{index}]"
        entry = _check_paths_entry(entry, place)
        if not entry.endswith("/**"):
            raise CheckPathsError(
                f"{place} `{entry}` is a file; `tests` names directories, written `dir/**`. Tag a "
                "single test file with a marker in it instead."
            )
        entries.append(entry)
    return tuple(entries)


def _entries_overlap(first: str, second: str) -> bool:
    """Whether some path matches both entries. Exact for the two forms D2 allows."""
    first_dir, second_dir = first.endswith("/**"), second.endswith("/**")
    if first_dir and second_dir:
        return first[:-2].startswith(second[:-2]) or second[:-2].startswith(first[:-2])
    if first_dir:
        return second.startswith(first[:-2])
    if second_dir:
        return first.startswith(second[:-2])
    return first == second


def check_paths(text: str) -> CheckPaths:
    """Parse and validate a declaration, or raise CheckPathsError naming what's wrong."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise CheckPathsError(f"it isn't valid TOML ({error}).") from None
    unknown = sorted(set(data) - {"version", "skip", "scopes", "comments"})
    if unknown:
        raise CheckPathsError(
            f"unknown key `{unknown[0]}`; only `version`, `skip`, `scopes` and `comments` are read."
        )
    version = data.get("version")
    if type(version) is not int or version != 1:
        raise CheckPathsError(f"`version` must be 1, not {version!r}.")
    skip = _check_paths_group(data["skip"], "skip") if "skip" in data else ()
    scopes_table = data.get("scopes", {})
    if not isinstance(scopes_table, dict):
        raise CheckPathsError("scopes is not a table of `[scopes.<name>]` tables.")
    scopes = []
    tests = []
    for name, table in scopes_table.items():
        if not SCOPE_NAME.match(name) or name in RESERVED_SCOPES:
            raise CheckPathsError(
                f"scope name `{name}` must match [a-z][a-z0-9_]* and not be `none` or `full`."
            )
        scopes.append((name, _check_paths_group(table, f"scopes.{name}", SCOPE_KEYS)))
        directories = _check_paths_tests(table, f"scopes.{name}")
        if directories is not None:
            tests.append((name, directories))
    # Scopes may overlap one another (a path then runs each), but not the skip list (design D2).
    for name, entries in scopes:
        for entry in entries:
            for skipped in skip:
                if _entries_overlap(skipped, entry):
                    raise CheckPathsError(
                        f"`{skipped}` in skip overlaps `{entry}` in scopes.{name}: a path can't "
                        "be both unread and read by a scope's tests.",
                        f"Take the path out of skip or out of scopes.{name}, in {CHECK_PATHS}.",
                    )
    declared = {name for name, _ in scopes}
    comments = _check_paths_comments(data["comments"], declared) if "comments" in data else ()
    return CheckPaths(skip=skip, scopes=tuple(scopes), tests=tuple(tests), comments=comments)


def _check_paths_comments(table: object, declared: set[str]) -> tuple[str, ...]:
    """`[comments]`: the declared scopes a comment-only change runs (design D3)."""
    if not isinstance(table, dict):
        raise CheckPathsError("comments is not a table.")
    unknown = sorted(set(table) - {"scopes"})
    if unknown:
        raise CheckPathsError(f"comments has an unknown key `{unknown[0]}`; only `scopes` is read.")
    if "scopes" not in table:
        raise CheckPathsError("comments.scopes is missing.")
    names = table["scopes"]
    if not isinstance(names, list) or not names or not all(isinstance(x, str) for x in names):
        raise CheckPathsError("comments.scopes is not a non-empty list of scope names.")
    for name in names:
        if name not in declared:
            raise CheckPathsError(
                f"comments.scopes names `{name}`, which no `[scopes.{name}]` table declares."
            )
    return tuple(names)


def _matches(entry: str, path: str) -> bool:
    return path.startswith(entry[:-2]) if entry.endswith("/**") else path == entry


STEERING_COMMENT = re.compile(
    r"type:|noqa|pragma|mypy:|fmt:|pyright:|ruff:|isort:|pylint:|nosec", re.IGNORECASE
)
"""A comment a tool reads, so a change to it is a change, not a comment. Matching too much only
runs the full check (cheap-rules-and-comment-scope design D2)."""
ENCODING_COMMENT = re.compile(r"coding[:=]")
"""PEP 263's encoding declaration, on line 1 or 2."""


def _code_tokens(source: bytes) -> list[tuple[int, str]]:
    """The tokens a program depends on: every token but blank lines and plain `#` comments."""
    kept = []
    for token in tokenize.tokenize(io.BytesIO(source).readline):
        if token.type == tokenize.NL:
            continue
        if token.type == tokenize.COMMENT:
            row, text = token.start[0], token.string
            if not (
                (row == 1 and text.startswith("#!"))
                or (row <= 2 and ENCODING_COMMENT.search(text))
                or STEERING_COMMENT.search(text)
            ):
                continue
        kept.append((token.type, token.string))
    return kept


def comment_only(before: bytes | None, after: bytes | None) -> bool:
    """Whether a Python file's change is only to `#` comments and blank lines (design D2).

    Not for a new or deleted file (None), an unchanged one, or one either side of which doesn't
    tokenize: when in doubt, the full check runs.
    """
    if before is None or after is None or before == after:
        return False
    try:
        return _code_tokens(before) == _code_tokens(after)
    except tokenize.TokenError, SyntaxError, ValueError:
        return False


def _show_bytes(root: Path, revision_path: str) -> bytes | None:
    """`git show <revision>:<path>`, or None if git can't (no such file there)."""
    result = subprocess.run(
        ["git", "show", revision_path],
        cwd=root,
        capture_output=True,
        check=False,
        env=_committing_env(root),
    )
    return result.stdout if result.returncode == 0 else None


def comment_test(
    root: Path, base: str, read: Callable[[str], bytes | None]
) -> Callable[[str], bool]:
    """Whether a path's change from `base` to what `read` gives is only comments (design D4)."""
    return lambda path: comment_only(_show_bytes(root, f"{base}:{path}"), read(path))


def base_comment_test(root: Path, base: str | None) -> Callable[[str], bool] | None:
    """CI's test, from `base`'s merge base with HEAD to the checked-out tree; None with no base or
    a merge base git can't find, so no file counts as comment-only (design D4)."""
    merge_base = git(root, "merge-base", base, "HEAD", check=False) if base else ""
    if not merge_base:
        return None

    def read(path: str) -> bytes | None:
        target = root / path
        return target.read_bytes() if target.is_file() else None

    return comment_test(root, merge_base, read)


def check_scope(
    paths: Iterable[str],
    declaration: CheckPaths | None,
    is_comment_only: Callable[[str], bool] | None = None,
) -> Scope:
    """What a change to these paths needs from scripts/check.py (design D4).

    The full check, unless there's a declaration, at least one path, the declaration isn't among
    them, and every path is skipped or in a scope. Then every scope any path is in, sorted (none
    means skip): scopes may overlap, and a path in two runs both. With a `[comments]` table and an
    ``is_comment_only`` test, a `.py` path that isn't skipped and changes only comments is in the
    `[comments]` scopes instead (cheap-rules-and-comment-scope design D4).
    """
    changed = [path for path in paths if path]
    if declaration is None or not changed or CHECK_PATHS in changed:
        return FULL_CHECK
    groups = [(None, entry) for entry in declaration.skip] + [
        (name, entry) for name, entries in declaration.scopes for entry in entries
    ]
    names: set[str] = set()
    matched: set[str] = set()
    for path in changed:
        found = [(name, entry) for name, entry in groups if _matches(entry, path)]
        if (
            declaration.comments
            and is_comment_only is not None
            and path.endswith(".py")
            and all(name is not None for name, _ in found)
            and is_comment_only(path)
        ):
            found = [(name, f"{path} (comments only)") for name in declaration.comments]
        if not found:
            return FULL_CHECK
        for name, entry in found:
            matched.add(entry)
            if name is not None:
                names.add(name)
    return Scope(full=False, names=tuple(sorted(names)), matched=tuple(sorted(matched)))


def marker_expression(names: Iterable[str]) -> str:
    """pytest's `-m` expression selecting the tests tagged with any of these scopes (design D8)."""
    return " or ".join(names)


@dataclass(frozen=True)
class TestReads:
    """What one test read, from any test runner: its id, its tags, and the repository-relative
    POSIX paths it opened (design D9). A runner's adapter collects it; tag_violations judges it."""

    __test__: ClassVar[bool] = False  # not a pytest test class, despite the name

    test: str
    tags: frozenset[str]
    reads: frozenset[str]


def tag_violations(test: TestReads, declaration: CheckPaths) -> list[str]:
    """Each read the test's tags don't cover: a skipped path, or a scope's path without its tag.

    Paths in no group are fine: the full check covers them (design D9).
    """
    found = []
    for path in sorted(test.reads):
        skipped = next((entry for entry in declaration.skip if _matches(entry, path)), None)
        if skipped is not None:
            found.append(
                f"{test.test} reads {path}, but {CHECK_PATHS} skips `{skipped}`, so a change to it "
                "would run no test. Take it out of skip (and into a scope), or don't read it."
            )
            continue
        needed = sorted(
            {name for name, entries in declaration.scopes for e in entries if _matches(e, path)}
        )
        missing = [name for name in needed if name not in test.tags]
        if missing:
            tags = " and ".join(f"`{name}`" for name in missing)
            found.append(
                f"{test.test} reads {path}, which {CHECK_PATHS} puts in scope {tags}, so a change "
                f"to it wouldn't run this test. Tag the test {tags} (pytest: @pytest.mark.<name>)."
            )
    return found


def directory_tags(path: str, declaration: CheckPaths) -> frozenset[str]:
    """The scopes whose `tests` directories hold this test file, a repository-relative POSIX path.

    A runner's adapter adds them to the test's own tags, before it selects by tag, so a scope
    selects whole suites and tag_violations counts them like any other tag (scope-test-directories
    design D4).
    """
    return frozenset(
        name for name, entries in declaration.tests if any(_matches(e, path) for e in entries)
    )


@dataclass(frozen=True)
class UnmatchedTests:
    """A scope's `tests` entry that no collected test is under."""

    scope: str
    index: int
    entry: str

    @property
    def place(self) -> str:
        return f"scopes.{self.scope}.tests[{self.index}]"

    @property
    def message(self) -> str:
        return (
            f"{CHECK_PATHS}: scope `{self.scope}` runs the tests under `{self.entry}` "
            f"({self.place}), but no collected test is there, so `--scope {self.scope}` would "
            "quietly stop running them. Correct the entry if the directory moved, or take it out."
        )


def _under_root(path: str, root: str) -> bool:
    """Whether a repository-relative path is the root or under it ("" is the repository)."""
    return root == "" or path == root or path.startswith(root + "/")


def unmatched_tests(
    test_files: Iterable[str], roots: Iterable[str], declaration: CheckPaths
) -> list[UnmatchedTests]:
    """Each `tests` entry inside the run's roots that none of the collected test files is under.

    The roots are what the run was asked to collect, as repository-relative POSIX paths ("" for
    the repository). An entry outside every root isn't checked, so running one file or one suite
    never fails for another (scope-test-directories design D6).
    """
    files = list(test_files)
    run_roots = list(roots)
    found = []
    for name, entries in declaration.tests:
        for index, entry in enumerate(entries):
            directory = entry.removesuffix("/**")
            if not any(_under_root(directory, root) for root in run_roots):
                continue
            if not any(_matches(entry, path) for path in files):
                found.append(UnmatchedTests(scope=name, index=index, entry=entry))
    return found


def read_working_tree(root: Path) -> Callable[[str], str | None]:
    def read(path: str) -> str | None:
        target = root / path
        return target.read_text(encoding="utf-8") if target.is_file() else None

    return read


class ReadStaged:
    """Reads a file's contents in the index git is committing (None when it isn't there)."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def __call__(self, path: str) -> str | None:
        result = subprocess.run(
            ["git", "show", f":{path}"],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
            env=_committing_env(self.root),
        )
        return result.stdout if result.returncode == 0 else None


def _stop_process_tree(process: subprocess.Popen[str]) -> None:
    """Stop the check and everything it started (uv, python, pytest's children)."""
    if process.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, check=False
        )
    else:
        os.killpg(process.pid, signal.SIGKILL)


CHECKED_TREES = "guard-checked-trees"
"""Trees whose commit check passed or was skipped, in the git common dir (archive-in-last-commit
D2), trimmed to the newest CHECKED_TREES_KEEP past CHECKED_TREES_LIMIT lines."""
CHECKED_TREES_LIMIT, CHECKED_TREES_KEEP = 1000, 500
HEAD_UNCHECKED = "HEAD's tree isn't known checked, so the full check runs"


def checked_trees_path(root: Path) -> Path | None:
    common = git(root, "rev-parse", "--git-common-dir", check=False)
    return (root / common / CHECKED_TREES).resolve() if common else None


def head_unchecked(root: Path) -> str | None:
    """None if HEAD's tree is recorded or HEAD is on origin/main; what can't be read isn't (D2)."""
    tree = git(root, "rev-parse", "--verify", "--quiet", "HEAD^{tree}", check=False)
    path = checked_trees_path(root)
    if not tree or path is None:
        return HEAD_UNCHECKED
    if git(root, "branch", "-r", "--list", "origin/main", "--contains", "HEAD", check=False):
        return None
    try:
        return None if tree in path.read_text(encoding="utf-8").splitlines() else HEAD_UNCHECKED
    except OSError, UnicodeDecodeError:
        return HEAD_UNCHECKED


def record_checked_tree(root: Path, env: dict[str, str] | None = None) -> None:
    """Append the committing index's tree; a failure only costs a later commit the full check."""
    tree, path = git(root, "write-tree", check=False, env=env), checked_trees_path(root)
    if not tree or path is None:
        return
    try:
        with path.open("a", encoding="utf-8") as record:
            record.write(f"{tree}\n")
        lines = path.read_text(encoding="utf-8").splitlines()
        if len(lines) > CHECKED_TREES_LIMIT:
            spare = path.with_name(f"{CHECKED_TREES}.{os.getpid()}")
            spare.write_text("\n".join(lines[-CHECKED_TREES_KEEP:]) + "\n", "utf-8")
            os.replace(spare, path)
    except OSError, UnicodeDecodeError:
        pass


def commit_checks(
    root: Path,
    *,
    timeout: float = CHECK_TIMEOUT_SECONDS,
    progress: TextIO | None = None,
) -> Decision:
    """Refuse unless the tracked work equals what's staged and scripts/check.py passes (D4).

    What runs is what the staged paths need, by the repository's check-paths declaration:
    nothing, `check.py --scope <name>...`, or the full check (commit-check-paths design D4, D8).
    It narrows only from a checked HEAD (archive-in-last-commit D2). The check never runs silently:
    it is announced, its output is streamed to ``progress`` (stderr by default) as it runs, and it
    is stopped after ``timeout`` seconds.
    """
    out = sys.stderr if progress is None else progress
    # Against the index git is committing, so `git commit -a` and `git commit <path>` are judged
    # on what they commit (minor-corrections design D2).
    unstaged = git(root, "diff", "--name-only", env=_committing_env(root))
    if unstaged:
        files = ", ".join(unstaged.splitlines()[:5])
        return Decision(
            "commit-checks",
            f"tracked files have unstaged changes ({files}), so the check wouldn't test what's "
            "being committed.",
            "Stage them (git add) or set them aside (git stash --keep-index), then commit again. "
            "With `git commit <path>`, name them too, or commit without paths.",
        )
    staged = committing_paths(root)
    text = ReadStaged(root)(CHECK_PATHS)
    staged_test = comment_test(root, "HEAD", lambda path: _show_bytes(root, f":{path}"))
    try:
        scope = check_scope(staged, None if text is None else check_paths(text), staged_test)
    except CheckPathsError as error:
        return error.decision()
    unchecked = None if scope.full else head_unchecked(root)
    if unchecked is not None:
        print(f"guard: {unchecked}.", file=out, flush=True)
        scope = FULL_CHECK
    if not scope.full:
        *rest, last = scope.matched
        listed = f"{', '.join(rest)} and {last}" if rest else last
        verb = "are" if rest else "is"
        if not scope.names:
            print(
                f"guard: only {listed} {verb} staged; the check is skipped ({CHECK_PATHS}).",
                file=out,
                flush=True,
            )
            record_checked_tree(root, _committing_env(root))
            return ALLOW
        command = " ".join(("scripts/check.py", *scope.args))
        print(
            f"guard: only {listed} {verb} staged; running {command} instead of the full check "
            f"({CHECK_PATHS}; gives up after {timeout:.0f}s)...",
            file=out,
            flush=True,
        )
    else:
        command = "scripts/check.py"
        print(
            f"guard: running scripts/check.py, the same check CI runs (gives up after "
            f"{timeout:.0f}s)...",
            file=out,
            flush=True,
        )
    check = root / "scripts" / "check.py"
    started = time.monotonic()
    process = subprocess.Popen(
        ["uv", "run", "--quiet", str(check), *scope.args],
        cwd=root,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env=_git_env(),
        start_new_session=sys.platform != "win32",
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )
    timed_out = threading.Event()

    def give_up() -> None:
        timed_out.set()
        _stop_process_tree(process)

    timer = threading.Timer(timeout, give_up)
    timer.start()
    output: list[str] = []
    try:
        for line in process.stdout or ():
            output.append(line)
            print(f"  | {line}", end="", file=out, flush=True)
        process.wait()
    finally:
        timer.cancel()
    elapsed = time.monotonic() - started
    if timed_out.is_set():
        return Decision(
            "commit-checks",
            f"the check was still running after {timeout:.0f}s, so it was stopped.",
            f"Run `uv run {command}` on its own to see what is slow or stuck, then commit again. "
            "If it passes on its own but takes longer than the limit, raise an issue in "
            f"{SOURCE_REPOSITORY} to change CHECK_TIMEOUT_SECONDS in scripts/guard_commits.py, "
            "rather than asking for an override.",
        )
    if process.returncode != 0:
        failed = re.search(r"^check: (.+?) failed", "".join(output), re.MULTILINE)
        gate = failed.group(1) if failed else "a"
        return Decision(
            "commit-checks",
            f"the {gate} gate failed.",
            f"Run `uv run {command}`, fix what it reports, then commit again.",
        )
    what = "the check" if scope.full else command
    print(f"guard: {what} passed in {elapsed:.0f}s.", file=out, flush=True)
    record_checked_tree(root, _committing_env(root))
    return ALLOW
