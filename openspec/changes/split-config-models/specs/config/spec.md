## ADDED Requirements

### Requirement: Config's generated types may span files, each type in one
Config's generated types MAY be split across more than one file. Each type SHALL be generated once, and every type
SHALL be importable from the one module config's types are read from. The quality check SHALL check every generated
file, and SHALL fail on a file in the generated types' package that the schemas don't generate.

#### Scenario: A file the schemas don't generate
- **WHEN** the generated types' package holds a file the schemas don't generate
- **THEN** `scripts/check.py` fails, naming that file and the command that regenerates the types

#### Scenario: A type two schemas use
- **WHEN** a definition is used by more than one config schema
- **THEN** its type is generated once, and each schema's types use that one type

#### Scenario: Every type from one module
- **WHEN** a config type is imported from the module config's types are read from
- **THEN** it's the same type its own generated file defines
