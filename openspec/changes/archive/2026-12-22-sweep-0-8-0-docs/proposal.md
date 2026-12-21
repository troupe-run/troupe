# Proposal: sweep-0-8-0-docs

## Why

The sweep before 0.8.0 (owner, 2026-12-21) found five small docs and test-tidiness fixes that were still open. Each one
is checked against main as it stands on 2026-12-22 (9ccf83e1):

- **troupe-run/troupe#455.** `contributing/quality-gates.md` says troupe's mutation run "hasn't completed on troupe
  yet", and calls it weekly. It runs nightly (`cron: "23 3 * * *"` in infrastructure's `mutation.yml`), and every
  scheduled run from 2026-12-12 to 2026-12-20 succeeded. The run of 2026-12-20 covered 174 modules and judged 73,
  and 30 `test-quality` issues for a module's score are open. The issue also asks for a check that a ready pull
  request gets the `mutation-pr` comment the page describes. It does, but since #553 the run mutates only once, at
  ready, and later pushes mark its comment "Not current" (seen on #858 to #865). The page still says it runs and
  edits the comment on each push.
- **troupe-run/troupe#809.** `scripts/openspec_pinned.py`'s docstring says 2.3.0 accepts a requirement over 500
  characters that 2.0.0 refuses. It's the other way round, and the example isn't needed: website's copy of the script
  already drops it.
- **troupe-run/troupe#513.** The Claude Code runner's unit half of its process tests still carries the whole file's
  docstring from before the split ("Finding, starting and stopping…"). Its tests only find `claude` and map its exit
  status.
- **troupe-run/troupe#514.** Core's tests define the same local stage dictionary in seven modules: as `STAGE` in the
  three the issue names (`runtesting.py`, `run_queries_shared.py`, `integration/test_event_payloads_integration.py`)
  and `unit/test_cli_perform_unit.py`, as `UNENFORCED_LOCAL` in `event_schemas.py`, and as `LOCAL` in
  `integration/test_effects_done_when.py` and `integration/test_perform.py`.
- **troupe-run/troupe#836.** `contributing/releasing.md` doesn't say how a pinning pull request picks up a fix on
  `main` when its checks went red because of `main`. The owner's close and reopen of #833 is the route that works, and
  it's undocumented.

## What Changes

- **Mutation testing (#455).** `quality-gates.md` says nightly, in the gates table and the section heading. The
  nightly section says what a contributor sees after a run, from what a finished run reports: the run's summary
  (every module's score, mutants and whether it was judged, what it did to each issue, the results it carried over,
  and the baselines to raise) and the `test-quality` issue per module that's under. It replaces the "hasn't completed"
  sentence. "On your pull request" says the run mutates once at ready, that a later push marks the comment Not
  current, and that the `mutate` label mutates the current head. No baselines are added to `quality-gates.toml`: the
  run suggests 73, and raising them sets a policy, so the owner left that to #886, which the page links.
- **OpenSpec pin docstring (#809).** The sentence takes website's wording, with no version example.
- **Runner process tests (#513).** The unit half's docstring says it finds `claude` on the runner's `PATH` and maps
  Claude Code's exit status onto the runner's exit code (design D7, D9), and points at the integration half for
  starting and stopping the process (D6). The integration half's docstring also claimed finding `claude`, which none
  of its tests do, so it says starting and stopping (D6) and points back.
- **The stage dictionary (#514).** `runtesting.STAGE` is the one definition, and the other six modules use it
  (owner, 2026-12-22: every named copy). `event_schemas.UNENFORCED_LOCAL` stays as a name for it, since it pairs with
  `ENFORCED` there; the two `LOCAL`s become `STAGE`. `test_run_queries.py` takes it from `runtesting` rather than
  through `run_queries_shared`. The copies written inline in single tests are #885.
- **Refreshing the pinning pull request (#836).** `releasing.md`, under "After the release pull requests merge", says
  the owner closes and reopens it, why the other routes don't work, to check the merge commit's parents first, and to
  set auto-merge again if closing turned it off.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. Contributor docs, a docstring and test helpers only, so the change sets `skip_specs: true`.

## Impact

- Docs: `contributing/quality-gates.md`, `contributing/releasing.md`.
- Code: the docstring of `scripts/openspec_pinned.py`. No behaviour changes.
- Tests: the docstrings of the Claude Code runner's `unit/test_claude_code_processes.py` and
  `integration/test_claude_code_processes_integration.py`, `packages/troupe/tests/integration/test_run_queries.py`,
  and, using `runtesting.STAGE`, `packages/troupe/tests/{event_schemas.py,run_queries_shared.py}`,
  `unit/test_cli_perform_unit.py` and `integration/test_{event_payloads_integration,effects_done_when,perform}.py`.
  No test's assertions change. `event_schemas` now imports `runtesting`, so troupe-store-text's tests that import it
  load core's test helpers too.
