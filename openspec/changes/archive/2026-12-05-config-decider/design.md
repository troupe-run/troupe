# Design: config-decider

## Context

The decider primitive (`troupe.core.events.decider`, #553) decides a command with a pure `decide(state, command)`
over its boundary's folded events, and runs it through `Handler`. Performances use it. Config's change commands don't
(the #563 audit, troupe#590). `config/syncing.py`'s `_sync` sweeps the files under the config files' lock, works out
the command's change, refuses in several places, plans the files, checks config's own rules (`record_check`), stages,
records (`stream.record_with_edits`) and moves files into place. A rehearsal takes no lock and runs no store check.

Every command that records on the config stream holds the config files' lock: config set, unset and mv, sync and the
sync before perform and init, config get's record, and config drop. Only git (a pull or a merge) changes the stream
without it.

## Goals / Non-Goals

**Goals:**
- One pure decider for config's change commands, giving the whole batch (`Settled`, the sweep's edits, the command's
  change) or a refusal.
- The sweep and the files lock belong to the handler. The files plan is a check that can only refuse.
- Effects with phases, and the batch checked by the store before any of them runs. A rehearsal runs the same checks.
- A follow-the-suggestion matrix over config's states.
- The two recording paths with no callers in `src/` removed.

**Non-Goals:**
- config drop (#592) and perform's start (#591).
- Changing what a refusal says, beyond the one clause the audit names (D8).
- Changing what the sweep finds, or how files are rendered or written back.

## Decisions

### D1. The boundary is the config stream, and the sweep is part of the command

The state (`ConfigState`) is the stream's history, with lineage, folded by `merge` into `Merged`. It holds the history
too, because a change made while config has conflicts is checked by merging it after every head
(`merge(history, extra=…)`). It also holds the installed runners, which come from `local` (D6).

The handler reads what only this clone can see: the sweep (`sweep.sweep`), git's merges (`projection.merges`) and the
installed runners. The sweep's hand edits are a command by another actor (the file's unknown author), so they go in
the command, not in `local`. A command carries the sweep's `Swept`: the edits, the bytes the sweep read for each path, which
files it read and which it set aside under `--force`, and whether the command's own change goes first. The person's
files are written back surgically from those bytes, and the command's change records the hashes of the files it
writes. Both depend on what was read, so the decider needs the bytes as input. It reads no file itself.

Commands:
- `Change(operations, sweep)`: config set, unset and mv, and init's change. Which paths the person typed is worked
  out from the operations inside `decide`.
- `Sync(sweep, resolve_all, force)`: troupe sync (`resolve_all`), and the sync perform runs first.
- `Get(sweep)`: config get's record.

*Alternative:* decide the sweep first as a command of its own, then the person's. Rejected. They're one batch, all
or nothing (hand-edit-sweep design D7). Their conflict and rule checks are made on both together. Two decisions would
check the second against a state that's never recorded.

### D2. One decision, one batch, two lineages

`decide` gives `Allowed` with emits on the config stream, in this order:
1. `settle` (the merged config) when the stream has forked. It's recorded with the lineage of the first change that
   follows, as today: the command's when its change goes first, else the sweep's, else the command's.
2. One `change` per hand-edited file, with lineage role `file` and the file as its `source`.
3. The command's `change`, with lineage role `command`, holding its entries and the files it writes.

The primitive's `LineageRole` gains `file` (a hand edit read from a file, by the unknown author), and `Emit` gains
`source`, the file an event was read from (`events.Source`), recorded in that event's lineage. Config has no aggregate
methods (its stream is merged across forks, never loaded). So config records its emits itself
(`deciding.record`), numbering versions on from `merged.version` and settling with every head as parents, as
`record_with_edits` did. The store's insert guards stay the last line.

The table:

| Command | Config has conflicts | Rows |
|---|---|---|
| Change | no | `refuse_move`, then `change` (refusals as now), then rules (`config.invalid`, `runner.not-installed`) |
| Change | yes | same; the batch must resolve every conflict, else `config.conflict` naming what's left |
| Sync | no | the sweep's edits, if any, checked by the rules |
| Sync | yes | no edits: `config.conflict`; edits that leave a conflict: `config.conflict` |
| Get | no | the sweep's edits, if any, checked by the rules |
| Get | yes | edits that resolve every conflict are recorded; otherwise nothing is, and the result says why (`config.hand-edit-unrecorded`) |

A batch with nothing in it records nothing and has no effects but the files' write (sync makes the files say what
config says even when nothing is recorded).

### D3. The files lock is held around the whole command, and it's decided once

Under the convention, `Handler` reads and decides, then decides again inside its claim and lock. Config's boundary
can't be read safely outside the files lock: the sweep reads files another command may be part-way through writing,
and a refusal read from them would be wrong. Sweeping twice would also double the git call and the file reads every
perform makes.

`Handler` gains `guard`, a context manager held around the whole command, its first read included. A command with a
guard and no claim or lock is decided once, inside the guard: its only decision is already made holding its lock. The
commands spec's "decided again under its locks" requirement says so. Config's handler sets `guard` to the files lock,
for rehearsals too.

*Alternative:* take the lock as `lock` and sweep outside it first. Rejected for the race above, and for the cost.

### D4. A rename of files already moved by hand

Whether the person already moved the files (`moves.already_moved`) is something only this clone can see, so the
handler asks it. When they have, the sweep has to be worked out against the config the rename leaves (config-mv
design D5). The handler gets that config from the decider's own first rows (`deciding.own_change`: `refuse_move` then
`change`, pure), sweeps against it with `config_before`, and marks the sweep `own_first`. A refusal there is the
decider's own, with the same code, problem and fix. Then `decide` runs on the whole command as usual.

### D5. Effects and their phases

- `stage` (`before`), one per file the command's change writes: the file staged beside its target.
- `still` (`at-record`): every file the write will replace or remove still holds what the sweep read. Otherwise it's
  refused with `config.file-changing`, recording nothing. Today that check runs only after the record.
- `write` (`after`): the files planned again with the command's hashes vouched, then moved into place (`execute`, which
  checks each file again just before replacing it), and the files present remembered.
- `mark` (`after`): files rewritten from git's unmerged versions marked resolved, as the setting says.

An `after` failure becomes a notice, as the primitive does. It can't carry the refusal's own text, which says nothing
was recorded. So it's a new notice, `config.write-unfinished`, naming the change, the error's code as its `cause`, and
the file where known. Its fix is the error's own, except for a file changed after the record, where it says to finish
saving and run troupe sync, which reads the edit back. The change is recorded, and the next sync finishes moving the
staged files into place. If anything fails before the record, or the
record itself fails, the handler removes the files it staged, as it does now.

### D6. Installed runners are a clone-local fact

`kinds.check` refuses `runner.not-installed`, and leaves an untouched actor's options unchecked, depending on whether
its runner's package is found (`interim.installed`, a `find_spec`). That differs from install to install, so the
handler reads it once (`local.installed`), and the fold puts it in the state. `kinds.check`, `problems` and
`actor_problems` take `installed`. When they aren't given it, they ask `interim` as now, so perform's `check_actor`
is unchanged. The error is built once, in `interim`, for both. The rules themselves (troupe's schemas, and an
installed runner's options schema) are code, not state.

### D7. The store checks the batch before anything is staged

`run_effects`' `ready` checks the batch's plan, one entry `(config stream, merged.version + 1, no chain)`, and the
lineages of both commands, with `EventStore.check_record`. The record hands the store that plan (`checked=`), so a
batch it doesn't cover is a caller's bug. A rehearsal runs the same `ready`. Whether a settle names every head is
still checked at insert only: `BatchPlan` doesn't carry it, and under the files lock only git can add a head.

### D8. Fixes name only what their state allows

`config.file-not-troupes` for a file git merged said "Run troupe sync … (or, if config has a conflict, the troupe
config set that resolves it)". While config has a conflict, every file git merged may be rewritten (`_resolve`), so
this refusal only arises when config has no conflict, where troupe sync is allowed. The clause is dropped. Every other
refusal keeps its code, problem and fix.

Order changes in one case. The files plan is now a check after the decision, so when a change both breaks a rule and
meets a file troupe can't replace, the rule's refusal comes first (before, the file's did). Each is still refused with
its own code, and fixing either one leaves the other's refusal, as before.

### D9. The follow-the-suggestion matrix

`tests/integration/test_config_matrix.py` builds each state once:
- clean
- forked with no conflict
- a value conflict
- a hand edit
- a hand edit that resolves the conflict
- a hand edit that leaves it
- a file git merged cleanly from troupe's versions
- a file git left conflicted from troupe's versions
- a file with markers and a side troupe didn't write
- a hand-written file troupe can't read
- an unknown file
- a hand move
- an abandoned round trip

It asks each command of each state: config set (an unrelated value), unset, mv, sync, sync --force and config get. It
checks that the rehearsal and the real command agree (both allowed, or refused with the same code). Then it follows
every command a refusal's fix names: troupe sync, sync --force and config get as named, a git checkout of the side
the fix names before the troupe command after it, and "one troupe config set that sets every value named above" as a
set of each conflicting path to one side's value. Each followed command must succeed.

### D10. Recording paths with no callers

`stream.record` and `Command.settle` go. The test helpers that seeded config through `stream.record` record through
the decider (`deciding.record` of a `Change` with no sweep). The store-text fork tests settle with
`record_with_lineage(…, settling_parents=…)` directly.

## Risks / Trade-offs

- [The rewrite touches every command that uses config] → The existing config unit and integration suites (syncing,
  sweep, merges, hand moves, abandoned edits, init) run unchanged except where they patched the removed functions,
  and the matrix covers the states together.
- [An `after` failure no longer fails the command] → It's reported as `config.write-unfinished`, naming its cause. The
  check that matters, that nothing changed since the sweep, now refuses before the record.
- [A new notice code is a protocol change] → It's additive: a client that doesn't know it shows its problem and fix,
  as for any notice.
- [The decider takes file bytes as input] → They're the sweep's reading, given as data. The decider still touches no
  file.
- [`guard` widens the primitive] → It's a context manager. Commands without one behave exactly as before.
