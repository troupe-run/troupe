# Tasks

## 1. troupe.core.init (#548)

- [x] 1.1 Add unit tests for `init` over a `files` theatre (design D1, D2): a bare theatre and an audition,
  rehearsed and not; each refusal before anything is made; the files, actor, entries and steps; the local-stage
  step and the runner's extra; the warm-up's notice and notices; the `.troupe/` removed or kept when recording
  fails; and `methods()`. Verify they pass and the kinds detector passes them; commit. 26 tests
  (`test_init_command_unit.py`), kinds: unit; 27 after task 1.2
- [x] 1.2 With the local mutation slot granted, run mutmut on the unit tests, scoped to `troupe.core.init` (design
  D5). Verify it scores over 60%; kill what's worth killing; record the score and the survivors left, with why.
  Measured 2026-11-29 (mutmut 3.8.1, 1 child, the memory cap nulled in the clone only): 180 of 186 caught
  (96.8%); with the tests of a bare theatre needing nobody identified, the send passed to recording, and the
  handler's send, 183 of 186 (98.4%). The 3 left are `rmtree`'s `ignore_errors=True` mutated to `None`, `False`
  or left out: they differ only when removing the half-made `.troupe/` fails, which no in-process test can make
  happen portably

## 2. troupe.platform.locks (#551)

- [x] 2.1 Add unit tests for `hold`'s wait with a stand-in lock attempt and clock (design D3), and one real
  contention. Verify they pass and the kinds detector passes them; commit. 20 tests
  (`test_platform_locks_wait_unit.py`), kinds: unit
- [x] 2.2 With the slot granted, run mutmut on the unit tests, scoped to `troupe.platform.locks`. Verify it scores
  over 60%; record the score and survivors. Measured 2026-11-29 (mutmut 3.8.1, 1 child, the memory cap nulled in
  the clone only): 44 of 45 caught (97.8%). The one left, `announced = None` for `False`, is equivalent: `not
  None` is `True`, as `not False` is

## 3. troupe.core.config.commands (#547)

- [x] 3.1 Add unit tests for each command over a `files` theatre (design D1): results, rehearsals, the waiting
  notice, `--resolved` and its refusal, drop refused, kept and done, keep, and `methods()`. Verify they pass; commit.
  57 tests (`test_config_commands_unit.py`, `test_config_commands_drop_unit.py`, sharing
  `config_commands_shared.py`), kinds: unit; after task 3.2, 63 test functions, 74 tests with their
  parametrized cases
- [x] 3.2 With the slot granted, run mutmut on the unit tests, scoped to `troupe.core.config.commands`. Verify it
  scores over 60%; record the score and survivors. Measured 2026-11-29 (mutmut 3.8.1, 2 children at load under
  10, the memory cap nulled in the clone only): 545 of 587 caught (92.8%); with the tests of each command's send
  (a wait announced through it), its marking, the store's and the file notices, the conflicts config get shows,
  and the keep record a drop leaves, 582 of 587 (99.1%). The 5 left: `_in_stream`'s default for a record with no
  change id (3 mutants), which no config event is; and a conflict's `rule` left out or `None` (2), which only a
  conflict over a config rule has, not the conflicting values the test makes

## 4. Checks

- [x] 4.1 `uv run scripts/check.py` passes before each commit
- [x] 4.2 Record each module's score and the survivors left, with why each is equivalent or out of reach, here and
  in the PR. `troupe.core.init` 98.4%, `troupe.platform.locks` 97.8%, `troupe.core.config.commands` 99.1%
  (tasks 1.2, 2.2, 3.2)

## Workflow follow-up

- Draft PR closing #548, #551 and #547, with the scores and survivors in its body; act on the review; CI's
  mutation-pr judges; archive on the branch before merge.
