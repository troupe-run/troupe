## MODIFIED Requirements

### Requirement: Files in config directories are known kinds
Every file in a config directory SHALL match a kind in the registry of file kinds, be a staged write, or be a named
operating-system file. Any other file SHALL be refused when syncing, with `config.unknown-file`, naming it.
`events/`, `local/`, `.gitignore`, `.gitattributes` and `troupe.yaml` SHALL be reserved and never config.
`theatre.yaml` at the top of `.troupe/` SHALL be the theatre's settings file.

#### Scenario: A stray file
- **WHEN** `.troupe/actors/notes.txt` exists and a person runs `troupe sync`
- **THEN** it is refused with `config.unknown-file`, naming the file

#### Scenario: Finder's metadata
- **WHEN** `.troupe/actors/.DS_Store` exists
- **THEN** syncing ignores it

#### Scenario: The theatre's file
- **WHEN** `.troupe/theatre.yaml` exists and a person runs `troupe sync`
- **THEN** it is read as the theatre's settings, not refused

## ADDED Requirements

### Requirement: The theatre's settings are projected to their own file
When config's theatre has any setting, it SHALL be written to `.troupe/theatre.yaml`, holding every field config sets
in the theatre schema's order, and naming the theatre schema as actor files name theirs. When it has none, the file
SHALL be removed. A hand edit to it SHALL be swept like an actor file's.

#### Scenario: The theatre's file
- **WHEN** a person runs `troupe config set theatre.questions.to=director`
- **THEN** `.troupe/theatre.yaml` names the theatre schema twice and holds `questions` with `to: director`

#### Scenario: No settings
- **WHEN** the theatre's only setting is unset
- **THEN** `.troupe/theatre.yaml` is removed

#### Scenario: A hand edit
- **WHEN** a person writes `.troupe/theatre.yaml` by hand with `questions: {to: director}` and runs a troupe command
- **THEN** the sweep records the change with an `unknown` actor and the file in its lineage

#### Scenario: A hand edit naming a role that can't be asked
- **WHEN** a person edits `.troupe/theatre.yaml` so `questions.to` is `reviewer`, and runs a command that sweeps
- **THEN** the sweep refuses it as setting it would, and config keeps the theatre's settings as they were
