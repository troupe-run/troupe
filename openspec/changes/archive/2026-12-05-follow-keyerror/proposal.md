# Proposal

## Why

`troupe logs <performance> --follow` can fail with `internal.unexpected` (`KeyError: 'sha256:…'`) while another
process records (troupe-run/troupe#589). `TextStore.ensure_ordered()` checks the order log against the events this
store has indexed, then, when nothing was pending, reads the order log from disk a second time without the write
lock. Another process can append a batch and its order lines in between, so the order handed to
`notifications()` names an event the store hasn't indexed, and the lookup raises.

## What Changes

- A store hands its readers only an order whose every ID names an event it has indexed. When nothing is pending,
  `ensure_ordered()` returns the order exactly as it checked it, without reading the file again; when it orders
  events, it returns the order read while it still holds the write lock, when no other store can append.
- An event another store records after that check is read on the next call (an order position is never reused, so
  nothing is skipped).
- A test interleaves another store's write between a reader's check of the order and its use of it, and fails
  before the fix.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `event-store`: "Notification IDs are local, dense and never renumbered" gains a scenario: a store reading
  notifications while another records never names an event it can't give.

## Impact

- `packages/troupe-store-text/src/troupe_store_text/store.py` (`ensure_ordered`), used by `notifications()`,
  `max_notification_id()` and subscription delivery.
- A new test in `packages/troupe-store-text/tests/unit/test_shared_theatre.py`.
- No protocol, schema, setting or file-format change.
