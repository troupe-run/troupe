## ADDED Requirements

### Requirement: The Claude Code runner doesn't accept resume yet
The Claude Code runner SHALL NOT accept the `resume` capability until it can keep and restore Claude Code's session
(#655), so its actors are offered no pausing tool.

#### Scenario: Its handshake
- **WHEN** troupe offers `transcript-kinds` and `resume`
- **THEN** the Claude Code runner's answer names neither
