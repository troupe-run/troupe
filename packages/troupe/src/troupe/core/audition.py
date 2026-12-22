"""The example actors and flow troupe init --audition defines (spec: auditions; init-and-audition
design D6, audition-flow design D1-D4).

What the example holds is decided here and nowhere else: the actors' names, for each runner troupe
knows the actors' values, the flow that performs them in turn, and the direction the printed next
step suggests. Every runner in troupe.core.interim has an audition (a test checks), so a new runner
can't quietly fall through to another runner's example.

The values are built when asked for, not at import: the scripted runner's ``init`` event reports
the installed runner's version, so the event it plays is true.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from importlib.metadata import version
from typing import Any

from troupe.core import interim
from troupe.core.config.kinds import ACTORS, FLOWS
from troupe.core.errors import TroupeError

ACTOR = "lead"
"""The example actor's name, whatever its runner (design D6): the flow's first step."""

REVIEWER = "reviewer"
"""The second example actor's name, whatever its runner: the flow's last step (audition-flow D2)."""

FLOW = "review"
"""The example flow's name: ACTOR, then REVIEWER, then APPROVE."""

APPROVE = "approve"
"""The example flow's last step: an ask, to director, whether to keep the flow's work
(remove-gates design D8)."""

KEEP = "keep"
"""The approve step's answer that lands the flow's work."""

THROW_AWAY = "throw-away"
"""The approve step's answer that discards the flow's work."""

DEFAULT_RUNNER = "claude-code"
"""The runner an audition uses when none is named (#232: Claude Code by default)."""

FILE = "AUDITION.md"
"""The file the example direction asks for, and the scripted example writes and checks."""

DIRECTION = f"Write {FILE}: a short note on what this repository holds, for someone new to it."
"""The direction the printed perform step suggests, for every runner."""

CLAUDE_CODE_MAX_BUDGET_USD = 1
"""The Claude Code example's budget per run, in US dollars: small, and the figure the first-run page
already used."""

CLAUDE_CODE_TOOLS = ("Read", "Glob", "Grep")
"""What the Claude Code example may use besides editing: enough to read the repository. Bash isn't
allowed, though Claude Code still runs commands it classes as read-only (init-and-audition task
7.2). Editing comes from its effects, never from a tool rule (declared-effects design D8)."""

CLAUDE_CODE_EFFECTS = {"write": ["**"]}
"""What the Claude Code example may change: any file in its worktree, which reaches the theatre only
when the flow lands, after troupe diff shows it. It can't delete or move a file, so
a direction that does fails the run's audit (declared-effects design D10)."""

CHARACTER = (
    "You are a careful developer working in this repository. Read what's there before you change "
    "anything, keep each change small, and finish by saying what you changed and why.\n"
)
"""The Claude Code example's character. It is sent to the model as it is, so it holds no note to
the person: the printed output says how to change it."""

REVIEWER_CHARACTER = (
    "You are a careful reviewer working in this repository. Read what the step before you changed, "
    "and the files around it, before you change anything. Fix what's wrong or unclear with small "
    "changes, and finish by saying what you checked and what you changed.\n"
)
"""The reviewer's character, for every runner that reads one: it differs from lead's in this
alone (audition-flow design D2)."""

REVIEWER_DIRECTION = (
    "Review what the step before changed: fix anything wrong or unclear, and say what you checked."
)
"""The reviewer step's own direction in the flow. It names no file: with a real runner, the
person's direction decides what lead changes (audition-flow design D4)."""

OLLAMA_AUDITION_MODEL = "qwen3.5:4b"
"""The Ollama example's model: it calls tools and thinks, is about 3.4 GB, and runs on a laptop
(local-model-runner design D13). Named here alone, so changing it is one line."""

OPENAI_AUDITION_MODEL = "gpt-6-luna"
"""The OpenAI example's model: OpenAI's cheapest current model, which calls tools over the Responses
API at its default reasoning (#290's probe, 2026-11-05). Named here alone, so changing it is one
line."""

OPENAI_AUDITION_LIMITS = {"maxTurns": 10, "maxTotalTokens": 100_000}
"""The OpenAI example's limits: enough to read a few files and write one, on a small budget
(owner, 2026-11-05; openai-style-runner design D7)."""

ANTHROPIC_AUDITION_MODEL = "claude-haiku-5-5"
"""The Anthropic example's model: Claude's cheapest current model, which calls tools over the
Messages API, as the OpenAI example names OpenAI's cheapest (anthropic-runner design D15). Named
here alone, so changing it is one line."""

ANTHROPIC_AUDITION_LIMITS = {"maxTurns": 10, "maxTotalTokens": 100_000}
"""The Anthropic example's limits, as the OpenAI example's: enough to read a few files and write
one, on a small budget (anthropic-runner design D15)."""

MISTRALRS_AUDITION_LIMITS = {"maxTurns": 10}
"""The mistralrs example's options. It names no model: its model is a GGUF file on the person's
machine, which they point TROUPE_RUNTIME_MISTRALRS_MODEL at (in-process-runner design D10)."""

SCRIPTED_CONTENT = (
    "# Audition\n\nWritten by troupe's scripted runner, which plays a script instead of running an "
    "agent. Swap the runner for claude-code to run a real one.\n"
)
"""What the scripted example writes to FILE."""

SCRIPTED_REVIEWED_CONTENT = (
    SCRIPTED_CONTENT + "\nReviewed by the scripted reviewer, the flow's second step.\n"
)
"""What the scripted reviewer writes to FILE: lead's content with a line added, so its run modifies
the file lead's run added (audition-flow design D3)."""


@dataclass(frozen=True)
class Audition:
    """The example: its runner, each actor's values under ``actors.<name>`` in the flow's order,
    the flow's steps by id under ``flows.<FLOW>.steps``, in the order they run from the first,
    and a direction for the flow."""

    runner: str
    actors: Mapping[str, Mapping[str, Any]]
    steps: Mapping[str, Mapping[str, Any]]
    direction: str

    @property
    def start(self) -> str:
        """The flow's first step: lead's (flow-steps-map design D7)."""
        return next(iter(self.steps))

    def operations(self) -> list[tuple[tuple[str, ...], object]]:
        """The actors and the flow as config-set operations: one for each value, a group's values
        each on its own, since an object in config is a group (spec: config), each step its own
        group (flow-steps-map design D10)."""
        found: list[tuple[tuple[str, ...], object]] = []
        for name, values in self.actors.items():
            _leaves((ACTORS, name), values, found)
        found.append(((FLOWS, FLOW, "start"), self.start))
        _leaves((FLOWS, FLOW, "steps"), self.steps, found)
        return found


def _leaves(
    base: tuple[str, ...], value: object, found: list[tuple[tuple[str, ...], object]]
) -> None:
    if isinstance(value, Mapping):
        for key, inner in value.items():
            _leaves((*base, key), inner, found)
    else:
        found.append((base, value))


def _claude_code() -> dict[str, Any]:
    return {
        "runner": "claude-code",
        "options": {
            "maxBudgetUsd": CLAUDE_CODE_MAX_BUDGET_USD,
            "allowedTools": list(CLAUDE_CODE_TOOLS),
        },
        "effects": {key: list(value) for key, value in CLAUDE_CODE_EFFECTS.items()},
        # No file has to change, so whatever direction the person types can succeed (design D6).
        "expect": [],
        "character": CHARACTER,
    }


def _anthropic() -> dict[str, Any]:
    # Like the Claude Code example: it may write any file in its worktree, and no file has to
    # change. Its service is the built-in anthropic runtime, Claude's API, so its key is
    # ANTHROPIC_API_KEY's.
    return {
        "runner": "anthropic",
        "runtime": "anthropic",
        "model": ANTHROPIC_AUDITION_MODEL,
        "options": dict(ANTHROPIC_AUDITION_LIMITS),
        "effects": {key: list(value) for key, value in CLAUDE_CODE_EFFECTS.items()},
        "expect": [],
        "character": CHARACTER,
    }


def _mistralrs() -> dict[str, Any]:
    # Like the Claude Code example: it may write any file in its worktree, and no file has to
    # change. Its runtime is the built-in, in-process mistralrs, and its model is the person's own
    # file, from TROUPE_RUNTIME_MISTRALRS_MODEL, so it sets none.
    return {
        "runner": "mistralrs",
        "runtime": "mistralrs",
        "options": dict(MISTRALRS_AUDITION_LIMITS),
        "effects": {key: list(value) for key, value in CLAUDE_CODE_EFFECTS.items()},
        "expect": [],
        "character": CHARACTER,
    }


def _ollama() -> dict[str, Any]:
    # Like the Claude Code example: it may write any file in its worktree, and no file has to
    # change. Its service is the built-in ollama runtime, the local Ollama, and it takes no
    # options (ollama-uses-runtime design D6).
    return {
        "runner": "ollama",
        "runtime": "ollama",
        "model": OLLAMA_AUDITION_MODEL,
        "effects": {key: list(value) for key, value in CLAUDE_CODE_EFFECTS.items()},
        "expect": [],
        "character": CHARACTER,
    }


def _openai() -> dict[str, Any]:
    # Like the Claude Code example: it may write any file in its worktree, and no file has to
    # change. Its service is the built-in openai runtime, so its key is OPENAI_API_KEY's.
    return {
        "runner": "openai",
        "runtime": "openai",
        "model": OPENAI_AUDITION_MODEL,
        "options": dict(OPENAI_AUDITION_LIMITS),
        "effects": {key: list(value) for key, value in CLAUDE_CODE_EFFECTS.items()},
        "expect": [],
        "character": CHARACTER,
    }


def _script(content: str, message: str) -> dict[str, Any]:
    """A scripted actor that writes ``content`` to FILE and reports ``message``."""
    runner = {"name": "scripted", "version": version(interim.RUNNERS["scripted"].package)}
    steps: Sequence[Mapping[str, Any]] = (
        {"event": {"type": "init", "runner": runner, "tools": ["Write"]}},
        {"writeFile": {"path": FILE, "content": content}},
        {"event": {"type": "result", "status": "ok", "message": message}},
    )
    # The effect check is shown where it can't fail by chance; no character, since the scripted
    # runner doesn't read one (design D6).
    return {
        "runner": "scripted",
        "options": {"script": {"steps": list(steps)}},
        "effects": {"write": [FILE]},
        "expect": [FILE],
    }


def _scripted() -> dict[str, Any]:
    return _script(SCRIPTED_CONTENT, f"wrote {FILE}")


def _scripted_reviewer(_lead: Mapping[str, Any]) -> dict[str, Any]:
    # It rewrites the file lead wrote, so its run modifies it (audition-flow design D3).
    return _script(SCRIPTED_REVIEWED_CONTENT, f"reviewed {FILE}")


def _approve() -> dict[str, Any]:
    """The approve step: it asks director whether to keep the work, and its answer is its exit,
    keep to land and throw-away to discard. It routes no timeout, so with no theatre-wide question
    limit it waits until answered (remove-gates design D8)."""
    return {
        "tool": "ask",
        "with": {
            "to": "director",
            "headline": "Keep the flow's work?",
            "synopsis": "lead and reviewer changed your files in their worktrees.",
            "detail": [{"ref": "diff"}],
            "answer": {
                "type": "choice",
                "options": [
                    {"label": KEEP, "consequence": "applied to your files, unstaged"},
                    {"label": THROW_AWAY, "consequence": "worktrees removed, your files unchanged"},
                ],
            },
        },
        "next": {KEEP: "land", THROW_AWAY: "discard"},
    }


def _reviewer(lead: Mapping[str, Any]) -> dict[str, Any]:
    """A runner's reviewer: its lead's values, with the reviewer's character where lead has one,
    since only a runner that reads a character has one (audition-flow design D2)."""
    if "character" not in lead:
        return dict(lead)
    return {**lead, "character": REVIEWER_CHARACTER}


AUDITIONS: Mapping[str, Callable[[], dict[str, Any]]] = {
    "anthropic": _anthropic,
    "claude-code": _claude_code,
    "mistralrs": _mistralrs,
    "ollama": _ollama,
    "openai": _openai,
    "scripted": _scripted,
}
"""Each runner's example lead, by the runner's name."""

OWN_REVIEWERS: Mapping[str, Callable[[Mapping[str, Any]], dict[str, Any]]] = {
    "scripted": _scripted_reviewer,
}
"""The runners whose reviewer isn't its lead's values with the reviewer's character: the scripted
runner plays a fixed script, so its reviewer has a script of its own."""


def audition(runner: str | None) -> Audition:
    """The example actors and flow for ``runner`` (DEFAULT_RUNNER when None). A runner troupe
    doesn't know is runner.unknown, naming the ones it does, never the default; one that isn't
    installed is runner.not-installed, naming its extra (runner-extras design D8)."""
    name = DEFAULT_RUNNER if runner is None else runner
    interim.installed_runner(name)
    build = AUDITIONS.get(name)
    if build is None:
        raise TroupeError(
            "internal.unexpected",
            problem=f"troupe knows the runner {name!r} but has no audition for it.",
            fix="This is a bug in troupe: add the runner's audition to troupe.core.audition.",
        )
    lead = build()
    reviewer = OWN_REVIEWERS.get(name, _reviewer)(lead)
    steps = {
        ACTOR: {"performer": ACTOR, "next": REVIEWER},
        REVIEWER: {"performer": REVIEWER, "direction": REVIEWER_DIRECTION, "next": APPROVE},
        APPROVE: _approve(),
    }
    # The flow asks once, at its approve step, after both actors (remove-gates design D1, D8).
    actors = {ACTOR: dict(lead), REVIEWER: dict(reviewer)}
    return Audition(name, actors, steps, DIRECTION)
