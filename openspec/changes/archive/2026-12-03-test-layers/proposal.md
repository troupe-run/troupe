# Proposal

## Why

troupe's full check is too slow: about 640 s locally against a 450 s target (#587), and 42–44 min on Windows CI
against a 45 min cap the owner won't raise again. The #587 audit (owner decision 2026-12-02, "Redirect #587 to a
test-layer audit") found that the cost is git processes and real performs in tests whose claim is a decision the
pure decider makes, or a read of the store, and that several tests repeat the same perform only to read different
things off it. The owner agreed the audit's moves on 2026-12-02 (comment on #587): go ahead in the proposed order.

## What Changes

Each move keeps every claim it moves, at the cheapest layer that can still check it (P pure, S the real event store
on a plain directory with no git, G a real git repository with no perform, E end to end), and each adds a test that
fails on a planted wrong decision at its new layer. In the owner's order:

1. **The overclaiming Anthropic test (a defect).** `test_anthropic_runner.py`'s credential test `[not json]`
   never reaches the unreadable-event path: the library drops the bare `data:` line, so the run retries as a network
   error through four real backoffs (17 s) and ends `server`. Script an event the runner reads as unreadable, and
   assert the result's reason is `engine`.
2. **Settling refusals to the no-git `Theatre`** in `unit/test_run_settling_unit.py`: run_gates' refusal,
   rehearsal and identity tests (approve and reject through the same `Backends`, an identity per call), run_changes'
   refusals, and the flows tests whose claim is a refusal or a read (flows_settle, flows_home's settled split,
   flows_races' held lease, flows_reading's status and logs). Tests a `Theatre` test already checks identically are
   removed, naming the test that holds the claim.
3. **The flows matrix's states to the store layer:** every state built from the one-line property's model (real
   `Run`/`Performance` aggregates recorded through `handling.record` into a plain-directory store, splits by merging
   event directories), checking every suggestion, the summary's settle line against the decider, and the cues.
   About 8 states stay end to end, one per distinct handler or git path, for the handlers' rehearsals, the
   fingerprint and the one real follow-up.
4. **Shared performs:** tests that only read the same perform (flows_perform's three-step flow, run_workspaces' two
   performs, cli_runs' status, logs and failed perform) read one perform, each claim keeping its name. The pure
   builders those reads rely on and no test checks (`briefs.direction_for`, `briefs.history_files`,
   `gate.reaches_gate`, `gate.cue_changes`, `workspaces._uncommitted`, `shared_changed`/`shared_data`, `_counts`)
   get pure tests.
5. **The Anthropic runner in process:** tests that need no process exit, no process environment and no fresh
   interpreter drive `Runner` on a thread over pipes, against the same stand-in endpoint.
6. **Config merges to the fake-VCS layer:** `test_cli_config_merges.py` keeps 7 tests on real git (one or two per
   command, plus the two index facts only git can falsify); the rest move to `unit/test_config_files.py`'s fake VCS,
   or are removed where a test there checks the same claim.

Also agreed by the owner:

- **Shorter waits, injected by tests:** tests whose claim isn't the wait's length run with a shorter performance
  lease wait (`queries.CLAIM_WAIT_SECONDS`) and runner cancel grace. The production values don't change, and no
  production code reads a new setting.
- **git_state_cache:** the four StatsOnly state machines fold into one machine that draws its layout per example
  (4–6 examples).
- **Docs walkthroughs** keep running every line, for every runner.

Last, as #587's own final part (moved here from #587's tasks 4 and 5, orchestrator 2026-12-02): measure the full
check locally (under 450 s) and Windows CI (comfortably under 30 min) once the moves are in, then bring ci.yml's
check-legs timeout down to fit, with a comment citing #587, and name the new `CHECK_TIMEOUT_SECONDS` for an
infrastructure follow-up. If the targets aren't met, the numbers go to the owner before anything is lowered.

Out of scope: the per-process plugin lookup (#607), git_state_cache's oracle trim and racy-window split, and the
Windows worker count (#605, part of #587). This change closes #587.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. Only tests change; no behaviour does (`skip_specs: true`).

## Impact

Tests under `packages/troupe/tests/`, `packages/troupe-vcs-git/tests/` and `plugins/runner-anthropic/tests/`, and
helpers beside them, and `.github/workflows/ci.yml`'s check-legs timeout. No production code or setting changes. The audit estimates about 1,000 worker-seconds saved of
the 15 costliest files' ~1,715; each move's saving is measured before and after (worker-seconds and git processes)
and reported in the pull request.
