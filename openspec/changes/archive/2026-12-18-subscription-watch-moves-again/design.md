# Design

## Context

`TextStore._watch_nearest` arms a watch on the events directory, or, while it doesn't exist, on its nearest existing
ancestor in the theatre, trying each directory from the events directory up. `_Subscription.start` calls it once;
`_Subscription._rearm` calls it again whenever a watch on an ancestor reports a change, to move nearer. Between
finding that a directory is missing and arming the watch on its parent, another writer can make it. The parent's
new watch doesn't report an entry made before it was armed, and nothing else looks again, so the subscription stays
on the parent (see proposal.md, Why).

The tests' independent witness (`storetesting.OsReports`, #803) already moves the same way and looks again after
each move.

## Goals / Non-Goals

**Goals:** once `_watch_nearest` returns a watch on an ancestor, every directory nearer the events directory that is
made afterwards is reported by that watch, whichever window it was made in.

**Non-Goals:** directories removed and made again repeatedly while the watch moves (the store already handles a
watched directory going, through `WatchDirectoryMissingError`); macOS, whose stream sees the subtree; anything about
the check or polling.

## Decisions

### D1. `_watch_nearest` looks again after arming an ancestor's watch

After arming a watch on an ancestor, `_watch_nearest` checks whether the next directory toward the events directory
now exists. If it does, it closes that watch and starts again from the events directory; if it doesn't, it returns
the watch. A directory made after that check is an entry of the watched directory made after its watch was armed,
so the watch reports it and `_rearm` moves on that report as now. Each retry starts nearer or finds a directory
removed again, so the loop ends unless the tree keeps changing under it.

The fix goes in `_watch_nearest`, not `_rearm`, so the start's arming gets it too: the start has the same window.

Alternatives: looking again in `_rearm` only (what the issue sketches) leaves the start's window; looking again only
after the caller's `_deliver` adds nothing, since an unreported directory doesn't change what `_deliver` reads.

### D2. Events recorded before the nearer watch is armed

An event appended in the events directory between its creation and the nearer watch being armed isn't reported by
any watch. That's already covered: `_run` delivers right after `_rearm` and on its first pass after `start`, reading
whatever is there.

### D3. The test drives the window through the store's `watcher` seam

The store takes its watcher as a constructor argument. The tests' stand-in arms a watch only on a directory that
exists, makes the events directory inside the call that arms the parent's watch (after the parent was found, before
the watch exists), and reports a change only to watches on the directory whose entries changed, as inotify and
`ReadDirectoryChangesW` do. Each test waits on the subscription entering its wait on a watch armed since the window,
not on a clock, then asserts that watch is on the events directory, records an event from another store, reports
it, and requires delivery and no polling notice. Poll and check intervals are out of the tests' reach, so only the
watch can deliver. Nothing they assert depends on load, and their watcher is a stand-in nothing load-dependent
drives, so they don't take `timing_sensitive`; their waits are bounded (`WITHIN`) only so a broken store fails
rather than hangs.

A third test makes `.troupe/` while the theatre's watch is armed, so the look-again restarts from a level further up.
