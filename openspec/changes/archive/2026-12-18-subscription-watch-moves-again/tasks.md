## 1. The failing tests first

- [x] 1.1 In `packages/troupe-store-text/tests/unit/`, add tests with a stand-in watcher (design D3) that make the
  events directory while the store arms its watch on the parent: once as the subscription starts, once as it moves
  from the theatre to `.troupe/`; and that make `.troupe/` as the theatre's first watch is armed. Each requires the
  subscription to end up waiting on a watch of the events directory, an event another store records to reach the
  listener on that watch's report, and no `events.subscription-polling` notice. Run them on main's code and record
  that they fail. On main's `_watch_nearest` (6b2a5530) all three failed at once, each saying the subscription
  stayed on an ancestor (`.troupe/` for the first two, the theatre for the third).

## 2. The fix

- [x] 2.1 `TextStore._watch_nearest`: after arming a watch on an ancestor, look again and start over while a nearer
  directory exists (design D1). Run 1.1's tests and the text store's and event subscription suites. 1.1's tests
  pass; the text store's suites and `packages/troupe/tests/integration/test_event_subscription.py`: 197 passed.

## 3. Checks

- [x] 3.1 Run 1.1's tests repeatedly with `scripts/flake_hunt.py` under `--load 2` (with the slot), and the full
  `uv run scripts/check.py`. The hunt: 4 workers, 100 rounds, 0 failed. The full check: all gates passed (13523
  tests passed, 22 skipped).
