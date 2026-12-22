# Proposal

## Why

An error's code is how a script tells what went wrong, so a code that names the wrong kind of failure misleads it.
Some refusals do: a malformed command-line argument is reported as a config or performance refusal, or exits 1
instead of 2, and an OS delete that failed is reported as a failed git command, with a made-up `command` and
`exitStatus` (#815, #817). The owner bundled these from the sweep before 0.8.0 (2026-12-22). The sweep found two
more usage errors of the same kind, and the owner folded them in. It also found three OS errors raised under domain
codes, which are #890.

## What Changes

- **BREAKING** `troupe config set` refuses a `path=value` with no `=` as `usage.invalid-value`, exit 2 (was
  `config.invalid`, exit 1). Its problem and fix text stay the same. It still names the argument only by its
  position (#815).
- **BREAKING** `troupe perform --input <x>` with no `=` is refused as `usage.invalid-value` (was
  `performance.input-refused`). Its exit (2), problem and fix text stay the same.
- **BREAKING** `config.path-malformed` exits 2 (`USAGE`), not 1. Every caller parses a path typed on the command
  line, and its meaning already says so. Its details stay the same.
- **BREAKING** `usage.invalid-value`'s `details.value` becomes optional. It's absent when the value may hold a
  secret, and then `argument` names the argument by its position, such as `path=value 2` or `--input 2`.
- **BREAKING** a run's worktree directory that can't be deleted is a new error code, `workspace.not-removed`, exit 1
  (was `vcs.failed`). Its details are `worktree` (the directory) and `reason` (the OS's reason), not a git command
  and exit status that didn't fail. The fix text stays the same. `vcs.failed`'s meaning no longer mentions removing
  a worktree (#817). `workspace.not-removed` is already a notice code, for the same failure when troupe carries on.
  The error and the notice now share it, as `performance.split` and `question.no-longer-fits` already do.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `cli-errors`: a value that may hold a secret is refused with `usage.invalid-value` without the value.
- `config-commands`: a `path=value` with no `=` is `usage.invalid-value`, and a malformed config path exits 2.
- `step-references`: an `--input` with no `=` is `usage.invalid-value`.
- `vcs`: the git adapter refuses a worktree directory it can't delete as `workspace.not-removed`.

## Impact

- Code: `packages/troupe/src/troupe/cli/config.py`, `cli/commands.py`, `core/error_codes.py`;
  `packages/troupe-vcs-git/src/troupe_vcs_git/worktrees.py`.
- Protocol: `protocol/schemas/error/usage.schema.json` and `error/workspace.schema.json`, and the package's copy
  under `packages/troupe/src/troupe/protocol/`. This releases `protocol`, `troupe` and `troupe-vcs-git`.
- Docs: the generated `docs/prompt-book/error-codes.md`, `docs/prompt-book/cli.md`, `contributing/runs.md` and
  `contributing/config.md`.
- Scripts that match on `config.invalid`, `performance.input-refused` or `vcs.failed` for these failures, or on exit
  1 for `config.path-malformed`, see the new code or exit. It's one `fix!:` commit whose `BREAKING CHANGE:` footer
  names each one.
