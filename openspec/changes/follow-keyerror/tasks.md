## 1. The failing test first

- [ ] 1.1 In `packages/troupe-store-text/tests/unit/test_shared_theatre.py`, add a test where another store records
  an event each time the reader reads the order log without holding the write lock, a bounded number of times.
  The reader's reads succeed and give only events it can give, and a last read gives every event in order, the
  same as a store opened afterwards. Run it on main's code and record that it fails with the issue's `KeyError`.

## 2. The fix

- [ ] 2.1 `TextStore.ensure_ordered()`: return the order as checked when nothing is pending, and the order read
  under the write lock when it ordered events (design D1). Run 1.1's test and the store's suites.

## 3. Checks

- [ ] 3.1 Run `test_logs_follow_a_flow_from_another_process_step_by_step_to_its_end` repeatedly, and the full
  `uv run scripts/check.py`.
