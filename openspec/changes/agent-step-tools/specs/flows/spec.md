# Spec Delta

## MODIFIED Requirements

### Requirement: Every earlier step reads back the same way, whatever its kind
Each earlier step's history folder SHALL also hold `step.json`: its step number, its id when it has one, its kind
(`actor` or `tool`), its actor's or tool's name, its inputs and outputs as typed values as recorded, and its status:
its run's outcome and, for an actor step, its changes' state. An actor step's inputs SHALL be empty, and its outputs
SHALL be those its run recorded (spec: step-tools).

#### Scenario: An actor step read back
- **WHEN** reviewer, step 2, reads `.troupe/performance/1-writer/step.json` after writer, which declares no outputs,
  succeeded with changes and was approved
- **THEN** it reads step 1, kind `actor`, actor `writer`, empty inputs and outputs, outcome `succeeded` and changes
  `approved`

#### Scenario: A tool step read back
- **WHEN** reviewer, step 3, reads `.troupe/performance/2-wait/step.json` after a wait of 0s whose id is `pause`
- **THEN** it reads step 2, id `pause`, kind `tool`, tool `wait`, its input `for` and its outputs typed as its run
  recorded them, and outcome `succeeded`

#### Scenario: A tool step's folder
- **WHEN** reviewer, step 3 after a wait, lists `.troupe/performance/2-wait/`
- **THEN** it finds `brief.md`, `step.json`, `output.json` and `log.md`, and no `changes.diff`

## ADDED Requirements

### Requirement: An actor step with outputs reads back its outputs
An earlier actor step whose actor declares outputs SHALL read back with them: its `step.json`'s outputs hold what its
run recorded, and its folder holds `output.json`, those outputs as typed values.

#### Scenario: Writer's PR read back
- **WHEN** reviewer, step 2, reads `.troupe/performance/1-writer/` after writer set `pr` to 12 and succeeded
- **THEN** `step.json`'s outputs and `output.json` both hold `pr` as `{"type": "number", "value": 12}`
