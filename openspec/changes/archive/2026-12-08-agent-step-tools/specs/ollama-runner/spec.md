# Spec Delta

## MODIFIED Requirements

### Requirement: The runner identifies itself as ollama
The runner SHALL answer `initialize` with the name `ollama` and its package's version. Its `init` event SHALL name
the runner the same way, the engine `ollama` with the version Ollama reports and the model from the run's runtime, the
SDK's tools for the run, and `effects` `checked`.

#### Scenario: Init for a run
- **WHEN** a run starts with a runtime whose model is `qwen3:4b`, against an Ollama that reports version `0.12.6`, for
  an actor that declares no outputs
- **THEN** the `init` event's engine is `{"name": "ollama", "version": "0.12.6", "model": "qwen3:4b"}`, its tools are
  `Read`, `Write`, `Edit`, `Glob`, `Grep`, `Delete`, `Move` and `Steps`, and its `effects` is `checked`
