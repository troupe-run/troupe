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
