# Tasks

## 1. The harness (design D1)

- [x] 1.1 Add `tests/resumetesting.py`: a files theatre with tool flows performed in process, a settable clock and
  zone, `resume` and `answer` called as the client protocol calls them, and each stream's events read back. Verify: a
  first test through it passes and reaches nothing outside the process (the kinds plugin passes it as a unit test).

## 2. Through resume and answer (design D2)

- [x] 2.1 In `tests/unit/test_resume_unit.py`: refused before due records nothing; due, and `--now` with a reason,
  record `Run.Resumed` and `Run.Ended` with who, why and the tool's output, and drive the next step; a second pause;
  the last step ends the performance; the result's run, performance and landing; what the driver is handed. Verify:
  the file passes.
- [x] 2.2 In the same file, rehearsals with steps after and with none after; a Ctrl-C before the batch records nothing
  and returns the run still waiting; a claim held by another command is refused as running; a resume decided again
  under the claim is refused for what came first. Verify: the file passes.
- [x] 2.3 In `tests/unit/test_resume_answer_unit.py`, through `answer` and resume: who answers is recorded; after the
  deadline a limit taking the recommendation is recorded with troupe's lineage, and one failing the step sends its
  notice and ends the performance with nothing after; each rehearsed records nothing. Verify: the file passes.

## 3. Helpers (design D3)

- [x] 3.1 In `tests/unit/test_resume_helpers_unit.py`: `_claim`, `_identity`, `_base_of`, `_built_on`,
  `_built_on_by` and `_reentering`. Verify: the file passes.

## 4. Re-entry (design D4)

- [x] 4.1 Record a real perform's mid-step pause (the scripted runner's writer calling wait at step 2) as
  `tests/fixtures/mid-step-paused.json`, normalised, and add `tests/integration/test_resume_mid_step_fixture.py`,
  which records it again for real and fails when it differs. Verify: the integration test passes twice running.
- [x] 4.2 In `tests/unit/test_resume_mid_step_unit.py`, writer's run recorded from that fixture: resume refused when
  its conversation, worktree or baseline tree is gone, a rehearsal re-planning the step at the run's own base, and a
  resume recording only `Run.Resumed` and handing the driver its arguments and a `reenter` with the tool's output.
  Verify: the file passes.

## 5. Checking it (design D5)

- [x] 5.1 With the orchestrator's slot, a local mutation run of `troupe.core.runs.resume` with the unit tests only.
  Verify: the score is at least 60%; each remaining survivor is answered or named in design D5 as equivalent or
  out of reach. Result: 89.1% (542 of 608).
- [x] 5.2 With the slot, `uv run scripts/check.py` passes (the commit's hook ran it).

## Workflow follow-up

- Archive on the branch before merging; after the merge, check #694 closed and its card says Done.
