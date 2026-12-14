# Proposal

## Why

A user can't look up what troupe's errors and notices mean, or what fields a value-type declaration takes. The docs
mention 24 of the 149 error codes and 10 of the 37 notice codes, and no error code has a stated meaning anywhere:
each call site writes its own problem text. The value-type fields are only in `value.schema.json` and the
value-types spec, and the generated config reference shows nested objects (Outputs, Questions, Credential, Prices,
Inputs, the step kinds) as a bare `object (...)`. Found by the docs audit of 2026-12-10 ([#747]).

## What Changes

- **Every error code gets a one-line meaning, in the code.** `troupe.core.errors.CODES` maps each code to its exit
  code and its meaning, as `troupe.core.notices.CODES` already does for notices. The meaning says what the code
  identifies, whatever a call site's problem text says. An empty or multi-line meaning is refused.
- **A generated error and notice code reference.** A new page, `docs/prompt-book/codes.md`, lists every error code
  by family with its exit code, meaning and details, and every notice code with its meaning and details. The codes
  and meanings come from `CODES`; the details from `protocol/schemas/error/*.schema.json` and
  `notice.schema.json`. Notice meanings lose the design references they cite, which readers can't follow.
- **A generated value-types reference.** A new page, `docs/prompt-book/value-types.md`, generated from
  `protocol/schemas/value.schema.json`: each of the nine types with how it's given, its declaration fields and what
  each means, and the value troupe records. It says that a malformed declaration is refused. Schema fields that
  have no description get one, in the schema.
- **Nested config objects expanded.** The generated config reference follows each object field that has its own
  fields (Outputs, Questions, Credential, Prices, Inputs, Wait for, Run limits, the step kinds, and so on) and gives
  it a field table of its own, once per object, linked from the field that holds it.
- **Linked from where users write these things.** build-a-flow's inputs, ask and outputs sections and
  roles-and-actors' outputs link the value-types page; the CLI page's errors section links the codes page.
- **Checked like the other generated pages.** `scripts/docs_reference.py --check` fails when either new page is
  stale, and the generator refuses a code with no meaning, naming the code and where to add one.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `user-docs`: "The reference pages generate what has a source" adds the value-types page, the error and notice code
  page, and the expanded nested config objects.
- `protocol`: "Every error and notice code is catalogued with its details" adds that troupe's catalogue gives every
  code a one-line meaning, which the reference is generated from.

## Impact

- `packages/troupe/src/troupe/core/errors.py`: `CODES` values become an exit code and a meaning; `TroupeError`
  reads the exit code from them. No error's code, exit code or data changes.
- `packages/troupe/src/troupe/core/notices.py`: meanings reworded where they cite designs. No code changes.
- `protocol/schemas/value.schema.json`, and config schemas where a nested field lacks a description: descriptions
  only, so nothing that validates changes. Generated models are regenerated if their docstrings follow.
- `scripts/docs_reference.py` and its tests; `docs/prompt-book/` gains two pages; `config-schema.md` grows.
- troupe.run builds `/docs` from `docs/`: the new pages carry the site's front matter and their links resolve.
- No spec that track-c-62 is splitting (cli, quality-check, questions, claude-code-runner, anthropic-runner) gains
  a requirement.

[#747]: https://github.com/troupe-run/troupe/issues/747
