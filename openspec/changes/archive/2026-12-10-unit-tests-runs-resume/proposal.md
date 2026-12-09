# Proposal

## Why

#694: `troupe.core.runs.resume` scored 0% in the nightly mutation run, under the 60% threshold. 524 mutants were
reached by no test in the test process. Its tests (`tests/integration/test_flows_resume.py`, `..._question*.py`,
`..._mid_step_*.py`) run it against a git theatre, and the mutation run uses only the unit tests
(contributing/quality-gates.md). So every line of `resume` and `carry_on_paused`, which `troupe answer` shares, reads
as untested, and a later change could break it with only the slow integration tests to notice. #724 (#653, runner
resume) has just added the re-entry branch to it.

## What Changes

- **A unit-level harness for paused flows** (design D1): a theatre with the files version control, opened by name as
  troupe opens git, where a flow of tool steps (`wait`, `ask`) is performed in process and then resumed or answered,
  at a clock the test moves. A tool step needs no runner, so nothing leaves the process.
- **Unit tests through `resume` and `answer`** (design D2): refused before it's due, carried on when due and with
  `--now` and a reason, a second pause, the last step ending the performance, a rehearsal with and without steps
  after it, a Ctrl-C before the batch, the claim held by another command, a question's limit failing the step and
  taking the recommendation as troupe, each checked by what's recorded and what's returned.
- **Unit tests on the helpers** (design D3): `_claim`, `_identity`, `_base_of`, `_built_on_by`, `_commands`,
  `_reentering` and `_nothing_after`, where the flows above don't show their result.
- **The re-entry branch** (design D4): an actor's run paused mid-step, recorded from a real perform's record kept as a
  fixture, resumed: refused when it can't carry on, rehearsed, and recorded, with the driver it hands to replaced by
  one that records its call, since the real one starts a runner process. An integration test records the fixture
  again for real and fails when it differs.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

(none: tests only, no behaviour changes; `skip_specs: true`)

## Impact

- `packages/troupe/tests/`: a new helper `resumetesting.py`, and new unit test files `test_resume_unit.py` (resume),
  `test_resume_answer_unit.py` (answer and a question's limit), `test_resume_mid_step_unit.py` (re-entry) and
  `test_resume_helpers_unit.py` (the helpers); the fixture `fixtures/mid-step-paused.json` and
  `integration/test_resume_mid_step_fixture.py`, which keeps it true.
- No source, protocol, schema, error-code or spec change.
