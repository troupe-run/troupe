# Tasks

## 1. A meaning for every code

- [x] 1.1 In `troupe.core.errors`, add `ErrorCode` (frozen: `exit`, `meaning`); make `CODES` map each code to one,
  and `TroupeError.exit_code` read `.exit` (design D1). Every code keeps its exit code. Verify with unit tests: each
  code's exit code equals main's (the usage codes pinned from main's `CODES`), and `test_errors.py` passes.
- [x] 1.2 Write each error code's meaning from every place that raises it (design D2), one family at a time. Verify
  a unit test over `errors.CODES` and `notices.CODES`: every meaning is one non-empty line that cites no design
  (`design D`, `#<n>`) and ends with a full stop; and spot-check ten codes' meanings against `grep` of their raise
  sites, listed in the PR description.
- [x] 1.3 Reword the notice meanings that cite designs (`run.passthrough-unset` and any other), keeping the
  citation in a comment. Verify with the test from 1.2.

## 2. The error and notice code pages

- [x] 2.1 Add `error-codes` and `notice-codes` regions to `scripts/docs_reference.py`, taking the catalogues through
  `Sources` and details from the schemas (design D3); refuse a code with no meaning naming it and where it goes.
  Verify with reference tests: the regions list every code in both catalogues with its exit code and meaning; a
  replaced catalogue with a new code makes `--check` fail naming the page and the region; a code
  with an empty meaning is refused naming the code; a code with no details says "None", and one with an optional
  detail marks it.
- [x] 2.2 Write `docs/prompt-book/error-codes.md` and `notice-codes.md` (front matter per design D6, prose saying
  what a code, problem, fix and details are, and how surfaces use the code), generate them, and link both from
  `cli.md`'s Errors section; each family on the error page links its schema. Verify the
  user-docs tests (front matter, links, reference) pass and `uv run scripts/docs_reference.py --check` exits 0.

## 3. The value-types page

- [x] 3.1 Give every field `value.schema.json`'s declarations and values use a description where it lacks one
  (descriptions only), and regenerate generated models if they change. Verify `uv run scripts/generate_models.py
  --check` exits 0 and the value and protocol tests pass.
- [x] 3.2 Add the `value-types` region (design D4): a section per declaration branch in order, its fields, what's
  recorded, and the forms section, with field kinds linking their form. Verify with reference tests: every type in
  the declaration's `oneOf` has a section listing every field of its `*Fields` definition (the issue's list: number
  `precision`, `min`, `max`, `unit`; duration and date `min`, `max`; time `zone`, `min`, `max`; datetime `min`,
  `max`, `offset`; yes-no `consequences`; choice `options`, `several`, `other`); a schema description edit makes the
  check fail naming the page and region.
- [x] 3.3 Write `docs/prompt-book/value-types.md` (front matter per D6, prose on where declarations are written and
  that a malformed one is refused), generate it, and link it from build-a-flow's inputs, an actor's outputs and ask
  sections, and roles-and-actors' outputs paragraph. Verify the user-docs tests pass and `--check` exits 0.

## 4. Nested config objects

- [x] 4.1 Expand nested config objects in the `config` region (design D5): each once by file and pointer, linked
  from each field that holds it, maps saying what a name's value holds, distinct titles qualified by their file, and
  value-schema definitions linked to `value-types.md`. Add descriptions to config schema fields the expansion finds
  without one. Verify with reference tests: Outputs, Questions, Credential, Prices, Inputs and each step kind have a
  table; Run limits appears once though actor and theatre both hold it; the actor's and theatre's different
  Questions each get a table headed by their file; a field's Holds cell links its table.
- [x] 4.2 Make the link check read generated regions too (design D5), and change its test of what isn't read to
  code only. Verify a crafted generated region with a broken anchor fails naming the page, link and line, and every
  page passes.
- [x] 4.3 Regenerate `config-schema.md`. Verify `--check` exits 0 and the user-docs tests pass.

## 5. Integration

- [x] 5.1 Run the full check with the slot (`uv run scripts/check.py`). Verify it passes.
- [x] 5.2 Confirm the website builds the new pages: run the website's troupe docs sync against this branch's
  `docs/` if it can run locally, or check the pages against `scripts/troupe-docs-lib.mjs`'s front-matter contract and
  link rewriting, and say which in the PR.

## Workflow follow-up

- Draft PR closing #747; act on Claude's review; mark ready; archive; ready-to-queue to the coordinator.
- After the merge: comment on #747 with the PR and archived change; check the card says Done.
