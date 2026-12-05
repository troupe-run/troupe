# Design

## Context

Three appenders write line-per-record files through `platform/files.py:append_bytes`: the text store's segments
(`TextStore._append`), its order and tracking logs (`local.py`), and config's record of the files flush wrote
(`projection.py:_record_written`). Every one of them appends while holding its writer's lock: the store's write lock,
or config's `locked(troupe_dir)`. The order and tracking logs already cut a torn last line under the write lock
before they append (`_read_lines(trim=True)`). Segments and `written.jsonl` don't, which is #588 (see proposal.md).

## Goals / Non-Goals

**Goals:**

- An append that raises leaves its file as it was, whoever called it.
- The text store never builds on a segment whose append failed, even when it couldn't be put back.
- `written.jsonl` recovers from a torn last line however it got there, a raised append or a crash.

**Non-Goals:**

- Changing the segment format, or how readers treat an incomplete batch at the end of a segment (event-store design
  D4 stands).
- A reader in another process that read part of the failed append before it was cut off keeps that partial batch
  until it reopens the store, and may report the segment as ending with an interrupted write. Nothing is lost and
  nothing more is appended to that segment (D2). Making readers notice a segment that shrank is left out.

## Decisions

### D1. `append_bytes` rolls back what it wrote

On any exception (an `OSError`, or anything else, such as a `KeyboardInterrupt` between writes), `append_bytes`
puts the file back before re-raising: for a file it created, it closes the handle and removes the file, so its name
never appears; otherwise it `os.ftruncate`s the handle to the size it had before the append, fsyncs, then closes.
If putting it back fails, the original exception is raised with a note (`add_note`) naming the path and why, and the
file is left as it is.

This is safe only because every caller holds its writer's lock, so no one else's append can have landed after
`before`. The docstring says so as the function's precondition.

Alternatives: fixing each caller (cut a torn tail before appending, as the order log does). It covers a crash too,
but each caller has to get it right, and a segment has no "torn tail" rule: a reader can't tell a torn batch from one
another process is writing without taking the lock. Rolling back where the bytes are written covers every caller at
once. Callers whose file can be left torn by a crash keep their own repair (D3).

### D2. The store forgets the segment whose append failed

`TextStore._append` sets `_writing` to None when `append_bytes` raises, so the next write starts a new segment with a
new session id and header, and removes the segment's name from `_own`. It does this whether or not D1 managed to put
the file back, so the store never relies on the rollback:

- rolled back, the old segment is whole again (or, if the failed append created it, gone), and nothing more goes in;
- not rolled back, it ends with an incomplete batch, and since it's no longer this session's own, reads report it as
  an interrupted write (event-store, "A batch is all or nothing"), the same as after a crash.

Alternative: keep appending to the same segment after a successful rollback. It saves a segment, but it makes the
store's correctness depend on the rollback, and a new segment per failure costs one header line.

### D3. Flush cuts a torn last line of `written.jsonl` before appending

`_record_written` runs inside `execute`, which holds config's lock. Before appending, it cuts the file back to just
after its last line feed, through a small `platform/files.py` helper, `cut_torn_line(path)`, that truncates and
fsyncs. A crash part-way through an append (which D1 can't undo) then never breaks a later flush. `written_by_flush`
already skips a torn last line, so readers are unchanged.

## Risks / Trade-offs

- [A caller that appends without holding a lock would have another writer's bytes cut off by D1] → every caller holds
  one today; the precondition is in `append_bytes`' docstring, and the shared-theatre tests exercise concurrent
  writers.
- [Windows can't remove a file while it's open] → D1 closes the handle before removing; the tests run on all three
  platforms in CI.
