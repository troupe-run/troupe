# Proposal

## Why

troupe#604: a troupe command asks git the same question more than once within one decision. #587's `GIT_TRACE`
profile found the "merge in progress?" check (`rev-parse --git-path MERGE_HEAD` and `rev-parse HEAD^@`) runs once per
config folder, so 3 times in a sync, and settling commands read the runs twice before deciding. A profile of main on
2026-12-02 found two more of the same kind: approve checks its diff twice (`git apply --numstat` and `--check`), and a
run's effects audit asks for its worktree's layout (`rev-parse --show-toplevel --show-prefix`) once at the start and
again at the end. Each costs a git process on every command. The owner's decision (2026-12-02) is to work each answer
out once per command and pass it down, with no cache that outlives a command.

## What Changes

- The VCS port reports merge sides for several directories in one call. The git adapter looks up the merge (the merge
  in progress, else HEAD's merge commit) once for them all, and lists their unmerged and merged paths in one command
  each. A config sync asks once for all three config folders: the merge check runs once per sync instead of 3 times.
- A settling or answering command (accept, discard, approve, reject) and `diff` read the runs once to resolve the
  reference and pass them to the first read of the performance's state. The read inside the command's locks still
  reads them again, as it must, so a race gives a refusal.
- Applying a run's work takes the check the caller has just made, instead of the adapter checking again. git's own
  apply is still all or nothing.
- A run's effects audit locates its workspace in the repository once, and reads the start and end states from it.
- A test counts the git commands `config set`, `perform` and `approve` run, and fails when any command repeats a
  question, except for repeats allowlisted with a reason each (a re-read inside a lock, a snapshot before and after
  the run, the adapter's own branch-and-HEAD reads).
- perform keeps its two syncs (a rehearsal, then the real one): each reads the merge state once, so perform asks it
  twice. Reusing the rehearsal's answer would act on a state read moments earlier (decided 2026-12-02).
- No change to what any command does or prints.

## Capabilities

### New Capabilities

### Modified Capabilities

- `vcs`: merge sides are asked for several directories at once and the merge is looked up once for them; the git
  adapter applies a diff given the check its caller made, without checking again; a command asks git each question
  once, except where it reads again on purpose.

## Impact

- `troupe.core.vcs.Vcs`: `merge_sides_under` takes one or more directories; `apply` takes the `Applicability` its
  caller read; `file_states_in` gives a file-states reader located once. Both adapters (`troupe-vcs-git`,
  `troupe-vcs-files`) and the test doubles that implement these change with it.
- `troupe.core.config.projection.merges`, `troupe.core.runs.handling` (`resolve_command`, `settle`, `answer`,
  `diff`, `Effects.apply`), `gate.approve` and `carry_on.approve`, and `troupe.core.runs.perform` (the
  declared-effects audit).
- New tests: the git-call count and the runs-read count in `packages/troupe/tests/integration/`, and merge sides
  asked together in `packages/troupe-vcs-git/tests/integration/`. #587's tests (`test_flows_matrix`, `test_flows_*`)
  are left alone.
