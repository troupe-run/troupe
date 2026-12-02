# Measurements

Local, this Mac, the touched tests alone (`uv run pytest --durations=0`), against the audit's costs.tsv
(main @ e3b6e7a4, 6 workers). Load at the time is noted; times under load are high.

## 1. The overclaiming Anthropic test

| test | before (audit) | after |
|---|---|---|
| `test_the_credential_is_only_in_authorization_..._however_it_ends[not json]` | 17.2 s, ends `server` after 5 requests | ~3 s, ends `engine` after 1 request |
| the 9 endings together | 37.1 worker-s | 27.5 worker-s (load ~30) |

## 2a. Settling refusals to the no-git Theatre: run_gates and run_changes

Summed setup + call + teardown, `-n 4`, load ~45 (high; the audit's run was quieter).

| file | tests before | before (audit) | tests after | after |
|---|---|---|---|---|
| integration/test_run_gates.py | 28 | 77.9 worker-s | 7 | 22.2 worker-s |
| integration/test_run_changes.py | 26 | 61.7 worker-s | 6 | 10.0 worker-s |
| unit/test_gate_answers_unit.py (new) | - | - | 10 | 1.2 worker-s |
| unit/test_run_settling_unit.py | 28 | - | 39 | 3.8 worker-s |

Where each removed test's claim went:

- run_gates → `unit/test_gate_answers_unit.py`: approve while still conflicting, rehearsed approve, rehearsed reject,
  approve with no cue, approve after troupe kept, accept after reject, another person approves, an agent refused,
  status lists every open cue whatever the limit.
- run_gates → `unit/test_run_settling_unit.py`: accept of a waiting run, for real and rehearsed (now also
  `details.role`); discard of a waiting run was already `test_discard_of_a_run_waiting_at_its_gate_is_refused`.
- run_gates → `unit/test_flow_decider_unit.py`: a run that changed nothing reaches no gate, whoever is first.
- run_gates → its own anchors: default approvers, the kept run's summary and no cue into
  `test_with_the_default_approvers_troupe_keeps_clean_changes_and_raises_no_cue`; the actor's approvers and the one
  batch into `test_an_actors_person_first_gets_a_cue_recorded_in_one_batch_with_the_runs_end`.
- run_gates → `integration/test_run_workspaces.py`: a theatre run records no approvers; the rehearsal's approvers;
  a failed run's changes pending and past no gate.
- run_changes → `unit/test_run_settling_unit.py`: diff of a run elsewhere, a performance's start missing, status
  beside an orphaned cue, the rehearsed conflict (conflict test parametrized), accept of uncaptured changes with the
  capture's error, a diff not in this clone (`artifact.missing`), accept after discard, an interrupted discard ending
  its performance rejected.
- run_changes, already held by a Theatre test with the same claim: a no-change run's diff, a theatre run's diff, a
  conflicting accept (details diff and worktree), a rehearsed accept, accept of a no-change run, a rehearsed discard,
  discard after accept, a worktree that can't be removed after accept.
- run_changes → its accept anchor: the diff byte for byte on HEAD, the accept's lineage, the settled status
  (`test_a_clean_accept_shows_then_writes_the_changes_unstaged_and_records_who_and_when`).
- run_changes → `integration/test_run_workspaces.py`: discarding a run that couldn't start removes its worktree and
  git registration.
- run_changes → troupe-vcs-git `test_git_worktrees.py`: a non-UTF-8 text file keeps its bytes in the captured diff
  (the base64 rendering is the Theatre's `test_diff_shows_a_patch_that_isnt_utf8_as_base64`).

## 2b. The flows refusals and reads at the store layer

`flowmodel.py` is the one-line property's model, shared now; `flowstates.py` builds the flows states with it (this
clone's leases, worktrees and went-on written as perform and approve write them; splits by merging branches' event
files and local leases) and runs commands through the real handlers with git's work stood in for. Summed worker-s,
`-n 4`, load 15-30.

| file | tests before | before (audit) | tests after | after |
|---|---|---|---|---|
| integration/test_flows_settle.py | 46 | 190.1 | 21 | 105.5 |
| unit/test_flows_settle_unit.py (new) | - | - | 21 | 5.1 |
| integration/test_flows_home.py | 18 | 120.9 | 2 | 21.2 |
| unit/test_flows_home_unit.py (new) | - | - | 15 | 6.9 |
| integration/test_flows_races.py | 12 | 73.9 | 11 (6 end to end, 5 store layer) | 38.7 |
| integration/test_flows_reading.py | 12 | 66.3 | 3 | 17.9 |
| unit/test_flows_reading_unit.py (new) | - | - | 9 | 3.5 |

Where each moved claim went (each removed test's keeper):

- flows_settle → `unit/test_flows_settle_unit.py`: naming a run of a stopped flow (both commands, both runs), a flow
  stopped at its first step naming its run, a later step still running, a no-change middle step (accept, discard,
  diff, from the decider's emits), settling a flow waiting at a no-change last step, accepting a rejected flow,
  settling a landed flow again, a forced walk over a settled run, a flow pulled mid flow, an approval pulled from
  another clone, a corrupted went-on, a flow found elsewhere once the claim is held.
- flows_settle, kept by the decider's tests: an undo step isn't walked past
  (`test_an_undo_step_is_never_walked_past`, `test_accepting_a_flow_with_nothing_to_keep_names_only_discard[undid]`);
  answering a flow stopped between steps (`test_answering_a_stopped_flow_with_work_points_to_accept_or_discard`, now
  also asserting "final" isn't in the fix).
- flows_settle, folded into its anchors: config as at the start into the approve anchor (approving by performance,
  after the reviewer is changed to fail); the one-batch discard into the died-making-step-two discard. Narrowed to
  one case per failing method and command: can't-be-built (`accept`+`add_worktree`, `discard`+`apply_in_worktree`),
  carried on then failing (`accept`), died making step two (`discard`).
- flows_settle, kept end to end because approve reads the config recorded at the flow's start, which the model
  doesn't record: Ctrl-C in approve before and after the approval, an approval that failed to record then one
  pulled, a late second approve, an approve cancelled after a reject. A follow-up can record config in the model.
- flows_home → `unit/test_flows_home_unit.py`: outside its home every command refused (5), the settle field
  outside its home, a waiting flow outside its home with no cue, the settled split refusing every settling command
  (4), a later gate waiting beside a reject, an open split answered by neither, a split discard of work let go on.
  "never stops anything else" folded into the real-git split test. The overclaiming "pending after its last step"
  test is renamed to what it builds (`test_a_flow_waiting_at_its_last_step_outside_its_home_is_unfinished_elsewhere`);
  the matrix's "pending after the last step, outside its home" builds the pending case.
- flows_races → the store layer, in the same file: a held lease refusing whatever the runs say, a settle that raced
  approve's start (both commands), a lease locked by an ended holder (one subprocess for an ended pid). `[discard]`
  between steps dropped (the matrix's "driven here"); the finished perform's pid check folded into the between-steps
  test. The claim's wait is injected at 0.2 s where its length isn't the claim; the second approve's test keeps the
  production wait, since it is.
- flows_reading → `unit/test_flows_reading_unit.py`: status of a waiting, failed and completed flow (one
  parametrized test), of a performance and of one step, the status limit, the stranded flow's diff. The no-cue
  approve is the decider's `test_answering_a_failed_step_holding_pending_work_names_the_performance_not_the_run`.
  Logs of each step stays end to end: the model records no log reports.

## 3. The flows matrix at the store layer

| file | tests before | before | tests after | after |
|---|---|---|---|---|
| integration/test_flows_matrix.py | 49 | ~340 (533 on main before D1) | 13 (10 states) | 143.8 |
| unit/test_flows_matrix_unit.py (new) | - | - | 48 (40 states) | 28.9 |

Every state but "one step, in the theatre" (the model draws only worktree runs) is built at the store layer and
checked for its phase, every suggestion followed, the cues answerable, open outside its home, and the settle line
against the decider; three planted wrong decisions (a fix's command refused, the settle line disagreeing, a cue
nobody here can answer) make it fail. End to end, 10 states keep the handlers' rehearsals, the fingerprint, perform's
error exits and one real follow-up: gone on; waiting at a middle step; failed holding work; a step that couldn't
start; pending after the last step; settled, rejected; driven here; outside its home; one real-git split (pending and
gone on then accepted); one step in the theatre. The judge-equals-handler test moved to the store layer and widened
to every command on five states; R5-1 to R5-4 moved to the store layer, and git removing the gone-on holder's
worktree stays end to end.

## 4. Shared performs, and the builders they read

| file | before (audit) | after |
|---|---|---|
| integration/test_flows_perform.py | 135.5 (27 tests) | 57.1 (17 tests, one with 10 subtests) |
| integration/test_flow_one_line_property.py | 130.7 | 80.7 (its 3 capture checks folded into flows_perform) |
| integration/test_run_workspaces.py | 78.1 | 66.0 |
| integration/test_cli_runs.py | 66.1 | 47.3 (the double Ctrl-C 12 s → ~5 s) |
| unit/test_step_builders_unit.py (new) | - | 18 tests, ~0.4 s |

- flows_perform: one three-step perform (`test_a_three_step_flow_performed_once`) with a subtest per test it replaces
  (10). The person-first empty middle, the undo whose third step changes nothing and the conflict whose last step
  has no own diff are each the same git path as a kept case; their difference is a decision, now pure
  (`test_a_step_that_changed_nothing_reaches_no_gate_whoever_is_first`, `gate.reaches_gate` and `gate.cue_changes`
  in `unit/test_step_builders_unit.py`). The property test's model-versus-real capture check runs inside four kept
  performs (`flowmodel.capture_disagrees`), with a planted drift it catches.
- run_workspaces: one plain worktree run read for its start, lineage, no-diff state and started update.
- cli_runs: one run read for status as text and JSON (4 subtests); the never-started run's two tests as one; logs
  JSON and follow JSON as one; `status <run> --limit` refused before any run is read. Removed as held by unit tests
  with the same claim: logs of a context event (`test_cli_render.py::test_a_context_line_names_kind_and_by_with_each_count_it_carries`),
  following a run's notices (`test_cli_queries_unit.py::test_followed_entries_are_shown_as_they_come_and_not_again`).
  The double Ctrl-C test starts troupe with a 3 s cancel grace (`cli_runs_shared.with_cancel_grace`), which refuses to
  start if the limits were read before the grace was set.
- The writing-run fold and cli_runs' rendering-only moves came after, in section 4b.

## 5. The Anthropic runner in process

| file | before (audit) | after |
|---|---|---|
| integration/test_anthropic_runner.py | 85.1 (39 tests) | 23.4 (39 tests) |

`InProcessSession` (beside `Session` in `anthropic_harness.py`) runs `Runner` on a thread over pipes, with the same
messages. In process now: init first, 8 of the 9 credential endings, no credential, the 401 and non-UTF-8 bodies, the
transcript with and without the capability, cancel between calls, shutdown after the result, a second initialize,
and the three lone-surrogate tests. Still processes: the handshake, one whole run, the refusals, the `success`
ending under `ANTHROPIC_LOG=debug`, the library's environment (the `ANTHROPIC_CONFIG_DIR` profile folded in), cancel
and end of input with a request in flight, and the import check. A planted check: with the runner's masking switched
off, an in-process credential ending fails.

## 6. Config merges: the decisions at the fake VCS, the wiring on git

| file | before (audit) | after |
|---|---|---|
| integration/test_cli_config_merges.py | 67.2 (23 tests) | 38.4 (12 tests) |

Removed, each held by a test with the same claim at the fake-VCS or the git layer:

- a resolution started by hand kept under the notice's hash → `unit/test_config_files.py`'s
  `test_a_conflicted_file_from_troupes_versions_is_written_from_the_merged_config_and_kept[half-resolved-by-hand]` and
  `test_flushing_a_merged_file_reports_config_merge_rewritten_with_its_kept_hash`;
- a clean merge edited after git made it → `test_a_clean_merge_edited_after_git_made_it_is_refused_as_a_hand_edit`;
- a clean merge older than HEAD → troupe-vcs-git's
  `test_a_single_parent_head_with_no_merge_in_progress_reports_none` and the sweep's hand-edit tests;
- a rehearsed sync of a merged file → `test_a_rehearsed_flush_of_a_merged_file_names_it_and_its_reason_and_writes_nothing`;
- markers without git → `integration/test_config_files_integration.py`'s
  `test_conflict_markers_typed_by_hand_outside_any_merge_are_refused_and_left_alone`;
- marking off (the default) for two conflicted files, a committed clean merge and a forced sync →
  `test_with_marking_off_nothing_is_marked_and_the_notice_says_why[setting]`, `test_a_clean_merge_is_never_marked`,
  `test_a_file_forced_past_a_side_troupe_didnt_write_is_never_marked`; the default's wiring stays in the canonical
  `test_sync_writes_a_conflicted_file_from_the_merged_config_keeps_it_and_leaves_git_unmerged`;
- marking on, forced past a person's side → `test_a_file_forced_past_a_side_troupe_didnt_write_is_never_marked`;
- an unmerged file already what config writes → `test_an_unmerged_file_already_what_config_writes_is_left_unmarked`;
- a rehearsed sync with marking on → `test_a_rehearsal_marks_nothing_and_says_it_would_mark`.

Kept on git: the canonical sync, the marking sync and its commit, config set over a clean merge and over a conflict
(the found bug), perform refusing, the no-merge index, only the config file staged, the policy's wiring, a config set
that doesn't write the file, the modify/delete written and removed, and the malformed setting. Mutation check: with
flush ignoring marking off, the marking-off keepers fail (2 of them).

## 7. git_state_cache: one StatsOnly machine

| file | before (audit) | after |
|---|---|---|
| packages/troupe-vcs-git/tests/integration/test_git_state_cache.py | 157.0 | 127.2 |

The four StatsOnly machines are one, `TestMovesStatsOnly`, whose first rule draws a layout (ref storage x reflogs)
per example, with 6 examples (16 before, 4 per layout). The shipped-configuration machine keeps its one layout.

## 4b. The two cheap follow-on moves (orchestrator, 2026-12-02)

- run_workspaces: one writing worktree run (`test_a_writing_worktree_run_performed_once`) read for its files, its
  diff by reference and counts, the `.troupe` write left out and counted, the ignored file kept, and no shared change:
  66.0 → 54.8 worker-s.
- cli_runs: the render-only claims to the unit render tests. Removed, each held by: the turn limit's problem and fix
  → `unit/test_run_outcome.py::test_a_turn_limit_says_why_and_how_to_raise_it` (new) and the result line →
  `test_cli_render.py::test_a_result_line_without_not_retried_names_only_its_reason`; a timed-out run's added file and
  a failed run's all-declared line → `unit/test_cli_render_summary.py::test_one_change_outside_the_declaration_is_named`
  (now `added` and `modified`) and its all-declared summary; the theatre note →
  `test_changes_outside_the_declaration_in_the_theatre_say_anyone_may_have_made_them`; a cancelled run's logs footer
  → `test_cli_queries_unit.py::test_logs_names_a_renamed_actor_and_the_audit`. Recording those audits is
  `test_perform_failed_audit.py`'s. The notice tests (fell silent, the list's counts, the retry's order) and the
  estimated cost stay: they need the store layer, listed in the follow-up issue.

The rest of the audit's moves are in the follow-up task "Finish the test-layer moves from #587's audit".

## 9. Against #587's targets

**Local (task 9.1):** the full check (`uv run scripts/check.py`) on 504e0ea1, main with #608 (plugins looked up once
per process) and every move above, 6 workers, 9192 tests: **tests step 441.3 s**, all gates passed. Load 12.5 at the
start, 20-22 during it (other sessions on the machine). Target: under 450 s. When #587 started, ~760 s.

The guard's full check on be2534c4 (the commit after): tests 420.4 s.

**CI (task 9.1):** run 46893767299 on be2534c4, the pull request marked ready. Tests step (`tests passed in`), and
the whole job:

| leg | tests | job |
|---|---|---|
| windows-latest, 3.14 | 1486 s (24.8 min) | 26.5 min |
| windows-latest, 3.15 | 1279 s (21.3 min) | 23.2 min |
| ubuntu-latest, 3.14 | 322 s | 6.1 min |
| ubuntu-latest, 3.15 | 451 s | 8.4 min |
| macos-latest, 3.15 | 886 s | 16.0 min |

Before #587 the Windows jobs took 42-44 min. Target: comfortably under 30 min. macos-latest 3.14 was never given a
runner (GitHub's capacity message), and was re-run.

**Timeouts (tasks 9.2, 9.3; owner, 2026-12-03):** ci.yml's check-legs `timeout-minutes` 45 → 30, with the numbers in
its comment. The guard's `CHECK_TIMEOUT_SECONDS` (900 s since troupe-run/infrastructure#445) → 600 s, an
infrastructure follow-up the orchestrator files.

