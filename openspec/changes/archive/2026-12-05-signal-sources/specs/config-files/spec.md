## ADDED Requirements

### Requirement: Each source in config is projected to its own file
Each source in the theatre's config SHALL be written to `.troupe/sources/<name>.yaml`, holding only the fields config
sets and naming its schema as every config file does (`config/source.schema.json`). A built-in source config doesn't
set SHALL have no file.

#### Scenario: An override of the built-in
- **WHEN** config sets only `sources.github.endpoint=https://ghe.example.com/api/v3`
- **THEN** `.troupe/sources/github.yaml` holds its two schema lines and the endpoint, and nothing else

#### Scenario: No sources in config
- **WHEN** config has no `sources`
- **THEN** there's no `.troupe/sources/` directory

#### Scenario: The file validates against its schema
- **WHEN** a written source file is validated against the source schema troupe carries
- **THEN** it is valid

### Requirement: Source files are a known kind
`.troupe/sources/<name>.yaml` SHALL be a kind in the registry of file kinds. Any other file in `.troupe/sources/` SHALL
be refused when syncing with `config.unknown-file`, as in any config directory.

#### Scenario: A stray file
- **WHEN** `.troupe/sources/notes.txt` exists and a person runs `troupe sync`
- **THEN** it is refused with `config.unknown-file`, naming the file
