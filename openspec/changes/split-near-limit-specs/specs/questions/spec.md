## REMOVED Requirements

### Requirement: A question's time limit is set only in config
**Reason**: Moved unchanged, to keep the questions spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/question-limits/spec.md`.

### Requirement: Each limit setting resolves through the layers on its own
**Reason**: Moved unchanged, to keep the questions spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/question-limits/spec.md`.

### Requirement: A limit that takes a recommendation needs one
**Reason**: Moved unchanged, to keep the questions spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/question-limits/spec.md`.

### Requirement: A question records its limit when it's asked
**Reason**: Moved unchanged, to keep the questions spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/question-limits/spec.md`.

### Requirement: Resume before a question's deadline is refused
**Reason**: Moved unchanged, to keep the questions spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/question-limits/spec.md`.

### Requirement: After the deadline, resume can take the recommendation
**Reason**: Moved unchanged, to keep the questions spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/question-limits/spec.md`.

### Requirement: After the deadline, resume can fail the step
**Reason**: Moved unchanged, to keep the questions spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/question-limits/spec.md`.

### Requirement: A recommendation that no longer fits after the deadline fails the step
**Reason**: Moved unchanged, to keep the questions spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/question-limits/spec.md`.

### Requirement: An answer given after the deadline still wins
**Reason**: Moved unchanged, to keep the questions spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/question-limits/spec.md`.

### Requirement: Troupe question shows the limit
**Reason**: Moved unchanged, to keep the questions spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/question-limits/spec.md`.

### Requirement: Status shows an open question's limit
**Reason**: Moved unchanged, to keep the questions spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/question-limits/spec.md`.

### Requirement: Logs show a question that timed out
**Reason**: Moved unchanged, to keep the questions spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/question-limits/spec.md`.

### Requirement: Resume after a deadline can be rehearsed
**Reason**: Moved unchanged, to keep the questions spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/question-limits/spec.md`.

### Requirement: An agent can ask a question mid-step
**Reason**: Moved unchanged, to keep the questions spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/agent-questions/spec.md`.

### Requirement: An agent's question brings a recommendation
**Reason**: Moved unchanged, to keep the questions spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/agent-questions/spec.md`.

### Requirement: A malformed question from an agent is an error result
**Reason**: Moved unchanged, to keep the questions spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/agent-questions/spec.md`.

### Requirement: An agent's question can only be for director
**Reason**: Moved unchanged, to keep the questions spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/agent-questions/spec.md`.

### Requirement: An agent's question goes to a role through the call and config's layers
**Reason**: Moved unchanged, to keep the questions spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/agent-questions/spec.md`.

### Requirement: An agent's call can't set a question's time limit
**Reason**: Moved unchanged, to keep the questions spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/agent-questions/spec.md`.

### Requirement: An agent's question's limit resolves through the actor and the theatre
**Reason**: Moved unchanged, to keep the questions spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/agent-questions/spec.md`.

### Requirement: Answering an agent's question carries the agent on
**Reason**: Moved unchanged, to keep the questions spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/agent-questions/spec.md`.

### Requirement: After the deadline, an agent's question takes its recommendation
**Reason**: Moved unchanged, to keep the questions spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/agent-questions/spec.md`.

### Requirement: After the deadline, an agent's question can fail its step
**Reason**: Moved unchanged, to keep the questions spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/agent-questions/spec.md`.

### Requirement: An agent's question is shown as a flow's is, naming the agent
**Reason**: Moved unchanged, to keep the questions spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/agent-questions/spec.md`.

## MODIFIED Requirements

### Requirement: The flow decider has an asking phase
While a performance's latest run is paused on an answer cue, the performance SHALL be asking. `troupe answer` is
decided as above. `troupe resume` SHALL be decided by the question's limit (spec: question-limits). Approve, reject
and accept SHALL be refused, their fix naming `troupe answer <performance>` and `troupe discard <performance>`.

#### Scenario: Resuming a question
- **WHEN** a flow asks at step 1 with no limit, and a person runs `troupe resume <performance>`
- **THEN** it is refused with `performance.asking`, naming `troupe question <performance>` and `troupe answer
  <performance>`

#### Scenario: Approving a question
- **WHEN** a flow asks at step 2, and a person runs `troupe approve <performance>`
- **THEN** it is refused, and its fix names `troupe answer <performance>` and `troupe discard <performance>`
