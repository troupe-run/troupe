# Proposal: decide config's change commands with a config decider

## Why

The #563 audit found config's change commands don't follow the decider convention (#562, `contributing/commands.md`),
and they're the most used group: every perform, config get and init syncs first (troupe#590). The decision is spread
over `_sync`'s pipeline (`config/syncing.py`: `refuse_move`, `refuse_conflicts`, `plan`/`refuse`, `record_check`).
Fixes carry state in their prose ("or, if config has a conflict, …"), and nothing shows that a named command is
allowed in that state. The store's insert rules aren't checked before staging; only config's own rules are.
Rehearsals skip the files lock and the store check.

## What Changes

- A pure config decider, `decide(state, command)`, over the config stream's folded history. It gives one batch, or a
  refusal: `Settled` first when the stream has forked, then the sweep's hand edits, then the command's own change. It
  covers config set, unset and mv, init's change, sync and the sync perform runs first, and config get's record.
- The sweep's hand edits are decided as a second command, by the file's unknown author, in the same decision as the
  person's command. One batch holds both, each with its own lineage.
- The handler holds the config files' lock for the whole command. It sweeps the files and reads git's merges, passes
  what it found to the decider, and checks the files plan (a check that can only refuse).
- Effects with phases: staging the command's files is a `before` effect. Checking that each file is still what the
  sweep read is an `at-record` effect. Moving files into place and marking them resolved in git are `after` effects.
  An `after` failure becomes a `config.write-unfinished` notice naming its cause, since the change is already
  recorded. A new notice code in the protocol's notice schema.
- The batch's plan is checked by the store's `check_record` before anything is staged. A rehearsal holds the lock and
  runs the same checks, the store's included.
- Which runners are installed becomes a clone-local fact passed in, so the decider reads no package metadata.
- The primitive gains a `guard` on `Handler`. It's held around the whole command, reads included, for a boundary that
  can only be read under its lock, and such a command is decided once while holding it.
- `config.file-not-troupes` for a file git merged loses its "(or, if config has a conflict, …)" clause. With a
  conflict, every merged file may be rewritten, so the refusal can't arise in that state. Refusals otherwise keep
  their codes and messages.
- A follow-the-suggestion matrix for config's states, like `tests/integration/test_flows_matrix.py`.
- Removed: `config/stream.py`'s `record` and `events/service.py`'s `Command.settle`, which had no callers in `src/`.
  Tests that used them record through the decider instead.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `commands`: config's change commands are decided by a decider over the config stream, with the sweep's edits as a
  second command in the same batch. A command whose boundary can only be read under its lock is decided once,
  holding it.
- `config-files`: a file that changed since the sweep refuses the command before anything is recorded. A rehearsal
  holds the config files' lock and runs the store's check.

## Impact

- Code: `core/config/syncing.py` (rewritten as the handler), a new `core/config/deciding.py` (state, commands and
  `decide`), `core/config/stream.py`, `core/config/commands.py`, `core/config/kinds.py` and `core/interim.py`
  (installed runners passed in), `core/config/projection.py` (the fix's wording, `still`), `core/notices.py`,
  `core/events/decider.py` (`guard`, lineage role `file`, an emit's `source`), `core/events/service.py`.
- Tests: config syncing and command unit tests that patched `record_with_edits`, test helpers that recorded config
  through `stream.record`, the store-text fork tests that used `Command.settle`, and a new config matrix.
- Docs: `contributing/commands.md` (config converted; `guard`).
- Protocol: `notice.schema.json` gains `config.write-unfinished` (details `cause`, `file`, `change`), and
  `contributing/config.md` lists it. No error code changes.
