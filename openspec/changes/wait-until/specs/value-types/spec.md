## RENAMED Requirements

- FROM: `### Requirement: There are eight value types`
- TO: `### Requirement: There are nine value types`

## MODIFIED Requirements

### Requirement: There are nine value types
A type declaration SHALL name one of exactly nine types: `text`, `number`, `duration`, `date`, `time`, `datetime`,
`zone`, `yes-no` and `choice`. A declaration that names any other type, or none, SHALL be refused, naming the field
and the nine types. `zone` was added by the owner on 2026-12-06 (troupe#648), revising #640 Q7's eight.

#### Scenario: A declaration of each type
- **WHEN** the SDK reads `{"type": "duration"}`
- **THEN** it's a duration declaration, and the same holds for each of the nine types

#### Scenario: An unknown type
- **WHEN** the SDK reads `{"type": "boolean"}` for the field `inputs.ok`
- **THEN** it's refused, naming `inputs.ok.type`, `boolean` and the nine types

#### Scenario: No type
- **WHEN** the SDK reads `{"min": 1}`
- **THEN** it's refused, naming the field's `type` as required

### Requirement: The schema defines declarations and recorded values
`protocol/schemas/value.schema.json` SHALL define a type declaration and a typed value, as JSON Schema draft 2020-12,
strict like every other schema. Every declaration and value the SDK writes SHALL validate against it, and the SDK
SHALL refuse everything the schema refuses. The SDK also refuses what a schema can't express, such as a date that
doesn't exist or bounds the wrong way round.

#### Scenario: What the SDK writes validates
- **WHEN** the SDK writes a declaration or a typed value of any of the nine types
- **THEN** it validates against the schema's definition

#### Scenario: What only the SDK can refuse
- **WHEN** the SDK reads the recorded date `2026-02-30`
- **THEN** it's refused, though the schema's pattern accepts it

#### Scenario: A field the schema doesn't define
- **WHEN** the SDK reads `{"type": "text", "max": 5}`
- **THEN** it's refused, naming `max` as a field `text` doesn't take, and the schema refuses it too

## ADDED Requirements

### Requirement: A zone is an IANA zone name
A `zone` declaration SHALL take no other field. A zone value SHALL be an IANA zone name the zone database knows,
matched with its case, and SHALL be recorded as that name. An unknown name SHALL be refused as a `time`
declaration's unknown zone is, naming the field and that it must be an IANA zone name.

#### Scenario: A zone
- **WHEN** the SDK parses `Europe/London` against `{"type": "zone"}`
- **THEN** the value is the zone `Europe/London`

#### Scenario: An unknown zone
- **WHEN** the SDK parses `Mars/Olympus` against `{"type": "zone"}`
- **THEN** it's refused, naming the field, `Mars/Olympus` and that it must be an IANA zone name

#### Scenario: A zone in the wrong case
- **WHEN** the SDK parses `europe/london` against `{"type": "zone"}`, on any platform
- **THEN** it's refused, naming the zone as unknown and saying names are case-sensitive

#### Scenario: A field a zone doesn't take
- **WHEN** the SDK reads `{"type": "zone", "min": "UTC"}`
- **THEN** it's refused, naming `min` as a field `zone` doesn't take
