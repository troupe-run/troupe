## ADDED Requirements

### Requirement: A step is told the performance's inputs
When a performance has inputs, every step's direction SHALL hold them, one line each with the input's name and its
value, after the performance's direction and before the step's own direction.

#### Scenario: A first step told the inputs
- **WHEN** the flow `release` declares `pr`, a number, its first step is writer, and a person performs it with
  `--input pr=12`
- **THEN** writer's direction holds a line naming `pr` and 12

#### Scenario: A flow with no inputs
- **WHEN** a flow that declares no inputs is performed
- **THEN** its steps' directions hold no line of inputs

### Requirement: Every earlier step reads back the same way, whatever its kind
Each earlier step's history folder SHALL also hold `step.json`: its step number, its id when it has one, its kind
(`actor` or `tool`), its actor's or tool's name, its inputs and outputs as typed values as recorded, and its status:
its run's outcome and, for an actor step, its changes' state. An actor step's inputs and outputs SHALL be empty until
actors declare outputs.

#### Scenario: An actor step read back
- **WHEN** reviewer, step 2, reads `.troupe/performance/1-writer/step.json` after writer succeeded with changes and
  was approved
- **THEN** it reads step 1, kind `actor`, actor `writer`, empty inputs and outputs, outcome `succeeded` and changes
  `approved`

#### Scenario: A tool step read back
- **WHEN** reviewer, step 3, reads `.troupe/performance/2-wait/step.json` after a wait of 0s whose id is `pause`
- **THEN** it reads step 2, id `pause`, kind `tool`, tool `wait`, its input `for` and its outputs typed as its run
  recorded them, and outcome `succeeded`

#### Scenario: A tool step's folder
- **WHEN** reviewer, step 3 after a wait, lists `.troupe/performance/2-wait/`
- **THEN** it finds `brief.md`, `step.json`, `output.json` and `log.md`, and no `changes.diff`

### Requirement: The performance's inputs are readable in each step's worktree
When a performance has inputs, every step's worktree, the first's included, SHALL hold
`.troupe/performance/inputs.json`, the inputs as typed values as the performance's start recorded them. No tool SHALL
change it, and it SHALL NOT be part of any diff.

#### Scenario: Reading the performance's inputs
- **WHEN** the flow `release` was performed with `--input pr=12` and its first step, writer, reads
  `.troupe/performance/inputs.json`
- **THEN** it reads `pr` as the number 12, typed as recorded

#### Scenario: No inputs, no file
- **WHEN** a flow that declares no inputs is performed
- **THEN** no step's worktree holds `.troupe/performance/inputs.json`
