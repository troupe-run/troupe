# Tasks

## 1. Reproduce (#742)

- [x] 1.1 Before the fix, show both tests fail on `main` when the machine's local time is just before midnight (a `TZ` such as `ZZZ+07:48` chosen so local time is about 23:55), with the line showing the date

## 2. Pin the clock

- [x] 2.1 In `packages/troupe/tests/cli_runs_shared.py`, add `pin_clock(monkeypatch, at)`, pinning the command line's session clock and the reader's clock to `at` (design D1)
- [x] 2.2 In `test_mid_step_pause.py`, pin `NOW` (2026-12-11 06:00 UTC) in the perform test and assert the exact line, `waiting until 06:15.` (design D1)
- [x] 2.3 In `test_mid_step_resume.py`, pin `NOW` in the status test, check the cue's `until` is `NOW` plus 15 minutes, and expect `waiting until 06:15` (design D1)
- [x] 2.4 Add `test_a_mid_step_wait_ending_after_midnight_is_shown_with_its_date`, pinned at 23:50 UTC, expecting `waiting until 2026-12-12 00:05.` (design D2)
- [x] 2.5 Verify both files pass under `TZ` = `UTC`, `Australia/Sydney`, `Pacific/Honolulu`, `Pacific/Kiritimati`, `Etc/GMT+12`, and the just-before-midnight `TZ` from 1.1
- [x] 2.6 Verify the tests still catch the behaviour: in a scratch edit, make `when_text` always show the date (then never), see the affected tests fail, then revert

## 3. Check

- [x] 3.1 `uv run scripts/check.py` passes (with the full-check slot)
