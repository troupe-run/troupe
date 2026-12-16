# Design

## Context

See proposal.md, "Why". `scripts/docs_reference.py` regenerates marked regions in `docs/prompt-book/` from their
sources, and `--check` (run by the docs tests) fails on a stale region. It already renders the CLI from
`troupe.cli.COMMANDS`, the exit codes from `ExitCode`'s docstrings, and the events and config pages from the schemas
through `_Schemas`, which follows `$ref`s and refuses a field with no description.

Error codes are declared once in `troupe.core.errors.CODES` (code → `ExitCode`) on main, and `TroupeError` refuses a code
that isn't there. Notice codes are declared once in `troupe.core.notices.CODES` (code → meaning). Tests already check
both catalogues match the protocol's schemas both ways. The schemas hold each code's `details`, but no meaning.

troupe.run builds `/docs` from `docs/` with the same front-matter contract and resolves `.md` links between pages; it
needs no list of pages.

## Goals / Non-Goals

**Goals:** a meaning for every error code, kept beside its declaration; the two new pages and the expanded config
objects generated, never hand-kept; a stale page or a missing meaning failing the docs check.

**Non-Goals:**
- Changing any error's or notice's code, exit code, problem text, fix or details.
- Moving meanings into the protocol's schemas (D1).
- Rewording the contributor docs that list codes (`contributing/runs.md` and others). They say where each code is
  raised, for people working on troupe; the code pages are the user's reference.
- Changing what any schema accepts. Schema edits are descriptions only.

## Decisions

### D1. The meaning lives in troupe's catalogue, beside the code's declaration

`CODES` becomes `dict[str, ErrorCode]`, where `ErrorCode` is a frozen dataclass of `exit` (the `ExitCode`) and
`meaning` (one line). `notices.CODES` stays code → meaning. A code is then declared, with its meaning, in exactly one
place, and adding a code without one is caught where it's added.

The meanings make the table about 32 KB, past the size gate's warning, so it moves to its own module,
`troupe.core.error_codes`, and `troupe.core.errors` re-exports `CODES` and `ErrorCode`, so every import of them is
unchanged. `errors.py` keeps only `TroupeError`; the table has room to grow below the gate (coordinator, 2026-12-14).

Alternative: a `description` on each code's branch in `protocol/schemas/error/*.schema.json`. That would reach
clients in other languages, but the codes are declared in troupe's catalogue, which `TroupeError` checks, and
notices already keep their meaning there. Two places for errors (schema) and notices (Python) would be worse than
one rule. Putting the meaning into the schemas can come later, generated from `CODES`, without changing this page.

### D2. A meaning says what the code identifies, read from its call sites

Each meaning is written from every place that raises the code, so it covers all of them, not the first one found.
It's one sentence, present tense, saying what went wrong or what's happening, in the docs' vocabulary, with no
design or issue references (a reader can't follow "design D8"). Notice meanings that cite designs today lose the
citation; the comments above the entries keep the provenance for contributors.

The check: a unit test runs over both catalogues and fails naming any code whose meaning is empty, more than one
line, or cites a design; the generator refuses the same, naming the code and the catalogue it's in. `ErrorCode`
itself doesn't refuse one: it can't name the code it belongs to, and refusing at import would turn the docs check's
named failure into a traceback.

### D3. Two code pages: errors by family, and notices

`docs/prompt-book/error-codes.md` holds the `error-codes` region and `docs/prompt-book/notice-codes.md` the
`notice-codes` region. Errors are grouped by family (the part before the dot), each family a `###` heading so other
pages can link it (`error-codes.md#lock`), with a link to the family's schema and a table: Code, Exit code, Meaning,
Details. Notices are one table: Code, Meaning, Details. Codes are in alphabetical order within a family, families
alphabetical, so the order doesn't depend on how the schemas are split. The Details cell lists each detail field as
`` `name` `` with its kind, marked when it's optional, or "None" when the code's schema allows none.

One page holding both, with each detail field's schema description, came to 63 KB, over the 48 KiB size gate. The
owner's direction is to split rather than exempt, and the coordinator chose (2026-12-14) two pages with the details
lean: the field descriptions stay in the schemas each page links. The error page is then about 40 KB and the notice
page about 10 KB. The other options were three pages (errors split by family group) or one lean page at about
43 KB, with room for few more codes.

The generator takes the catalogues through `Sources` (as it takes `COMMANDS`), so tests can replace them to show a
region going stale or a meaning going missing.

### D4. The value-types page: one section per type, in the declaration's order

`docs/prompt-book/value-types.md` holds one generated region, `value-types`. For each branch of the declaration's
`oneOf` it gives a `###` heading of the type's name (`number`, `yes-no`), the declaration's description, the
declaration's field table (from its `*Fields` definition), and what troupe records (the matching `value*`
definition's description and fields). A section after them lists the forms the fields refer to (Duration, Date,
Today-relative bound, Time of day, Datetime, Zone, Label, Consequence, Option), each with its description, and a
field whose kind is one of them names it with a link to that section. The page's prose, outside the region, says
where declarations are written and that a malformed one is refused, naming the field and what's valid. The
recorded values' `value` fields get a description in `value.schema.json`. A `type` field reads "Always `x`." from
its const. A list with no description of its own (`options`) reads from its items' definition ("A list of at least
2. Each: One of a choice's options.").

The declarations' own descriptions, and the fields of their `*Fields` definitions, are left as they are. The `ask`
tool's `answer` input embeds the declaration schema, so an agent reads those same descriptions. Two fixtures pin that
input (`troupe-plugin-sdk/tests/ask_pausing.json` and `tests/fixtures/mid-step-unchanged.json`, which is never
regenerated to follow a change). How a value is written is given by the Forms section, from the form definitions'
descriptions, which the declarations link to.

### D5. Nested config objects: expanded once, linked from each field

After each config file's table, the generator expands every object a field holds that has properties, `oneOf`
object branches, or a map's value object, as a `####` table of its own, recursively, each object once, identified by
the file and JSON pointer it resolves to. A field's Holds cell then links its table: `object ([Questions](#questions))`.
Two different objects with the same title get distinct headings, qualified by the file that holds them
("Runtime's credential", "Source's credential"), so anchors never depend on the slugger's numbering. A map says what
each name's value holds. Definitions from `value.schema.json` aren't expanded here: they link to the value-types
page (`value-types.md#…`).

The link check skipped generated regions, when none emitted a link (user-docs design D7 gives no other reason, and
every page passes with them read). It now reads them, so a generated link to a missing heading fails like a written
one; links in code still aren't read. The generator makes no anchor by numbering: every heading it emits is unique
on its page.

### D6. Both new pages are written and not prerelease

Both pages describe what troupe does today, so they're `status: written`, `prerelease: false`, with a title and
description like the other prompt-book pages. Being plain pages under `docs/prompt-book/`, the site builds them
without changes.

### D7. No requirement lands in a spec another worker is splitting

The deltas modify `user-docs` and `protocol` only. Neither is among the specs track-c-62 is splitting (cli,
quality-check, questions, claude-code-runner, anthropic-runner).

## Risks / Trade-offs

- [About 150 meanings in one diff is a lot to review] → They sit in one file, one line each beside their code, in
  the existing order, so the diff reads as a list. If review finds it too much, the owner can ask to split the
  meanings into a change per family before the generator lands.
- [A meaning written from one call site misses another] → D2: each code's every raise site is read; the review
  checks a sample against `grep`.
- [Expanding nested objects makes the config page much longer] → Each object appears once, and links replace
  repetition; the page stays one reference users search.
- [Schema description edits could change generated models' docstrings] → Regenerate with
  `scripts/generate_models.py` and commit what it produces; `--check` catches a miss.
