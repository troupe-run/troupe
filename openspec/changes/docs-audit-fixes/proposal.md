# Proposal: docs-audit-fixes

## Why

The docs audit of 2026-12-10 found pages and runner READMEs that say a shipped feature is missing, or promise one
troupe ruled out (troupe-run/troupe#746). It also found that nothing published says what an agent's environment
holds or which limits a run is held to (troupe-run/troupe#748). Main has moved since the audit: #753 (run limits) and
#754 (environment pass-through) already put a limits table and the pass-through rules into
`performances-and-runs.md`, so some items are already fixed, and the rest are checked against main's code and specs
rather than the audit's text. 0.6.0 ("Cues") is the release that ships these features, so its docs should describe
them truthfully.

## What Changes

Each audit item, as main stands on 2026-12-14:

- **Glossary.** Escalation's row stops saying "Not built yet" (mid-step `ask` shipped in #654). The `tool` and
  `question` rows cover mid-step tools: an agent offered `wait`, `wait-until`, `ask` or `wait-for` calls them in its
  own step, and an agent's question is a question like a flow's.
- **Rehearsal.** `performances-and-runs.md` stops calling rehearsal unbuilt: `--rehearse` exists on every command that
  changes something.
- **Research steps.** `principles.md` stops promising "the research steps your theatre defines" (#126 Q6 ruled them
  out; `escalation.md` agrees), and `what-is-troupe.md` says the agent's instructions can tell it to research. The
  docs check's research-steps rule covers every page, not only the glossary's escalation row.
- **Gates page.** It stops saying escalation "will raise a cue (#126)": a question is already a cue.
- **Performances page.** `Run.Paused`, `Run.Resumed` and `Run.Answered` cover an agent's mid-step pause, not only a
  tool step's.
- **Runner READMEs.** All five that list pausing tools (claude-code, ollama, anthropic, mistralrs, openai) name every
  one an actor can list: `wait`, `wait-until`, `ask` and `wait-for`. A check fails when a README misses one.
- **Layout trees.** `theatres.md`'s config tree gains `flows/`, `sources/` and `theatre.yaml`; `first-theatre.md`'s
  gains `sources/` and `theatre.yaml`.
- **Hand-edit page.** Its opening and its renaming section cover flows (and say where sources and the theatre's
  settings are written): `troupe config mv flows.review flows.check` and a hand move of a flow's file are renames too.
- **Changelog page.** The anthropic, mistralrs, ollama and openai runners and the plugin SDK have released, so the page
  links their changelogs. A new rule in the docs check: a part with a release tag must have its changelog linked.
  `troupe-source-github` has no release yet and stays named.
- **Tool inputs and outputs.** `build-a-flow.md` gets a generated region listing each tool's inputs and outputs from
  the tools' own declarations, so `wait-until`'s outputs (`until`, `due`, `resumed`, `early`) and every other tool's
  are there and can't drift. The page says that a mid-step `wait-until` takes `until` as a datetime with an offset,
  and no `zone`.
- **CLI overview.** `cli.md`'s prose covers `troupe resume`, `troupe question` and `troupe answer`.
- **Design references.** The events page stops citing internal design decisions ("wait-for design D5"). They come
  from event schema descriptions, so they're removed there, and the docs generator refuses a description that cites a
  design decision.
- **Install page.** `install.md` cites #139 for "not on PyPI". That's correct: #139's decision comment records it.
  Left as it is.
- **The stripped environment (#748).** `runtimes.md` and `roles-and-actors.md` say an agent's tools see only what the
  runner gets, why, and to list what they need in `env`, linking the full rules in `performances-and-runs.md`.
  `performances-and-runs.md` adds why, and a region generated from troupe's runner table lists the variables each
  of the six runners gets (only Claude Code's README listed them, and the page named four runners in prose).
- **Run limits (#748).** `roles-and-actors.md`'s and `escalation.md`'s "its time limit" link the limits table, and
  `runtimes.md` links it, saying a runtime sets no limits of its own. `performances-and-runs.md` adds the fixed
  timings that aren't run limits but that a user notices: the worktree notice after 2 s, `logs --follow`'s 1 s check
  that its run is still going, and a runner's warm-up's 2 min, each named as not settable. It also says each runner's
  own network and model-load limits are fixed in the runner, and links #750, which plans them as runtime settings.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `user-docs`: the glossary's escalation row doesn't say it isn't built; no page promises research steps troupe
  defines; a released part's changelog is linked; generated reference carries no internal design references; the
  tools' inputs and outputs are a generated region; what each runner gets from the environment is a generated
  region; each runner README that describes pausing names every tool an
  actor can list (the READMEs are what the docs link for each runner).

## Impact

- Docs: `docs/prompt-book/glossary.md`, `docs/prompt-book/cli.md`, `docs/prompt-book/events.md` (regenerated),
  `docs/programme/principles.md`, `docs/programme/what-is-troupe.md`, `docs/the-company/performances-and-runs.md`,
  `docs/the-company/gates-and-decisions.md`, `docs/the-company/theatres.md`, `docs/the-company/roles-and-actors.md`,
  `docs/the-company/escalation.md`, `docs/opening-night/first-theatre.md`, `docs/stagecraft/hand-edit-config.md`,
  `docs/stagecraft/build-a-flow.md`, `docs/stagecraft/runtimes.md`, `docs/backstage/changelog.md`.
- READMEs: `plugins/runner-{claude-code,ollama,anthropic,mistralrs,openai}/README.md`.
- Schemas: descriptions only, in `protocol/schemas/events/run-{ended,observed,paused,resumed}.schema.json` and
  their packaged copies. No field, type or rule changes.
- Checks: `scripts/docs_reference.py` (`tools` and `runner-environment` regions; refusing design references), the
  user-docs vocabulary, changelog, reference and fixed-timings tests, and a runner README test.
- The website builds `/docs` from `docs/`: no page is added, moved or renamed, and front matter is unchanged.
- Out of scope: #747 (value-type and error/notice references, nested config objects) is its own change.
