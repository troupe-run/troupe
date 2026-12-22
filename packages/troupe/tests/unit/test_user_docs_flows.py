"""Every example flow the user docs show is one config accepts: each whole flow in a YAML block
on the pages that teach flows, set beside an actor for each performer it names, has no problem
config's checks find in it (spec: user-docs; step-exits tasks 7.1)."""

from pathlib import Path
from typing import Any

import pytest

from troupe.core.config.kinds import problems
from troupe.core.config.reading import _yaml
from user_docs_pages_shared import blocks_in

DOCS = Path(__file__).resolve().parents[4] / "docs"
PAGES = ("stagecraft/build-a-flow.md", "the-company/flows.md")
"""The pages that teach flows. Walk a flow through every cue's flow is performed by its own test."""

pytestmark = pytest.mark.docs  # reads docs/ (scripts/check-paths.toml)


def _flows() -> list[tuple[str, dict[str, Any]]]:
    found: list[tuple[str, dict[str, Any]]] = []
    for page in PAGES:
        for lang, _, body in blocks_in((DOCS / page).read_text(encoding="utf-8")):
            if lang != "yaml" or "\n      ...\n" in body:
                continue  # a fragment of a step, elided with "...", isn't a flow
            # As troupe reads a flow's file: YAML 1.2, where yes is a string, not true.
            parsed = _yaml().load(body)
            if isinstance(parsed, dict) and "steps" in parsed:
                found.append((f"{page}: {', '.join(parsed['steps'])}", parsed))
    return found


FLOWS = _flows()


def test_the_pages_show_example_flows_including_one_that_branches() -> None:
    branching = [
        flow
        for _, flow in FLOWS
        if any(isinstance(step.get("next"), dict) for step in flow["steps"].values())
    ]
    assert len(FLOWS) >= 8
    assert len(branching) >= 2


@pytest.mark.parametrize("flow", [flow for _, flow in FLOWS], ids=[name for name, _ in FLOWS])
def test_an_example_flow_is_one_config_accepts(flow: dict[str, Any]) -> None:
    performers = {str(step["performer"]) for step in flow["steps"].values() if "performer" in step}
    # The pages' actors are set elsewhere on them, with outputs an example's references name.
    actors = {
        name: {"runner": "scripted", "expect": [], "outputs": _outputs(flow)} for name in performers
    }
    config = {"flows": {"example": flow}, "actors": actors}
    found = [
        (problem.path, problem.rule)
        for problem in problems(config, touched=())
        if problem.path[:1] == ("flows",)
    ]
    assert found == []


def _outputs(flow: dict[str, Any]) -> dict[str, Any]:
    """An output for every one an example's references name, of the type its input takes."""
    named: dict[str, Any] = {}
    for step in flow["steps"].values():
        for value in (step.get("with") or {}).values():
            if isinstance(value, dict) and "output" in value:
                kind = "number" if value["output"] == "pr" else "duration"
                named[str(value["output"])] = {"type": kind}
    return named
