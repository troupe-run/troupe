# Design: a reader never meets an ordered event it hasn't indexed

## Context

`TextStore.notifications()` (and `max_notification_id()`, and a subscription's delivery) calls `refresh()`, which
reads the segments under `events/`, then `ensure_ordered()`, then looks each ordered ID up in the events it indexed.

`ensure_ordered()` reads the branch's order log (`_pending()`, through `_load_local()`), and compares it with the
index: an ordered ID it hasn't indexed counts as gone, an indexed event with no ID as waiting. Either way it takes
the write lock, reads the segments again and orders or rebuilds. It then ends with `return self._load_local()`,
which reads the order log again, after the write lock is released or when it was never taken.

Another process records a batch by appending it to its segment, then its IDs to the order log, both under the write
lock. If that happens after this reader's check, the second read returns IDs the reader has never indexed, and
`self._events[...]` raises `KeyError` (troupe-run/troupe#589, seen once in
`test_logs_follow_a_flow_from_another_process_step_by_step_to_its_end`).

## Goals / Non-Goals

**Goals:**

- Every ID in the order `ensure_ordered()` returns names an event the store has indexed.
- An event recorded meanwhile is given on the next read, under its ID; nothing is skipped or renumbered.
- A test that interleaves another store's write between the reader's check and its use of the order, failing on
  main.

**Non-Goals:**

- Changing when the order is rebuilt, what a rebuild reports, or the order file's format.
- Making a read wait for, or chase, writes that land while it runs.

## Decisions

### D1. `ensure_ordered()` returns the order it checked

When nothing is pending, `ensure_ordered()` returns the order log as `_pending()` read and checked it, without
reading the file again. When something is pending, it returns the order read while it still holds the write lock,
after ordering: no other store can append then, and `refresh()` under the same lock has indexed every event the
order names.

The order log object is this store's, and every caller holds the store's thread lock, so nothing else in the
process catches it up between the check and the use.

Alternatives:

- **Each reader stops at the first ID it hasn't indexed.** The issue's second suggestion. It works, since an ID is
  never reused, but puts the invariant in every reader (`notifications()`, `max_notification_id()`, delivery)
  instead of the one place that hands the order out, and `max_notification_id()` would still report an ID the
  store can't give.
- **Refresh again when the order names an unknown ID.** Another write can land during that refresh too, so it's
  a loop with no bound, and a read must never wait indefinitely.

### D2. An ID appended after the check still takes the lock path

`_pending()` reads the order log after `refresh()`, so an append landing between them already shows as an ordered
ID that isn't indexed, which `_pending()` counts as gone. That path takes the write lock and reads the segments
again before deciding, so it finds the event and doesn't rebuild. This is how main already behaves; D1 only
removes the second, unchecked read. The test covers both points: a write before the check and one after it.

## Risks / Trade-offs

- [A reader returns an order one batch behind the file] → The next read gives it, as with any write landing just
  after a read; a subscription is woken by the segment change and delivers it then.
- [A caller relying on `ensure_ordered()` reading the newest file] → Every caller refreshes first and uses only
  events it indexed; none needs IDs past those.
