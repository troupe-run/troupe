# Tasks

## 1. The audition's reviewer and flow

- [x] 1.1 In `troupe.core.audition`, add `REVIEWER`, `FLOW`, the reviewer's character and the reviewer step's
  direction (D2, D4), build each runner's `reviewer` from the same values as its `lead` but its character, and the
  scripted `reviewer` that rewrites `AUDITION.md` (D3). `Audition` carries both actors and the flow, and its
  operations set `actors.lead`, `actors.reviewer` and `flows.review.steps` with the step approvers (D1). Verify: unit
  tests that every runner's audition is valid config (actor, flow and options schemas, flow rules), that `reviewer`
  equals `lead` but its character for every non-scripted runner, and that the flow's steps and approvers are D1's.
- [x] 1.2 Init records them in one change. Verify: `test_init.py` asserts one `Config.Changed` whose entries set both
  actors and the flow, the files `.troupe/actors/reviewer.yaml`, `reviewer.md` (not for scripted) and
  `.troupe/flows/review.yaml`, and both actors' approvers `director`.

## 2. The init protocol and printed steps

- [x] 2.1 Change `InitResult` to `actors` and `flow`, and `PerformStep.actor` to `name` (D5); regenerate the
  `init-result` schema. Verify: client-message tests for an audition's result (actors `lead`, `reviewer`; flow
  `review` with its steps) and plain init's (neither), and the schema check passes.
- [x] 2.2 Print the actors, the flow, both character files and `troupe perform review --direction ...` with D6's note
  in `troupe.cli.init`. Verify: CLI init tests for the text, the perform line, the note naming diff, approve, reject
  and `troupe perform lead`, and each runner's notes unchanged in substance.
- [x] 2.3 The printed steps perform the flow end to end offline. Verify: a CLI init test runs init with
  `--runner scripted`, then each printed step, and asserts both runs succeeded, exit 4 at reviewer's gate for
  `director`, then `troupe approve <performance>` exits 0 with `AUDITION.md` holding the reviewer's content, and
  `troupe perform review --rehearse` once the theatre is committed shows both steps and records nothing.

## 3. The first-run page

- [x] 3.1 Rewrite `docs/opening-night/first-performance.md` in D7's order: the opening says a first performance runs
  a flow; perform `review`; follow it; diff; approve or reject; read the lineage; perform `lead` alone and drop the
  wait; each runner's section performs `review`; "Define your own actor" uses `critic`. Verify: the docs check's
  vocabulary, links and page tests pass (`uv run scripts/check.py`'s docs scope).
- [x] 3.2 Update the first-run docs checks (D8): the Claude Code walkthrough runs perform review, status,
  `logs --follow`, diff, approve and the lineage commands, then `perform lead`, unset approvers and perform lead again;
  the offline, Ollama, OpenAI, Anthropic and mistralrs walkthroughs each write at both steps, exit 4 at reviewer's
  gate and land on approve; the own-actor test uses `critic`. Verify: `test_user_docs_pages_integration.py` and
  `test_user_docs_pages.py` pass.
- [x] 3.3 Update any other page or reference quoting init's output or `troupe perform lead` as the audition's next
  step (`docs/prompt-book/cli.md`, `install.md`). Verify: `grep -rn "perform lead" docs` shows only the single-actor
  section and pages about single actors.

## 4. Whole check

- [x] 4.1 Run `uv run scripts/check.py` (full) with its log kept in the scratchpad, and the live runner suites'
  audition tests where they're skipped without credentials. Verify: the check passes; record which live tests were
  skipped.
- [x] 4.2 Do the done-when by hand with the scripted runner in a fresh repository: `troupe init --audition --runner
  scripted`, then the page's commands. Verify: perform exits 4 at reviewer's gate, approve lands `AUDITION.md`, and
  `troupe status <performance>` shows it `completed`.

## Workflow follow-up

- Draft PR closing #565; act on Claude's review; mark ready; archive on the branch; owner merges.
- After merge: check #565 closed and its card Done.
