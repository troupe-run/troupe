# Tasks

## 1. The question schema and its checker

- [x] 1.1 Add `protocol/schemas/question.schema.json` with `asked` and `recorded` (design D1, D2), and its row in
  `protocol/README.md`.
  - Tests: the schema scenarios in questions' "A question's shape is a published schema", and the gate test case.
  - Verify: the protocol strictness tests pass.
- [x] 1.2 `core/questions/`: `ROLES`, the shape checker (schema first, then "a headline alone", then the
  recommendation parsed against the answer type), problems that name the field and what's valid but never the value,
  and building and reading a recorded question (refs resolved, the recommendation typed, `to` and its source) (D3, D5,
  D7).
  - Tests: every refusal, with an assertion that no refused value appears in any message.
  - A hypothesis property test that the schema and the checker agree on what the schema can express.
  - A test that `ROLES` matches each schema's enum.

## 2. The tool contract's shaped fields, and `ask`'s declaration

- [x] 2.1 `tool/declaration.schema.json`: a field is a `oneOf` of typed (`value`) and shaped (`shape`) (D4). The
  registry reads both, refuses a `shape` whose `$id` troupe doesn't carry, records a shaped value as `{shape, data}`,
  and reads it back.
  - Tests: tools' "The tool contract is a published schema" scenarios, and `wait.json` still reading as before.
- [x] 2.2 `core/tools/ask.json` (D4), plus the registry's cross-field check by tool name. `ask` becomes available.
  - Tests: tools' "ask is declared in the contract's shape", and "There are four tool names" (`wait-for` not
    available yet, naming `wait` and `ask`).
- [x] 2.3 `run-started` and `run-ended`: a tool's input and output are each a typed or a shaped value.
  - Verify: the event-schema tests check a recorded ask run's start and end against the schemas.

## 3. `ask` steps in config, and the theatre layer

- [x] 3.1 `config/flow.schema.json`: the `ask` step's `with` refers to the question schema's `asked` properties.
  `config/tool_steps.py` runs the question checker for an `ask` step (D3).
  - Tests: every scenario in questions' "An ask step is checked when the flow is set or swept", and its role
    scenario "A role that can't be asked".
- [x] 3.2 Config kind `theatre` (D8):
  - `protocol/schemas/config/theatre.schema.json`, with config's generated types;
  - `KINDS`, with a flag for a single-group kind;
  - checks, refused renames, and the unknown-kind wording naming every kind.
  - Tests: config's "Config's kinds are…" and "The theatre holds theatre-wide settings" scenarios, set, unset, merge
    and conflict included.
- [x] 3.3 The theatre's file (D8): `.troupe/theatre.yaml` written with its schema named twice, removed when empty,
  in the file-kind registry, and swept.
  - Tests: config-files' "The theatre's settings are projected to their own file" and "Files in config directories
    are known kinds" scenarios.

- [x] 3.4 Beside step-references (merged first): an `ask` step's `with` is never read as references, a
  reference to its shaped `answer` is refused, every step kind may carry an `id`, and `step.json` reads back shaped
  values as `declaration.schema.json`'s `recorded`. Unit tests in `test_config_step_references.py` and
  `test_tool_briefs.py`.

## 4. Recording a question and an answer

- [x] 4.1 `cues.py`'s `AnswerCue`, and `run-paused`'s `answer` branch (D5).
  - Verify: the event-schema tests check a recorded answer cue.
- [x] 4.2 The run aggregate gains `answer`: it comes only after an `answer` cue, at most once, before the end, and
  never beside a resume. A resume comes only after a `time` cue, and a tool's end only after either, or `cancelled`
  (D6). Also add `events/run-answered.schema.json` and the store's topic registration.
  - Tests: pauses' "A paused run records its pause and its resume", and questions' "The question and its answer are
    events with lineage".
- [x] 4.3 Projections: `RunView` reads the answer cue and the answer; the summary's `pause` carries the question and
  `answered` (D13).
  - Tests: client-protocol's "A run summary carries its pause" scenarios.

## 5. Running `ask`

- [x] 5.1 `ToolContext` for every tool's start: the recording, with the machine's zone from `Session.zone` and never
  UTC in its place (owner, 2026-12-06); the theatre's `questions.to` from config at the performance's start; and the
  performance id. `wait` reads only the clock (D5).
  - Verify: the existing wait tests pass unchanged.
- [x] 5.2 `core/tools/ask.py`'s `start` (a tool's outcome gains `failed`, and the notice code
  `question.no-longer-fits`), which resolves `to` and its source, resolves refs, re-checks the
  recommendation and pauses. A recommendation that no longer fits fails the run with a notice (D5).
  - Tests: questions' "A question goes to a role through config's layers" scenarios, "A reference to the diff", and
    "A recommendation that no longer fits when asked".
- [x] 5.3 Perform's driver pauses on an ask: the `Paused` update with the answer cue, the stderr line, the stdout
  headline and commands, and exit 4 (D13).
  - Tests: questions' "Performing a flow that asks", through the CLI.

## 6. The flow decider and answering

- [x] 6.1 `fold`'s `asking` phase and `core/runs/flow_asking.py` (D9):
  - `Answer`'s holder, recommendation and parse refusals;
  - the allowed batch;
  - `Resume` refused with `performance.asking`;
  - approve, reject and accept refused, naming answer and discard;
  - discard and diff shared with `flow_paused`;
  - `performance.not-asking` in every other phase.
  - Tests: questions' "The flow decider has an asking phase", and pauses' modified "Resume is decided by the flow's
    decider", as decider tests on folded events.
- [x] 6.2 Factor resume's "holding the claim, record, drive the rest" into one shared function. Then build
  `core/runs/answer.py` on it, with the home and driven checks, `--rehearse`, and nothing recorded on a Ctrl-C (D11).
  - Verify: the existing resume tests pass unchanged.
  - Tests: questions' "Answering carries the performance on", "A question is answered once, in its home, by its role's
    holder" (the race included, with two answers at once), "Answering can be rehearsed" and "Ctrl-C before an answer
    is recorded leaves the question open".
- [x] 6.3 The brief's ask form, and history's `question.json` and `output.json` (D12).
  - Tests: questions' "The next step's brief" and "Reading the answer's output", and tools' "A tool step's output is
    its brief".

## 7. Client protocol and CLI

- [x] 7.1 Client schemas, Python message types and dispatch:
  - `question-request` and `-result`, `answer-request` and `-result`;
  - `status-result`'s `questions`, and a performance's `answer` cue;
  - `perform-update`'s `Paused` with either cue;
  - `error/question.schema.json`, and `error/performance`'s two new codes (D14).
  - Verify: the messages-against-schemas tests.
  - Tests: client-protocol's "Question and answer are protocol calls" and "Status and perform's updates carry an open
    question" scenarios.
- [x] 7.2 `troupe question <id> [--json]`, rendering the whole brief (D13).
  - Tests: questions' "Troupe question shows the whole brief" scenarios, through the CLI.
- [x] 7.3 `troupe answer <id> [value] [--choice …] [--other …] [--recommended] --reason … [--rehearse]`, with a usage
  code for each shape: no reason, a value given two ways, no value (D10).
  - Tests: every scenario in questions' "Troupe answer records an answer checked against its type", through the CLI,
    and the lazy-loading tests for the two new commands.
- [x] 7.4 Status lists open questions first, and the waiting line for an answer cue. Logs and `status <run>` show
  the question and the answer (D13).
  - Tests: questions' "Status lists open questions first" and "Logs show the question and its answer" scenarios, and
    one status rendering that holds a question, a gate's cue, a wait and runs.
- [x] 7.5 The issue's end-to-end flow, through the CLI:
  1. perform asks and exits 4;
  2. status lists the question;
  3. `question` shows the brief;
  4. `answer yes --reason "looks fine"` runs reviewer, which is told the answer.
  - Also: a recommendation that no longer fits makes perform exit 1, through the CLI.

## 8. Docs, and closing out

- [x] 8.1 Rewrite `docs/the-company/escalation.md`: troupe defines no research steps, an agent's instructions can tell
  it to research first, a question goes to a role, and `ask` is built. Update the glossary's question and escalation
  entries, and cue's to name an answer. Update `flows.md` and `build-a-flow.md` with an `ask` step, and the theatre
  layer.
  - Verify: the docs check passes, the glossary scenarios included.
- [x] 8.2 Regenerate the CLI reference, config schema reference and events reference.
  - Verify: the generated-reference check passes.
- [x] 8.3 `protocol/CHANGELOG.md`'s next minor entry, listing every breaking change. release-please writes it from
  the commits, so it isn't edited by hand: each breaking commit's `BREAKING CHANGE:` footer names what readers must
  accept (shaped tool fields and values, the answer cue, a tool run that fails, status's question cue and its required
  `questions`).
  - Verify: `git log origin/main..HEAD` shows a footer on each breaking commit.
- [ ] 8.4 Run `uv run scripts/check.py` with the full-check slot, and fix anything it finds.
- [x] 8.5 Open the infrastructure pull request adding the `questions` spec's Purpose to
  `oob/troupe-spec-purposes.json`, to merge after this one. Handed off to
  [infrastructure#515](https://github.com/troupe-run/infrastructure/issues/515), blocked by #651, so the Purpose
  matches what merges; its own worker opens the pull request after this one merges.
