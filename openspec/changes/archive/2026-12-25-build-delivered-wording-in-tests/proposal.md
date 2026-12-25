# Proposal

## Why

#940 (part of troupe-run/infrastructure#658): eight of troupe's test files copy sentences the guard delivers, so
infrastructure can't reword a message without failing troupe's delivery preview (infrastructure#656 had to revert
one). infrastructure's `delivered-wording` change (#673, delivered to troupe as abb58df2) exports the functions and
constants that build each sentence, and its `delivered-wording` rule warns about five of these files. This change
makes troupe's tests build that wording from the delivered scripts, as infrastructure's `docs/delivery-preview.md`,
"Testing a delivered script in a target", says.

## What Changes

Tests only. Each one still checks which case was hit and which of troupe's values appear; only the delivered sentence
around them is built rather than typed.

- `scripts/tests/unit/test_capacity_legs.py`: the retyped `CAPACITY` literal goes. The pull request and merge group
  cases expect `runner_capacity.leg_line(<the lost leg's name>, runner_capacity.next_step(Leg(...), now)) + "\n"`,
  and still check the leg's name and #608 appear, the `rerun-failed-jobs` POST and the `pr comment 608` write.
- `scripts/tests/unit/test_check_result.py`: the reasons expect `runner_capacity.result_problem("the legs'", legs)`,
  in place of typed sentences and the negative `"known to report" not in` pin.
- `scripts/tests/integration/test_check_result_integration.py`: the output starts `"check: failed, "` followed by
  `result_problem("the legs'", "abandoned")`, and `runner_capacity.NO_RUNNER` replaces the typed marker.
- `scripts/tests/integration/test_check_activation.py`: `guard.HOOKS_PATH` replaces `".githooks"`, and the notice
  holds `guard.hooks_activated(<core.hooksPath before>)`.
- `scripts/tests/integration/test_size_limits_integration.py`: the problem is
  `quality_gates.size_problem("contributing/releasing.md", BEFORE, AFTER, 49152, False)`; 49,152 is troupe's own
  limit.
- `scripts/tests/unit/test_check_scope.py`: the message holds the text of the `CheckPathsError` that
  `guard.check_paths(<the same bad declaration>)` raises.
- `scripts/tests/integration/test_guard_pytest_workers.py`: each expected `guard:` line is
  `guard_pytest.report_text(guard.tag_violations(guard.TestReads(<nodeid>, <tags>, <reads>),
  guard.check_paths(<the declaration>)))`, matched exactly.
- `scripts/tests/unit/test_openspec_pinned.py`: the validated, failing and unreadable-report cases run
  `guard.openspec_strict(root, scope, run=<the test's runner>, notes=notes)` with the same inputs and expect its notes
  and `decision.text()` in the output; the failing case also asserts `decision.rule == guard.OPENSPEC_RULE` and
  `decision.refused`. troupe's own wording in `openspec_pinned.py` stays pinned as written.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

(none: test changes only, no behaviour change; `skip_specs: true`)

## Impact

- Eight test files. No source, delivered file, spec or dependency change. design.md is left out: the issue settles
  every choice.
- Class: the `delivered-wording` rule, run over every troupe test file, names only five of these files (the other
  three pins are shorter than its 5 words). Run at 4 words it adds no other delivered sentence: its further hits are
  troupe's own wording that shares 4 words with a delivered string. So no test outside the eight is changed.
