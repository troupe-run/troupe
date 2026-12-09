"""Every limit the Claude Code runner has, each with its default in this one place (design D11).

troupe's own limits (contributing/runners.md, "Limits") are troupe's; these are the runner's.
"""

DEFAULT_MAX_BUDGET_USD = 5.0
"""A run's spend, in US dollars, when the options don't set maxBudgetUsd (owner, 2026-10-24)."""

SUMMARY_MAX_BYTES = 4096
"""The UTF-8 bytes one summary field of an event keeps, before run/start's eventMaxBytes cuts it
further."""

CLAUDE_STOP_GRACE_SECONDS = 5.0
"""How long Claude Code has to exit after it is asked to stop before it is killed. Below troupe's
default RUNNER_CANCEL_GRACE_SECONDS (10), so the runner finishes its own stop first."""

CLAUDE_EXIT_WAIT_SECONDS = 5.0
"""How long the runner waits for Claude Code to exit after its result before stopping it."""

MIN_PAUSING_VERSION = (2, 1, 296)
"""The oldest Claude Code a run that can pause, or is resumed, starts with: the oldest version the
#655 spike and the pausing fixtures cover (claude-code-resume design D8). Raise it only when a test
proves an older one fails or a newer one is needed."""

CLAUDE_VERSION_TIMEOUT_SECONDS = 10.0
"""How long ``claude --version`` has to answer before a run that can pause is refused: a cold start
of Claude Code on a loaded machine takes a few seconds. It stays well inside the 30 seconds troupe
gives a runner to answer run/start, so the refusal reaches troupe rather than troupe giving up
first (claude-code-resume design D8)."""
