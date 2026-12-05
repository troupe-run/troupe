# Tasks

## 1. The regression case first (design D2)

- [x] 1.1 In `test_quiet_servers_pytest_runs.py`, parametrize the without-plugin reset test over the plain case and
  one whose child `conftest.py` makes `traceback.print_exc` sleep 1 s first.
- [x] 1.2 Run it against the old example, and record that the slowed case fails with socketserver's header and no
  traceback, as #680's CI run did.

## 2. The fix (design D1)

- [x] 2.1 In the reset example, record the handler's thread in `handle()`, and after `reset` is set, join it within
  `READ_WITHIN` and assert it finished.
- [x] 2.2 Run the whole file: every test passes, the slowed case included.

## 3. Check

- [x] 3.1 Run the file's reset tests under `scripts/flake_hunt.py` (load agreed with the orchestrator), and record the
  result in the PR.
- [ ] 3.2 Full `uv run scripts/check.py` in a slot agreed with the orchestrator, with the log saved to a scratch file.

## Workflow follow-up

- Draft PR closing #680, act on Claude's review, mark ready, archive on the branch, hand to the owner to queue.
