# Design

## Context

`test_processes.py` imports `event` from `storetesting` (a helper that writes an event) and, in two tests, loops
`for event in events:` over the `Polled` records `polled()` returns, each one delivery the store made: when it was
appended, its delay, and the look that delivered it. ruff 0.17.7 flags both loops as F402. Running
`uvx ruff@0.17.7 check .` on main (0e06c59e) finds these two errors and no others.

## Goals / Non-Goals

**Goals:** ruff 0.17.7 passes on the whole repository, with both tests asserting exactly what they did.

**Non-Goals:** changing the ruff pin (#788 does), suppressing F402 with `noqa` or config, or touching the tests'
logic.

## Decisions

### D1. Rename the loop variable, not the import

The loop variable becomes `polled_event`: each item is one event `polled()` measured, with the look that delivered it.
`delivered` would read better but is itself imported (from `processes_shared`), and ruff 0.17.7 flags it the same way.
Renaming the import instead would touch every other use of the `event` helper in the module for no gain, and a `noqa`
would leave the shadowing in place. The loop body is renamed with it; nothing else changes, so the
assertions and their failure messages carry the same values.

## Risks / Trade-offs

- None beyond the rename: neither test calls the `event` helper after its loop, so the shadowing never changed what
  they did. The two tests are run to confirm.
