# Design

## Context

`error.schema.json` is one draft 2020-12 document: `$ref: #/$defs/fields` (code, problem, fix, path),
`unevaluatedProperties: false`, and a `oneOf` of 116 branches, one per code, each
`{"properties": {"code": {"const": ...}, "details": ...}, "required"?: ["details"]}`. Codes are unique. The file is
written as `json.dumps(indent=2, ensure_ascii=False)` plus a newline.

Who reads it:

- Other schemas refer to it by relative path: `runner/errors.schema.json` and each runner plugin's
  `errors.schema.json` (`#/$defs/fields` only), `events/run-ended.schema.json` and `client/run.schema.json` (the
  whole schema).
- troupe's runtime registry (`troupe.core.schemas`) and the tests' registry (`protocol_schemas.registry`) load every
  `*.schema.json` under the protocol directory recursively, by `$id`. `scripts/package_schemas.py` copies every
  `*.schema.json` recursively and checks the copy. The wheel ships the package's `protocol/` directory whole.
- `catalogues.branches(name)` reads the top-level `oneOf` as code → branch; `test_errors`, `test_event_payloads`
  and the protocol guard use it. The guard's `_problems` picks the leaves under the code's branch by its index after
  the first `oneOf` in the error's schema path.
- The six runner harnesses (`plugins/runner-*/tests/*_harness.py`) build a registry from a hand-written list that
  names `error.schema.json`.
- `test_notices` reads `error.schema.json`'s `$defs/fields`, which stays.

## Goals / Non-Goals

**Goals:** every schema file under 49,152 bytes with room to grow; the same `$id` entry point; the same verdict for
every instance; consumers updated.

**Non-Goals:** changing any code, details schema or description; splitting `notice.schema.json` (27 KB, under the
limit); changing how other schemas refer to the error schema.

## Decisions

### D1. One file per code family, under `error/`

`protocol/schemas/error/<family>.schema.json`, `$id` `https://troupe.run/protocol/error/<family>.schema.json`, where the
family is the code's first dotted segment. Each holds `$schema`, `$id`, `title` ("<Family> errors"), a `description`,
and `$defs/codes`, whose `oneOf` is that family's branches as they were, in their old relative order, except their
references. Those were written relative to `protocol/` and now sit in `error/`, so each is rebased: a file reference
gains `../` (`../lineage.schema.json#/$defs/hash`), and `#`, which meant the whole error (five branches nest one, as
`effects.audit-failed` does), becomes `../error.schema.json`. Left as `#` it would mean the family file, which lacks the
fields and the closed object. The families appear in `error.schema.json`'s `oneOf` in the order each first appeared in
the old file.

Why: the rule says where any new code goes without judgement (#553's `performance.elsewhere` goes in
`performance.schema.json`), and the largest family (`config`, ~18 KB written) is far from the limit. Alternatives:
splitting into a few size-balanced files (no rule for where a code goes; files fill up again); moving each details
schema into a `$defs` file and keeping the branches in the top file (116 branches of `$ref`s still grow the top file
by every code, and a code's branch and its details sit apart).

The branches sit in `$defs/codes`, not at the file's root, because a family file isn't a schema on its own: a
branch only refines `code` and `details`, and the closed object and the fields come from `error.schema.json`. The
strictness check (`tests/strictness.py`) walks every document's root by itself, where the branches would be objects
that aren't closed; a definition it checks only where it's used, here under `error.schema.json`'s
`unevaluatedProperties: false`. Teaching the check that a document can be only a fragment was the alternative: a
change to every schema's check for one file's sake.

`error/` rather than `errors/`, so it doesn't read as the runner contract's `runner/errors.schema.json`.

### D2. Nested `oneOf`, meaning unchanged

The top level becomes `oneOf: [{"$ref": "error/<family>.schema.json#/$defs/codes"}, ...]`; each family's `$defs/codes`
holds its branches in a `oneOf`. Old: valid iff the fields hold, exactly one branch matches, and no property is left
unevaluated. New: a family matches iff exactly one of its branches does. Every valid error has a `code` (fields require
it), and only branches whose `const` is that code can match, all in one family (codes are unique), so exactly one family
matches iff exactly one branch matches. In 2020-12, annotations from a passing `$ref` and a passing `oneOf` subschema
reach `unevaluatedProperties`, so `details` is evaluated exactly when it was. An instance without `code` fails the
fields `required` in both. So the verdicts are identical; D3 tests it rather than trusting the argument.

### D3. Proving it: a flat twin, checked on every error the suite makes and on generated ones

The "old" schema is the flat one: the entry point with every family's branches inlined into one `oneOf`, which is
exactly the old file's form, once the rebasing of D1 is undone (`../X` back to `X`, `../error.schema.json` back to
`#`). At this change, the flat schema built from the family files equals main's
`error.schema.json` as JSON, apart from branch order across families (checked once while applying, and its output put in
the pull request; branch order inside a `oneOf` has no meaning).

Two permanent checks keep the split honest as codes are added:

- **The protocol guard** validates each error troupe constructs in the tests against the split schema, as now, and
  also against the flat twin, and fails if the verdicts differ. A full run raises every catalogued code (the
  quality-check requirement), so this covers every code with real shapes.
- **Named cases** with an expected verdict that both must give, including a nested error with a field errors
  don't have (which a nested reference to the wrong file would let through).
- **A property test** generates errors (catalogued and unknown codes, details from each code's own property names
  with arbitrary JSON values, missing and extra fields) and checks the two verdicts agree; plus named cases for each
  refusal (unknown code, no code, extra top-level field, details on a code that allows none, missing required
  details, an undefined detail key).

There are no stored error fixtures or examples in the repository to replay, so these are the corpus.

Alternative: keep a frozen copy of the old file as a fixture and compare against it forever. Rejected: the first
code #553 adds, or any later edit to a details schema, would make the frozen copy wrong, and the test would then
fail on a correct change or need updating with every one.

### D4. Consumers follow the references

- `catalogues.branches(name)` expands a `oneOf` entry that is a `$ref` to another file into that file's branches,
  so its callers keep a code → branch map. It works the same for `notice.schema.json`, which has no references.
- The guard's `_problems` chooses the leaves under the code's branch by (family index, branch index): the index
  after the first `oneOf` in the schema path, and the one after the next `oneOf`.
- The runner harnesses add `sorted((SCHEMAS / "error").glob("*.schema.json"))` beside `error.schema.json`.
- A test checks each family file holds only codes of its family, that every reference in one starts `../`, and that
  `error.schema.json` refers to every file under `error/` and holds no branch in place, so a new family's file can't
  be left out.

### D5. Commit type

A `protocol/schemas/**` change needs a releasing type (the guard's `schema-commit-type`). The split adds published
files but changes no validation, so it is `fix(protocol): ...`: a protocol patch release.

## Risks / Trade-offs

- [A protocol consumer outside troupe that loads only `error.schema.json` by URL breaks] → pre-1.0, no external
  consumers; `protocol/README.md` says to load every file under `protocol/schemas/` by `$id`, as `runner/` and
  `events/` already require.
- [Guard messages change wording] → the guard keeps picking the code's branch, so its messages name the same detail;
  the existing message tests (`test_errors`) run unchanged.
- [The twin doubles the guard's validation cost] → one extra validation per constructed error; measured while
  applying with the unit suite's time before and after.
- [#553 conflicts] → #553 adds one branch; after this lands it adds it to `error/performance.schema.json` instead.
