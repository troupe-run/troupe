## 1. The failing tests first

- [x] 1.1 In `packages/troupe/tests/unit/test_config_merge_rename_references.py` (the history helpers moved to
  `tests/config_merge_histories_shared.py`, so the renames file stays under the size gate's warning), add tests, each
  run with the lines both ways round and in every arrival order: a flow naming an actor another line renamed (and
  renamed again); a flow named as another line renames an actor to; an actor naming a role another line renamed,
  through a stand-in rule (no rule on main names a role yet). Run them on main's `merge.py` and record that they
  fail. On main's `merge.py` (3be7ad56) all four failed: each found no conflict.
- [x] 1.2 Add the tests that must keep merging cleanly or as before: a removal against a reference still conflicts;
  a flow naming the new name its own line made; a rename with a change elsewhere; a rename that carried a flow, with a
  change to the flow on the other line; the other line breaking the renamed actor alone, by a value or through a rule
  whose `related` lies inside the actor; a rename before the split; a name the rename passed through that another
  entity holds now, after the rename's entity moved on or was removed; a rename left out by a name conflict, with its
  own line naming its new name.
  Run them on main's and the fixed `merge.py`; they pass on both. They did (the history-order test, added with D2,
  needs a conflict to list, so it runs on the fixed code only).

## 2. The fix

- [x] 2.1 `merge._moves` and `merge._invalid` (design D1, D2). Run 1.1's and 1.2's tests, and mutate each guard by
  hand to check a test fails for each. The 41 tests of the two files pass. Each mutant failed at least one: the
  common-history check dropped; `related` inside the problem's own entity kept; the vacancy check or the shown-name
  check always true, or either never; the presence check dropped; the history order. Dropping "not hidden" failed none
  at first; a test added after review reaches it (design, Risks) and fails without it. The pull request's mutation
  report (at 85252b04) left 5 survivors in `_moves`: a move's index (twice), which nothing reads, and a slice of the
  rename's source, always two long: equivalent; and two `continue`s turned to `break`, which weren't: a rename after a
  settle in the history, or after another entry in its change, was missed. Two tests now fail for those two on
  85252b04's code. Moves became `(event, path)` pairs read straight from `changes`, which removed all five, and each
  index the new code reads was mutated by hand: a test fails for each.

## 3. Checks

- [x] 3.1 The merge suites (`tests/unit -k "merge or rename or config_mv or moves"`) and the full
  `uv run scripts/check.py` (with the slot) pass. The merge suites: 165 passed. The full check, on the commit: all
  gates passed (13636 tests passed, 22 skipped).
