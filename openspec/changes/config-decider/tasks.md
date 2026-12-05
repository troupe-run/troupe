# Tasks

## 1. The primitive

- [ ] 1.1 `events/decider.py`: `Handler.guard` (held around the whole command, its first read included; with no
      claim or lock the command is decided once inside it), lineage role `file`, and `Emit.source`. Unit tests in
      `tests/unit/test_decider_unit.py` (or the primitive's existing test file): with a guard, `read` runs once and
      inside the guard; without one, behaviour is unchanged (read twice). Verify: those tests pass, and the
      performance handler suites pass unchanged.
- [ ] 1.2 `contributing/commands.md` describes `guard`, the `file` role and `source`, and lists config's change
      commands as converted (config drop and perform's start still to come). Verify: the doc names `guard` and
      #590.

## 2. Installed runners passed in

- [ ] 2.1 `interim`: one builder for `runner.not-installed`'s error, used by `installed_runner` and by the rules.
      `kinds.check`, `problems` and `actor_problems` take `installed` (None asks `interim`, as now). Unit tests: with
      `installed` given, the rules read no package metadata (patch `interim.installed` to fail) and refuse or leave
      options unchecked as that set says. Verify: those tests and `test_config_uninstalled.py` pass.

## 3. The config decider

- [ ] 3.1 Tests first: `tests/unit/test_config_decider_unit.py` holds table tests on `deciding.decide` alone, with
      states built from recorded fields and sweeps given as data (no theatre, no git). Rows: a Change on a clean
      stream; forked (settle first, with the right lineage role for each order); with hand edits (one emit per file,
      role `file`, its source); own-first; conflicts resolved and left (`config.conflict`); a Sync or Get with
      nothing; a Get leaving conflicts (nothing recorded, unrecorded result); `config.invalid`;
      `runner.not-installed` from the installed set; `refuse_move`'s refusals; the effects and their phases. Verify:
      the tests fail before 3.2 (module missing) and pass after.
- [ ] 3.2 `core/config/deciding.py`: `ConfigState` and its fold, `Sweep`, the commands `Change`, `Sync` and `Get`,
      `own_change`, `decide` (design D1, D2, D4, D5), the batch's plan, and `record` (the emits recorded through
      `record_with_lineages` with every head as the settle's parents and `checked=`). Verify: 3.1's tests pass, and
      mypy --strict is clean.

## 4. The handler

- [ ] 4.1 `core/config/syncing.py` becomes the handler. It holds the files lock as `Handler.guard` (rehearsals too),
      reads the state and `local` (git's merges, installed runners), sweeps (own-first through `own_change`), and
      decides. The files plan is an after-decide check. `ready` is the store's `check_record`. The effects are
      `stage`, `still`, `write` and `mark`, and the staged files are removed when anything fails before or at the
      record. Notices and `Synced` are as now. `config/commands.py`'s callers keep their results. Verify: the config
      unit and integration suites pass (`test_config_syncing_unit.py`, `test_config_commands_unit.py`,
      `test_config_sync.py`, `test_config_sweep.py`, the hand-move, merge, abandoned and init suites). Tests that
      patched `record_with_edits` patch the new record path instead.
- [ ] 4.2 Tests that fail on the old code for each behaviour that changes: a rehearsal holds the files lock (it waits
      on a held lock and says so); a rehearsal is refused by the store's check (a taken version, say); a real
      command the store refuses stages nothing; a file saved after the sweep and before the record refuses with
      `config.file-changing` and records nothing; one saved after the record leaves the change recorded and gives a
      `config.file-changing` notice. Verify: each fails with 4.1 reverted (run against `main`), and passes with it.
- [ ] 4.3 `stream.record_with_edits`, `refuse_unrecordable`'s callers and the unused `stream.record` move onto
      `deciding`. `Command.settle` is removed from `events/service.py`. The test helpers (`configtesting`,
      `runtesting`, `flowtesting`, `test_run_notices_unit`, `test_runs_follow_renames`) record config through
      `deciding`. The store-text fork tests settle with `record_with_lineage(…, settling_parents=…)`. Verify:
      `grep -rn "def settle\|stream import.*record\b"` finds neither, and those suites pass.

## 5. Fixes and the matrix

- [ ] 5.1 `config.file-not-troupes` for a merged file drops "(or, if config has a conflict, …)" (design D8), and its
      tests are updated. Verify: `grep -rn "if config has a conflict" packages/troupe/src` finds nothing.
- [ ] 5.2 `tests/integration/test_config_matrix.py`, the follow-the-suggestion matrix (design D9): each state built
      once, every command asked, rehearsal and real compared, every fix's command followed. Verify: it passes, and
      it fails when the D8 clause is put back with a state that reaches it, or when a fix is made to name a refused
      command (checked once by hand, by editing a fix).

## 6. Integration

- [ ] 6.1 The full check passes (`uv run scripts/check.py`, after asking the orchestrator for the slot), with the
      spec size gate (`scripts/quality_gates.py size`) and `openspec validate config-decider --strict`.

## Workflow follow-up

- Draft PR closing #590. Act on Claude's review of the last push, then mark it ready once the review is clean.
- Archive on the branch before merging. The owner merges, and the issue gets a comment and its card goes to Done.
