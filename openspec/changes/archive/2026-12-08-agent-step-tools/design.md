# Design: agent step tools, Steps and Output

See proposal.md for why. The requirements are in `specs/step-tools` (new) and the deltas to `runner-protocol`,
`runner-tools`, `step-references`, `flows`, `claude-code-runner`, `scripted-runner` and the runners' identity
requirements.

## Context

- The SDK's `Tools` (`troupe_plugin_sdk/tools.py`) is how every troupe runner but Claude Code carries out a model's
  calls: `Tools.for_declaration(Declaration.from_run_start(start))`, `offered()`, `run(...)`, and the static
  `Tools.names()` for `init`. Claude Code's runner runs the same `Tools` inside its MCP server
  (`effects_server.py`), a separate process Claude Code starts from the config the runner writes, today only when
  `Delete` or `Move` is declared.
- #649 writes every earlier step's `step.json` (`protocol/schemas/performance/step.schema.json`) into the step's
  worktree at `.troupe/performance/<n>-<name>/`, read-only to tools and outside every diff. An actor step's inputs
  and outputs are `{}` there, and a reference to an actor step is refused (`core/config/references.py`).
- A run's outcome is derived in `core/runners/outcome.py` from `RunFacts`; `expect` is an `EffectCheck` judged only
  for an ok result. `Run.Ended` has `output` only for a tool's run.
- The handshake's capabilities are a closed list (`transcript-kinds` only). Rehearsal starts no runner, so what a
  runner can do before it's started is known only from the interim runner table (`core/interim.py` `RUNNERS`).
- The value types and their reader, parser and checker are the SDK's (`values.py`); core's `value_text` renders a
  recorded value for briefs.

## Goals / Non-Goals

**Goals:** the whole of #650's scope; one definition of each step tool, in the SDK, used by every runner that offers
them; outputs checked twice, by the SDK at the call (so the agent can fix them) and by core at the run's end (so a
runner can't record what the declaration refuses).

**Non-Goals:** pausing tools mid-step (`wait`, `ask`, `wait-for`; #640's runner-resume slice); offering earlier steps'
events or diffs through `Steps` (they stay files, #124 3c); references in an actor step's direction or `with`.

## Decisions

### D1. Declaring outputs: flat, with `required` and `description` beside the type

`outputs: {pr: {type: number}, summary: {type: text, required: false}}`, as #650 writes it. An output is a value
type declaration with two more optional fields: `required` (default true) and `description`. Names follow the actor
name rule, as flow inputs do.

`protocol/schemas/value.schema.json` gains `$defs/output`, the declaration plus those two fields, strict. Since each
declaration variant is closed, the variants are split into an open base and the closed variant built on it with
`unevaluatedProperties: false`, and `output` closes each base with `required` and `description` allowed; a test
checks every variant accepts and refuses the same documents as before. `config/actor.schema.json` gains `outputs`, a
map of `output`. Core reads one with the SDK's `values.read_output` (the declaration through `read_declaration`, after
taking off the two fields), so config, run start and the SDK agree on one reader. Models are regenerated.

*Alternative:* the tool declaration's `{description, required, value: {...}}` shape. Rejected: #650 approved the
flat form, and it's how flow inputs are written.

### D2. The runner contract

- **Capability `step-tools`** (initialize's closed list gains it; troupe offers both). Accepting it means: the
  runner offers `Steps` on every run, `Output` when run start carries `outputs`, and sends the outputs set with its
  result. A runner that didn't take it offers neither: the SDK's `Tools` offers them only with
  `step_tools=True`, which each SDK runner passes from its handshake. Offering `Steps` regardless would change every
  recorded runner fixture (the request's tools and its token counts) for runs that can't use it.
- **The field-name rule** moves into `value.schema.json` (`$defs/fieldName`), and `tool/declaration.schema.json`'s
  `fieldName` refers to it, so the runner contract's schemas reach `value.schema.json` but not `tool/` or
  `question.schema.json`.
- **Run start's `outputs`**: a map of `value.schema.json#/$defs/output`, sent only when the actor declares outputs
  and the runner accepted `step-tools`.
- **Run start's `zone`**: the recording machine's zone, an IANA name, sent exactly with `outputs` (D4).
- **The result event's `outputs`**: a map from name to a recorded typed value (`value.schema.json#/$defs/value`).
  The host refuses it as a protocol violation when run start carried none.
- **`protocol/schemas/runner/step-tools.schema.json`**: the two tools' names, descriptions and input schemas as
  `$defs`, which the SDK's definitions are tested against.

A protocol minor bump under the pre-1.0 rule, noted in `protocol/CHANGELOG.md`.

*Alternative:* run start carries the earlier steps' records for `Steps`. Rejected: `step.json` is already the
published read-back shape in the workspace (D3), and carrying every earlier value in run start would grow it without
bound.

### D3. `Steps` reads `step.json` from the workspace

`Steps` reads `<workspace>/.troupe/performance/*/step.json`, the files #649 writes and publishes. The step number in
the folder's name orders them; an absent folder means the first step (an empty list). A file that won't read or
doesn't parse as the schema is left out with a note in the result naming the folder, never an error: the agent can
still use the rest.

- **`Steps()`** writes one block per step: `#1 write: actor writer, succeeded (changes approved)`, then a line per
  input and output: `  output pr (number): 12`. Values are shown with the SDK's `value_text`, moved there from core
  (core imports it back), so a brief and `Steps` show a value alike.
- **`Steps(step: ...)`** takes an id or `#<n>`, and writes the same block with each value up to the larger limit,
  its declared type in full (bounds, options), and the folder's other files listed by name.
- **Limits** (`ToolLimits`, defaults in `defaults.py`): `steps_list_value_max_bytes` (200), `steps_value_max_bytes`
  (8 KiB) and the whole result, `steps_max_bytes` (64 KiB); a list cut there ends by naming how to read the rest. A cut value ends with `[cut at N bytes: the whole value is in
  .troupe/performance/1-writer/step.json]`.

Input schema: `{step?: string}`, closed.

### D4. `Output` checks with the SDK's parser

Input schema: `{name: string, value: string | number | array of strings}`, closed. `Field` gains a `value` type
for the `value` field, whose schema is that union.

- `name` not declared: error naming it and the declared names.
- A string is parsed with `values.parse` as written text; a JSON number only for a `number` (as its decimal text); a
  list of strings only for a choice of several. Any other mix is an error naming the output and its form.
- The parse's `Recording` is the call's clock and the zone run start's `zone` names: the machine's zone, which
  core finds with its zones seam (`machine_zone`) when the actor declares outputs, as it does for a flow's inputs
  (step-references D4), so a datetime without an offset, a time with no declared zone and `today` mean what they
  mean where troupe runs. The SDK has no zone lookup of its own, since finding the OS's zone is platform code. A
  machine whose zone can't be named refuses the perform with `environment.zone-unknown` before anything is
  recorded.
- Accepted: kept in the `Tools` object (`tools.outputs()`), replacing an earlier value; the result says
  `Set pr to 12.`

### D5. `Tools` offers what the run has

`Declaration` gains `outputs` (read from run start with `read_output`). `Tools` offers the seven file tools, `Steps`,
and `Output` when there are outputs; `names()` becomes an instance method for `init`, and an unknown tool's error
lists what's offered. Each SDK runner (Anthropic, OpenAI, Ollama, mistral.rs) accepts `step-tools` at the handshake
and passes `tools.outputs_data()` to its `ResultEvent`; that's the only change each needs, since they already offer
`offered()` and run every call through `run()`.

`Steps` and `Output` are `Tools`' own tools, but carried out with no path checks: neither touches the workspace except
`Steps`' read of `.troupe/performance/`, which goes through `Workspace.path` like `Read`'s.

### D6. Claude Code: the MCP server always starts, and writes outputs to a file

With `step-tools` accepted, the runner always writes the MCP config: the server offers `Steps`, `Output` when there
are outputs, and `Delete`/`Move` as declared. Each is allowed by an `mcp__troupe__<Tool>` rule. The server's config
gains the outputs' declarations and an `outputsFile` in the runner's private directory; after each accepted `Output`
it rewrites that file atomically with every output set. When the runner builds its result, it reads the file (absent:
none set) and sends its outputs. `allowedTools` naming `Output` or `Steps` is refused as troupe's own tools already
are.

*Alternative:* reading `Output` calls back from Claude Code's stream. Rejected: the stream shows the call's input,
not whether the server accepted it, so a refused value could be recorded.

### D7. Scripted

It accepts `step-tools`; its `tool` steps run through the same `Tools`, so they can call `Steps` and `Output`. A
result event in a script is sent as written, its `outputs` included, so tests can send outputs a declaration refuses
and check troupe's end-of-run check.

### D8. Checked at the run's end, as `expect`

`RunFacts` gains `outputs: OutputVerdict | None`, judged only for an ok result, after the effect check: the
result's outputs read with `read_value` and checked with `values.check` against the actor's declarations, then each
required one present. A failure is `failed` with `run.output-missing` ("writer didn't set output pr", details
`{actor, output, type}`) or `run.output-refused` (`{actor, output, problem, valid}`, never the value). A succeeded run's
outputs are recorded as its `Run.Ended` already records its result: `outcome.result.outputs`, which this check has
passed for a run that succeeded. `Run.Ended`'s own `output` stays a tool's: widening its schema's condition to
succeeded actor runs would need a condition on a nested outcome the strict-schema rules don't allow, and would
record the same values twice.

### D9. A runner that can't offer the tools

The interim runner table gains `step_tools: bool`, true for all six runners here. Preparing a perform or rehearsal
refuses a step whose actor declares outputs on a runner without it: `performance.runner-lacks-step-tools`, naming the
actor and the runner, before anything is recorded. At run time, a runner that didn't accept the capability while its
actor declares outputs ends the run `could-not-start` with `run.step-tools-unsupported`, since the table only says
what a runner should do.

### D10. Read-back and briefs

`Earlier` gains an actor step's recorded outputs. `step.json`'s outputs hold them (the schema's actor branch keeps
inputs empty, and allows outputs); the folder gains `output.json` when the actor declares outputs, the name a tool's
step uses (the owner, through the orchestrator, 2026-12-07: one name for every kind, over #650's "outputs.json").
The brief adds `Outputs: pr: 12, summary: …` after "What it said last".

### D11. References to an actor's outputs

`references.reference_problems` looks up the step: for an actor step, the actor's declared outputs (from the same
config being checked), with the same fit rules as a tool's output (step-references D3). Resolution reads the actor
run's recorded result's `outputs` (D8); an optional output not set ends the referring step `could-not-start` with
`run.reference-refused`, its problem naming the output as not set.

## Risks / Trade-offs

- [The MCP server now starts for every Claude Code run] → one more process per run; it's the runner's own module,
  and the tests that pinned "no `--mcp-config`" change to "no `Delete`/`Move`".
- [An agent can read `step.json` directly as well] → both stay: `Steps` is the reliable way, the files the full one.
- [The interim table's `step_tools` can disagree with the runner] → the handshake decides at run time (D9).
- [Splitting value.schema's declaration variants] → covered by a test that the closed variants accept and refuse
  exactly what they did.

## Migration Plan

Pre-1.0: no old records to read. After this PR merges, an infrastructure PR adds `step-tools`' Purpose to
`oob/troupe-spec-purposes.json`.
