# Proposal: every-cue-page

## Why

0.6.0 ("Cues") adds tool steps, pausing, questions, step references, agent outputs and the `wait-for` source across
slices #646–#657. Each slice documents its own part in `build-a-flow.md` and the company pages, but nothing shows
them working together in one flow. `build-a-flow.md` is `prerelease: true` and the docs tests don't run its commands,
so nothing stops what it says from drifting away from what troupe does. The owner decided on 2026-12-05 to add a
tested walkthrough to 0.6.0 (troupe-run/troupe#672).

## What Changes

- **A new page, `docs/stagecraft/walk-through-every-cue.md`.** It builds and performs one flow, `release`, in a new
  git repository, using only the scripted runner, so a reader needs no account and no model. The flow uses every kind
  of cue:
  - `writer` declares an output, `settle`, and sets it with `Output`.
  - A `wait` step takes its `for` from that output. `troupe status` shows `waiting until …`, and
    `troupe resume --now --reason` cuts the wait short.
  - An `ask` step asks director a question. `troupe question` shows it, a wrong answer is refused with its fix, and
    `troupe answer` carries the flow on.
  - A `wait-for` step waits for a pull request, given as the flow's input `pr`, to merge. `troupe diff` shows the
    work so far while the flow waits. `troupe resume` is refused while the pull request is still open, then carries
    the flow on once it has merged.
  - `reviewer` reads `writer`'s step with `Steps`, waits mid-step with `wait`, and is resumed with `--now`. Its work
    then waits at its gate for director, and `troupe diff` and `troupe approve` keep it.
  - A second performance is stopped with `troupe discard`.
- **Show what the reader sees.** Each command's output that matters is shown as troupe prints it, including the
  refusal of a wrong answer with its fix. The docs test checks that every shown line is one troupe printed, with only
  ids and clock times masked.
- **A new docs test runs the page line by line** on Linux, macOS and Windows, as `first-performance.md`'s are run. It
  asserts the page's commands are exactly the ones it runs. The `github` source is pointed at a stand-in for GitHub's
  GraphQL API through `TROUPE_SOURCE_GITHUB_ENDPOINT`, the reader's own override. The page says what a real run needs
  instead: a pull request in a GitHub repository, and a token from `gh auth login` or `GITHUB_TOKEN`.
- **Link the page from the glossary** for cue, question and waiting, and from `build-a-flow.md`.
- **The docs navigation.** The site's sidebar lists every page under `docs/stagecraft/`, and puts a page its order
  doesn't name after the ones it does, sorted by title. So the page appears in Stagecraft with no other change.
  troupe-run/website#217 places it straight after Build a flow, in the website's `docs-nav.ts` (coordinator
  decision, 2026-12-13).

Found while writing it: an `ask` step's `answer` and `recommendation` inputs read as `None` in `troupe status`, briefs
and `Steps` (troupe-run/troupe#767). The page doesn't show that line, and doesn't work around the bug. #767 fixes it.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `user-docs`: adds a requirement that a stagecraft page walks one flow through every cue, with each of its commands
  run as written by the docs check, and the glossary linking to it for cue, question and waiting.

## Impact

- `docs/stagecraft/walk-through-every-cue.md` (new), `docs/prompt-book/glossary.md`, `docs/stagecraft/build-a-flow.md`.
- `packages/troupe/tests/integration/test_user_docs_pages_integration.py`, or a new docs integration test beside it
  marked `docs`, and `user_docs_pages_shared.py` for the shared names.
- No change to troupe's behaviour, its CLI or its schemas.
- #673 (rehearse every cue) is separate: this page doesn't show `--rehearse`.
