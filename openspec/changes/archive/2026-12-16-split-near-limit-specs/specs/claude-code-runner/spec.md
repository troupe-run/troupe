## REMOVED Requirements

### Requirement: System init maps to the init event
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-events/spec.md`.

### Requirement: The runner sends init before any other event
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-events/spec.md`.

### Requirement: Assistant messages map to turns and tool calls
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-events/spec.md`.

### Requirement: Tool results map to tool_result events
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-events/spec.md`.

### Requirement: API retries map to retry events
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-events/spec.md`.

### Requirement: Rate limit records are reported only when not allowed
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-events/spec.md`.

### Requirement: The result record maps to the result event
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-events/spec.md`.

### Requirement: Permission denials are reported before the result
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-events/spec.md`.

### Requirement: Records the mapping doesn't name are kept and noted
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-events/spec.md`.

### Requirement: The runner never invents a result
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-events/spec.md`.

### Requirement: Summaries fit below the event limit
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-events/spec.md`.

### Requirement: Write effects become edit rules
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-effects/spec.md`.

### Requirement: The scratch directory is Claude Code's to use
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-effects/spec.md`.

### Requirement: Delete and move effects are troupe's own tools
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-effects/spec.md`.

### Requirement: Options can't widen the effects
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-effects/spec.md`.

### Requirement: What the translation can't cover is said, not hidden
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-effects/spec.md`.

### Requirement: A pattern Claude Code would read differently is refused
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-effects/spec.md`.

### Requirement: An error result's reason comes from Claude Code's own fields
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-events/spec.md`.

### Requirement: An API error maps by its error code, then the last retry, then its status
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-events/spec.md`.

### Requirement: An assistant message's other model is a served_model event
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-events/spec.md`.

### Requirement: The result's other models are served_model events before it
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-events/spec.md`.

### Requirement: Claude Code's context limit maps to context-length
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-events/spec.md`.

### Requirement: Claude Code's compaction is a context event
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-events/spec.md`.

### Requirement: The step tools are troupe's own tools too
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-effects/spec.md`.

### Requirement: Outputs set through the server reach the result
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-effects/spec.md`.

### Requirement: The Claude Code runner can carry a run on
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-pausing/spec.md`.

### Requirement: Pausing tools are offered through troupe's MCP server
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-pausing/spec.md`.

### Requirement: A pausing call is deferred by the runner's own hook
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-pausing/spec.md`.

### Requirement: A deferred call maps to a paused result
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-pausing/spec.md`.

### Requirement: A pausing tool's call is reported by troupe's name
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-pausing/spec.md`.

### Requirement: The session is kept only in troupe's store
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-pausing/spec.md`.

### Requirement: A resumed run carries Claude Code's session on
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-pausing/spec.md`.

### Requirement: Each part reports only its own cost
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-pausing/spec.md`.

### Requirement: Pausing needs a Claude Code new enough to defer
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-pausing/spec.md`.

### Requirement: A pausing call that reaches the server doesn't hang
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-pausing/spec.md`.

### Requirement: The live test pauses and carries on
**Reason**: Moved unchanged, to keep the claude-code-runner spec under the size gate (#772).
**Migration**: The same requirement, word for word, in `openspec/specs/claude-code-pausing/spec.md`.
