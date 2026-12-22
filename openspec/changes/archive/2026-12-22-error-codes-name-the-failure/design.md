# Design

## Context

The motivation is in proposal.md, under Why. These are the refusals involved:

- `cli/config.py` `_assignments` raises `config.invalid` for a `path=value` with no `=`. It names the argument by its
  position only, because a value typed after a space is read into the path (config-commands, "A refused config value
  is repeated nowhere").
- `cli/commands.py` `_inputs` raises `performance.input-refused` for an `--input` with no `=`, named the same way.
- `core/config_paths.py` `_malformed` raises `config.path-malformed`. `CODES` gives it `ExitCode.FAILURE`. Its only
  callers parse argv in `config set/unset/mv/get`.
- `troupe_vcs_git/worktrees.py` `remove_worktree` turns the `OSError` from `remove_tree` into `vcs.failed`, with the
  details `{"command": "git worktree remove --force --force <path>", "exitStatus": 128}`. Its callers in core
  (`core/runs/changes.py` `sweep_worktrees`, the settle path, and `core/runs/perform.py` when a step builds on a
  worktree) catch any `TroupeError` and announce the `workspace.not-removed` notice. The notice's details are
  `{worktree}`, a path relative to the theatre.
- `usage.invalid-value`'s details schema requires `command`, `argument` and `value`. The parser's `_invalid_value`
  always has a value it can repeat.

## Goals / Non-Goals

**Goals:** each refusal's code names the kind of failure it is, and its exit code follows from that code. No
refused value that may be a secret reaches an error.

**Non-Goals:** the three OS errors under domain codes (#890). Wording changes to any problem or fix text. The
`config set` values that aren't JSON, a boolean or a number stay `config.invalid`, as config-commands' scenarios
name them.

## Decisions

### D1. `usage.invalid-value`'s `value` is optional, and its absence means "may hold a secret"

The schema's `value` property gets a description: "The value as given. Absent when the value may hold a secret, such
as an argument with no `=` that a value typed after a space was read into: `argument` then names the argument by its
position." `required` drops `value`. The owner chose this on 2026-12-22, over a new usage code. Absence carries one
meaning, so it follows the protocol's rule that absent fields are left out and each optional field says what its
absence means.

`argument` holds `path=value <n>` for `config set` and `--input <n>` for `perform`, the same words the problem text
already uses. `command` is `config set` or `perform`, as the parser writes it.

The secret-bearing raise sites build the error directly with `details={"command": ..., "argument": ...}`. They don't
pass the value to a helper that could repeat it. The parser's `_invalid_value` is unchanged.

### D2. `config.path-malformed` keeps its code and details, and exits 2

Only `CODES`' exit changes, from `ExitCode.FAILURE` to `ExitCode.USAGE`. The details (`text`, `offset`, `rule`)
already redact the value, which `usage.invalid-value`'s shape couldn't do, and every spec scenario names this code.
The CLI maps a code to its exit through `CODES`, so no raise site changes.

### D3. `workspace.not-removed` is an error code as well as a notice code

The new error goes in `error/workspace.schema.json`. Its details are `worktree` (string, minLength 1: the absolute
directory the adapter was asked to remove, as `workspace.diff-too-large`'s `worktree` is) and `reason` (string,
minLength 1: the operating system's `strerror`, or the exception's text when it gives none). Its meaning: "A run's
worktree directory couldn't be deleted, for instance because a program has a file in it open." Exit 1. The top-level
`path` stays the directory, and the problem and fix text don't change.

The notice keeps its `{worktree}` theatre-relative details, so error and notice details differ. They live in
separate schemas (`error/workspace.schema.json` and `notice.schema.json`), as `performance.split`'s and
`question.no-longer-fits`'s already do. Sharing the code says it's one failure: the adapter raises it, and core
announces it when it carries on. Another code for the error was considered. It would give one failure two names.

`git worktree remove --force --force` that can't delete the directory reports it, unregisters the worktree anyway,
and exits 255. Its other failures `die()` with 128, which the adapter already allows. So the adapter now allows 255
too, and its own delete that follows raises `workspace.not-removed` with the OS's reason. Otherwise the first try would
be a `vcs.failed` naming git and only a retry would be `workspace.not-removed` (found while building: the existing
test's first try got git's 255). A real git failure that leaves the directory deleted still ends in `git worktree
prune`, whose failure is `vcs.failed`.

Core's callers catch `TroupeError` whatever its code, so they need no change. `vcs.failed`'s meaning drops "or
removing a worktree", and becomes "A version control operation troupe ran, such as a git command, failed or was
refused."

### D4. One breaking commit

The release rules make a schema change `feat`, `fix` or breaking. This is one `fix(protocol)!:` commit. Its
`BREAKING CHANGE:` footer names each changed code: `config.invalid` → `usage.invalid-value` for a `path=value` with no
`=`, `performance.input-refused` → `usage.invalid-value` for an `--input` with no `=`, `config.path-malformed` exits
2, `usage.invalid-value`'s `value` is optional, and `vcs.failed` → `workspace.not-removed` for a worktree directory
that can't be deleted. It touches `protocol/`, `packages/troupe` and `packages/troupe-vcs-git`, so all three
release.

## Risks / Trade-offs

- [A script reads `details.value` of every `usage.invalid-value`] → the schema now says when it's absent, and the
  breaking footer names the change. Nothing in this repository reads it.
- [Making the value optional lets a future raise site leave it out by mistake] → only the two secret-bearing sites
  leave it out. A unit test checks that the parser's own refusal still carries `value`, and that the two sites never
  do, with a canary.
