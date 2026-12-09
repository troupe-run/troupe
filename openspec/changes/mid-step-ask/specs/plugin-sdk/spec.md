## ADDED Requirements

### Requirement: The SDK checks a question as troupe does
The SDK SHALL check a question as asked, with the standard library only, by the rules troupe's question schema
publishes and the rules across its fields. troupe SHALL check a flow's `ask` step with the same code, so an agent's
question and a flow's are refused for the same problems, worded the same way.

#### Scenario: A headline alone, both ways
- **WHEN** the same question, with a headline and an answer type and no synopsis or detail, is checked as a flow's
  `ask` step and as an agent's call
- **THEN** both are refused for the same problem, the step's naming `with.synopsis` and the call's `synopsis`

### Requirement: The SDK offers a pausing tool's shaped input with its schema
The SDK SHALL describe a pausing tool's shaped input to the model with the schema run start gives it, and SHALL check
a call to a pausing tool with a shaped input with its own check for that tool. A run start offering a pausing tool
with a shaped input the SDK has no check for SHALL be refused as a protocol error.

#### Scenario: A shaped input the SDK can't check
- **WHEN** a run start's `pausing` offers a tool named `poll` with a shaped input
- **THEN** the SDK refuses the run start, naming `poll` and that it can't check its call
