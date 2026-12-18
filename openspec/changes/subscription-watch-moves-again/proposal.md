# Proposal

## Why

A text-store subscription that starts before its events directory exists watches the nearest existing ancestor, and
moves nearer as directories are made (troupe-run/troupe#810). If the next directory down is made after the store has
chosen where to watch but before that watch is armed, the new watch never reports the creation and the store doesn't
look again. It stays on the ancestor. On Linux (inotify) and Windows (`ReadDirectoryChangesW` without its subtree) a
watch sees only its own directory's entries, so later appends in the events directory aren't reported: delivery
falls back to polling once the check finds the missed event, with `events.subscription-polling`
(`watch-missed-write`). macOS's FSEvents sees the subtree and isn't affected. #589 (fixed by #663) was the same kind
of race in another part of the store.

## What Changes

- Each time the text store's subscription arms a watch on an ancestor of its events directory, at its start and on
  each move, it looks again once the watch is armed, and moves nearer while a nearer directory exists. A directory
  made inside the arming window can no longer leave it on an ancestor.
- A test makes the events directory inside that window, deterministically, through a stand-in watcher that reports
  only its own directory's entries, as Linux and Windows do. It fails on main's code.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `event-store`: "A subscription delivers other writers' events as they're recorded" gains a scenario: the text
  store's events directory made while its watch moves to a nearer directory.

## Impact

- `packages/troupe-store-text/src/troupe_store_text/store.py` (`TextStore._watch_nearest`, used by
  `_Subscription.start` and `_Subscription._rearm`).
- A new test in `packages/troupe-store-text/tests/unit/`.
- No protocol, schema, setting or file-format change.
