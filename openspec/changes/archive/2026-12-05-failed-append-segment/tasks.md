# Tasks

## 1. Failing tests first

- [x] 1.1 Platform tests: an append that fails after a partial write, one that fails before writing to a new file,
  and one whose fsync fails each leave the file as it was (or absent); a rollback that itself fails raises the
  original error with a note. Verify: they fail on main's `append_bytes`.
- [x] 1.2 Store tests: a batch torn mid-line, a 0-byte failed first write of a segment, a two-line batch torn on a line
  boundary, and a failed write that couldn't be undone, each followed by a retry from the same store and a read from
  a fresh store. Verify: the first three fail on main with `events.malformed-record`.
- [x] 1.3 Config tests: `written.jsonl` ending with a torn line, and a flush whose append fails part-way, each
  followed by a flush that writes a file. Verify: they fail on main with `config.local-malformed`.

## 2. Fix

- [x] 2.1 `append_bytes` rolls back on failure (design D1), with its precondition in the docstring. Verify: 1.1 passes.
- [x] 2.2 `TextStore._append` forgets the segment on failure (design D2). Verify: 1.2 passes.
- [x] 2.3 `cut_torn_line` and `_record_written` cut a torn last line before appending (design D3). Verify: 1.3 passes.

## 3. Verification

- [x] 3.1 `uv run scripts/check.py` passes, full log kept in a scratch file.

## Workflow follow-up

- Draft PR closing #588; act on Claude's review; mark ready; archive on the branch; hand to the owner to queue.
