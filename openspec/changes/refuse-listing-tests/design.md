# Design

## Context

`projection.refuse(plan)` raises one `TroupeError` for a `Plan`: `config.unknown-file` when it met unknown files,
then the conflicted refusal (`_conflicted`, tested already), then `config.file-not-troupes` for files git merged from
troupe's versions, then for any other refused file. Each lists its files joined by `", "`, sets `path` to the first,
and lists every path in `details["paths"]`. The existing tests go through `flush` with one file each, and check the
code, the paths and fragments of the fix.

The survivors (#712): the separator (`"XX, XX".join`, or `listed = None`) on the three listings; `path=None` or
dropped on the three errors; and the problem text of the merged and other refusals.

## Goals / Non-Goals

**Goals:** each of #712's 15 survivors is caught by a unit test named for what it checks, asserting the exact text a
user sees.

**Non-Goals:** changing any message; the conflicted refusal, which #712 doesn't list; other modules.

## Decisions

### D1. Call `refuse` directly with a built `Plan` of two files

A `Plan` is a frozen dataclass of `Action`s and unknown paths, so each shape is built in one line, with no theatre:
`Plan(unknown=(a, b))`, two `Action(path, "refuse", MERGED, ...)`, two with `"troupe didn't write it"`. Each test
asserts `code`, the whole `problem` and `fix`, `path` (the first file), and `details`. Two files make the separator
show; the whole problem catches the problem-text and `listed = None` mutants; `path` catches the dropped path.

A test that the merged shape wins over the other refused files when both are present pins the order of `refuse`'s
branches too.

Alternative: through `flush` on a theatre with two edited files. Rejected: slower, and it adds nothing the shape needs;
the existing `flush` tests already cover how a plan gets its refusals.

## Risks / Trade-offs

- [The tests pin whole messages, so rewording one means editing a test] → intended: the message is what the user sees,
  and the issue asks for exactly that.
