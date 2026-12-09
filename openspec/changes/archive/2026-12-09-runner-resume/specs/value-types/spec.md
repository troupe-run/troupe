## ADDED Requirements

### Requirement: A datetime declaration can require an offset
A `datetime` declaration SHALL take an optional `offset`, whose only value is `required`. With it, a datetime given
without an offset SHALL be refused, naming the field and a form with an offset, and SHALL NOT take the recording
machine's zone. Any other value of `offset` SHALL be refused as a malformed declaration.

#### Scenario: A datetime with an offset where one is required
- **WHEN** the SDK parses `2026-12-08T09:00+11:00` against `{"type": "datetime", "offset": "required"}`
- **THEN** the value is that instant

#### Scenario: A datetime without one
- **WHEN** the SDK parses `2026-12-08T09:00` against `{"type": "datetime", "offset": "required"}`
- **THEN** it's refused, naming the field and `2026-12-08T09:00+11:00` as the form with an offset

#### Scenario: A malformed offset rule
- **WHEN** a declaration is `{"type": "datetime", "offset": "optional"}`
- **THEN** the schema refuses it
