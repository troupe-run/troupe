# Spec Delta

## MODIFIED Requirements

### Requirement: The tools are file tools, with no shell
The SDK SHALL offer the seven file tools, `Read`, `Write`, `Edit`, `Glob`, `Grep`, `Delete` and `Move`, then, when the
runner took the `step-tools` capability, the step tools (spec: step-tools): `Steps`, and `Output` when the run's actor
declares outputs. Each SHALL come with a
definition a runner can give its model: its name, a description and a closed JSON Schema for its input. There SHALL
be no tool that runs a command.

#### Scenario: The definitions a runner offers
- **WHEN** a runner that took the `step-tools` capability asks the SDK for its tool definitions for an actor that
  declares no outputs
- **THEN** it gets the seven file tools and `Steps`, each with a name, a description and an input schema whose objects
  are closed

#### Scenario: A model asks for a shell
- **WHEN** a model calls a tool named `Bash`
- **THEN** the result is an error naming `Bash` as unknown and listing the tools offered, and nothing runs
