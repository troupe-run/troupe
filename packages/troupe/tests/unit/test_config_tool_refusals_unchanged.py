"""Config's refusals of flows with wait, wait-until and ask steps, and of actors' tools lists, as
they were before wait-for (wait-for design, "What must stay the same", item 3): the same problems,
in the same order, with the same paths, rules, fixes and related paths. The corpus is every
combination of a valid flow with each kind of malformation, built the same way every run.
``fixtures/config-tool-refusals.json`` was captured on main at 13625393 by ``captured()`` below;
never regenerate it to follow a change. The two deliberate differences, the tools an agent can be
offered gaining wait-for, and an ask step's role that isn't declared refused by naming the declared
roles and relating to the role it names (questions-to-roles design D1), are put back as main wrote
them before comparing, and nothing else is.

Since flow-steps-map (design D10), a flow's steps are a map by id: each step here is written under
its label in ``STEPS`` as its id, an actor's step naming its ``performer``, and a step's problem is
at its own path and names it by its id. Those are put back too, each problem checked to be at the
path of the step it names: its number, its path as the whole ``steps``, and actor for performer.
Two fixes now name the field's path, which they named by the step's number before (``_BY_PATH``).

Since step-exits (design D9), an ask step's deadline takes its timeout exit, so a step takes no
``onTimeout``, and config no longer checks that a limit taking the recommendation has one. The
corpus's ask steps leave ``onTimeout`` out, as the theatre's limit does, and the fixture's refusals
of a limit with no recommendation to take (``_NO_LONGER``) are left out before comparing: the one
deliberate removal, beside the hint for a question's misplaced time limit (``_HINT_IS``)."""

import itertools
import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from flowmaps import as_map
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
    "ask-limit": {"tool": "ask", "timeout": "1h", "with": QUESTION},
    "ask-zero": {"tool": "ask", "timeout": "0s", "with": QUESTION},
    "ask-no-recommendation": {
        "tool": "ask",
        "timeout": "1h",
        "with": {k: v for k, v in QUESTION.items() if k != "recommendation"},
    },
    "ask-with-timeout": {"tool": "ask", "with": {**QUESTION, "timeout": "1h"}},
    "ask-bad-to": {"tool": "ask", "with": {**QUESTION, "to": "reviewer"}},
    "ask-headline-only": {"tool": "ask", "with": {"headline": "Ship it?"}},
    "unknown-tool": {"tool": "run", "with": {}},
    "actor-tools": {"performer": "tester", "tools": ["wait", "ask"]},
    "actor-tools-twice": {"performer": "tester", "tools": ["wait", "wait"]},
    "actor-tools-unknown": {"performer": "tester", "tools": ["run"]},
    "both": {"performer": "tester", "tool": "wait", "with": {"for": "1m"}},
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


def _flow(labels: Sequence[str]) -> dict[str, Any]:
    """The flow whose steps are ``STEPS``' ``labels``, in this order, each under its label."""
    return as_map([{**STEPS[label], "id": label} for label in labels])


def corpus() -> list[tuple[str, dict[str, Any]]]:
    """Each config to check: one or two steps of ``STEPS``, an actor's ``tools`` and a theatre."""
    configs: list[tuple[str, dict[str, Any]]] = []
    names = sorted(STEPS)
    for pair in itertools.chain(((n,) for n in names), itertools.combinations(names, 2)):
        configs.append(
            (
                "+".join(pair),
                {"actors": {"tester": ACTOR}, "flows": {"f": _flow(pair)}},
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
                        "flows": {"f": _flow([step])},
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


_BY_PATH = (
    (
        re.compile(
            r"^Set flows\.f\.steps\.([a-z-]+)\.timeout to (.*), "
            r"or unset it for the theatre's limit\.$"
        ),
        r"Set step \1's timeout to \2, or take it off for the theatre's limit.",
    ),
    (
        re.compile(r"^Unset flows\.f\.steps\.([a-z-]+)\.direction\.$"),
        r"Take direction off step \1.",
    ),
)
"""The fixes that name the field's path since flow-steps-map, each as it named the step before."""


def _named_by_number(labels: Sequence[str], problem: list[Any]) -> list[Any]:
    """``problem`` as main wrote it for a flow whose steps were a list, ``labels`` in order: each
    step named by its number (with its tool or actor in brackets in a rule), and at the whole
    steps' path, once it's checked to be at the path of the step it names."""
    path, rule, fix, related = problem
    if path[:3] != ["flows", "f", "steps"]:
        return problem
    ids = "|".join(re.escape(label) for label in sorted(labels, key=len, reverse=True))
    step = re.compile(rf"\b([Ss])tep ({ids})(?: \(([a-z-]+)\))?(?![a-z0-9-])")
    named: list[str] = []

    def number(found: re.Match[str], *, bracketed: bool) -> str:
        label = found[2]
        named.append(label)
        at = labels.index(label) + 1
        written = STEPS[label]
        what = written.get("tool", written.get("performer"))
        if "tool" in written and "performer" in written:  # named for neither (both)
            return f"{found[1]}tep {at}"
        return f"{found[1]}tep {at} ({what})" if bracketed else f"{found[1]}tep {at}"

    for by_path, by_step in _BY_PATH:
        fix = by_path.sub(by_step, fix)
    rule = step.sub(lambda m: number(m, bracketed=True), rule)
    fix = step.sub(lambda m: number(m, bracketed=False), fix)
    assert len(set(named)) == 1, problem
    assert path[3] == named[0], problem  # at the step it names
    rule = rule.replace(
        "names both a performer and a tool: a step names exactly one of performer or tool",
        "names both an actor and a tool: a step names exactly one of actor or tool",
    )
    return [["flows", "f", "steps"], rule, fix, related]


def _as_lists_named_them(found: dict[str, list[list[Any]]]) -> dict[str, list[list[Any]]]:
    """``found``, each flow's problems as main wrote them for its steps as a list."""
    labels = {label: _labels(label) for label, _ in corpus()}
    return {
        label: [_named_by_number(labels[label], problem) for problem in problems]
        for label, problems in found.items()
    }


def _labels(label: str) -> list[str]:
    """The ``STEPS`` labels a corpus entry's flow runs, in order."""
    if label.startswith("tools:"):
        return []
    if label.startswith("theatre:"):
        return label.split("+")[-1:]
    return label.split("+")


_NO_LONGER = "has a time limit that takes the recommendation"
"""The refusal step-exits removes (design D9): an ask step's limit never takes the
recommendation."""


_HINT_WAS = "beside tool: timeout and onTimeout)"
_HINT_IS = "beside tool: timeout, and its deadline takes the step's timeout exit)"
"""A question's misplaced time limit now points at the timeout exit, not the step's onTimeout."""


def _without_removed(expected: dict[str, list[list[Any]]]) -> dict[str, list[list[Any]]]:
    return {
        label: [
            [problem[0], problem[1].replace(_HINT_WAS, _HINT_IS), *problem[2:]]
            for problem in problems
            if _NO_LONGER not in problem[1]
        ]
        for label, problems in expected.items()
    }


def test_config_refuses_the_existing_tools_exactly_as_it_did() -> None:
    expected = _without_removed(json.loads(FIXTURE.read_text(encoding="utf-8")))
    assert _as_main_wrote_it(_as_lists_named_them(captured())) == expected
