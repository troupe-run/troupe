# Tasks

## 1. Checks first (design D3, D4, D5)

- [x] 1.1 Vocabulary: the glossary rule also fails an escalation row that says "not built"; a scan of every page
  fails a line promising research steps troupe or a theatre defines, with samples for each pattern and the escalation
  page's "troupe defines no research steps" passing. Verify: the new tests fail on main's glossary and
  `principles.md`, and pass once 2.1 and 2.2 land.
- [x] 1.2 Changelog: a part with a `<component>-v*` tag that the page only names fails, naming the part and its tag; a
  part with a changelog and no tag passes; no `*-v*` tags at all fails, naming `git fetch --tags`. Verify: unit tests
  with a fake tag list for each case, and the real page fails before 2.6 and passes after.
- [x] 1.3 Runner READMEs: every pausing section names every tool an actor can list (`troupe.core.tools.mid_step()`). Verify: it fails
  on main's five READMEs, naming `ask` and `wait-for`, and passes after 2.5.

## 2. The pages (proposal, per audit item)

- [x] 2.1 Glossary: escalation, tool and question rows cover mid-step tools and asks. Verify: 1.1's glossary tests
  pass, and the every-cue links stay.
- [x] 2.2 `principles.md`, `what-is-troupe.md`: no research steps troupe defines; the agent's instructions can tell it
  to research, then it brings a brief. Verify: 1.1's scan passes.
- [x] 2.3 `performances-and-runs.md`: rehearsal isn't unbuilt; `Run.Paused`, `Run.Resumed`, `Run.Answered` cover an
  agent's mid-step pause and question; why a runner's environment is stripped; "Fixed timings" under the limits table
  (design D6) with a test reading the three values from `troupe.core.defaults`, and the runner-fixed limits linked to
  #750. Verify: the docs tests pass, and the timings test fails with a changed default.
- [x] 2.4 `gates-and-decisions.md`: a question is already a cue, from a flow's `ask` or an agent mid-step. Verify:
  links test passes.
- [x] 2.5 The five runner READMEs name `wait`, `wait-until`, `ask` and `wait-for`. Verify: 1.3 passes.
- [x] 2.6 `changelog.md` links anthropic, mistralrs, ollama, openai and the plugin SDK; `troupe-source-github` stays
  named. Verify: 1.2 and the existing changelog tests pass.
- [x] 2.7 `theatres.md` and `first-theatre.md` trees gain `flows/`, `sources/` and `theatre.yaml` as each lacks them.
  Verify: each matches the file kinds in `troupe.core.config.kinds` (checked by reading it).
- [x] 2.8 `hand-edit-config.md`: flows, sources and the theatre's settings in the opening; flows in renaming, by
  `config mv` and by hand. Verify: claims checked against `core/config/moves.py` (`MOVABLE`) and the config-renames
  spec.
- [x] 2.9 `cli.md`: prose for `troupe resume`, `troupe question` and `troupe answer`. Verify: each claim matches the
  command's help and the pauses/questions specs; the CLI docs tests pass.
- [x] 2.10 `runtimes.md` and `roles-and-actors.md`: the stripped environment and what to do (design D7);
  `roles-and-actors.md` and `escalation.md` link "time limit" to the limits table, and `runtimes.md` links it saying a
  runtime sets no limits of its own. Verify: links test passes.

## 3. Generated reference (design D1, D2)

- [x] 3.1 `docs_reference.py` refuses a rendered description citing a design decision; remove the seven from the event
  schemas and their packaged copies. Verify: a unit test shows the refusal naming file, field and reference; the
  events region regenerates without them; the schema/package sync check passes.
- [x] 3.2 A `tools` region on `build-a-flow.md` from the tools' declarations: description, inputs, outputs and the
  mid-step inputs; replace the hand-written `wait` outputs with a link to it. Verify: a unit test shows the region
  going stale when a declaration gains an output, and `docs_reference.py --check` passes.

- [x] 3.3 A `runner-environment` region on `performances-and-runs.md` from `troupe.core.interim.RUNNERS` (design D8):
  each runner and the variables it gets; the prose no longer names them. Verify: a unit test shows every runner's row
  matching its `environment`, and the region going stale when a runner gains a variable.

## 4. Check

- [x] 4.1 Run the full check (`uv run scripts/check.py`) with the slot. Verify: it passes.
