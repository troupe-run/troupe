"""Config's refusals of flows with wait, wait-until and ask steps, and of actors' tools lists, as
they were before wait-for (wait-for design, "What must stay the same", item 3): the same problems,
in the same order, with the same paths, rules, fixes and related paths. The corpus is every
combination of a valid flow with each kind of malformation, built the same way every run.
``fixtures/config-tool-refusals.json`` was captured on main at 13625393 by ``captured()`` below;
never regenerate it to follow a change. The two deliberate differences, the tools an agent can be
offered gaining wait-for, and an ask step's role that isn't declared refused by naming the declared
roles and relating to the role it names (questions-to-roles design D1), are put back as main wrote
them before comparing, and nothing else is."""

import itertools
import json
import re
from pathlib import Path
from typing import Any

from troupe.core.config import kinds

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "config-tool-refusals.json"
ACTOR: dict[str, Any] = {
    "runner": "scripted",
    "expect": [],
    "options": {"script": {"steps": [{"exit": 0}]}},
}
QUESTION: dict[str, Any] = {
    "headline": "Ship it?",
    "synopsis": "The tests pass.",
    "answer": {"type": "yes-no"},
    "recommendation": {"answer": "yes", "rationale": "green"},
}

STEPS: dict[str, dict[str, Any]] = {
    "wait": {"tool": "wait", "with": {"for": "10m"}},
    "wait-bad-for": {"tool": "wait", "with": {"for": "10 minutes"}},
    "wait-unknown-field": {"tool": "wait", "with": {"for": "10m", "until": "09:00"}},
    "wait-missing-for": {"tool": "wait", "with": {}},
    "wait-direction": {"tool": "wait", "with": {"for": "1m"}, "direction": "go"},
    "until-time": {"tool": "wait-until", "with": {"until": "09:00"}},
    "until-zone": {"tool": "wait-until", "with": {"until": "09:00", "zone": "Europe/London"}},
    "until-bad-zone": {"tool": "wait-until", "with": {"until": "09:00", "zone": "Mars/Base"}},
    "until-offset-zone": {
        "tool": "wait-until",
        "with": {"until": "2026-12-12T09:00+11:00", "zone": "Europe/London"},
    },
    "until-bad": {"tool": "wait-until", "with": {"until": "nine"}},
    "ask": {"tool": "ask", "with": QUESTION},
    "ask-limit": {"tool": "ask", "timeout": "1h", "onTimeout": "recommendation", "with": QUESTION},
    "ask-zero": {"tool": "ask", "timeout": "0s", "with": QUESTION},
    "ask-no-recommendation": {
        "tool": "ask",
        "timeout": "1h",
        "onTimeout": "recommendation",
        "with": {k: v for k, v in QUESTION.items() if k != "recommendation"},
    },
    "ask-with-timeout": {"tool": "ask", "with": {**QUESTION, "timeout": "1h"}},
    "ask-bad-to": {"tool": "ask", "with": {**QUESTION, "to": "reviewer"}},
    "ask-headline-only": {"tool": "ask", "with": {"headline": "Ship it?"}},
    "unknown-tool": {"tool": "run", "with": {}},
    "actor-tools": {"actor": "tester", "tools": ["wait", "ask"]},
    "actor-tools-twice": {"actor": "tester", "tools": ["wait", "wait"]},
    "actor-tools-unknown": {"actor": "tester", "tools": ["run"]},
    "both": {"actor": "tester", "tool": "wait", "with": {"for": "1m"}},
}

ACTOR_TOOLS: dict[str, list[Any]] = {
    "none": [],
    "wait": ["wait"],
    "every": ["wait", "wait-until", "ask"],
    "twice": ["ask", "ask"],
    "unknown": ["run"],
    "not-a-name": ["Run It"],
}

THEATRES: dict[str, dict[str, Any]] = {
    "plain": {},
    "limit": {"questions": {"timeout": "2h", "onTimeout": "recommendation"}},
    "never": {"questions": {"timeout": "never"}},
}


def corpus() -> list[tuple[str, dict[str, Any]]]:
    """Each config to check: one or two steps of ``STEPS``, an actor's ``tools`` and a theatre."""
    configs: list[tuple[str, dict[str, Any]]] = []
    names = sorted(STEPS)
    for pair in itertools.chain(((n,) for n in names), itertools.combinations(names, 2)):
        configs.append(
            (
                "+".join(pair),
                {"actors": {"tester": ACTOR}, "flows": {"f": {"steps": [STEPS[n] for n in pair]}}},
            )
        )
    for label, listed in sorted(ACTOR_TOOLS.items()):
        configs.append((f"tools:{label}", {"actors": {"tester": {**ACTOR, "tools": listed}}}))
    for label, theatre in sorted(THEATRES.items()):
        for step in ("ask", "ask-limit", "ask-no-recommendation"):
            configs.append(
                (
                    f"theatre:{label}+{step}",
                    {
                        "theatre": theatre,
                        "actors": {"tester": ACTOR},
                        "flows": {"f": {"steps": [STEPS[step]]}},
                    },
                )
            )
    return configs


def _found(config: dict[str, Any]) -> list[list[Any]]:
    return [
        [list(p.path), p.rule, p.fix, [list(r) for r in p.related]]
        for p in kinds.problems(config, installed=("scripted",))
    ]


def captured() -> dict[str, list[list[Any]]]:
    return {label: _found(config) for label, config in corpus()}


_LISTS = re.compile(
    r"(this troupe has: |tools from |tools an agent can be offered are )"
    r"wait, wait-until, ask, wait-for"
)
"""The phrases that list the tools a step or an agent can use: the only text wait-for changes."""


_ROLE = "isn't a declared role: it takes one of the declared roles: director"
_ROLE_FIX = "to one of the declared roles: director."
"""How an ask step's undeclared role is refused since questions-to-roles: the only text it changes
here, with the role the problem relates to."""


def _as_main_wrote_it(found: dict[str, list[list[Any]]]) -> dict[str, list[list[Any]]]:
    """The tools a step or an agent can use, listed as main listed them, and an ask step's role
    refused as main refused it: the two deliberate changes to these refusals. The list of every
    tool name is left alone: it hasn't changed."""
    text = _LISTS.sub(r"\1wait, wait-until, ask", json.dumps(found))
    text = text.replace(
        _ROLE,
        "isn't a role a question can be for: only director can be asked in this troupe: "
        "it takes director",
    ).replace(_ROLE_FIX, "to director.")
    listed: dict[str, list[list[Any]]] = json.loads(text)
    for problems in listed.values():
        for problem in problems:
            if "only director can be asked" in problem[1]:
                assert problem[3] == [["roles", "reviewer"]], problem
                problem[3] = []
    return listed


def test_config_refuses_the_existing_tools_exactly_as_it_did() -> None:
    expected = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert _as_main_wrote_it(captured()) == expected
