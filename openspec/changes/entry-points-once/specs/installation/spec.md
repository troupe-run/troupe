## ADDED Requirements

### Requirement: The installed plugins are looked up once per process
troupe SHALL look up the plugins installed with it (stages, VCS adapters, artifact stores, event stores and identity
sources) once per process, the first time it needs any of them, and SHALL serve every later need in that process from
that lookup, because what's installed can't change while a process runs. The plugins found, and each refusal of a
plugin that isn't installed or can't be loaded, SHALL be the same as looking them up each time.

#### Scenario: Several commands in one process
- **WHEN** one process runs `init` and then several commands that open the event store, the VCS adapter and the
  identity chain
- **THEN** the installed plugins are looked up once

#### Scenario: A plugin that isn't installed is still refused
- **WHEN** a process has looked up its plugins and is then asked for a stage named `docker` that no package installs
- **THEN** it fails with `stage.unknown`, naming the stages that are installed

#### Scenario: A plugin that fails to load still fails each time
- **WHEN** an installed plugin's module raises when it's loaded, and it's asked for twice in one process
- **THEN** both asks fail as the first did, since only the lookup is kept, not the loading
