## ADDED Requirements

### Requirement: Each person in config is projected to its own file
Each person in the theatre's config SHALL be written to `.troupe/people/<handle>.yaml`, holding the fields config
sets for them, `emails` then `roles`, and naming its schema as every config file does (`config/person.schema.json`).

#### Scenario: A person with emails and roles
- **WHEN** config sets `people.ada.emails` to `["ada@example.com", "ada@personal.dev"]` and `people.ada.roles` to
  `["director", "qa"]`
- **THEN** `.troupe/people/ada.yaml` holds its two schema lines, then `emails` and `roles` with those values, and
  nothing else

#### Scenario: No people in config
- **WHEN** config has no `people`
- **THEN** there's no `.troupe/people/` directory

#### Scenario: A removed person
- **WHEN** `people.ada` is removed from config
- **THEN** `.troupe/people/ada.yaml` is removed

#### Scenario: The file validates against its schema
- **WHEN** a written person file is validated against the person schema troupe carries
- **THEN** it is valid

### Requirement: Person files are a known kind
`.troupe/people/<handle>.yaml` SHALL be a kind in the registry of file kinds. Any other file in `.troupe/people/`
SHALL be refused when syncing with `config.unknown-file`, as in any config directory.

#### Scenario: A stray file
- **WHEN** `.troupe/people/notes.txt` exists and a person runs `troupe sync`
- **THEN** it is refused with `config.unknown-file`, naming the file

#### Scenario: A person file written by hand
- **WHEN** a person writes `.troupe/people/sam.yaml` holding `emails: [sam@example.com]` and runs `troupe sync`
- **THEN** one change by the `unknown` actor declares `people.sam` with that email

#### Scenario: A person's file moved by hand
- **WHEN** a person runs `git mv .troupe/people/ada.yaml .troupe/people/ada-l.yaml`, then `troupe sync`
- **THEN** one change by the `unknown` actor renames `people.ada` to `people.ada-l`
