# Tasks

## 1. The handler, `syncing._Run` (design D1)

- [x] 1.1 In a new `tests/unit/test_config_syncing_handler_unit.py`, test on `_Run` directly: `_outcome`'s message, a
  new run's starting state, `_sweep`'s arguments for a rename already moved by hand, `command`'s `Sync`,
  `check_files`'s `resolve` and `plan` arguments, `ready`, `_expect`, each `_do` effect, `_write`'s `vouched`, `plan`
  and `execute` arguments, `rehearse`'s `mark_resolved` arguments and fallback, a rehearsal of a sync that records
  nothing, and a rehearsed config get that records nothing. Verify: the file passes.
- [x] 1.2 In `test_config_syncing_unit.py`, through `sync_config`: an `after` effect that fails (write, mark) becomes
  `config.write-unfinished` naming the change or "nothing new", with no actions, no kept files and an empty
  `Resolved`; a mark's result is the sync's `resolved`; the record gets the plan `ready` checked; a failed record
  whose staged file is gone raises the record's error; troupe sync passes its sweep's change to `remind`; config get
  that leaves an edit unrecorded answers config as it stands, and one that records a resolution says it resolved.
  Verify: the file passes.
- [x] 1.3 In the new file, test `_notice`: a file changing after the record, another failure naming a file, and the
  problem losing only its full stop. Verify: the file passes, and a local run of `_notice`'s mutants leaves only the
  one design D1 names.

## 2. Projection (design D2)

- [x] 2.1 In `test_config_files.py`, assert the merged-file refusal's whole fix and rename the test to say it names
  troupe sync; add `still` tests for a write and a finish whose file changed. Verify: the file passes.

## 3. `_work`'s dead argument (design D3)

- [x] 3.1 In `test_config_sweep.py`, a test that every rename a hand move's sweep records has none of its old files
  seen. Verify: it passes before the removal.
- [x] 3.2 Remove `moved_files(swept.entries)` from `before_files` in `deciding._work`. Verify: the config unit tests
  and `tests/integration/test_config_hand_moves.py` and `test_config_mv.py` pass.

## 4. Pragmas (design D4)

- [x] 4.1 Add `# pragma: no mutate` with its reason to `_resolved_notices(..., rehearse=False)` in `execute` and
  `_got`. Verify: the config syncing tests pass.

## 5. Checking it

- [x] 5.1 With the orchestrator's slot, a local mutation run of `syncing`, then `projection` and `deciding`, limited
  to the functions #671 lists: none of #671's survivors survives. Verify: the run's survivors, filtered to those
  names' lines, are empty, and the result is recorded on the PR.
- [x] 5.2 With the slot, `uv run scripts/check.py` passes.

## Workflow follow-up

- Archive on the branch before merging; after the merge, comment on #671 and check its card says Done.
