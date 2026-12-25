# Source: troupe-run/infrastructure. Change it there; copies in other repositories are delivered.
"""The delivered-wording rule (spec: guard-delivery): a test in a repository that receives
the guard copies no delivered script's sentence, so a rewording at the source doesn't fail that
repository's delivery preview (#658; delivered-wording design D3-D6).

A copy is a run of at least WORDING_MIN_WORDS consecutive whitespace-separated words in one of a
test file's strings that is also in one string of a delivered .py file, and whose 4-word runs are
in none of the repository's own .py files. Strings are the module's string constants, f-strings'
fixed parts included; a string standing alone as a statement (a docstring) doesn't count. The rule
refuses; WORDING_REFUSES set False would turn it back to warning (delivered-wording-refuses
design D1).

Part of the guard, split from scripts/guard.py to keep each file short enough to review in one read
(split-guard-modules design D1). Standard library only, like the rest of the guard."""

from __future__ import annotations

import ast
import sys
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from guard_facts import ALLOW, DELIVERED_WORDING_RULE, SOURCE_REPOSITORY, Decision, git

WORDING_REFUSES = True
"""Refuse, now every receiving repository's tests are clean (#672). False turns the rule back to
warning, the one place to do so if a false positive turns up in a target (delivered-wording-refuses
design D1)."""
WORDING_MIN_WORDS = 5
"""The fewest words a shared run flags. Runs are found _GRAM words at a time, and each 4-word part
the repository's own code also holds is excused, so a copy is 5 or more words made of parts it
doesn't hold (delivered-wording design D3)."""
_GRAM = 4
_GUIDE = 'docs/delivery-preview.md, "Testing a delivered script in a target"'

_Read = Callable[[str], str | None]
_Gram = tuple[str, ...]


@dataclass(frozen=True)
class _Text:
    """One string in a file: where it starts, its words, and the top-level name it's under."""

    line: int
    words: tuple[str, ...]
    owner: str


@dataclass(frozen=True)
class WordingCopy:
    """A test string that copies a delivered one: the longest shared run of words."""

    path: str
    line: int
    words: tuple[str, ...]
    source: str
    owner: str


def is_test_file(path: str, delivered: frozenset[str]) -> bool:
    """A .py file, not delivered, in a `tests` directory or named as pytest collects it."""
    if not path.endswith(".py") or path in delivered:
        return False
    parts = PurePosixPath(path).parts
    name = parts[-1]
    return (
        "tests" in parts[:-1]
        or name == "conftest.py"
        or name.startswith("test_")
        or name.endswith("_test.py")
    )


def _owners(tree: ast.Module) -> Iterator[tuple[ast.AST, str]]:
    """Each top-level statement, or each method of a top-level class, with its name."""
    for statement in tree.body:
        if isinstance(statement, ast.FunctionDef | ast.AsyncFunctionDef):
            yield statement, statement.name
        elif isinstance(statement, ast.ClassDef):
            for inner in statement.body:
                if isinstance(inner, ast.FunctionDef | ast.AsyncFunctionDef):
                    yield inner, f"{statement.name}.{inner.name}"
                else:
                    yield inner, statement.name
        elif isinstance(statement, ast.Assign | ast.AnnAssign):
            targets = statement.targets if isinstance(statement, ast.Assign) else [statement.target]
            names = [target.id for target in targets if isinstance(target, ast.Name)]
            yield statement, names[0] if names else ""
        else:
            yield statement, ""


def _strings(source: str) -> list[_Text]:
    """Every string constant in the source that isn't a statement of its own. Raises
    SyntaxError (or ValueError) when the source doesn't parse."""
    tree = ast.parse(source)
    found = []
    for top, owner in _owners(tree):
        standalone = {
            id(node.value)
            for node in ast.walk(top)
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
        }
        for node in ast.walk(top):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and id(node) not in standalone
            ):
                words = tuple(node.value.split())
                if len(words) >= _GRAM:
                    found.append(_Text(node.lineno, words, owner))
    return found


def _grams(words: tuple[str, ...]) -> Iterator[tuple[int, _Gram]]:
    for start in range(len(words) - _GRAM + 1):
        yield start, words[start : start + _GRAM]


def _parsed(path: str, read: _Read, notes: list[str]) -> list[_Text]:
    text = read(path)
    if text is None:
        return []
    try:
        return _strings(text)
    except (SyntaxError, ValueError) as error:
        skipped = f"skipped {path}, which doesn't parse: {error}"
        notes.append(f"guard: {DELIVERED_WORDING_RULE}: {skipped}")
        return []


_Index = dict[_Gram, list[tuple[str, _Text]]]


def _index(paths: Iterable[str], read: _Read, notes: list[str]) -> _Index:
    """Each run of _GRAM words, and the (file, string) pairs holding it."""
    index: _Index = {}
    for path in sorted(paths):
        for text in _parsed(path, read, notes):
            for _, gram in _grams(text.words):
                index.setdefault(gram, []).append((path, text))
    return index


def _longest(starts: set[int]) -> tuple[int, int]:
    """The first start and count of the longest run of consecutive starts."""
    best = (0, 0)
    for start in sorted(starts):
        if start - 1 in starts:
            continue
        length = 1
        while start + length in starts:
            length += 1
        if length > best[1]:
            best = (start, length)
    return best


def wording_copies(
    tests: Iterable[str],
    read: _Read,
    delivered: frozenset[str],
    own: Callable[[], Iterable[str]],
    notes: list[str] | None = None,
) -> list[WordingCopy]:
    """Each test string that copies delivered wording. `tests` are the paths to judge, `read`
    reads a path's contents, and `own` lists the repository's own .py files, read only when a
    candidate copy needs checking against them (design D3, D5)."""
    said = [] if notes is None else notes
    judged = sorted({path for path in tests if is_test_file(path, delivered)})
    sources = sorted(path for path in delivered if path.endswith(".py"))
    if not judged or not sources:
        return []
    candidates = [(path, text) for path in judged for text in _parsed(path, read, said)]
    if not candidates:
        return []
    index = _index(sources, read, said)
    owned: _Index | None = None
    found = []
    for path, text in candidates:
        hits = _hits(text, index)
        if not hits:
            continue
        if owned is None:
            mine = [p for p in own() if p.endswith(".py") and not is_test_file(p, delivered)]
            owned = _index([p for p in mine if p not in delivered], read, said)
        copy = _best(path, text, hits, owned)
        if copy is not None:
            found.append(copy)
    return found


_Hits = dict[tuple[str, int], tuple[_Text, set[int]]]


def _hits(text: _Text, index: _Index) -> _Hits:
    """For each delivered string sharing a 4-word run with the text, where those runs start."""
    hits: _Hits = {}
    for start, gram in _grams(text.words):
        for source, held in index.get(gram, []):
            hits.setdefault((source, id(held)), (held, set()))[1].add(start)
    return hits


def _best(path: str, text: _Text, hits: _Hits, owned: _Index) -> WordingCopy | None:
    """The longest run the text shares with one delivered string, once the 4-word parts the
    repository's own code holds are excused, if it's at least WORDING_MIN_WORDS long."""
    theirs = {start for start, gram in _grams(text.words) if gram in owned}
    best: tuple[int, int, str, str] | None = None
    for (source, _), (held, starts) in sorted(hits.items(), key=lambda item: item[0][0]):
        start, count = _longest(starts - theirs)
        if count + _GRAM - 1 >= WORDING_MIN_WORDS and (best is None or count > best[1]):
            best = (start, count, source, held.owner)
    if best is None:
        return None
    start, count, source, owner = best
    words = text.words[start : start + count + _GRAM - 1]
    return WordingCopy(path, text.line, words, source, owner)


def _instead(copy: WordingCopy) -> str:
    module = PurePosixPath(copy.source).stem
    name = copy.owner.split(".")[0]
    if not name:
        return (
            f"the text in {copy.source} is under no named definition: ask in "
            f"{SOURCE_REPOSITORY} for it to be exported"
        )
    if name.startswith("_") or copy.owner.split(".")[-1].startswith("_"):
        return (
            f"`{copy.owner}` in {copy.source} is private: call the public function that returns "
            f"its text with this test's inputs, or ask in {SOURCE_REPOSITORY} for it to be exported"
        )
    called = f" (its `{copy.owner}`)" if "." in copy.owner else ""
    return f"`from {module} import {name}`{called}, called with this test's values"


def wording_decision(found: list[WordingCopy]) -> Decision:
    """One decision listing every copy, each with the import to build it from (design D4)."""
    if not found:
        return ALLOW
    listed = "; ".join(
        f'{copy.path}:{copy.line} copies "{" ".join(copy.words)}" from {copy.source} '
        f"({copy.owner or 'module level'})"
        for copy in found
    )
    instead = "; ".join(dict.fromkeys(_instead(copy) for copy in found))
    return Decision(
        DELIVERED_WORDING_RULE,
        f"{listed}, so rewording it in {SOURCE_REPOSITORY} fails this test.",
        f"Build the expected text from the delivered script: {instead} ({_GUIDE}).",
    )


def wording_warning(found: Decision) -> str:
    """The rule's text while it warns: the decision's, marked as a warning."""
    prefix = f"guard: {DELIVERED_WORDING_RULE}: "
    return found.text().replace(prefix, f"guard: {DELIVERED_WORDING_RULE} (warning): ", 1)


def _judged(found: Decision, warn: Callable[[str], None]) -> Decision:
    """The decision itself while the rule refuses; with WORDING_REFUSES False, ALLOW, with the
    warning given."""
    if WORDING_REFUSES:
        return found
    if found.refused:
        warn(wording_warning(found))
    return ALLOW


def wording_in_commit(
    root: Path, staged: Iterable[str], read: _Read, delivered: frozenset[str]
) -> Decision:
    """The rule for the commit hook: the staged test files, read from the index, judged against
    the delivered files and the repository's own files there (design D5). While it warns, the
    warning goes to stderr."""
    notes: list[str] = []
    found = wording_copies(
        staged, read, delivered, lambda: git(root, "ls-files").splitlines(), notes
    )
    for note in notes:
        print(note, file=sys.stderr)
    return _judged(wording_decision(found), lambda text: print(text, file=sys.stderr))


def wording_in_range(
    root: Path, head: str, changed: Iterable[str], read: _Read, delivered: frozenset[str]
) -> Decision:
    """The rule for the guard's GitHub check: the range's changed test files at its head. A
    warning, while it warns, is a `::warning::` line, so the pull request shows it (design D5)."""
    notes: list[str] = []
    found = wording_copies(
        changed,
        read,
        delivered,
        lambda: git(root, "ls-tree", "-r", "--name-only", head).splitlines(),
        notes,
    )
    for note in notes:
        print(note)
    return _judged(wording_decision(found), lambda text: print(f"::warning::{_escape(text)}"))


def _escape(text: str) -> str:
    """As the runner's toolkit escapes a workflow command's message, so no input starts a line."""
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
