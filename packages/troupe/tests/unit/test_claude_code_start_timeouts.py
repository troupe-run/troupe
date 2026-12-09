"""The Claude Code runner's version check fits inside the time troupe gives a runner to start
(claude-code-resume design D8)."""

from troupe.core.defaults import RUNNER_START_TIMEOUT_SECONDS
from troupe_runner_claude_code.defaults import CLAUDE_VERSION_TIMEOUT_SECONDS


def test_the_version_check_gives_up_well_before_troupe_stops_waiting_for_run_start() -> None:
    # When `claude --version` hangs, the runner refuses run/start with claude-code.cannot-pause.
    # That refusal only reaches troupe if the runner gives up first, with time left to answer.
    assert CLAUDE_VERSION_TIMEOUT_SECONDS * 2 <= RUNNER_START_TIMEOUT_SECONDS
