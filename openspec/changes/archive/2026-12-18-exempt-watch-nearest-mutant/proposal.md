# Proposal

## Why

troupe-run/troupe#853, from #851 (troupe-run/troupe#810, `subscription-watch-moves-again`): #851's mutation report
left one mutant surviving on its changed lines, `TextStore._watch_nearest`'s `return armed, True` made
`return armed, False`. It is equivalent, so no test can fail for it, and it costs a look on every report until the
line is exempt.

## What Changes

- **`# pragma: no mutate` on `_watch_nearest`'s `return armed, True`**, with its reason on the line above, as #853
  gives it. The second value becomes `_Subscription._on_events`, which only `_run`'s `if not self._on_events:
  self._rearm(current)` reads. With the watch on an existing segments directory, `_rearm` finds the nearest
  directory is the watched one and returns before calling the watcher; if the directory goes, the next wait raises
  `WatchDirectoryMissingError`, which sets `_on_events` False anyway. No watch, delivery or notice differs.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

(none: no behaviour changes; `skip_specs: true`)

## Impact

- `packages/troupe-store-text/src/troupe_store_text/store.py`: a comment and a pragma only.
- No protocol, schema, error-code or spec change.
