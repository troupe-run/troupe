# Proposal

## Why

Tests fail on a loaded machine with nothing wrong in troupe, because each holds a step it doesn't control to a fixed
wall-clock bound that only an idle machine meets: a child Python starting, a thread being scheduled, a fake answering.
load-bound-flakes (#830) fixed four of them. Its sweep listed 22 more in troupe#888, and today a 23rd failed at load
about 50 (`test_a_byte_that_isnt_utf_8_in_the_stream_is_retried_as_network`, a 30 s per-line wait). A second, wider
sweep found 21 more that #888 doesn't list. Fixing them one flake at a time hasn't held, so this change fixes the
class (worker prompt, 2026-12-24): a test waits on the event it's about, and a bound on a step the test doesn't
control comes from one shared, configurable allowance.

troupe#928 is the same run's other failure, and a race of its own: the install check's retry test counts the
requests the fake index read, but uv counts every attempt against its retry budget, one whose connection was lost
before the index read it included. Planting a lost first connection reproduces the failure exactly (design D2).

## What Changes

- **One shared allowance.** `TROUPE_TEST_ALLOWANCE` (seconds, default 30) is the one value every hang guard, and
  every bound on a step a test doesn't control, comes from. It is read by one small reader in core's
  `storetesting` and in each self-contained plugin harness, and a scripts test checks that every copy reads it the
  same way and refuses a bad value at collection. `scripts/check.py` doesn't raise it by itself; contributing
  docs say when to raise it (coordinator decision, 2026-12-24, Q1 option A).
- **#928.** Both install-check tests whose claim is uv's retry count assert uv's own report ("Request failed after N
  retries"), read by one helper that fails naming its pattern and uv's output if uv stops reporting it that way. The
  index's count must be between one and every attempt (coordinator decision, 2026-12-24, option A).
- **#888's rows and today's openai row.** Each is fixed by its kind (design D3–D9): wait on the event, record and
  assert what happened instead of how long it took, hold a timeout's clock until the child is ready, split a test
  whose two claims pull one bound both ways, or take the bound from the allowance. Each keeps `timing_sensitive`
  only if its result can still turn on load. Row 6's `_SLACK` can't be failed by load and comes off the list; the
  same test's `< 10` bound is the one fixed.
- **The sweep's 21 new candidates** are taken in, each proven the same way, and dropped with a note if a planted
  stall never fails it (coordinator decision, 2026-12-24, Q2 option A). `packages/troupe/tests/runtesting.py`'s
  `LIMITS` and `test_flows_exits_integration.py` are left while #910 and #931 change those files; troupe#935
  holds them.
- **One product fix (R13).** Stopping a subscription whose thread doesn't end now announces the wait before it
  fails, even when the first look came late. Before, a late first look raised `events.subscription-not-stopped`
  with no announcement, against the event-store spec ("announced once"). A `fix` commit, with its own test.
- **A scripted-runner step for tests (R10).** A `waitForFile` step waits, answering troupe's messages, until a file
  exists. With `onCancel: ignore` it lets a test hold a cancelled run open exactly as long as it needs, instead of
  for a fixed grace. Documented as being for tests.
- Two product limits load can exceed in real use, both failing safe, are filed rather than changed: troupe#936
  (`PROBE_RETRY_SECONDS`) and troupe#937 (`SUBSCRIBE_STOP_TIMEOUT_SECONDS`).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `event-store`: stopping a subscription announces the wait before failing at the bound, however late its first
  look.
- `scripted-runner`: a script can wait for a file to exist.

## Impact

Tests across `packages/troupe`, `packages/troupe-store-text`, `packages/troupe-vcs-git`, every runner plugin and
`scripts/tests`, plus `contributing/testing.md`. Product code: `troupe_store_text.store._Subscription.join` (R13) and
`troupe_runner_scripted` (R10, the new step and its schema). No setting or default changes.
