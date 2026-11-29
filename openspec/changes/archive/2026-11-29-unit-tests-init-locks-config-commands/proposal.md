# Proposal

## Why

The nightly mutation run (troupe-run/infrastructure run 46142480463) scored three modules under the 60% threshold:
`troupe.core.init` 2.7% (#548, 186 mutants, 180 reached by no test in the test process), `troupe.platform.locks`
4.4% (#551, 45 mutants, 43 survived) and `troupe.core.config.commands` 4.3% (#547, 587 mutants, 557 not reached).
init and the config commands are tested end to end through the CLI against a git theatre, which mutmut can't see.
locks is reached in-process, but only to take a free lock and to refuse one already held, so nothing checks how it
waits: when it announces, what it reports, when it gives up and how long it sleeps.

## What Changes

- New unit tests under `packages/troupe/tests/unit`, one module at a time, in this order, that run each module
  in-process and reach no process, socket or git theatre (the kinds detector checks every one):
  - `troupe.core.init`: `init` over a theatre with the `files` version control (no git), for a bare theatre and
    an audition, rehearsed and not: each refusal before anything is made (a theatre here or above, a `.troupe`
    made meanwhile, an unknown runner), the files, actor, entries and steps it reports, the local-stage step
    only when the policy doesn't allow it, the runner's extra, the warm-up and its notices (a stand-in
    `warm_up`, so nothing starts), the `.troupe/` removed when recording fails before anything is recorded and
    kept once it has been, and `methods()`.
  - `troupe.platform.locks`: `hold` and its wait, with the lock attempt and the clock stood in so each wait is
    exact: the poll's delays and their cap, the announcement once (after `announce_after`, or at the timeout
    when a stall passes both), what `on_wait` and `LockTimeoutError` are given, the boundaries of `>=`, the
    lock released and the held set cleared after the block or a refusal; and one real contention inside the
    process (a second descriptor on the same lock file).
  - `troupe.core.config.commands`: `config_set`, `config_get`, `sync_files_method`, `sync_files`,
    `record_change`, `config_drop` and `config_keep` over a `files` theatre and a real event store, with
    each result's fields, rehearsals, the waiting notice, `config get --resolved` and its refusal, a drop
    refused, kept and done, a keep, and `methods()`.
- No source change: the tests pin what the code does today. A defect a test finds is raised as its own issue.
- Not `core/runs/perform.py`, `core/runs/gate.py` or anything troupe#553 (actor-sequences) changes.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. Only tests change; no behaviour does (`skip_specs: true`).

## Impact

New unit test files under `packages/troupe/tests/unit/`, each under the size gate's warning, and any helper they
share beside the suites in `packages/troupe/tests/`. The three modules' mutation scores rise over 60%, measured
locally with mutmut on the unit tests only, one module at a time, and judged by CI's mutation-pr. Closes #548, #551
and #547.
