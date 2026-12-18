# Tasks

## 1. The pragma

- [x] 1.1 In `packages/troupe-store-text/src/troupe_store_text/store.py`, put `# pragma: no mutate` on
  `_watch_nearest`'s `return armed, True`, with the reason on the line above: `# False reads the same: _rearm returns
  early while the watch is already here.` Verify: the `store_text` scope check passes
  (`uv run scripts/check.py`, which the commit's hook runs on the staged scope).
