# Design: docs-audit-fixes

## Context

The 2026-12-10 docs audit (#746, #748) was written against main of that day. Since then #753 and #754 merged, and
`performances-and-runs.md` already has "What a run's runner gets" (the pass-through rules) and "A run's limits" (a
table of every settable limit, its default, what happens at it and how to change it). Each audit item was re-checked
against main on 2026-12-14. The proposal lists the outcome per item. This design covers the parts that are more than
an edit to prose: the checks, and where each fact's single source is.

## Goals / Non-Goals

**Goals:** every audit item fixed, or left with a reason; a check for each claim that could come back (the glossary,
research steps, pausing tools in READMEs, released changelogs, design references, tool outputs); facts that have a
source in the code rendered from it, not copied.

**Non-Goals:** #747's references (value types, error and notice codes, nested config objects), which are their own
change; making any fixed timing configurable (#752's audit); a change to troupe's behaviour.

## Decisions

### D1. The tools' inputs and outputs are a generated region on build-a-flow

`wait-until`'s outputs were missing because build-a-flow lists tool outputs by hand (only `wait`'s). Each tool's
declaration (`packages/troupe/src/troupe/core/tools/<name>.json`) already holds its inputs and outputs, each with a
description and a value type. `scripts/docs_reference.py` gains a `tools` region on `stagecraft/build-a-flow.md`,
rendered from `troupe.core.tools.available()` and each declaration: per tool, its description, then a table of inputs
(name, required, type, what it is) and one of outputs (name, type, what it is). The mid-step form (`midStep` in a
declaration, where `wait-until` takes `until` as a datetime with an offset, and no `zone`) is rendered too, so the
"mid-step `until`" item is generated rather than written. The hand-written list of `wait`'s outputs is replaced by a
link to the region.

Alternative: write `wait-until`'s outputs in prose next to `wait`'s. Rejected: the next tool output would drift the
same way, and the declarations are already the source.

### D2. Design references are removed at their source, and the generator refuses new ones

The events page's design references come from event schema descriptions. The generator could strip them, but then
the schemas (published as the protocol) would still carry text no reader can follow, and a stripped sentence can read
oddly. Instead the five references in `run-observed`, `run-paused` and `run-resumed` are removed from the schemas
(and their packaged copies, kept in step by `scripts/package_schemas.py`), and the generator raises `ReferenceError`
for any description it renders that matches `<name> design D<n>` (or `D<n>` alone after `design`), naming the
schema, the field and the reference. That makes the docs check fail at once if one comes back. Schemas the docs don't
render (client and error schemas) keep their references; #747 meets the error schemas when it renders them.

### D3. Research steps are checked on every page

The vocabulary test's glossary rule (escalation mustn't say troupe defines research steps) moves to a scan of every
page: a line fails when it says troupe or a theatre *defines* or *runs* research steps
(`research steps (your|the|a) theatre defines`, `runs the research steps`, `troupe's research steps`). The escalation
page's "troupe defines no research steps" doesn't match. The glossary rule keeps its own check (it also catches
"Not built yet" now), and a test feeds each pattern a sample line, so the scan is shown to catch what it's for.

### D4. A released part is one with a release tag

The changelog spec deliberately lets a first release pull request pass with the part only named, because the release
PR writes the changelog before the tag exists. "Released" is therefore read from the tags: a part is released once
`git tag -l '<component>-v*'` lists one. The release PR passes (no tag yet); the first PR after it fails until the
link is added, which is the nudge #746 asks for. CI's checkout uses `fetch-depth: 0`, which fetches tags. A clone with
no tags at all would make every part look unreleased and the check pass vacuously, so with zero `*-v*` tags the check
fails, naming `git fetch --tags`. Tag names come from release-please's `component`s, which the changelog test already
reads.

### D5. Pausing tools in READMEs come from the tool names

A unit test (marked `docs`) reads each runner README's pausing section (`## Pausing` or `## Pausing mid-step`), and
requires every name in `troupe.core.tools.available()` to appear in it in code (`` `ask` ``). The scripted runner's
README describes pausing in its step table instead; it already names `wait`, `ask` and `wait-for` and the test covers
it by its table row. A README with no pausing section is skipped only when its runner doesn't offer `resume`. All six
do, so all six are checked.

### D6. Fixed timings are named, not made settable

#748 lists the worktree notice (2 s, `WORKSPACE_ANNOUNCE_AFTER_SECONDS`) and the following lease check (1 s,
`LOGS_LEASE_CHECK_SECONDS`) as limits. Neither stops or fails a run: one is when troupe says a worktree step is slow,
the other how often `logs --follow` checks its run is still going. They go under the limits table as "Fixed timings",
saying they aren't settable and why they don't need to be, and linking #752 for whether more becomes settable. The
values are written in prose; a test reads them from `troupe.core.defaults` so a changed default fails it.

### D7. The stripped environment is linked where actors and runtimes are configured

`performances-and-runs.md#what-a-runs-runner-gets` stays the one full statement. `runtimes.md` (which says a key
reaches the runner as `TROUPE_RUNTIME_CREDENTIAL`) and `roles-and-actors.md` (where an actor's config is described)
each get a short paragraph: a run's runner, and the tools its agent runs, get only the variables troupe knows the
runner needs, so `GITHUB_TOKEN`, `AWS_*`, `DATABASE_URL` or a virtual environment don't reach `Bash(uv run pytest *)`
unless the actor's `env` lists them. Why: so a secret in your shell reaches an agent only when config names it. Each
runner README already lists what its runner gets.

## Risks / Trade-offs

- **The changelog check fails the first PR after a first release.** Accepted: that PR adds the link (a one-line
  edit), and the alternative is the page silently staying stale.
- **A clone without tags fails the docs check.** Accepted, as a malformed input is an error: the message names
  `git fetch --tags`. CI and every worktree have tags.
- **Editing schema descriptions touches the protocol package.** Only descriptions change, so the protocol's version
  doesn't need a feature or fix; the commit is `docs(protocol)`.
