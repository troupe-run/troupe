# Design

## Context

`merge._invalid` turns a rule the merged config breaks into a conflict when two or more lines since the split touched
what broke it: the writes overlapping the problem's path (the entity, `where`) or its `related` paths (the other
entities the rule spans). A rename entry (`renamedFrom`) isn't a write: `merge` leaves it out of `writes`, because
the entity it moves keeps its values and its key. So the line that renamed an actor counts as touching nothing, only
the referencing line is found, and the problem is skipped as one line's alone (see proposal.md, Why).

## Goals / Non-Goals

**Goals:** a rename on one line and a reference to the old name on another, for any kind a rule spans (actors now;
roles once approvers, holders and questions name them), are in conflict, whichever line is which and whatever order
the events arrive in.

**Non-Goals:** carrying a concurrent reference across the rename (rewriting the other line's step to the new name).
That would guess at what the other line meant; the spec makes it a conflict for a person to resolve.

## Decisions

### D1. A rename touches its old and new names, for `related` only

`_moves` lists each rename as two pseudo-writes, one at its old path and one at its new, by the names it was
recorded with. `_invalid` counts a move's event when it isn't in the common history and overlaps one of the
problem's `related` paths, never its own `where`.

- **Old name:** a step naming `tester` after another line renamed it to `author` is the issue's case.
- **New name:** a rename onto `author` while another line makes the flow `author` breaks "flows and actors share one
  namespace", whose `related` is the actor's path.
- **Not `where`:** a rename changes none of its own entity's values. If the other line broke the renamed actor's own
  values, that line broke it alone (it was refused when recorded), and counting the rename would make conflicts out
  of histories that merged cleanly before.

Recorded names, not shown ones, are right for the old name: the problem names the old name as the merged config
shows it, and nothing else on either line holds it (if a line had made a new `tester`, the reference would resolve
and there'd be no problem). A line that renames twice (`tester` to `author` to `writer`) is in conflict through the
first rename, the one that took `tester` away.

Alternatives: putting rename entries in `writes` would feed them to the per-point contests and replay, which treat
them specially already (config-mv design D2, D3); carrying entity identity into `kinds.problems` would be a far
larger change for the same answer.

### D2. A validation conflict lists its changes in the history's order

Writes and moves are each in history order, but moves come after writes, so the changes found are put back in the
order of `changes` (the history's) before the conflict is made.

## Risks / Trade-offs

- [A rule whose `related` names an entity that a rename moved, but which the rename didn't cause] → every `related`
  path is an entity the rule needs to be a certain way; a rename that took it away or onto it is part of why it isn't.
  The tests pin that a rename with changes elsewhere, a rename that carried a flow before the split's reference, and
  the other line breaking the actor alone all merge with no conflict.
- [Merge oracle] `merge_oracle` (no renames) calls `_invalid` without moves; the parameter defaults to none, so it's
  unchanged.
