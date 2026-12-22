# cli-errors Specification

## Purpose

Capability: `cap:cli`

How the troupe command line reports what goes wrong: errors rendered from structured data, each usage problem named by
its own code with the command it concerns, and exit codes defined in one place.

## Requirements

### Requirement: Errors are rendered from structured data
Every error SHALL originate as structured data with a problem, an optional path, and a fix. The CLI SHALL render it
to standard error, write nothing to standard output, and exit non-zero. The structured shape SHALL be defined once,
in the language-neutral protocol, so other surfaces can render the same error their own way.

#### Scenario: An error names the problem and the fix
- **WHEN** a command fails
- **THEN** standard error contains the problem and the fix
- **AND** it contains the path when the error concerns a file or directory
- **AND** standard output is empty
- **AND** the exit code is non-zero

#### Scenario: Error data matches the protocol schema
- **WHEN** any error the CLI can produce is serialised as data
- **THEN** it validates against the protocol's error schema, including the details schema for its code

### Requirement: Usage errors and unknown commands
A usage error SHALL exit with code 2. An unknown subcommand or flag SHALL be reported as a usage error that names
what was not recognised and, where one exists, the closest valid alternative.

#### Scenario: Unknown subcommand with a near match
- **WHEN** a user runs `troupe verison`
- **THEN** the exit code is 2
- **AND** the message names `verison` as unknown and suggests `--version`

#### Scenario: Unknown flag
- **WHEN** a user passes a flag the CLI does not define
- **THEN** the exit code is 2
- **AND** the message names the flag

#### Scenario: Unknown flag after a command
- **WHEN** a user runs `troupe status --bogus`
- **THEN** the exit code is 2
- **AND** the message names `--bogus` and `troupe status`
- **AND** the fix, when there is no near match, points at `troupe status --help`

#### Scenario: A separator before any command
- **WHEN** a user runs `troupe -- echo x`, with `--` before the command
- **THEN** the exit code is 2
- **AND** the message says `--` comes before any command, and the fix says to put the command first

#### Scenario: An empty argument where the command goes
- **WHEN** a user runs `troupe '' status`
- **THEN** the exit code is 2
- **AND** the error says an empty argument is not a troupe command, and validates against the protocol's error schema

### Requirement: A usage problem carries no surface prefix
A usage error's problem SHALL NOT begin with a surface's name or prefix, such as `troupe:`. Each surface SHALL add
its own prefix when it renders the error, so the CLI prints `troupe: ` exactly once at the start of the problem.

#### Scenario: The prefix appears once
- **WHEN** a person runs `troupe perform tester --runner scripted`
- **THEN** the first line of standard error starts with `troupe: ` and does not contain `troupe: troupe:`
- **AND** the error's problem data does not start with `troupe:`

#### Scenario: Every usage shape is prefix-free
- **WHEN** the CLI reports any usage error, whether an unknown command, an unknown flag, a dash-leading value, a
  missing argument, a missing one-of, conflicting options, an extra argument, a missing value, an invalid value or
  the backstop
- **THEN** its problem does not start with `troupe:`

### Requirement: A usage error names the command it concerns and points at its help
A usage error found after the command line has chosen a command SHALL name that command (for example
`troupe perform`) in its problem and in its details, and its fix SHALL point at that command's help
(`troupe perform --help`) unless it gives a more specific fix. A usage error found before any command is chosen SHALL
point at `troupe --help`.

#### Scenario: A command's usage error points at the command's help
- **WHEN** a person runs `troupe logs` with no run
- **THEN** the problem names `troupe logs`
- **AND** the fix says to run `troupe logs --help`

#### Scenario: An error before any command points at the root help
- **WHEN** a person runs `troupe nosuchthing`
- **THEN** the fix points at `troupe --help`

### Requirement: Each usage shape has its own code
Each usage shape SHALL have its own code, exiting 2, with details naming the command and what was wrong:
`usage.missing-argument`, `usage.missing-one-of`, `usage.conflicting-options`, `usage.extra-argument`,
`usage.missing-value` and `usage.invalid-value`. The scenarios define each shape.

#### Scenario: A required option is missing
- **WHEN** a person runs `troupe perform tester --no-effect-check`
- **THEN** it fails with `usage.missing-argument`, naming `troupe perform` and `--runner`

#### Scenario: A required positional is missing
- **WHEN** a person runs `troupe logs`
- **THEN** it fails with `usage.missing-argument`, naming `troupe logs` and the run

#### Scenario: A required one-of group got none
- **WHEN** a person runs `troupe perform tester --runner scripted`
- **THEN** it fails with `usage.missing-one-of`, naming `troupe perform`, `--expect` and `--no-effect-check`

#### Scenario: Two exclusive options given
- **WHEN** a person runs `troupe perform tester --runner scripted --expect out.txt --no-effect-check`
- **THEN** it fails with `usage.conflicting-options`, naming `troupe perform`, `--expect` and `--no-effect-check`

#### Scenario: A repeatable option given twice is not a conflict
- **WHEN** a person gives `--expect a.txt --expect b.txt` and no `--no-effect-check`
- **THEN** no `usage.conflicting-options` error is reported

#### Scenario: Too many positional values
- **WHEN** a person runs `troupe status one two`
- **THEN** it fails with `usage.extra-argument`, naming `troupe status` and `two`

#### Scenario: An option with no value at the end
- **WHEN** a person runs `troupe status --limit`
- **THEN** it fails with `usage.missing-value`, naming `troupe status` and `--limit`

#### Scenario: An option followed by another flag instead of its value
- **WHEN** a person runs `troupe status --limit --json`
- **THEN** it fails with `usage.missing-value`, naming `--limit`

#### Scenario: A value of the wrong type
- **WHEN** a person runs `troupe status --limit notanumber`
- **THEN** it fails with `usage.invalid-value`, naming `troupe status`, `--limit` and `notanumber`

#### Scenario: Values after `--` count as positionals
- **WHEN** a person runs `troupe status -- -5 -6`
- **THEN** it fails with `usage.extra-argument`, naming `-6`

### Requirement: An unanticipated usage problem is still reported as structured data
A usage problem the CLI's own checks do not recognise SHALL be reported as `usage.invalid`, exiting 2, with the
underlying message as its problem (with no surface prefix), the command in its details (or none, before a command is
chosen), and a fix pointing at the relevant help. It SHALL NOT fall through to a success or to another code.

#### Scenario: A parse failure the checks did not anticipate
- **WHEN** the argument parser reports a failure that is not one of the named usage shapes
- **THEN** the error is `usage.invalid`, exits 2, and validates against the protocol's error schema

### Requirement: Exit codes are defined in one place
Every exit code the CLI can return SHALL be defined in a single named table that the CLI and its documentation both
use. The CLI SHALL NOT return a code that is absent from that table.

#### Scenario: Every returned code is documented
- **WHEN** the CLI exits for any reason covered by the test suite
- **THEN** the exit code appears in the exit-code table

### Requirement: A value that may hold a secret is never in a usage error
When a command refuses a value that may hold a secret, such as an argument that should be `<name>=<value>` but has no
`=`, so a value typed after a space was read into it, the refusal SHALL be `usage.invalid-value` with no `value` in
its details. Its `argument` SHALL name the argument by its position, and no part of the value SHALL be in the error.

#### Scenario: A config value typed after a space
- **WHEN** a person runs `troupe config set runtimes.box.endpoint https://user:<canary>@example.com/v1`
- **THEN** it fails with `usage.invalid-value`, exiting 2, its details naming `config set` and `path=value 1` and
  holding no `value`, and the error holds the canary nowhere

#### Scenario: A value that can be repeated still is
- **WHEN** a person runs `troupe status --limit notanumber`
- **THEN** it fails with `usage.invalid-value`, its details holding `notanumber` as the value
