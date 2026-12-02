# Tasks

Each group is one commit (design D11). Before each, time the touched files alone (`--durations=0`, the check's
worker count) and count git processes; record before/after in `openspec/changes/test-layers/measurements.md` for the
PR body. A full check runs only when the orchestrator agrees.

## 1. The overclaiming Anthropic test

- [x] 1.1 Rescript `test_anthropic_runner.py`'s credential test `[not json]` so the runner reads an unreadable event
  (an `event:` line before the bad `data:`, as `test_anthropic_service.py::test_an_event_whose_data_isnt_json_is_unreadable`
  builds it), and assert the result's reason is `engine` and its message quotes the parser; verify the case runs in
  ~2 s, not 17 s, and that the credential checks still pass.
- [x] 1.2 Planted wrong decision (D1): every ending asserts its own status and reason, and a test feeds the check
  the result the old script produced (`server`) and expects it refused; verify it passes.

## 2. Settling refusals to the no-git Theatre

- [x] 2.1 `Theatre.call` takes an `env`, and approve and reject run through the same `Backends` (D3); verify with
  the moved run_gates tests below.
- [x] 2.2 Move run_gates' refusal, rehearsal and identity tests to a new `unit/test_gate_answers_unit.py` on the
  Theatre, now in `settletesting.py` beside both kinds (approve while still
  conflicting, rehearsed approve, rehearsed reject, accept of a waiting run rehearsed, approve with no cue, approve
  after troupe kept, accept after reject, another person approves, an agent identity refused, status lists every open
  cue whatever the limit); fold run_gates' anchors and drops as the audit lists, each removal naming its keeper (D10);
  verify `test_run_gates.py` and the unit file pass.
- [x] 2.3 Move run_changes' refusals to the Theatre (elsewhere for diff, a performance's start missing, status beside
  an orphaned cue, conflict with details, rehearsed conflict, uncaptured with an error, artifact missing, accept after
  discard, interrupted discard ending the performance rejected), fold diff/lineage/status into the accept anchor and
  the could-not-start discard into run_workspaces' shared-state test, and drop the eight the Theatre already holds,
  adding any assertion a keeper lacks; verify both files pass.
- [x] 2.4 Add `flowmodel.py` (D2) from the one-line property's model, with builders for the flows states (waiting,
  failed, stopped, gone on, pending after the last step, settled, not home, driven, went-on, split by merge); move the
  property test onto it and verify it passes unchanged in behaviour.
- [x] 2.5 Move flows_settle's refusals and reads to P or S as the audit lists (settled-whole naming a run, both
  commands and runs; not ended; no-change middle; settled landed; walk over a settled run; pulled mid flow; approval
  pulled; found elsewhere inside the claim; corrupted went-on; answering a stopped flow), fold the config-at-start
  claim into approve's anchor and the batch claim into the kept discard, drop the duplicates naming keepers; verify
  `test_flows_settle.py` and the unit files pass. The five that run approve (failed-to-record then pulled, late
  second approve, approve cancelled after a reject, Ctrl-C in approve before and after the approval) stay end to
  end: approve reads the config recorded at the flow's start, which the model doesn't record (measurements.md).
- [x] 2.6 Move flows_home's outside-home refusals (all five commands), settle field, settled split refusals, open
  split, waiting outside home, the split discard's lines and the later gate on one branch to S; fold "never stops
  anything else" into the kept real split; rename the overclaiming "pending after its last step" test to what it
  builds; verify the file passes.
- [x] 2.7 Move flows_races' held-lease refusals (ended performance with a held lease, a settle that raced approve's
  start, a lease locked by an ended holder) to S, drop `[discard]` between steps, fold the finished perform's pid check into a kept full flow, and patch
  `CLAIM_WAIT_SECONDS` where the wait isn't the claim (D6); verify the file passes. The second approve with a held
  lease (its wait is the claim) and approve while driven run approve, so stay end to end as in 2.5.
- [x] 2.8 Move flows_reading's status reads (one parametrized status test over waiting, failed, completed; status
  of a performance and of one step; status limit counts performances; the stranded diff) to S, drop the no-cue
  approve as covered; verify the file passes. Logs in step order stays end to end: the model records no log reports.
- [x] 2.9 Planted wrong decisions (D1) for the Theatre and the flows S tests: a settled check skipped, a home check
  skipped, a held lease ignored, status limit counting runs; each makes the moved check fail; verify they pass.

## 3. The flows matrix at the store layer

- [x] 3.1 `unit/test_flows_matrix_unit.py`: every matrix state built with `flowmodel`, each checked for phase,
  follow-every-suggestion, settle field vs the decider, cues approvable, and open outside its home (D4); verify all
  states pass.
- [x] 3.2 Keep about 8 states end to end (10 kept) in `test_flows_matrix.py` for the handlers' rehearsals, the fingerprint and
  the one real follow-up; move the single matrix tests the audit lists to S; verify the file passes and lists which
  states keep the git-side refusals.
- [x] 3.3 Planted wrong decisions: `flow.decide` allowing a refused command, the summary's settle field disagreeing
  with the decider, a cue the decider refuses; each makes the unit matrix fail; verify they pass.

## 4. Shared performs

- [x] 4.1 Pure tests for the builders the shared reads rely on: `briefs.direction_for`, `briefs.history_files`,
  `gate.reaches_gate`/landing, `gate.cue_changes`, `decide_step_end` with an uncaptured end and a person first on an
  empty step, `workspaces._uncommitted`, `shared_changed`/`shared_data`, `_counts`; verify each fails on a planted
  wrong output.
- [x] 4.2 flows_perform: one three-step perform with a subtest per claim it replaces (D5); move the person-first
  empty middle, the undo with a last step changing nothing and the conflict with no own diff to P; merge the two
  empty-step flows; non-ASCII path to G; fold the property test's three capture checks into the kept performs;
  verify the file and the property test pass.
- [x] 4.3 run_workspaces: one plain worktree run with a subtest per claim it replaces (lineage unenforced, no diff,
  the started update), and one writing run likewise (files, counts, `.troupe` left out, ignored file, nothing
  shared); verify the file passes. The shared-state fold is in the follow-up task.
- [x] 4.4 cli_runs: one status run with subtests, the never-started pair as one, logs JSON and follow JSON as one,
  `status --limit` with a run as a parse-only test, two tests held by unit tests removed; the double Ctrl-C through
  the short-grace launcher (D6), still checking two notices, the end recorded and exit 130; verify the file passes
  and the double Ctrl-C test takes about 5 s. The rendering-only claims (turn limit, audit lines) move to the unit
  render and outcome tests; the notice and cost tests are in the follow-up task.

## 5. The Anthropic runner in process

- [x] 5.1 The in-process harness beside `anthropic_harness.Session` (D7); verify one moved test passes through it.
- [x] 5.2 Move the audit's in-process tests to it, fold the config-dir profile into the environment test, keep the
  process tests D7 lists; verify the file passes.
- [x] 5.3 Planted wrong decision: the runner's masking of what it writes switched off makes an in-process credential
  ending fail; verify it passes.

## 6. Config merges to the fake VCS

- [x] 6.1 Remove the config-merge tests a fake-VCS (`unit/test_config_files.py`) or git-layer test already holds
  with the same claim, naming each keeper (measurements.md); keep the CLI wiring and the index facts on git (12
  tests); verify both files pass. The audit's new S cases (an absent side still troupe's, a config set that doesn't
  write recording nothing, unset removing a modify/delete file, the malformed setting writing nothing) stay on git,
  their claims unchanged.
- [x] 6.2 Planted wrong decision: `flush` marking a file with marking off makes the keepers fail (checked by mutation); verify it
  passes.

## 7. git_state_cache's machines

- [x] 7.1 Fold the four StatsOnly machines into one that draws its layout in `initialize`, 6 examples (D9); verify
  it passes, and that the layouts it draws from are the four (which ones a run draws is hypothesis's choice).

## 8. Integration

- [x] 8.1 With the orchestrator's agreement, run the full check once; verify it passes and record its time and each
  moved file's worker-seconds against the audit's costs in `measurements.md`.

## 9. Measure against #587's targets, then lower the timeouts

Moved here from #587's tasks 4 and 5 (orchestrator, 2026-12-02): #605 lands as "Part of #587", and this change
closes it.

- [x] 9.1 With the orchestrator's agreement, run the full check on the owner's Mac at normal load and record its time
  against the target (under 450 s); read the Windows CI legs' check-step times on the PR against theirs (comfortably
  under 30 min). If either misses after all the moves, send the numbers to the orchestrator before lowering anything.
- [x] 9.2 Bring ci.yml's check-legs timeout down to fit the measured times with headroom, with a comment citing
  #587; verify the workflow still parses (`actionlint` or the guard's workflow check).
- [x] 9.3 Name the new `CHECK_TIMEOUT_SECONDS` value (delivered from troupe-run/infrastructure) for an
  infrastructure follow-up, through the orchestrator.

## Workflow follow-up

- Open the draft PR "Closes #587" with the measurements table; act on Claude's review; archive before merging.
