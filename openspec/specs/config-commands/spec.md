# config-commands Specification

## Purpose

Capability: `cap:config`, `cap:cli`

How the config commands read what a person types: `troupe config set`, `unset`, `mv` and `get`, each value typed
by the schema at its path, a path that can put any key in brackets and is shown as it's typed, and a refused value
repeated nowhere.

## Requirements

### Requirement: Config commands
`troupe config set <path>=<value>…` SHALL set values, with `<path>=@<file>` reading a value from a file;
`troupe config unset <path>…` SHALL remove values or groups; `troupe config mv <kind>.<old> <kind>.<new>` SHALL rename
an actor or a runtime; and `troupe config get [<path>]` SHALL show the merged config, or the value or group at a path,
and with `--resolved`, a runtime's resolved values (spec: runtimes). A change SHALL accept `--reason`, recorded in its
lineage.

#### Scenario: A character from a file
- **WHEN** a person runs `troupe config set actors.tester.character=@tester-character.md`
- **THEN** the character is that file's text exactly

#### Scenario: A reason
- **WHEN** a person runs `troupe config set actors.tester.runner=scripted --reason "offline tests"`
- **THEN** the change's lineage records the reason

#### Scenario: Resolved runtimes
- **WHEN** a person runs `troupe config get --resolved`
- **THEN** it shows every runtime, built-in or in config, with each value's source

#### Scenario: A rename with a reason
- **WHEN** a person runs `troupe config mv actors.tester actors.qa --reason "clearer name"`
- **THEN** one change renames `tester` to `qa`, and its lineage records the reason

### Requirement: Command-line values are typed by the schema
The CLI SHALL type a value by the schema at its path: a string as given, an integer, number or boolean parsed
strictly, and an array as JSON. Where the schema doesn't give one type, the value SHALL be refused unless it is
given as JSON with `--json`, naming the path. A refusal SHALL NOT repeat the value.

#### Scenario: A number for a string field
- **WHEN** a person sets a string field to `3`
- **THEN** the value is the string `"3"`

#### Scenario: A boolean that isn't one
- **WHEN** a person sets a boolean field to `yes`
- **THEN** it is refused, naming the path and saying to write `true` or `false`, without repeating `yes`

#### Scenario: JSON that isn't JSON
- **WHEN** a person runs `troupe config set --json` with a value that isn't JSON
- **THEN** it is refused, naming the path, the line and column where the JSON stopped making sense and why, without
  repeating any of the value, and its details hold the path, the rule, the line and the column

### Requirement: A config path can put any key in brackets
A config path typed in a command SHALL be keys joined by dots, where any key MAY be written in square brackets instead,
with no dot before the bracket. Nothing inside brackets SHALL split the key. Inside brackets `\]` SHALL be a `]` and
`\\` a `\`. A bracketed key and the same key written plain SHALL be the same path.

#### Scenario: A model's name that holds a dot
- **WHEN** a person types the path `runtimes.openai.prices[gpt-4.1].input`
- **THEN** its keys are `runtimes`, `openai`, `prices`, `gpt-4.1` and `input`

#### Scenario: A plain path is unchanged
- **WHEN** a person runs `troupe config set actors.tester.runner=scripted`
- **THEN** the change has one entry, for the path `["actors", "tester", "runner"]`

#### Scenario: Brackets around a key that needs none
- **WHEN** a person runs `troupe config get actors[tester].runner`
- **THEN** it shows the same value as `troupe config get actors.tester.runner`

#### Scenario: Escapes inside brackets
- **WHEN** a person types the path `a[x\]y\\z]`
- **THEN** its keys are `a` and `x]y\z`

#### Scenario: A colon needs no brackets
- **WHEN** a person types the path `runtimes.ollama.prices.llama3:3b`
- **THEN** its keys are `runtimes`, `ollama`, `prices` and `llama3:3b`

### Requirement: Every config command reads a path the same way
`troupe config set` (including `<path>=@<file>`), `troupe config unset`, `troupe config get` and `troupe config get
--resolved` SHALL read a path with the same syntax. In `troupe config set`, the path SHALL end at the first `=` that
isn't inside brackets.

#### Scenario: Set at a bracketed key
- **WHEN** a person runs `troupe config set runtimes[my.rt].endpoint=http://localhost:9`
- **THEN** it is refused with `config.invalid` because `my.rt` isn't a runtime name, and the error's details hold the
  path `["runtimes", "my.rt"]`

#### Scenario: Unset a bracketed key
- **WHEN** a person runs `troupe config unset runtimes.openai.prices[gpt-4.1]`
- **THEN** the request it sends removes the path `["runtimes", "openai", "prices", "gpt-4.1"]`

#### Scenario: Get at a bracketed key
- **WHEN** a person runs `troupe config get runtimes[my.rt]` and nothing is set there
- **THEN** it says nothing is set at `runtimes[my.rt]`

#### Scenario: A key that holds an equals sign
- **WHEN** a person runs `troupe config set 'actors[a=b].runner=scripted'`
- **THEN** it is refused with `config.invalid` because `a=b` isn't an actor name, and the error's details hold the path
  `["actors", "a=b"]`

#### Scenario: A value from a file at a bracketed key
- **WHEN** a person runs `troupe config set runtimes[my.rt]=@runtime.json`
- **THEN** the file is read as the runtime's JSON, and the change is refused with `config.invalid` for the path
  `["runtimes", "my.rt"]`

#### Scenario: Resolved values for a bracketed runtime name
- **WHEN** a person runs `troupe config get --resolved runtimes[openai]`
- **THEN** it shows the runtime `openai`'s resolved values, as `troupe config get --resolved runtimes.openai` does

### Requirement: A config path is shown in the form it is typed
Wherever troupe shows a config path, in what a config command prints and in the problem and fix of an error, it SHALL
show it in the form a command reads. A key that holds `.`, `[`, `]`, `=` or `\` SHALL be shown in brackets, with `]`
and `\` escaped, and any other key plain. Reading a shown path SHALL give back the same keys.

#### Scenario: A plain key is shown plain
- **WHEN** a person runs `troupe config set actors[tester].runner=scripted`
- **THEN** standard output names the path as `actors.tester.runner`

#### Scenario: An entry at a key that holds a dot
- **WHEN** `troupe config set` or `troupe config unset` reports an entry for the path
  `["runtimes", "openai", "prices", "gpt-4.1", "input"]`
- **THEN** it names the path as `runtimes.openai.prices[gpt-4.1].input`

#### Scenario: An error from the core names a bracketed key
- **WHEN** a person runs `troupe config set runtimes[my.rt].endpoint=http://localhost:9`
- **THEN** the error's problem and fix name the runtime as `runtimes[my.rt]`

#### Scenario: A conflict at a key that holds a dot
- **WHEN** `troupe config get` reports a conflict at the path `["runtimes", "openai", "prices", "gpt-4.1", "input"]`
- **THEN** it names the path as `runtimes.openai.prices[gpt-4.1].input`

#### Scenario: Shown paths read back
- **WHEN** any path of non-empty keys, whatever characters they hold, is shown and the shown text is read as a path
- **THEN** the keys read are the keys shown

### Requirement: A malformed config path is refused
A config path that can't be read SHALL be refused with `config.path-malformed`, exiting 2 as a usage error, before
anything is recorded. The
error SHALL name the text up to where reading failed, or up to the `[` of a bracket it failed inside, the character
position where reading failed, and the rule broken. It SHALL NOT show the text after that, which in `config set` can
hold the value. Nothing about it SHALL be guessed or skipped.

#### Scenario: An unclosed bracket
- **WHEN** a person runs `troupe config unset runtimes.openai.prices[gpt-4.1`
- **THEN** it is refused with `config.path-malformed`, naming the text up to the `[` and saying the `[` has no closing
  `]`

#### Scenario: An escape at the end
- **WHEN** a person types the path `a[b\`
- **THEN** it is refused with `config.path-malformed`, saying the `\` escapes nothing

#### Scenario: An unknown escape
- **WHEN** a person types the path `a[b\.c]`
- **THEN** it is refused with `config.path-malformed`, saying inside brackets only `\]` and `\\` are escapes

#### Scenario: A backslash outside brackets
- **WHEN** a person types the path `runtimes.openai.prices.gpt-4\.1.input`
- **THEN** it is refused with `config.path-malformed`, and the fix says to put a key that holds a dot in brackets,
  such as `[gpt-4.1]`

#### Scenario: An empty key
- **WHEN** a person types the path `actors..runner`, `actors.`, `.actors`, `a[]` or nothing at all
- **THEN** it is refused with `config.path-malformed`, saying a key can't be empty

#### Scenario: Text straight after a bracket
- **WHEN** a person types the path `a[b]c`
- **THEN** it is refused with `config.path-malformed`, saying a `]` is followed by `.`, `[` or the end

#### Scenario: A dot before a bracket
- **WHEN** a person types the path `a.[b]`
- **THEN** it is refused with `config.path-malformed`, and the fix says to write `a[b]`

#### Scenario: A stray closing bracket
- **WHEN** a person types the path `a]b`
- **THEN** it is refused with `config.path-malformed`, saying the `]` closes no `[`

#### Scenario: The error is structured data
- **WHEN** a malformed path is refused
- **THEN** the error validates against the protocol's error schema, its details holding the text up to where reading
  failed, the position and the rule

#### Scenario: A malformed path is a usage error
- **WHEN** a person runs `troupe config unset 'a]b'`
- **THEN** it is refused with `config.path-malformed`, and troupe exits 2

#### Scenario: A value inside a bracket left open
- **WHEN** a person runs `troupe config set 'a[b=https://user:<canary>@example.com\x'`
- **THEN** it is refused with `config.path-malformed`, saying inside brackets only `\]` and `\\` are escapes, and the
  error shows the text only up to the `[`

#### Scenario: The value after a malformed path
- **WHEN** a person runs `troupe config set 'a]b=<canary>'`
- **THEN** it is refused with `config.path-malformed`, saying the `]` closes no `[`, and the error holds none of the
  text after the `]`

### Requirement: A refused config value is repeated nowhere
When `config set`, `config unset` or `config get` refuses a value for its shape, no error, notice, client message or
standard error SHALL hold any part of the value. The error SHALL name the path and what the path takes. A value
SHALL be named only when it has passed its shape check and the rule is about that name: an unknown runner or a
runtime config doesn't define.

#### Scenario: JSON that isn't JSON
- **WHEN** a person runs `troupe config set --json runtimes.box.endpoint=https://user:<canary>@example.com/v1`
- **THEN** it is refused with `config.invalid`, naming `runtimes.box.endpoint` and where the JSON stopped making sense,
  and neither the standard error nor the client message holds the canary or `example.com`

#### Scenario: A value that isn't the path's type
- **WHEN** a person sets a boolean, a number, a list or group, or a path with no single type to text holding a canary
- **THEN** it is refused with `config.invalid`, naming the path and what it takes, and neither the standard error nor
  the client message holds the canary

#### Scenario: A value file that isn't JSON or YAML
- **WHEN** a person runs `troupe config set actors.tester.options=@options.yaml` and the file's broken line holds a
  canary
- **THEN** it is refused with `config.invalid`, naming the file, the line and the column, and neither the standard
  error nor the client message holds the canary

#### Scenario: A value outside the schema's list
- **WHEN** a person sets `actors.tester.workspace` to a canary
- **THEN** it is refused with `config.invalid`, naming the path and the values it takes, and neither the standard
  error nor the client message holds the canary

#### Scenario: A malformed path before a value
- **WHEN** a person runs `troupe config set runtimes.box.endpoint.=https://user:<canary>@example.com/v1`
- **THEN** it is refused with `config.path-malformed`, and neither the standard error nor the client message holds
  the canary

#### Scenario: A value given to unset or get
- **WHEN** a person runs `troupe config unset` or `troupe config get` with `runtimes.box.endpoint=https://user:<canary>@example.com/v1`
- **THEN** it is refused with `config.path-malformed`, and neither the standard error nor the client message holds
  the canary

#### Scenario: A value typed after a space instead of an =
- **WHEN** a person runs `troupe config set runtimes.box.endpoint https://user:<canary>@example.com/v1`
- **THEN** it is refused with `usage.invalid-value`, exiting 2, saying which `path=value` has no `=` by its position,
  with its details naming `config set` and the argument by its position and holding no value, and neither the standard
  error nor the client message holds the canary

#### Scenario: A key inside a JSON group
- **WHEN** a person runs `troupe config set --json 'runtimes.box={"https://user:<canary>@example.com": 1}'`
- **THEN** it is refused with `config.invalid`, naming `runtimes.box` and the fields a runtime defines, and neither
  the standard error nor the client message holds the canary

#### Scenario: A rule broken under a map key
- **WHEN** a person runs `troupe config set --json 'runtimes.box.prices={"https://user:<canary>@example.com": {"input": "x", "output": 1}}'`
- **THEN** it is refused with `config.invalid`, naming `runtimes.box.prices` and the rule broken in one of its
  entries, and neither the standard error nor the client message holds the canary

#### Scenario: A null under a key inside a value
- **WHEN** a person runs `troupe config set --json 'runtimes.box={"https://user:<canary>@example.com": null}'`
- **THEN** it is refused, naming the value's place and saying it holds a null under one of its keys, and neither the
  standard error nor the client message holds the canary

#### Scenario: A key typed as a path is still named
- **WHEN** a person sets `actors.tester.runnr`
- **THEN** it is refused, naming `actors.tester.runnr` and saying there's no such field

#### Scenario: A name is still named
- **WHEN** a person sets `actors.tester.runtime=nowhere` and config defines no runtime `nowhere`
- **THEN** it is refused, naming `nowhere` and the command that defines it
