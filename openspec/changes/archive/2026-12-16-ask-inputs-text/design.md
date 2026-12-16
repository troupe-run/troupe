# Design

## Context

`troupe_plugin_sdk.value_text` renders a recorded value for every text surface: `troupe status` (`cli/render.py`,
`_tool_run`), briefs (`core/runs/briefs.py`), the Steps tool (`troupe_plugin_sdk/step_tools.py`) and, through
`cli/rehearsal_lines.py`, the rehearsal. It knows typed values (`{type, value}`) and unwraps a shaped value
(`{shape, data}`) to read its data the same way. An ask's inputs are shaped (`core/tools/ask.json`):

| input | shape | data |
|---|---|---|
| headline, synopsis, to | `question.schema.json#/$defs/headline` etc. | a string |
| detail | `question.schema.json#/$defs/detail` | a list of items |
| answer | `value.schema.json#/$defs/declaration` | `{type, ...fields}`, no `value` |
| recommendation | `question.schema.json#/$defs/recommendation` | `{answer: <given>, rationale}` |

A recommendation's answer is "as given" (`question.schema.json#/$defs/given`): a string, a number, a list of labels,
or `{other: text}`. `rehearsal_lines.py` special-cases the last three shapes, and reads the recommendation's answer
with `value_text`, which shows a list as Python's `['a', 'b']` and `{other}` as `None`.

An answered ask's brief (`Earlier.brief`, its question branch) names the headline and the answer, and never calls
`ToolBrief.given()`; an ask that ended before it paused has no recorded question and goes through `given()`, which
shows the `None`s.

## Goals / Non-Goals

**Goals:**

- One renderer, `value_text`, for every typed or shaped value on every surface; no surface special-cases a shape.
- No dict reads as `None`.
- The next step's brief says what an ask asked for and recommended.

**Non-Goals (each pinned by a test that passes on main before the change):**

- A typed value, a shaped typed value and a shaped string read exactly as before (a differential property test against
  main's `value_text`, copied into the test).
- A yes-no ask's rehearsal line is unchanged (`answer yes-no`; the every-cue rehearsal and build-a-flow.md).
- Nothing recorded changes: only how it reads. `troupe question` and `troupe logs`' question lines read a recorded
  question as before: a question records its recommendation typed, which reads as every other surface reads it
  (pinned for several labels and other text in `test_cli_question_unit.py`).

## Decisions

### D1. Shaped values are read by their shape, then by their data's form

`value_text` reads a shaped value by its shape's name: the schema file and `$defs` fragment at the end of its URI
(`value.schema.json#/$defs/declaration`, `question.schema.json#/$defs/recommendation`,
`question.schema.json#/$defs/detail`), whatever host and path come before them. Any
other shape's data is read as an unshaped value. Reading by the shape
rather than guessing from the data's keys means a declaration and a typed value can't be confused: a choice
declaration and a choice value both have `type: choice`.

Alternative: guess from keys (`type` without `value` is a declaration). Rejected: it guesses, and a choice value with
`other` has no `value` either.

### D2. A dict that isn't a typed value reads as compact JSON

An unshaped (or unknown-shaped) dict reads as a typed value when it has a `value` (as main read it, `type` or not),
or is a choice with `other`. Anything else reads as compact JSON (`json.dumps` with `", "` and `": "` separators,
keys in recorded order, non-ASCII kept), so a shape troupe adds later reads as what was recorded instead of `None`.
A list reads as compact JSON too, unless its shape says it's a detail: on main a bare list read as Python's
`['a', 'b']`, now `["a", "b"]`. No recorded value is a bare list today; JSON is how it was written.

### D3. A declaration reads as its type, a choice's with its labels

`yes-no`, `number`, `duration`; a choice as `choice: ship, hold`. Bounds, units, `several`, `other` and consequences
are left out: the line stays short, and `question.json` in the step's history holds the declaration whole.
Alternative: the declaration as compact JSON. Rejected as hard to read at a glance, which is what these lines are for.

### D4. A recommendation reads as its answer as given, then its rationale

`ship (it's one line)`: a string or number as itself, a list of labels joined with `, `, other text as
`other: "later"`, the same form a choice value's other takes.

### D5. A detail reads as its count

`2 items`, `1 item`: as the rehearsal already showed it (#673, decided with the owner). Detail can be long; Steps
names `question.json`, which holds it whole.

### D6. An answered ask's brief names what it asked for

Between the brief's first line and its answer: `It asked for <answer input>, recommending <recommendation input>.`,
or `It asked for <answer input>.` with no recommendation, each read by `value_text`. The next agent can then tell
whether the answer took the recommendation. An ask that ended before it paused keeps its other-tool brief, whose
inputs now read as given.

### D7. The rehearsal shows every input with `value_text`

`rehearsal_lines._input_text` and its three shape constants go. The rehearsal's choice answer now reads
`choice: ship, hold` rather than `choice`, as every other surface reads it; a yes-no's line is unchanged.

## Risks / Trade-offs

- [The shape names are spelled in the SDK] → They're the published protocol's `$defs`, which the SDK already ships
  and validates against; a test reads each name from `ask.json`, so a renamed shape fails it.
- [Compact JSON for an unknown shape can be long] → Steps cuts values by its named limits; status and briefs show
  what was recorded, which is better than `None`.
