# Tasks

## 1. troupe.core.runs.inputs (#715)

- [x] 1.1 Add unit tests for `parse`, `refuse_for_actor`, `refused`, `machine_recording`, `read` and `data` (design
  D1, D2). Verify they pass and the kinds detector passes them; commit. 29 tests (`test_runs_inputs_unit.py`),
  kinds: unit
- [x] 1.2 With the local mutation slot granted, run mutmut on the unit tests, scoped to `troupe.core.runs.inputs`
  (design D5). Verify it scores over 60%; kill what's worth killing; record the score and the survivors left, with
  why. Measured 2026-12-09 (mutmut 3.8.1, 2 children, the memory cap nulled in the clone only): 157 of 162 caught
  (96.9%); with the tests of a datetime read in the recording's zone and an actor's inputs ordered by name as text,
  160 of 162 (98.8%). The 2 left are equivalent: `_kind`'s `"aeiou"` mutated to `"XXaeiouXX"` (no type's name
  starts with X), and `values.parse`'s `field=None` (the field only words `values`' own message, which `parse`
  replaces with its own from `problem` and `valid`)

## 2. troupe.core.runs.rehearsals (#716)

- [x] 2.1 Add unit tests for `rehearsed` over real plans and a minimal `_Prepared` stand-in (design D3): an actor's
  run, a flow's steps, each step's direction, a tool step's inputs and references, the worktree base, runtime and
  approvers, and the refused actor-with-a-tool-step. Verify they pass and the kinds detector passes them; commit.
  18 tests (`test_runs_rehearsals_unit.py`), kinds: unit
- [x] 2.2 With the slot granted, run mutmut on the unit tests, scoped to `troupe.core.runs.rehearsals`. Verify it
  scores over 60%; record the score and survivors. Measured 2026-12-09 (mutmut 3.8.1, 2 children, the memory cap
  nulled in the clone only): 119 of 122 caught (97.5%); with the test of a flow's worktree step showing the base,
  120 of 122 (98.4%). The 2 left are equivalent: `"utf-8"` mutated to `"UTF-8"` (the same codec), and
  `direction_for`'s earlier steps `[]` mutated to `None` (it only tests them for truth, and both are false)

## 3. Checks

- [x] 3.1 `uv run scripts/check.py` passes before each commit
- [x] 3.2 Record each module's score and the survivors left, with why each is equivalent or out of reach, here and
  in the PR. `troupe.core.runs.inputs` 98.8%, `troupe.core.runs.rehearsals` 98.4% (tasks 1.2, 2.2)

## Workflow follow-up

- Draft PR closing #715 and #716, with the scores and survivors in its body; act on the review; archive on the
  branch before merge.
