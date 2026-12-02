# Design

## Context

See proposal.md for why. What a profile of main showed on 2026-12-02 (`GIT_TRACE`, a worktree actor with approvers,
through the in-process CLI): `config set` ran 11 git commands, `perform` 44 to 49 and `approve` 13. perform's count
varies between runs because the adapter's branch-and-HEAD reads repeat only after a racy read. The PR's table uses
one measurement of each, before and after: 11 → 5, 44 → 36 and 13 → 11.

- `projection.merges` calls `Vcs.merge_sides_under` once per config folder (actors, runtimes, flows). Each call runs
  `ls-files -u`, then `Merges._merge` runs `rev-parse --git-path MERGE_HEAD` and `rev-parse HEAD^@` (and, in a merge,
  `ls-files -s` or `ls-tree HEAD`, the parents' `ls-tree`s and `merge-tree`). That's 9 commands a sync with no merge.
  `perform` syncs twice (a rehearsal, then the real one), so 18.
- `handling.resolve_command_ref` calls `read_runs`, then the `Handler`'s first `read` calls `read_state`, which calls
  `read_runs` again. The `Handler` reads a third time inside its locks. `approve` from the CLI goes through
  `carry_on.approve`, which resolves and reads the state itself before handing a last-gate answer to `gate.approve`,
  so it read the runs four times before its locks.
- `handling.Effects.apply` calls `Vcs.check_apply` (`apply --numstat`, `apply --check`), then `Vcs.apply`, whose git
  implementation calls `check_apply` again before `git apply`.
- `perform`'s declared-effects audit calls `Vcs.file_states(workspace, at=baseline)` at the run's start and
  `Vcs.file_states(workspace)` at its end. Each starts with `rev-parse --show-toplevel --show-prefix` in `workspace`.

The owner's constraint (2026-12-02): work each answer out once per command and pass it down; no cache that outlives a
command. Decided through the orchestrator the same day: one merge check per sync (perform keeps two), and the apply
and layout repeats are fixed here too.

## Goals / Non-Goals

**Goals:**

- Each repeat above is gone, by passing the answer down.
- A test fails when a command starts asking git a question it has already asked, unless the repeat is on an allowlist
  that says why it's deliberate.

**Non-Goals:**

- Re-reads that are deliberate stay: the `Handler`'s read inside its locks, flush's plan again under the config lock,
  `perform`'s rehearsal sync and real sync, the worktree snapshot before and after a run, fill and capture's `add -A`
  and `write-tree`, and the adapter's branch-and-HEAD reads (its own token cache, cache-vcs-state).
- No new memo in any adapter. The git adapter's existing memo of the theatre's layout (`Worktrees._layout`) stays as
  it is.
- #587's tests (`test_flows_matrix`, `test_flows_*`) aren't edited.

## Decisions

### D1. `merge_sides_under` takes several directories

`Vcs.merge_sides_under(*directories: str)` reports every path under any of them. `projection.merges` asks once for
all three config folders. The git adapter's `Merges.under(directories)` runs one `ls-files -u -z -- <dirs...>`, one
merge lookup, and, in a merge, one `ls-files -s` or `ls-tree` of the merged state, one `ls-tree` per parent and one
`merge-tree`, each over all the directories. The result for each path is what asking for its directory alone gave,
because every step filters by pathspec, and pathspecs over disjoint directories are their union.

The single-directory form still works (`merge_sides_under(".troupe/actors")`), so existing callers and tests keep
their meaning. Alternatives: a memo of the merge lookup on the adapter (a cache, which the owner ruled out), or
passing a "merge" value from the caller to each per-directory call (leaks git's notion of a merge into the port).

### D2. The runs read to resolve a reference are the first read's

`resolve_command(store, ref) -> Resolved` gives the reference and the performance's runs it read, in step order.
`resolve_command_ref` stays, returning only the reference (#587's `test_flows_*` call it). `settle`, `answer` and
`diff` pass those runs to their first `read_state` (its `runs=` parameter already exists for status). The `Handler`'s
read inside its locks reads fresh, as now: `first_then_fresh(first, read)` gives the `Handler` a `read` that returns
the state already read the first time and reads again every later time. `carry_on.approve` passes the reference and
the state it read to `gate.approve`, and so to `answer`, which uses them for its first read instead of resolving
again. Alternative: change `Handler` to take a "first state". Rejected: `Handler` is shared by every command and
knows nothing of runs.

Behaviour is the same because nothing is recorded between the reads: all were before any lock, the checks and the
decision `carry_on.approve` made on its read are the ones `answer` made again on the same state, and the read inside
the locks, which decides what is recorded, still reads fresh.

### D3. `apply` takes its caller's check

`Vcs.apply(diff, checked: Applicability)`. The git adapter refuses as before when `checked` doesn't apply (naming its
failing files), applies nothing when `checked.files` is empty, and otherwise runs `git apply`. git's apply is atomic:
when the working tree changed after the check so a hunk no longer applies, it applies nothing and exits non-zero,
which the adapter reports as `vcs.failed` with git's message (it names the file). Before this change, the adapter's
second check would have named the files instead. Both refuse with `vcs.failed`, leaving every file as it was;
`handling` already turns an earlier conflict into `run.changes-conflict` from its own check, which is unchanged.

`checked` is required, so no caller can skip the check. Alternative: an optional `checked` that falls back to
checking. Rejected: an optional argument lets a new caller ask twice without noticing.

### D4. A file-states reader located once

`Vcs.file_states_in(directory) -> FileStates`, where `FileStates` is a callable `(at: str | None = None) ->
Mapping[str, str]`. The git adapter's reader runs `rev-parse --show-toplevel --show-prefix` on its first call and
keeps the answer for its later calls; the files adapter's reader walks the directory as `file_states` does.
`file_states(directory, at)` stays as the one-shot form (a fresh reader, read once), so its many tests keep their
meaning. `perform` makes one reader per run's audit and gives it to `start` and `now`. The reader lives as long as
the run's audit, inside one command.

The location is read on first use, not when the reader is made, because the audit is set up before the worktree
exists. Alternative: a `layout` argument to `file_states` (leaks git's layout into the port).

### D5. The counting test

`packages/troupe/tests/integration/test_git_once_per_command.py` runs `config set`, `perform` and `approve` through
the in-process CLI with `GIT_TRACE` pointed at a file, and reads each command's git commands from it (`trace:
built-in: git ...` lines; git runs no external commands for these). `GIT_TRACE` shows no directory, so a repeat is
a repeated argument list; the few commands run in more than one directory (the theatre and a worktree) are told apart
by the test spying on `subprocess.Popen`'s `cwd` too. The test checks the spy saw every command git traced (leaving
out any a git command started itself), so nothing reaches git unseen. The test then fails on any argument list in the same directory
seen twice, unless an allowlist entry matches it, each with its reason:

- the branch-and-HEAD read (`rev-parse HEAD --symbolic-full-name ...`, `rev-parse --git-common-dir --git-path HEAD
  ...`): the adapter's own token cache, which reads again when a read was racy (vcs spec, "A state read at a racy
  time is read again"), so its count depends on timing;
- perform's merge lookup and unmerged listing, twice: the rehearsal sync and the real sync (D1, decided 2026-12-02);
- the worktree snapshot (`for-each-ref`, `rev-parse --git-common-dir --git-path config.worktree --git-path hooks`),
  twice: before and after the run, compared to see what the run changed in shared state;
- `add -A` and `write-tree` in the worktree, twice: filling the worktree, then capturing the run's work.

A further test checks each bounded allowlist entry still repeats in `perform`, so a reason that stopped being true
can't hide the next repeat. It also pins each scenario of the spec's new requirement: one merge lookup in `config set`, two in `perform`, one
`apply --numstat` and one `apply --check` in `approve`, and one `rev-parse --show-toplevel --show-prefix` in the
worktree. `test_runs_read_once.py` counts `read_runs` calls outside and inside the settle lock for approve, reject,
accept, discard and diff (store reads aren't git commands while the token is unchanged, so `GIT_TRACE` can't see
them).

### D6. Differential tests against main

Each touched path has a test that passes on main before the change and after it: the merge sides of several
directories, compared with each directory asked alone over the merge states the existing tests build (in progress,
committed clean, conflicted, octopus, none); `apply` refusing a diff that doesn't apply, naming the files; and the
audit's start and end states. The new requirement's counts are the only expected difference.

## Risks / Trade-offs

- [The allowlist hides a real repeat] → each entry names one argument list and its reason, and the test pins the
  counts the spec states, so a new caller of an allowlisted question would still change a pinned count where one is
  pinned. The orchestrator asked for every reason to be true; each was checked against the stacks in the profile.
- [`GIT_TRACE` format changes across git versions] → the test reads only `trace: built-in: git ` lines, stable
  since git 2.x, and fails loudly (no commands read) rather than passing when it finds none.
- [A race between check and apply now gives git's message rather than the named files] → same code, nothing changes;
  the new spec scenario covers it.
