# Tasks

## 1. Merge sides for several directories at once (D1)

- [x] 1.1 Write the differential test first: for each merge state the git merge-sides tests build (conflicted,
  clean in progress, committed clean, edited, octopus, none), `merge_sides_under(a, b, c)` equals the union of each
  directory asked alone; verify it passes on main's single-directory calls before changing the adapter
- [x] 1.2 `Vcs.merge_sides_under(*directories)` in the port, the `MergeReader` protocol, the git adapter's `Merges`
  (one `ls-files -u`, one merge lookup, one listing per side and one `merge-tree` over all directories) and the files
  adapter; verify 1.1 and `packages/troupe-vcs-git/tests/integration/test_git_merge_sides.py` pass
- [x] 1.3 `projection.merges` asks once for every config folder; verify the config merge tests
  (`test_config_files.py`, `test_cli_config_merges.py`, `test_config_merge_files.py`) pass

## 2. Runs read once before the locks (D2)

- [x] 2.1 `resolve_command` returns the reference and its performance's runs; `settle`, `answer` and `diff` pass them
  to their first `read_state` (and `carry_on.approve` passes its own read to `answer`), and the read inside the locks reads fresh; verify a unit test counting `read_runs`
  before the lock (one) and inside it (one more), and the settling tests outside #587's `test_flows_*` pass

## 3. Apply takes its caller's check (D3)

- [x] 3.1 Write the differential tests first: applying a diff that conflicts is refused naming the files and changes
  nothing; a diff whose check passed and then conflicts is refused whole; verify they pass on main
- [x] 3.2 `Vcs.apply(diff, checked)` in the port and both adapters, `handling.Effects.apply` passes its check, and
  the test double in `test_run_settling_unit.py` follows; verify 3.1 and the vcs-git apply tests pass

## 4. The audit locates its workspace once (D4)

- [x] 4.1 `Vcs.file_states_in(directory)` gives a `FileStates` reader located on first use; `perform`'s audit makes one
  per run; the files adapter, and the patched adapter in `test_perform_failed_audit.py`, follow; verify a test that
  a reader's start and end states equal main's `file_states` results, and the effects/audit tests pass

## 5. Count git calls per command (D5)

- [x] 5.1 `test_git_once_per_command.py`: `config set`, `perform` and `approve` under `GIT_TRACE`, failing on a
  repeated command in the same directory unless allowlisted with its reason, and pinning the spec's counts; verify it
  fails on main (revert groups 1–4 in a scratch copy) and passes here
- [x] 5.2 Run the touched suites and `uv run scripts/check.py` (after the orchestrator clears a full run); verify a
  GIT_TRACE profile shows the counts dropped (config set 11 → 5, approve 13 → 11 without the second apply check,
  perform 44 → 36 with its merge lookups 6 → 2), and record before/after in the PR body

## Workflow follow-up

- Draft PR `Closes #604`, act on Claude's review, mark ready, archive on the branch, hand to the owner to queue.
