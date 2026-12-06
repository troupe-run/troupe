## MODIFIED Requirements

### Requirement: The tool contract is a published schema
`protocol/schemas/tool/declaration.schema.json` SHALL define a tool's declaration: its name, a description, its
inputs and outputs, and whether calling it pauses. Each input and output SHALL have a name, a description, whether
it's required, and either a type (typed) or a schema (shaped), never both. A type SHALL be a declaration from
`value-types`, or a list of two or more whose written forms don't overlap, meaning a value of any one of them. It SHALL
be strict, like every protocol schema.

#### Scenario: A declaration validates
- **WHEN** the declarations of `wait`, `wait-until` and `ask` are checked against the schema
- **THEN** they validate

#### Scenario: A malformed declaration
- **WHEN** a declaration gives an input whose type is `boolean`
- **THEN** the schema refuses it

#### Scenario: A list of one type
- **WHEN** a declaration gives an input whose type is a list holding only `{"type": "time"}`
- **THEN** the schema refuses it, since one type is written as itself

#### Scenario: A field both typed and shaped
- **WHEN** a declaration's input has both `value` and `shape`
- **THEN** the schema refuses it

### Requirement: There are four tool names
A tool's name SHALL be one of `wait`, `wait-until`, `ask` and `wait-for`. Any other name SHALL be refused, naming
the four. Of the four, `wait`, `wait-until` and `ask` SHALL be available: a step naming another SHALL be refused,
saying it isn't available yet and naming the tools that are.

#### Scenario: A tool that doesn't exist
- **WHEN** a person sets a flow whose step is `tool: run`
- **THEN** it is refused, saying there's no tool named `run` and that tools are wait, wait-until, ask and wait-for

#### Scenario: A tool not built yet
- **WHEN** a person sets a flow whose step is `tool: wait-for`
- **THEN** it is refused, saying `wait-for` isn't available yet and that `wait`, `wait-until` and `ask` are

### Requirement: A tool step is a run with no runner
A tool step SHALL be a run of its own, recorded from its start to its end like an actor's, that troupe runs itself:
with no runner, stage or worktree. Its start SHALL name the tool and its inputs as recorded values (typed, or shaped
by their schema), not an actor. It SHALL change no files, and SHALL reach no gate.

#### Scenario: A tool step's run
- **WHEN** a flow's step 2 is `wait` for `0s` and the performance runs it
- **THEN** step 2's run records a start naming `wait` and `for` as 0 seconds, and an end, with no runner, worktree
  or gate

#### Scenario: An ask step's run
- **WHEN** a flow's step 1 is `ask` and the performance runs it
- **THEN** step 1's run records a start naming `ask` and its headline and answer type as shaped values, with no
  runner, worktree or gate

### Requirement: A tool step's output is its brief
A tool step's end SHALL record its output as its declaration's outputs say, each a typed or shaped value. The next
step SHALL be told it as the step before's brief, naming the tool, its inputs and its output. Its history in later
steps' worktrees SHALL be `.troupe/performance/<n>-<tool>/`, with `brief.md`, `output.json` (its output as recorded)
and `log.md`, and, for an `ask`, `question.json` (the question as recorded).

#### Scenario: The step after a wait
- **WHEN** step 2 waited 10m and step 3, reviewer, starts
- **THEN** reviewer's direction tells it the step before was `wait` for 10m, when it was due and when it carried on

#### Scenario: Reading a wait's output
- **WHEN** step 3 reads `.troupe/performance/2-wait/output.json`
- **THEN** it reads the wait's output as recorded, its values typed

## ADDED Requirements

### Requirement: A shaped field names a schema troupe carries
A shaped field SHALL name the `$id` of a schema troupe carries, which its JSON must validate against. A recorded value
of a shaped field SHALL name its schema beside its data, so it can be read without the declaration. A declaration
whose shaped field names a schema troupe doesn't carry SHALL be refused whole.

#### Scenario: A shape troupe doesn't carry
- **WHEN** a declaration's input is shaped by `https://example.com/thing.schema.json`
- **THEN** troupe refuses the declaration, naming the field and the unknown schema

### Requirement: ask is declared in the contract's shape
`ask` SHALL be declared as data in the contract's shape. Its inputs SHALL be `headline`, `synopsis`, `detail`,
`answer`, `recommendation` and `to`, each shaped by the question schema, of which `headline` and `answer` are
required. Its outputs SHALL be `answer` (shaped as a typed value, whose type is the question's), and `reason`, `by`
and `role` (each text). It SHALL pause.

#### Scenario: ask's declaration
- **WHEN** troupe reads the declaration of `ask`
- **THEN** it has the required inputs `headline` and `answer`, the outputs `answer`, `reason`, `by` and `role`, and it
  pauses
