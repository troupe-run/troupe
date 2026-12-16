# Spec Delta

## MODIFIED Requirements

### Requirement: The reference pages generate what has a source
The user docs SHALL generate these regions: the CLI's commands, arguments, options and help text from the CLI's own
definitions; the exit codes from the exit-code enum; every event troupe records, with its fields and their
descriptions, from `protocol/schemas/events/`; the config schema from `protocol/schemas/`; the value types from
`protocol/schemas/value.schema.json`; and every error and notice code from troupe's catalogue of codes and the
protocol's error and notice schemas.

#### Scenario: The events page
- **WHEN** a reader opens the events page
- **THEN** it lists every event schema under `protocol/schemas/events/`, each with every field its schema defines

#### Scenario: The value-types page
- **WHEN** a reader opens `docs/prompt-book/value-types.md`
- **THEN** it lists each of the nine types the value schema's declaration allows, each with every field its
  declaration takes and that field's description, and the value troupe records for it
- **AND** it says that a declaration with a field its type doesn't take, or a bound that isn't a value of its type,
  is refused

#### Scenario: The error codes page
- **WHEN** a reader opens `docs/prompt-book/error-codes.md`
- **THEN** it lists every error code troupe's catalogue declares, by family, each with its exit code, its meaning
  and the fields its details hold, and links each family's schema

#### Scenario: The notice codes page
- **WHEN** a reader opens `docs/prompt-book/notice-codes.md`
- **THEN** it lists every notice code troupe's catalogue declares, each with its meaning and the fields its details
  hold

#### Scenario: A code added without a meaning
- **WHEN** a change declares a new error code with an empty meaning
- **THEN** the docs check fails, naming the code and where its meaning goes

## ADDED Requirements

### Requirement: The config reference expands every nested object
The generated config reference SHALL give every object a config field holds that has fields of its own, a field
table of its own: each such object once, however many fields hold it, and each field that holds it SHALL link to its
table. An object whose fields are names a person chooses SHALL say what each name's value holds.

#### Scenario: An actor's outputs
- **WHEN** a reader opens the config schema page's actor table
- **THEN** its `outputs` field links to a table for Outputs, which says each name's value is an output
  declaration and links to the value-types page

#### Scenario: A flow's steps
- **WHEN** a reader opens the config schema page's flow table
- **THEN** each step kind a flow's `steps` takes has a field table of its own

#### Scenario: An object two files share
- **WHEN** the actor's `runs` and the theatre's `runs` both hold Run limits, defined once
- **THEN** the page has one table for Run limits, and both fields link to it

#### Scenario: Two objects with the same title
- **WHEN** the actor and the theatre each define their own Questions, which differ
- **THEN** the page has a table for each, headed by the file that holds it, such as "Actor's questions" and
  "Theatre's questions", and each field links to its own

### Requirement: Generated pages link where users write values and read codes
The pages where a user declares a typed value SHALL link the value-types page: build-a-flow's sections on inputs,
an actor's outputs and asking a question, and roles-and-actors where it says what an actor's outputs are. The CLI
page's section on errors SHALL link the error and notice code pages.

#### Scenario: Declaring a flow input
- **WHEN** a reader of build-a-flow's inputs section wants the fields a number input takes
- **THEN** the section links `value-types.md`, where the number type's fields are listed
