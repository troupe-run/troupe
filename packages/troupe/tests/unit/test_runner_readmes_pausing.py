"""Each runner README that says which pausing tools an actor on it can be offered names every tool
an actor can list (spec: user-docs, "Runner READMEs name every pausing tool"; docs-audit-fixes
design D5)."""

import re
from pathlib import Path

import pytest

from troupe.core.tools import mid_step

TESTS_ROOT = next(p for p in Path(__file__).resolve().parents if p.name == "tests")
"""This suite's tests directory, found by name so the file can sit at any depth under it."""

pytestmark = pytest.mark.docs  # reads the runners' READMEs (scripts/check-paths.toml)

ROOT = TESTS_ROOT.parents[2]
PAUSING = re.compile(r"^## Pausing[^\n]*\n(?P<body>.*?)(?=^## |\Z)", re.MULTILINE | re.DOTALL)


def missing(readme: str, tools: tuple[str, ...]) -> list[str]:
    """The tools a README's pausing section doesn't name in code, or none when it has no such
    section."""
    match = PAUSING.search(readme)
    if match is None:
        return []
    return [tool for tool in tools if f"`{tool}`" not in match.group("body")]


def _readmes() -> list[Path]:
    return sorted(ROOT.glob("plugins/runner-*/README.md"))


def test_every_runner_readmes_pausing_section_names_every_tool() -> None:
    found = {
        readme.relative_to(ROOT).as_posix(): gaps
        for readme in _readmes()
        if (gaps := missing(readme.read_text(encoding="utf-8"), mid_step()))
    }
    assert found == {}, "Name every tool an actor can list in each README's pausing section."


def test_the_readmes_with_a_pausing_section_are_the_five_model_runners() -> None:
    # So a README whose section is renamed isn't skipped without anyone noticing.
    with_section = {
        readme.parent.name
        for readme in _readmes()
        if PAUSING.search(readme.read_text(encoding="utf-8"))
    }
    assert with_section == {
        "runner-anthropic",
        "runner-claude-code",
        "runner-mistralrs",
        "runner-ollama",
        "runner-openai",
    }


def test_a_readme_that_misses_ask_and_wait_for_names_both() -> None:
    readme = (
        "## Pausing mid-step\n\nAn actor whose `tools` lists `wait` or `wait-until`.\n\n## Next\n"
    )
    assert missing(readme, ("wait", "wait-until", "ask", "wait-for")) == ["ask", "wait-for"]


def test_a_tool_named_only_after_the_section_counts_as_missing() -> None:
    readme = "## Pausing\n\n`wait`\n\n## Other\n\n`ask`\n"
    assert missing(readme, ("wait", "ask")) == ["ask"]


def test_a_readme_with_no_pausing_section_has_nothing_missing() -> None:
    assert missing("## Options\n\nNothing about pausing.\n", ("wait",)) == []
