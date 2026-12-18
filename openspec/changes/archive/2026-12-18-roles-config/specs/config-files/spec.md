## ADDED Requirements

### Requirement: Each role in config is projected to its own file
Each role in the theatre's config SHALL be written to `.troupe/roles/<name>.yaml`, holding its description and naming
its schema as every config file does (`config/role.schema.json`). The built-in `director`, when config doesn't
override its description, SHALL have no file.

#### Scenario: A declared role
- **WHEN** config declares `roles.qa.description="Checks behaviour before release"`
- **THEN** `.troupe/roles/qa.yaml` holds its two schema lines and `description: Checks behaviour before release`, and
  nothing else

#### Scenario: No roles in config
- **WHEN** config has no `roles`
- **THEN** there's no `.troupe/roles/` directory

#### Scenario: A removed role
- **WHEN** `roles.qa` is removed from config
- **THEN** `.troupe/roles/qa.yaml` is removed

#### Scenario: The file validates against its schema
- **WHEN** a written role file is validated against the role schema troupe carries
- **THEN** it is valid

### Requirement: Role files are a known kind
`.troupe/roles/<name>.yaml` SHALL be a kind in the registry of file kinds. Any other file in `.troupe/roles/` SHALL
be refused when syncing with `config.unknown-file`, as in any config directory.

#### Scenario: A stray file
- **WHEN** `.troupe/roles/notes.txt` exists and a person runs `troupe sync`
- **THEN** it is refused with `config.unknown-file`, naming the file

#### Scenario: A role file written by hand
- **WHEN** a person writes `.troupe/roles/ops.yaml` holding `description: Runs the deploys` and runs `troupe sync`
- **THEN** one change by the `unknown` actor declares `roles.ops` with that description
