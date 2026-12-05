# Tasks

## 1. The regression test first (design D2)

- [x] 1.1 In `test_run_host.py`, add the stalled runner (the scripted runner through `runpy`, `Path.write_bytes`
  sleeping 3.5 s first). Parametrize the cancelled-run and timed-out-run audit tests over the plain and the stalled
  runner.
- [x] 1.2 Run both with `FAST` unchanged (grace 2.0 s), and record that the stalled cases fail with an empty audit, as
  #662's CI run did.

## 2. The fix (design D1)

- [x] 2.1 `run_host_shared.FAST`: `cancel_grace=30.0`, with a docstring that says why, and that a test checking the
  kill sets its own grace.
- [x] 2.2 Run `test_run_host.py` and `test_run_host_unit.py`: every test passes, the stalled cases included, and no
  test is slower apart from the stalled cases' 3.5 s.

## 3. Check

- [x] 3.1 Full `uv run scripts/check.py` in a slot agreed with the orchestrator, with the log saved to a scratch file.
- [x] 3.2 Run the affected tests under `scripts/flake_hunt.py` (load agreed with the orchestrator), and record the
  result in the PR.

## Workflow follow-up

- Draft PR closing #662, act on Claude's review, mark ready, archive on the branch, hand to the owner to queue.
