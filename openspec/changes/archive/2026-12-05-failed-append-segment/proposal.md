# Proposal

## Why

A write that fails part-way (the disk fills, a write or fsync raises) leaves its bytes at the end of the file, and
the next write appends after them. The text store then refuses every read of the theatre with
`events.malformed-record`, and config's record of the files flush wrote refuses with `config.local-malformed`
(troupe-run/troupe#588). Reaching it needs only a retry in the same process, such as perform's `_end` after a failed
progress record.

## What Changes

- A durable append that fails puts the file back as it was before the append: the bytes it wrote are cut off, and a
  file it created is removed.
- The text store never appends to a segment again after an append to it failed. Its next write starts a new segment,
  with its header. If the failed segment couldn't be put back, reads report it as an interrupted write, as for a
  crash.
- Config's record of the files flush wrote (`local/config/written.jsonl`) has a torn last line cut off before the
  next append, so a crash part-way through an append doesn't break the record for later flushes either.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `platform`: a failed append leaves the file as it was.
- `event-store`: a failed write leaves nothing a later write builds on.
- `config-files`: a torn record of the files flush wrote is repaired by the next flush.

## Impact

- `packages/troupe/src/troupe/platform/files.py` (`append_bytes`, a helper that cuts a torn last line).
- `packages/troupe-store-text/src/troupe_store_text/store.py` (`TextStore._append`).
- `packages/troupe/src/troupe/core/config/projection.py` (`_record_written`).
- No format, protocol or schema change.
