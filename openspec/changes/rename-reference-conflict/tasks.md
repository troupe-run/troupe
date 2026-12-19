## 1. The failing tests first

- [ ] 1.1 In `packages/troupe/tests/unit/test_config_merge_renames.py`, add tests, each run with the lines both ways
  round and in every arrival order: a flow naming an actor another line renamed (and renamed again); a flow named as
  another line renames an actor to; an actor naming a role another line renamed, through a stand-in rule (no rule on
  main names a role yet). Run them on main's `merge.py` and record that they fail.
- [ ] 1.2 Add the tests that must keep merging cleanly or as before: a removal against a reference still conflicts;
  a flow naming the new name its own line made; a rename with a change elsewhere; a rename that carried a flow, with a
  change to the flow on the other line; the other line breaking the renamed actor alone; a rename before the split.
  Run them on main's and the fixed `merge.py`; they pass on both.

## 2. The fix

- [ ] 2.1 `merge._moves` and `merge._invalid` (design D1, D2). Run 1.1's and 1.2's tests, and mutate each guard by
  hand (`related` widened to `spans`, the common-history check dropped, either name dropped, the order) to check a
  test fails for each.

## 3. Checks

- [ ] 3.1 The merge suites (`tests/unit -k "merge or rename or config_mv or moves"`) and the full
  `uv run scripts/check.py` (with the slot) pass.
