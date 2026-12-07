# Spec Delta

## MODIFIED Requirements

### Requirement: Delete and move effects are troupe's own tools
When the actor declares `delete` or `move`, the runner SHALL offer Claude Code troupe's `Delete` and `Move` tools,
carried out by the SDK and checked against the declaration on each call, through an MCP server of its own named only
by `--mcp-config`, and allow them by rule. Their calls and results SHALL be reported as the runner reports other tool
calls. With neither declared, the server SHALL offer neither.

#### Scenario: A declared delete
- **WHEN** the actor declares `delete` for `drafts/**` and Claude Code calls troupe's `Delete` on `drafts/a.md`
- **THEN** the file is removed, and a `tool_call` and `tool_result` for it are reported

#### Scenario: A refused move
- **WHEN** the actor declares `move` for `drafts/**` and Claude Code calls troupe's `Move` from `drafts/a.md` to
  `docs/a.md`
- **THEN** the result Claude Code gets is an error naming the `move` effect, and nothing moves

#### Scenario: Nothing to delete or move
- **WHEN** the actor declares only `write`
- **THEN** the MCP server offers no `Delete` or `Move`

## ADDED Requirements

### Requirement: The step tools are troupe's own tools too
The runner SHALL take the `step-tools` capability, and offer Claude Code `Steps`, and `Output` when run start carries
outputs, through the same MCP server, allowed by rule. The server SHALL start whenever any troupe tool is offered, so
with `step-tools` it always starts.

#### Scenario: A read-only actor
- **WHEN** an actor that declares no effects and no outputs starts a run on the claude-code runner
- **THEN** Claude Code is given `--mcp-config` for troupe's server, which lists `Steps` only

#### Scenario: An actor with outputs
- **WHEN** writer declares `pr`, a number
- **THEN** the server lists `Steps` and `Output`, and both are allowed by rule

### Requirement: Outputs set through the server reach the result
Each output Claude Code sets through troupe's `Output` SHALL reach the runner, and the runner SHALL send the outputs
set, the last value of each, with its result.

#### Scenario: An output set mid-run
- **WHEN** Claude Code calls `Output` with `pr` and 12, and its run ends ok
- **THEN** the runner's result carries `pr` as 12
