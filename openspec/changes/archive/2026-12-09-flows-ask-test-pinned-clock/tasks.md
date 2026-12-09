# Tasks

## 1. Reproduce (#731)

- [x] 1.1 Before the fix, show both tests pass under `TZ=UTC` and `TZ=Pacific/Kiritimati` (a date ahead of UTC), and fail with the issue's error when a scratch pytest plugin moves `troupe.core.client.session.utc_now` one day ahead after collection (design D1)

## 2. Pin the clock

- [x] 2.1 In `packages/troupe/tests/integration/test_flows_ask.py`, add a fixture that patches `troupe.core.client.session.utc_now` to return `NOW`, use it in the two stale-recommendation tests, set `TODAY = NOW.date()` with a docstring saying so, and ask at `NOW + 1 day` (design D2)
- [x] 2.2 Verify the file passes under `TZ` = `UTC`, `Australia/Sydney`, `Pacific/Honolulu`, `Pacific/Kiritimati` and `Etc/GMT+12`, and with the scratch midnight plugin from 1.1
- [x] 2.3 Verify the tests still catch the behaviour: in a scratch edit, make the recommendation `NOW + 1 day` (still fits when asked) and see both fail, then revert

## 3. Check

- [x] 3.1 `uv run scripts/check.py` passes (with the full-check slot)
