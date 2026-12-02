# Design

## Context

See proposal.md for why. The audit (per-test rows, claims, covering tests and savings) is the source for every move;
this design fixes how the moves are made so each keeps its claim. Facts it rests on:

- Since #553, a settling command is decided by `handling.checks_for` (checks only this clone makes) then
  `flow.decide`, over `handling.read_state`'s `FlowState` and `Local` (leases, went-on). Status and logs are queries
  over the store (`queries`).
- `unit/test_run_settling_unit.py`'s `Theatre` already runs diff, accept and discard in process over a `files`
  theatre: a `TextStore`, a `MemoryArtifactStore` and a stand-in `Git(FilesAdapter)` that records `check_apply`,
  `apply` and `remove_worktree` and answers what the test sets. Its `call` uses one identity (Ada).
- `integration/test_flow_one_line_property.py` builds states at the store layer: real `Run` and `Performance`
  aggregates and real decisions recorded through `handling.record` into `storetesting.files_service`, and splits by
  merging two theatres' event directories.
- A unit test may write files and take OS locks but may not start a process, open a socket or use a git theatre
  (quality-check, "A unit test stays inside its process").
- `queries.CLAIM_WAIT_SECONDS` is read when a claim is taken. `RunLimits.cancel_grace` defaults to
  `defaults.RUNNER_CANCEL_GRACE_SECONDS`, bound when `troupe.core.runners.limits` is imported.
- check.py runs pytest with xdist across 6 workers; a module-scoped fixture is set up once per worker that runs one of
  its tests, so it doesn't make a perform run once.

## Goals / Non-Goals

**Goals:**

- Every claim the audit lists is still checked after its move, by a test whose name says what its body checks.
- Each move adds a test that fails when a wrong decision is planted at the new layer.
- End to end, what only a real repository or process can falsify: worktrees made, filled, captured, applied and
  removed; a real git merge of segment files; the lease held by a live drive; process death and signals; the races
  between real processes; every docs walkthrough line.

**Non-Goals:**

- Production code changes, new settings or new environment variables.
- The docs pages' non-walkthrough moves (the notice block to P, the runtimes page to `files`), git_state_cache's
  oracle trim and racy-window split, and hypothesis example counts: not among the agreed moves. Raised as follow-ups
  if the measurements show they're worth it.

## Decisions

### D1. A planted wrong decision proves each move

Each moved group gets one test that plants a wrong decision where the moved tests now look for it, and asserts the
moved check catches it: for example, `flow.decide` patched to allow a command the state refuses must make the
matrix's follow-the-suggestion check fail, and `changes.accept` patched to skip the settled check must make the
`Theatre` refusal test fail. The planted test calls the moved test's check helper (not pytest on itself), expects
`AssertionError`, and names the decision it plants. Alternative considered: mutation runs per move. mutmut doesn't
reach integration tests, and its report isn't a test that keeps running.

### D2. One store-layer flow model, beside both kinds

The one-line property's model (`Line`, `_start`, `_record`, `_captured`, `_own`, the merge of event directories)
moves to a helper `flowmodel.py` beside the suites (quality-check, "Test modules share code only through helpers
beside both kinds"), with builders for what the flows tests need: a flow waiting, failed, stopped, gone on, pending
after its last step, settled; this clone not its home (no lease directory); driven (`claim_performance` held); a
went-on file; split by merging branches. The property test imports it unchanged in behaviour. States are built only
through the real aggregates and deciders, never hand-written payloads, so they carry what perform records.
`test_the_models_capture_is_what_perform_records` keeps tying the model's capture to real performs (folded into the
flows_perform performs that run the same shapes, D5).

### D3. The settling Theatre takes approve, reject and an identity per call

`Theatre.call` gains an `env` (default Ada) and runs `gate.approve`/`carry_on.approve` and `gate.reject` through the
same `Backends`. A cue is recorded as perform records it (`run.raise_cue`). The flows refusals that need a
performance use `flowmodel` states in the same theatre layout (`.troupe/local` leases, went-on), so the handler
runs unchanged over `files`. Where a handler reaches git before it refuses, that test is G with a synthetic state
instead (no perform, no worktree), and the PR says which.

### D4. The matrix at the store layer, ~8 states end to end

`unit/test_flows_matrix_unit.py` builds every matrix state with `flowmodel` and runs the matrix's checks on each:
the phase, every command a message names followed through checks then decider (or the first refusal says wait),
the summary's settle field equal to the decider's accept/discard allowances, every cue approvable, and open outside
its home: unfinished elsewhere with no cue. The end-to-end matrix keeps one state per distinct handler or git path
(about 8: gone on, waiting, failed holding work, pending after the last step, settled, driven, one real split, one
outside its home), for the handlers' rehearsals, the fingerprint (judging and rehearsing change nothing) and the
one real follow-up. The single matrix tests move as the audit says (split discard, rehearsed discard's Local, open
split outside its home) and the merge landing mid-perform stays end to end.

### D5. A shared perform is one test with a subtest per claim

Tests that read the same perform become one test that performs once and checks each claim in a `subtests.test(...)`
block named after the test it replaces, so a failure names the claim. A module-scoped fixture would perform once per
xdist worker, not once. Each fold keeps every assertion of the test it absorbs; where a fold would change a perform's
input (a reviewer changed before approving, an extra file written), the PR names the input change and why the
other claims don't depend on it.

### D6. Shorter waits are injected by the test, in the test's process or the child's

In process, a test whose claim isn't the wait's length patches `queries.CLAIM_WAIT_SECONDS` (0.2 s) or passes a
short `RunLimits`. `test_a_second_approve_while_the_flow_is_driven_is_refused_after_the_short_claim_wait` keeps the
production wait: the wait is its claim. For a real `troupe perform` process (the double Ctrl-C test), the test
starts it through a test-side launcher module that sets `defaults.RUNNER_CANCEL_GRACE_SECONDS` before troupe's
runner limits are imported, asserts `RunLimits().cancel_grace` took the short value (so an import-order change fails
loudly rather than quietly waiting 10 s), then runs troupe's own entry point. No production code reads anything new.
Alternative considered: an environment variable read where `RunLimits` is built. That is a production setting, which
the owner ruled out ("Production values don't change").

### D7. The Anthropic runner in process over pipes

A helper beside `anthropic_harness.Session`, with the same message API, runs `Runner(stdin, stdout, stderr,
environ=...)` on a thread over `os.pipe()` pairs against the same `FakeEndpoint`. The library is imported once per
worker. Kept as a process: the handshake, one whole run, the cheap refusals, one credential ending under
`ANTHROPIC_LOG=debug`, the library's process environment (with `ANTHROPIC_CONFIG_DIR` folded in), cancel and end of
input with a request in flight (they need `os._exit`), and the fresh-interpreter import check. In-process tests never
leave a request in flight at a stop.

### D8. Config merges: the decision at the fake VCS, the wiring and the index on git

Moved tests call `flush`/`config set` with `unit/test_config_files.py`'s fake VCS, which records `marked`. Seven
tests stay on real git (the audit's list). A test is removed only where a named test checks the same claim; where
that test lacks an assertion the removed one had (an event count, a rehearsal with marking on), the assertion is
added there first.

### D9. git_state_cache: one machine that draws its layout

The four StatsOnly machines become one whose `initialize` rule draws a layout from the four (ref storage × reflogs)
and builds its repository, with 6 examples. Every layout stays reachable; depth per layout per run drops, breadth
comes from hypothesis' randomisation across runs and the shared example database.

### D10. A removal names its keeper

A test is removed only when another test checks the same claim. Each removal is listed in its commit message with the
test that keeps the claim, and any assertion the keeper lacked is added in the same commit.

### D11. One commit per move, in the owner's order, measured

Each move is a commit (review fixes fold into it). Before and after each, the touched files are timed alone with
`--durations=0` at the check's worker count, and git processes counted, and the PR body carries the table. A full
check runs only when the orchestrator agrees, one at a time on this machine.

## Risks / Trade-offs

- [Synthetic states drift from what perform records] → built only through real aggregates and deciders (D2); the
  model's capture stays tied to real performs; ~8 matrix states stay end to end.
- [A handler refusal that comes from git (a patch that doesn't apply, a missing worktree) is checked on fewer
  states] → kept on the end-to-end states and in vcs-git's own G tests; the PR lists which states keep it.
- [A shared perform poisons its readers if one mutates the theatre] → the folded claims only read; a subtest that
  needs to act (approve, discard) runs after every read.
- [In-process runner shares the worker's loggers and threads] → no in-process test leaves a request in flight at a
  stop; the logging test that matters stays a process.
- [The folded git_state_cache machine reaches each layout less often per run] → accepted by the owner (2026-12-02).
- [The child launcher's grace depends on import order] → it asserts the value it set before running troupe.
