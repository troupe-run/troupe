# Design: questions

## Context

See proposal.md for why. #647 (`pause-and-resume`) gave us:

- tool steps, declared in `protocol/schemas/tool/declaration.schema.json` and registered in `core/tools/`;
- a tool's run (`Run.Started` with `tool`, then `Run.Paused {cue}`, `Run.Resumed`, and `Run.Ended` with a typed
  output);
- the flow decider's `paused` phase and `Resume` command (`core/runs/flow_paused.py`);
- `troupe resume` (`core/runs/resume.py`), which records the resume batch while holding the performance's claim, and
  then drives the remaining steps with perform's `_drive`, using config as it was at the performance's start.

A cue so far has one kind, a time (`core/tools/cues.py`), and `Run.Paused`'s schema says that later kinds add
branches. #646 put typed values in the SDK (`troupe_plugin_sdk.values`):

- `read_declaration` reads a type declaration;
- `parse(declaration, given, field, recording)` parses a value as given;
- `check` checks a typed value already held;
- `read_value` and `to_data` read and write the recorded form.

Gates are the only questions people answer today. `director` is held by any person whose identity resolves (gates
spec, "Whoever runs troupe holds director"), and an agent identity is refused.

Config's kinds are `actors`, `runtimes` and `flows` (`core/config/kinds.py`), each a map of named entities projected
to one file per entity. There's no theatre-wide setting yet. `.troupe/troupe.yaml` is reserved for #6's root file,
which holds values that locate the other files.

## Goals / Non-Goals

**Goals:**

- One question format, which `mid-step-ask`, `question-timeouts` and gates moving onto questions all reuse
  unchanged. The format is a published schema, and every rule in it is checked in one place (`core/questions/`).
- The question recorded whole when it's asked: its role and that role's source, and its recommendation as a typed
  value. A reader on any machine can then show it, and answer it, without config.
- Answering decided in the flow decider beside resume, so its refusals and fixes come from the same table.

**Non-Goals:**

- An agent asking mid-step, and the actor layer of `to` (`mid-step-ask`). See D8 and the open question.
- Time limits (`question-timeouts`): no deadline is recorded, and a question waits forever, as #126 Q9 decided by
  default.
- Prompting in the terminal (Q10 rejected it for 0.6.0), and moving gates onto questions.

## Decisions

### D1. The question schema: `protocol/schemas/question.schema.json`

The schema has two definitions: `asked` (a question as a flow step writes it) and `recorded` (as it's recorded once
asked).

`asked` is a closed object:

- `headline`: one line, 1 to 120 characters, no control characters, no surrounding whitespace.
- `synopsis`: text that isn't blank (several lines allowed).
- `detail`: one or more items. Each item is a closed object with exactly one of:
  - `text`: text that isn't blank;
  - `url`: an absolute `http` or `https` URL;
  - `path`: a relative path in the worktree, with `/` separators, no `..` part and not absolute;
  - `ref`: a troupe reference, `performance` or `diff`. Each names the asking performance (D2).
- `answer`: a type declaration (`value.schema.json#/$defs/declaration`).
- `recommendation`: a closed object `{answer, rationale}`. `answer` is the value in its given form: a string, a JSON
  number, a list of labels, or `{other: text}`. `rationale` is text that isn't blank.
- `to`: a role, `enum: ["director"]` (D7).

"At least one of synopsis and detail" is an `anyOf` of `required: [synopsis]` and `required: [detail]`, and it's
also checked in code so that it reads as a rule (D3).

`recorded` is `asked` with these differences:

- `to` is required, and gains `toSource` (`step`, `theatre` or `default`);
- the recommendation's `answer` is a typed value (`value.schema.json#/$defs/value`), checked when asked;
- each `ref` is recorded resolved (D2).

Every field is written whole, and an absent optional field has no `null` form.

- *Alternative:* put the question in the tool declaration's inputs, one typed field each. Rejected: a headline's
  limit, detail's items and the recommendation's link to the answer type aren't typed values (D4).

### D2. Detail links

- A `url` is shown as it is.
- A `path` is shown relative to the work so far's worktree when there is one, otherwise relative to the theatre.
  Only its shape is checked, since the worktree it names may not exist yet when the flow is set.
- A `ref` names the asking performance, since a flow can't name a run id in advance (references between steps are
  #649's):
  - `performance` is recorded as `{ref: "performance", performance: <id>}` and shown as `troupe status <short>`;
  - `diff` is recorded as `{ref: "diff", performance: <id>}` and shown as `troupe diff <short>`.

  Later kinds of reference add values to the enum.

This is the narrowest reading of Q7's "a troupe reference (such as a run's diff)" that a flow written in advance can
use. It's recorded here as an assumption for the owner to see in the proposal, not a new rule.

### D3. One checker: `core/questions/`

`core/questions/shape.py` checks a question, in this order:

1. against the schema's `asked`;
2. then the rules the schema can't phrase, or would phrase as an `anyOf` failure:
   - "a headline alone is refused";
   - the recommendation must be a valid answer: `values.parse(answer, recommendation.answer, field=
     "recommendation.answer", recording=…)`.

Each problem names the field (`with.headline`, `with.recommendation.answer`) and what's valid, never the value (the
config spec's "A refused config value is repeated nowhere"). Config's tool-step check (`config/tool_steps.py`) calls
it for an `ask` step, so a malformed question is refused wherever a flow is checked: when it's set, merged or swept.
`mid-step-ask` will call the same checker for an agent's call and return its problems as an error result.

`core/questions/record.py` builds the `recorded` question when the step starts (D5), and reads it back from an event.

### D4. The tool contract gains a shaped field

A declaration's field becomes a `oneOf` of two closed shapes:

- `{description, required, value}`: a typed value, as today;
- `{description, required, shape}`: `shape` is the `$id` (with an optional `#/$defs/<name>` fragment) of a schema
  that troupe carries. The input is JSON that must validate against it, and it's recorded as given.

A recorded input or output of a shaped field is `{shape: <$id>, data: <json>}`, so a reader can tell the two forms
apart without the declaration. `Run.Started`'s tool inputs and `Run.Ended`'s tool output are each a `oneOf` of a
typed value and a shaped value.

`ask.json` declares:

- inputs `headline`, `synopsis`, `detail`, `answer`, `recommendation` and `to`. Each is shaped, by the question
  schema's `asked` properties, and only `headline` and `answer` are required.
- outputs:
  - `answer`, shaped by `value.schema.json#/$defs/value`, since its type is the question's;
  - `reason`, `by` and `role`, each a typed `text`.

A tool's declaration can't say "at least one of", so a tool may also have a cross-field check. The registry looks it
up by name (`ask` has `questions.shape.problems`), and config's tool-step check runs it after the per-field checks.

- *Alternative:* one `question` input holding the whole question. Rejected: the issue's flow writes `headline`,
  `synopsis` and `answer` directly under `with`.
- *Alternative:* add a "json" type to typed values. Rejected: #646's eight types are the owner's list, and a typed
  value is something a person answers.

### D5. Running `ask`: a pause whose cue is the question

`core/tools/ask.py`'s `start(inputs, context)` takes the step's `with` and a context. The context holds:

- the recording (the clock and zone);
- the theatre layer's `questions.to`, from config as it was at the performance's start;
- the performance id.

`start` then:

1. resolves `to`: `with.to` (source `step`), else `theatre.questions.to` (source `theatre`), else `director` (source
   `default`);
2. resolves each `ref`;
3. checks the recommendation against the answer type with the recording now, so a `today`-relative bound is worked
   out when the question is asked (Q7: "a recommendation must fit the bounds when the question is asked");
4. returns `Pause(AnswerCue(question))`.

`cues.py` gains `AnswerCue`, recorded as `{kind: "answer", question: <recorded>}`. Unlike a time cue, it's never
"due": only an answer ends it. `Run.Paused`'s `cue` gains the `answer` branch, and its lineage is troupe's, as for a
wait.

The context is new, because `wait.start` took only the clock. `running.start` passes a `ToolContext` dataclass to
every tool, and `wait` reads only its clock.

**A recommendation that no longer fits** (it fitted when the flow was set, but a `today` bound has since moved past
it) can't be asked. The ask run then ends `failed`, with a `Run.Noticed` notice naming the field and the bounds, and
the performance ends `failed` as for any failed step: perform exits 1. That's the "refuse rather than guess" outcome.
A question without its recommendation would be a different question from the one the flow's author wrote.

### D6. Answering is `Run.Answered`, then `Run.Ended` with the output

`Run.Answered {answer, role, recommended}`:

- `answer` is the typed value (`to_data()`);
- `role` is the role the person answered in;
- `recommended` is true when they answered with `--recommended`.

Its lineage is the person who answered, via `cli`, with `--reason` as the lineage's reason, as approve's reason is.
So "who answered" and "their reason" are lineage, and "in which role" is in the payload, as with
`Run.ChangesApproved`.

It's recorded in one batch with:

- the tool's `Run.Ended {outcome: succeeded, output}`, whose output is the answer, the reason, who answered (their
  identity's id, such as `human:ada`) and the role;
- the performance's end, when the ask was its last step and nothing waits to land, as resume's batch has it.

The aggregate's rules:

- a pause ends with a resume or an answer, never both, and an answer comes only after an `answer` cue;
- a resume comes only after a `time` cue;
- the tool's end comes after either, or `cancelled` when the performance is discarded (as today).

- *Alternative:* record the answer on `Run.Resumed`. Rejected: Q10 says the answer is an event, and an answer isn't
  a resumption that comes early or on time. `question-timeouts` will record troupe's answer as a `Run.Answered` with
  troupe's lineage, which shows the difference.
- *Alternative:* a separate `Run.Asked` event before `Run.Paused`. Rejected: the question is what the run waits for.
  Recording it as the cue keeps one event per state change, and `pause-and-resume` D6 planned it that way.

### D7. Who a question goes to: the layers

The valid roles are a single tuple, `questions.ROLES = ("director",)`. The flow schema's `with.to`, the question
schema's `to` and the theatre schema's `questions.to` all use `enum: ["director"]`, and a test checks they match
`ROLES`. A value that's present but invalid is refused when it's set, naming `director`. It's checked in the same
code as the schema, so the message reads "to: only director can be asked in this troupe" rather than as an enum
failure.

The layers for a flow's `ask` step are step, then theatre, then the built-in default. They're resolved when the step
starts (D5), and both the role and its source are recorded. The source is always written, `default` included, as
the approvers' source is (gates spec): a recorded field is always present, pre-1.0.

### D8. The theatre layer: config kind `theatre`

The new kind `theatre` is **one group**, not a map of named entities. It holds settings that apply across the
theatre. Where a setting also exists on a step or an actor, the theatre's value is the default that they override.
0.6.0 has one setting, `theatre.questions.to`, and `question-timeouts` adds `questions.timeout` and
`questions.onTimeout` beside it.

- **Schema:** `protocol/schemas/config/theatre.schema.json`, a closed object (`$schema`, `questions: {to}`). Config's
  types are generated from it, as for the other kinds.
- **Paths:** `troupe config set theatre.questions.to=director`. `get`, `unset`, merge, conflicts and the sweep work as
  they do for a group in any other kind. `theatre` names no entity, so it can't be renamed.
- **File:** `.troupe/theatre.yaml`, naming its schema twice like every config file. It's written when the theatre has
  any setting and removed when it has none. The file-kind registry gains it at the top of `.troupe/`.
  `troupe.yaml` stays reserved for #6.
- **Reading it at run time:** from config as it was at the performance's start (`config_at`), as resume reads the
  actors, so a theatre setting changed while a question waits doesn't change the question.
- **The actor layer is not added in this slice.** A flow's `ask` step is a tool step with no actor, so an actor's
  `questions.to` would be a setting that changes nothing until an actor can ask mid-step. `mid-step-ask` adds
  `actors.<name>.questions.to` between the call and the theatre. This is the recommended option of the open question
  below, put to the owner on 2026-12-06.

- *Alternative:* theatre defaults under `defaults.actors.<field>`. Rejected for now: it puts each actor setting's
  default in a second tree. A setting that exists only at the theatre's level, such as a house setting later, would
  then have no home.
- *Alternative:* put it in `.troupe/troupe.yaml`. Rejected: #6 reserves that file for values that locate the other
  files.
- *Alternative:* the settings seam (`TROUPE_SETTING_*`). Rejected: a theatre default is shared config, recorded as
  events and merged like the rest. A setting in the environment is per machine.

### D9. The flow decider: the `asking` phase and the `Answer` command

`fold` gives the phase `asking` when the latest run has an open pause on an `answer` cue, and `paused` when it's a
`time` cue. A new module, `core/runs/flow_asking.py` beside `flow_paused.py`, decides the asking phase:

- **`Answer(ref, given, recommended, holder, recording)`**, where `given` is the value as given (D10).
  1. A holder whose identity is an agent is refused with `question.not-a-holder`, as gates refuse one, naming the role
     and that only a person holds it until roles config.
  2. `--recommended` on a question with no recommendation is refused with `question.no-recommendation`.
  3. Otherwise `values.parse(question.answer, given, field="answer", recording=recording)`. A `values.Refused` becomes
     `question.invalid-answer`, whose message is the SDK's problem and whose details are `{field, valid}`. For example,
     `maybe` gives "isn't one of the options; valid: keep, drop".
  4. Allowed: emit `Run.Answered`, the tool's `Run.Ended` and maybe the performance's end (D6), then
     `Continue("carry-on")`.

  The decider stays pure: the clock and zone come in as `recording`, as `Resume`'s `at` does.
- **`Resume`** is refused with `performance.asking`, naming `troupe question <short>` and `troupe answer <short>
  <value> --reason TEXT`.
- **Approve, reject and accept** are refused as `flow_paused` refuses them (`gate.no-cue`, `performance.waiting`).
  Their fix names `troupe answer` and `troupe discard`.
- **Discard and diff** behave as they do while paused: `flow_paused._discard_paused` and its diff are shared, not
  copied.
- In any phase other than `asking`, `Answer` and the `question` query are refused with `performance.not-asking`. Its
  fix comes from the helpers `not_paused_refusal` uses, and for a `paused` performance it names `troupe resume`.
  "Answered once" follows from this: once answered, the performance isn't asking, and a second answer gets this
  refusal, decided again while holding the claim (D11).

### D10. `troupe answer`: the value as given

The CLI has one positional `value` and the flags `--choice` (repeatable), `--other` and `--recommended`. Exactly one
of the value, a `--choice`, `--other` or `--recommended` is given; anything else is a usage error with its own code
(cli spec, "Each usage shape has its own code"). `--reason` is required in every form, `--recommended` included,
since Q7 says an answer is a value plus a reason. Without it, the CLI refuses with a usage error, and the request
schema requires `reason`.

The request carries the given form:

- `value`: a string. A number question parses the string, so `12.5` is read as typed.
- `choices`: a list of labels.
- `other`: free text.
- `recommended`: true.

The decider turns `choices` into a list and `other` into `values.Other`. The SDK then refuses whatever the type
doesn't take: a list for a non-choice, several labels without `several: true`, or `Other` without `other: allowed`.
With `--recommended`, the recorded recommendation (already a typed value) is the answer, re-checked with
`values.check` against the recording now, so a recommendation a `today` bound has since passed is refused, naming the
bounds.

The answer's recording is the answering machine's clock and zone. A datetime without an offset, or a time without a
declared zone, takes that zone (#126's types revision).

### D11. The answer handler reuses resume's carry-on

`core/runs/answer.py` follows `resume.py`'s order:

1. resolve the ref;
2. read the state;
3. run the home and driven checks (`checks_for(ref, "answer")`);
4. decide;
5. holding `claim_performance`, decide again;
6. record the batch as the person answering, with their reason;
7. drive the remaining steps with `_drive`, using config at the performance's start.

`--rehearse` decides (the parse included) and returns the remaining steps' rehearsal. A Ctrl-C before the batch is
recorded records nothing.

The part both handlers share (from "holding the claim" to "drive the rest") is factored out of `resume.py` into one
function that takes the command and the batch's reason, not copied. The answer reaches the next step's brief through
the tool's output (D12), as a wait's output does.

### D12. Output, brief and history

The brief's tool form renders an ask as, for example:

`Previous step (1): ask director "Ship the writer's change to reviewers?": yes, answered by human:ada as director:
looks fine.`

A choice shows its labels, or `other: "<text>"`. History is `.troupe/performance/1-ask/`, holding:

- `brief.md`;
- `output.json` (the recorded output);
- `question.json` (the recorded question);
- `log.md`.

### D13. `troupe question`, status and logs

- **`question` is a query** (`client/question-request {run}`, `question-result {performance, run, performed, step, steps,
  question, askedAt}`), refused with `performance.not-asking` when nothing is open. The CLI prints the question in
  this order:
  - the headline;
  - the synopsis;
  - the detail as a list (links rendered as links: a URL as itself, a path, a ref as its command);
  - the answer type with its options and consequences (`yes`/`no` with theirs, a number's bounds and unit, and so on);
  - the recommendation with its rationale;
  - who it's for, who asked (`flow <name>, step <k>/<n>`) and when;
  - the command that answers it.

  `--json` prints the result.
- **Status:**
  - `status-result` gains `questions`: every open question that can be answered here, whatever the limit, newest
    first, each `{performance, run, performed, step, steps, to, headline, askedAt}`. It's printed before the open
    cues as `<short>  <performed>  step <k>/<n> asks <role>: "<headline>"`.
  - A performance waiting on a question carries `cue: {step, tool: "ask", kind: "answer", to, headline}`, and its line
    says `step <k>/<n> ask: waiting for an answer from <role>`.
  - A question whose performance's home is elsewhere isn't listed, as for a gate's cue.
- **Run summary:** `pause` holds the `answer` cue and, once answered, `answered: {by, at, role, answer, reason,
  recommended}` where a time cue has `resumed`.
- **Logs** show the question asked (headline and role) and the answer (value, who, role, reason) in the order they
  were recorded.
- **Perform's `Paused` update** carries the answer cue. The CLI writes `troupe: step <k>/<n> ask: waiting for an
  answer from <role>` to standard error. On standard output it writes the headline, `troupe question <short>` and
  `troupe answer <short> <value> --reason TEXT`. It exits 4.

### D14. Protocol and error codes

- **New:**
  - `question.schema.json`;
  - `events/run-answered.schema.json`;
  - `config/theatre.schema.json`;
  - `client/question-request`, `question-result`, `answer-request` (`run`, `value` | `choices` | `other` |
    `recommended`, `reason`, `rehearse`) and `answer-result` (`run`, `rehearsed`, `carriedOn`);
  - `error/question.schema.json` (`question.invalid-answer`, `question.not-a-holder`,
    `question.no-recommendation`).
- **Changed:**
  - `tool/declaration` (shaped fields);
  - `events/run-paused` (answer cue);
  - `events/run-started` and `events/run-ended` (shaped values);
  - `client/run`, `client/status-result`, `client/perform-update`;
  - `config/flow` (the `ask` step's `with`);
  - `error/performance` (`performance.asking`, `performance.not-asking`).
- **Breaking:** pre-1.0, so a minor protocol bump and a `feat!` commit. Nothing already recorded changes meaning.

## Risks / Trade-offs

- [Shaped fields widen the tool contract that plugins will implement] → `shape` names only a schema troupe carries,
  found by `$id`. A plugin can't point at an arbitrary URL, and an unknown `$id` makes the declaration refused whole.
- [Two places check a question: the schema and the cross-field rules] → the checker in `core/questions/shape.py`
  runs both in a fixed order, and a property test generates questions and checks that the schema and the checker
  agree on everything the schema can express.
- [A recommendation valid when the flow was set but not when asked] → D5 fails the step with a notice naming the
  bounds. That's rare, and only happens with a `today`-relative bound on a flow left set across days. The step's
  failure says why.
- [`status` listing a fourth group] → questions are first by the owner's decision. The CLI's rendering is one helper
  per group, and a test renders a status holding a question, a gate's cue, a wait and runs.
- [The `theatre` group breaks the "kind = map of entities" assumption in config code (projection, renames, the file
  registry)] → the kind registry gains a flag for a single-group kind. Each place that iterates entities checks it,
  with a test for `theatre` at each: set, unset, sweep, merge, rename refused.

## Migration Plan

None: pre-1.0, nothing recorded changes meaning, and a theatre with no `theatre.yaml` reads as having no theatre
settings.

## Open Questions

- **The actor layer for a flow's `ask` step** (asked through the orchestrator, 2026-12-06): A, step > theatre >
  default, with the actor layer arriving with `mid-step-ask` (recommended, and what this design builds); B, add
  `actors.<n>.questions.to` now, checked but unused; C, read the previous actor step's actor. B adds a schema field, a
  check and a task, and C changes D5's resolution. Either would be folded into the plan before code relies on it.
