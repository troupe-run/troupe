"""What test_user_docs_pages.py and test_user_docs_pages_integration.py share."""

import re
from collections.abc import Collection
from pathlib import Path

from userdocs import DOCS

ROOT = Path(__file__).resolve().parents[3]
BLOCK = re.compile(
    r"^```(?P<lang>\w+)(?P<meta>[^\n]*)\n(?P<body>.*?)^```", re.MULTILINE | re.DOTALL
)


def blocks_in(text: str) -> list[tuple[str, str, str]]:
    """Each fenced block in ``text``: its language, its meta (such as ``title="x"``) and text."""
    return [
        (m.group("lang"), m.group("meta").strip(), m.group("body")) for m in BLOCK.finditer(text)
    ]


# Your first performance (first-run-walkthrough design D1-D5).

PAGE = "opening-night/first-performance.md"
LOCAL = "Try it with a model on your own machine"
OPENAI = "Try it on OpenAI"
ANTHROPIC = "Try it on Claude's API"
MISTRALRS = "Try it in-process with mistral.rs"


def sh_lines(text: str) -> list[str]:
    """Every line of every sh block in ``text``, in order: the commands a reader runs."""
    return [line for lang, _, body in blocks_in(text) if lang == "sh" for line in body.splitlines()]


# Performances and runs.


def section(page: str, heading: str) -> str:
    text = (DOCS / page).read_text(encoding="utf-8")
    match = re.search(
        rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL
    )
    assert match is not None, f"{page} has no section {heading!r}"
    return match.group(1)


# Point actors at a service (runtimes design; spec: runtimes).

RUNTIMES_PAGE = "stagecraft/runtimes.md"


# Walk a flow through every cue (every-cue-page design D4).

EVERY_CUE_PAGE = "stagecraft/walk-through-every-cue.md"


# Do a step yourself (person-steps task 9.1).

PERSON_STEP_PAGE = "stagecraft/do-a-step-yourself.md"

_IDS = re.compile(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})?\b")


def _id(match: re.Match[str], keep: Collection[str]) -> str:
    found = match.group(0)
    if found in keep:
        return found
    return "<id>" if len(found) > 8 else "<short>"


_TIMES = (
    re.compile(r"\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})"),
    re.compile(r"\b(?:\d{4}-\d{2}-\d{2} )?\d{2}:\d{2}(?::\d{2})?\b"),
)


def masked(line: str, keep: Collection[str] = ()) -> str:
    """``line`` with its ids and clock times masked, its trailing space dropped: what stands for the
    reader's own on the page. An id becomes ``<id>``, and its first 8 characters ``<short>``,
    unless it's in ``keep``. A clock time, alone, with its date, or as a timestamp, becomes
    ``<time>``. Nothing else is masked."""
    line = _IDS.sub(lambda match: _id(match, keep), line)
    for pattern in _TIMES:
        line = pattern.sub("<time>", line)
    return line.rstrip()


def shown_outputs(text: str) -> list[tuple[int, str]]:
    """Each ``text`` block in ``text``, with the command it shows the output of: the last line of
    the ``sh`` block before it, by its index in ``sh_lines(text)``."""
    pairs: list[tuple[int, str]] = []
    count = 0
    for lang, _, body in blocks_in(text):
        if lang == "sh":
            count += len(body.splitlines())
        elif lang == "text":
            assert count, "a text block before any command"
            pairs.append((count - 1, body))
    return pairs


def unprinted(shown: str, printed: str, keep: Collection[str] = ()) -> list[str]:
    """The non-blank lines of ``shown`` that aren't lines of ``printed`` in the same order, ids and
    times masked (``keep`` names the ids that aren't): the first shown line not found after the
    one before it, and every shown line after it."""
    lines = [masked(line, keep) for line in printed.splitlines()]
    wanted = [line for line in shown.splitlines() if line.strip()]
    at = 0
    for index, line in enumerate(wanted):
        try:
            at = lines.index(masked(line, keep), at) + 1
        except ValueError:
            return wanted[index:]
    return []
