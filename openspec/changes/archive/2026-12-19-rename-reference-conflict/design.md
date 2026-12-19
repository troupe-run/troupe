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

### D1. A rename touches the names it moved between, where merged config still shows the move

`_moves` lists each rename as pseudo-writes at the names it moved its entity between, and `_invalid` counts a move's
event when it isn't in the common history and overlaps one of the problem's `related` paths that lies outside the
problem's own entity (`where`). A rename counts:

- **For the name it left, when no entity holds that name in merged config.** A step naming `tester` after another
  line renamed it to `author` is the issue's case. If an entity holds the name now (another line made a new
  `author` after this line renamed `author` on to `writer`), the name is that entity's, and a rule spanning it isn't
  the rename's.
- **For the name it took, when its entity is still shown under it** (present in merged config, not hidden by a name
  contest, and named that). A rename onto `author` while another line makes
  the flow `author` breaks "flows and actors share one namespace", whose `related` is the actor's path. A rename
  left out by a name conflict (another line renamed or removed the same entity), or one whose entity has since moved
  on or been removed, isn't shown under the name, so a problem there is the name conflict's to resolve, not a second
  conflict made of the line's own changes.
- **Never for the problem's own entity.** A rename changes none of its entity's values. If the other line broke the
  renamed actor alone, even through a rule whose `related` lies inside the actor (approvers need the actor's
  `workspace`), that line broke it alone (it was refused when recorded).

A line that renames twice (`tester` to `author` to `writer`) is in conflict through the first rename, the one that
took `tester` away.

Alternatives: matching renames by the names they were recorded with alone (the first version of this fix) drew a
rename into conflicts over a name another entity holds now, and into a conflict of one line's own changes next to a
name conflict; both found by review. Putting rename entries in `writes` would feed them to the per-point contests
and replay, which treat them specially already (config-mv design D2, D3); carrying entity identity into
`kinds.problems` would be a far larger change for the same answer.

### D2. A validation conflict lists its changes in the history's order

Writes and moves are each in history order, but moves come after writes, so the changes found are put back in the
order of `changes` (the history's) before the conflict is made.

## Risks / Trade-offs

- [A rule whose `related` names an entity that a rename moved, but which the rename didn't cause] → every `related`
  path is an entity the rule needs to be a certain way; a rename that took it away or onto it is part of why it isn't.
  The tests pin that a rename with changes elsewhere, a rename that carried a flow before the split's reference, the
  other line breaking the actor alone, a name another entity holds now, and a rename left out by a name conflict all
  merge as they did before.
- [The "not hidden" part of the shown-name check is reached only through a name contest] → two lines renaming
  `tester` (so it falls back to `tester`) and a third renaming `reviewer` onto `tester` leave reviewer's entity
  present, hidden and named `tester`. A test pins that a flow named `tester` on a fourth line isn't the rename's
  conflict; without the check it would be. A generated-history search found the state first, and an earlier hand
  search had missed it.
- [Merge oracle] `merge_oracle` (no renames) calls `_invalid` without moves; the parameter defaults to none, so it's
  unchanged.
