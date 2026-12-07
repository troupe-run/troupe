# Spec Delta

## MODIFIED Requirements

### Requirement: The model is offered the SDK's tools
Each request SHALL offer the model the plugin SDK's tool definitions as Responses function tools, each with its name,
description and input schema unchanged and `strict` false, and the `init` event SHALL list the same tools.

#### Scenario: The tools offered
- **WHEN** the first request is sent for an actor that declares no outputs
- **THEN** its `tools` are the SDK's tools for the run, `Read`, `Write`, `Edit`, `Glob`, `Grep`, `Delete`, `Move` and
  `Steps`, in that order, each of type `function` with its `name`, `description`, `parameters` and `strict` false
