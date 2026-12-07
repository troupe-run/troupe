# Design

## Context

- `sync_config` builds a `_Run` and hands its methods to the event store's `Handler`: `read`, `decide`, `check_files`
  (after the decision), then `execute`, or `rehearse` for a dry run. Its `_do` runs the decision's effects (`stage`,
  `still`, `write`, `mark`).
- The existing unit tests (`test_config_syncing_unit.py`) drive `sync_config` over a theatre whose VCS is the files
  adapter, which reports no merges, never fails an `after` effect, and never rehearses `marking`. Each survivor is on
  a line whose result those tests don't look at: an argument passed through (`force`, `merged`, `resolve`,
  `config_before`, `expect`, `checked`, `rehearse`), a default for a result that's missing, or a guard for a state the
  handler only reaches when something fails.
- The survivor list, with each mutant's diff, is the `pr-report` artifact of mutation run 47502837309.

## Goals / Non-Goals

**Goals:**
- Each survivor #671 lists has a unit test that fails for it, a `# pragma: no mutate` with its reason, or its code
  removed.
- Each test is named for what its body checks.

**Non-Goals:**
- Changing what any command does.
- Answering survivors outside #671's list, or in other modules.

## Decisions

### D1. The handler's wiring is tested on `_Run` directly; its results through `sync_config`

Where a line only passes a value on (the arguments of `sweep`, `plan`, `execute`, `still`, `mark_resolved`,
`deciding.record` and `abandoned.remind`), the test replaces that function in `syncing`'s namespace with one that
records its call, and asserts the call. The run's inputs (`found`, `swept`, `first`, `outcome`, `request`) are set on
a `_Run` built with a fake store, so a merge, a forced file or a marking setting needs no git theatre. This is what #671
suggests ("driven with a fake store and a fake files plan").

Where the result shows the line, the test goes through `sync_config` on the files adapter, failing one effect by
replacing it: an `after` effect that fails becomes `config.write-unfinished` (and the result has no actions, no kept
files and an empty `Resolved`); a record that fails after a staged file has gone still raises the record's error;
config get and a rehearsal of it return the state's config and the sweep's notices.

Alternative: a git theatre with real merges, as the integration tests use. Rejected: slower, and the mutation run
wouldn't use them anyway.

The guards for a state the handler never reaches through the real decider (a `still` effect or a rehearsal with no
files plan, `_write` with none) are tested on `_Run` directly, as the method's own contract: removing them would
leave each method depending on the order `Handler` calls them in.

`_notice`, the notice an `after` effect's failure becomes, wasn't on #671's list (its lines predate #669), but the
first local run showed 27 of its mutants surviving for the same reason: only integration tests make a file change after
the record. It's the handler too, so it's tested here, on `_Run`: a file changing (its own problem and fix), another
failure that names a file, and the problem losing only its full stop. One mutant can't be caught: `file` taken from the
details even when it isn't a string, since every error that has a `file` detail gives a string.

### D2. `refuse`'s merged fix and `still` are tested in projection's own tests

The merged-file refusal test asserted only that its fix contains "Run troupe sync". It now asserts the whole fix, and
its name, which said it names "flush", says it names troupe sync. `still` gets two tests: a write, and a staged
write's finish, each refused with `config.file-changing` when the file no longer holds what the sweep read.

### D3. `_work` drops `before_files`'s moves

`before_files = targets(after_edits, swept.seen, readable, moved_files(swept.entries))`. `targets` writes a moved file
back from its old file's bytes only when the sweep saw the old file (`seen[old]` not None) and not the new one. A
hand move the sweep pairs is an entity whose needed files are all among the removed ones (`moves._gone`), so each
old file was seen as None. An old actor's `.md` that config doesn't hold, still there, is read as a hand edit of an
actor the move removes, and refused (`config.file-invalid`). A rename of files already moved by hand sweeps against
the renamed config, so the sweep records no rename then. So the argument never changes `before_files`.

Checked by a probe that compared `targets` with and without the argument on a plain move, a move with no character, a
`.yaml` moved with its `.md` left, a `.md` copied rather than moved, and a stray old `.md`: no difference in any. The
argument is removed, and a sweep test pins what made it dead: for every rename a hand move's sweep records, the sweep
saw none of the old files.

Alternative: keep it and test it. Rejected: no reachable state makes it differ, so a test would have to fake a sweep
that can't happen.

### D4. Two pragmas where `None` reads as `False`

In `execute` and `_got`, `_resolved_notices(..., rehearse=False)`: the surviving mutant passes `rehearse=None`, which
`_resolved_notice` reads only as a truth value, so the two are the same. The mutant to `True` is caught (by a new test
for `_got`'s). The pragma goes on each line with its reason above it.

## Risks / Trade-offs

- [Tests that replace a function in `syncing`'s namespace break if it's imported differently] → each such test also
  asserts the fake was called, so a rename fails the test rather than passing it silently.
- [Tests on `_Run` depend on its private attributes] → the handler is private by design; the tests live beside it in
  `tests/unit` and say which attribute they set.
