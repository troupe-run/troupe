# Spec Delta

## MODIFIED Requirements

### Requirement: The runner identifies itself as mistralrs
The runner SHALL answer `initialize` with the name `mistralrs` and its package's version. Its `init` event SHALL name
the runner the same way, the engine `mistral.rs` with the installed `mistralrs` version and the run's model, the SDK's
tools for the run, and `effects` `checked`.

#### Scenario: Init for a run
- **WHEN** a run starts with the model `/models/qwen3-0.6b.gguf`, and `mistralrs` 0.9.5 is installed, for an actor
  that declares no outputs
- **THEN** the `init` event's engine is `{"name": "mistral.rs", "version": "0.9.5", "model":
  "/models/qwen3-0.6b.gguf"}`, its tools are `Read`, `Write`, `Edit`, `Glob`, `Grep`, `Delete`, `Move` and `Steps`,
  and its `effects` is `checked`
