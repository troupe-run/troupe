# Tasks

## 1. Direct unit tests (design D1)

- [x] 1.1 scratch: `refuse_scratch_in_theatre`, `make_scratch` with a root, `remove_scratch`'s notice,
  `is_scratch`'s `..` and relative cases, `remove_recorded_scratch`'s notice path and problem. Verify: the file
  passes, and each scratch survivor applied by hand fails it.
- [x] 1.2 outcome's transcript-limit and run-timeout fixes; reentry's fix for a run with no recorded limits. Verify:
  the tests pass, and each survivor applied by hand fails them.

## 2. Through the files theatre (design D2, D4)

- [x] 2.1 `prepare`, `_ready` (fresh and carried) and `perform`'s `--timeout`. Verify: the file passes, and each
  perform survivor applied by hand fails it.
- [x] 2.2 `remaining`'s `--timeout`, and the `_Recorder`'s limits and recorded timeout. Verify: the tests pass, and
  each carry_on and recording survivor applied by hand fails them.

## 3. plan (design D3)

- [x] 3.1 A flow's step's layers and `_from_config`'s default refusal. Verify: the tests pass, and each plan
  survivor applied by hand fails them.

## 4. host (design D5, D6, D7)

- [x] 4.1 `not_started`'s and a never-started run's limits. Verify: the tests pass, and both survivors applied by
  hand fail them.
- [x] 4.2 A pragma with its reason on each line of the rest of host's survivors, and on any equivalent mutant.
  Verify: each mutant applied by hand fails the integration test its pragma names; the results are listed below.

### Results of 4.2

Each mutant was applied in a throwaway clone of the branch, the named test run, and the source restored. "Hangs"
means the test never ended and was stopped after 180s, which fails it.

| host.py line | Mutants | Fails for it, in `tests/integration/test_run_host.py` |
|---|---|---|
| `_Run(...)` `store` | `_run_actor` 6 | `test_an_oversized_event_is_kept_whole_out_of_line_and_the_run_carries_on` |
| `_Run(...)` `effect` | `_run_actor` 7 | none: equivalent, `_Run` never reads `effect` (design D7) |
| `_Run(...)` `on_event` | `_run_actor` 9 | `test_the_caller_receives_each_event_as_it_arrives` |
| `_Run(...)` `on_announce` | `_run_actor` 10 | `test_a_quiet_runner_is_announced_as_silent` |
| `_Run(...)` `on_message` | `_run_actor` 11 | `test_every_message_the_host_sends_in_a_full_run_validates` |
| `_Run(...)` `cancel` | `_run_actor` 12 | `test_a_run_cancelled_by_its_caller_is_cancelled` (hangs) |
| `line_limit=` | `_supervised` 15 | `test_a_message_over_the_maximum_size_is_a_violation_naming_the_limit` |
| `_StderrSink(...)` | `_supervised` 57 to 61 | `test_standard_error_is_stored_and_kept_to_its_first_and_last_halves` |
| `wait_for(_start(run), ...)` | `_supervised` 65 to 70 | `test_a_runner_that_never_answers_the_handshake_could_not_start` (65 and 67 hang) |
| the start-timeout error | `_supervised` 75 to 100 | `test_a_start_timeout_an_actor_set_names_the_actors_field_in_its_fix`; 86 to 88 only by the new `test_a_start_timeout_says_how_long_it_waited_and_to_check_the_runner_reads_its_input` |
| `wait_for(stderr_task, ...)` | `_supervised` 111 to 114 | the new `test_standard_error_held_open_after_the_runner_exits_is_read_for_its_cancel_grace_only`, with the fake runner's new `stderr-held-open` mode |

`_run_actor` 2 and `not_started` 2 fail the unit tests of 4.1. Two message literals in the start-timeout error are
split into adjacent literals so each line with a pragma fits the line length; their values are unchanged.

A survivor exposed a real bug, outside this change: `perform --timeout` isn't recorded when a flow's first step is a
tool (#761). The tests here check perform's start as it's handed to the first step, and `remaining` from a
performance recorded with a timeout, so they hold before and after #761's fix.

## 5. Checking it (design D8)

- [x] 5.1 With the slot, a local mutation run of perform, plan, carry_on, reentry, recording and outcome, one
  module at a time, unit tests only. Verify: none of the listed survivors survives. Result: none does, and no
  survivor in the functions run is on a line run limits' feature commit (688213dc) changed:

  | Module | Functions run | Killed | Survived (all on older lines) |
  |---|---|---|---|
  | `runs/perform` | `_ready`, `perform`, `prepare` | 262 (and 16 timed out) | 56 |
  | `runs/plan` | `_from_config`, `plan_steps` | 201 | 180 |
  | `runs/carry_on` | `remaining` | 63 | 7 |
  | `runs/reentry` | `cannot_carry_on` | 87 | 10 |
  | `runs/recording` | `_Recorder.__init__`, `_Recorder._start` | 92 | 28 |
  | `runners/outcome` | `derive_outcome` | 124 | 22 |

  No local run of host or scratch (owner's rule): their survivors were applied by hand, as 1.1 and 4.2 say.
- [x] 5.2 With the slot, `uv run scripts/check.py` passes (the commit's hook runs it). Result: it passed on
  6f07b8d6 (12699 passed, 21 skipped).

## Workflow follow-up

- Archive on the branch before merging. The PR says "Closes #762" (this half's sub-issue) and "Part of #760";
  the coordinator closes #760 once both halves are in.
