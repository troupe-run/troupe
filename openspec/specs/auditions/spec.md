# auditions Specification

## Purpose

Capability: `cap:actors`, `cap:config`

The example actors and flow that `troupe init --audition` defines for each runner troupe has: one config change
made with an identity, each runner's lead and reviewer, and the review flow whose last step waits for a person.

## Requirements

### Requirement: An audition records one change, like any other
`troupe init --audition` SHALL record exactly one `Config.Changed` defining the example actors and the example flow,
with lineage like any config change, checked against the actor and flow schemas, the effects rules, the flow rules and
each runner's options schema before it is recorded. Plain `troupe init` SHALL record no config event.

#### Scenario: One change for the actor
- **WHEN** a person runs `troupe init --audition`
- **THEN** the config stream holds one `Config.Changed`, whose entries set `actors.lead`'s and `actors.reviewer`'s
  runner, options, effects, `expect` and, for Claude Code, character, and `flows.review`'s `start` and `steps`
- **AND** no entry sets an actor's `approvers`
- **AND** its lineage names who ran it, via `cli`, with a command cause whose id is its change id

#### Scenario: Plain init records nothing
- **WHEN** a person runs `troupe init`
- **THEN** the config stream holds no event

#### Scenario: The audition's config is valid
- **WHEN** the example actors and flow for each runner troupe has are checked against the actor and flow schemas, the
  effects rules, the flow rules and that runner's published options schema
- **THEN** they are valid

### Requirement: An audition needs an identity before it makes anything
`troupe init --audition` SHALL work out who is acting before it makes `.troupe/`. When there is no identity, it SHALL
fail as recording any change does, and SHALL make nothing.

#### Scenario: No identity
- **WHEN** no identity source gives an identity and a person runs `troupe init --audition`
- **THEN** it fails with the identity error, and no `.troupe/` is made

### Requirement: The Claude Code audition can edit files on a small budget
The Claude Code example actor SHALL have `runner: claude-code`, options with `maxBudgetUsd` of 1 and `allowedTools`
holding `Read`, `Glob` and `Grep`, `effects` with `write: ["**"]`, an empty `expect`, and a short character. It SHALL
leave `permissionMode` and `workspace` unset, so its runs work in a worktree and Claude Code can change only what its
effects declare.

#### Scenario: The Claude Code actor's file
- **WHEN** a person runs `troupe init --audition`
- **THEN** `.troupe/actors/lead.yaml` holds runner `claude-code`, those options, `effects.write: ["**"]` and
  `expect: []`, and no `workspace`
- **AND** `.troupe/actors/lead.md` holds the character, which is non-empty text

#### Scenario: Any direction can succeed
- **WHEN** the Claude Code example actor is performed with a direction that changes no file, or only edits files, and
  Claude Code reports success
- **THEN** the run ends `succeeded`, because no file has to change and every change is declared

### Requirement: The scripted audition runs offline and checks its effect
The scripted example actor SHALL have `runner: scripted`, an inline script that writes one file and reports success,
`effects` with `write` naming that file, and an `expect` naming it too. It SHALL have no character and leave
`workspace` unset.

#### Scenario: The scripted actor offline
- **WHEN** a person runs `troupe init --audition --runner scripted`, commits, allows the local stage and runs
  `troupe perform lead`, with no network
- **THEN** the run ends `succeeded`, with its effect check passed on the file the script wrote and its audit passed

#### Scenario: No character for a runner that doesn't read one
- **WHEN** a person runs `troupe init --audition --runner scripted`
- **THEN** no `.troupe/actors/lead.md` or `.troupe/actors/reviewer.md` is written

### Requirement: The Ollama audition can edit files with a small local model
The Ollama example actor SHALL have `runner: ollama`, `runtime: ollama`, a `model` that is a small tool-capable model
named in one place in core, no options, `effects` with `write: ["**"]`, an empty `expect`, and the same short
character as the Claude Code audition. It SHALL leave `workspace` unset, and set no runtime of its own, so its runs
use the local Ollama and work in a worktree.

#### Scenario: The Ollama actor's file
- **WHEN** a person runs `troupe init --audition --runner ollama`
- **THEN** config's actor `lead` holds runner `ollama`, runtime `ollama`, the model, no options,
  `effects.write: ["**"]` and `expect: []`, and no `workspace`
- **AND** `.troupe/actors/lead.yaml` names the runner `ollama` and holds no options
- **AND** `.troupe/actors/lead.md` holds the character
- **AND** no file under `.troupe/runtimes/` is written

#### Scenario: What init prints for it
- **WHEN** a person runs `troupe init --audition --runner ollama`
- **THEN** the perform step's note says Ollama must be running, and names `ollama pull` with the actor's model

### Requirement: The OpenAI audition can edit files on a small budget
The OpenAI example actor SHALL have `runner: openai`, `runtime: openai`, a `model` naming a small current OpenAI model
that calls tools over the Responses API, named in one place in core, options with `maxTurns` of 10 and
`maxTotalTokens` of 100000, `effects` with `write: ["**"]`, an empty `expect`, and the same short character as the
Claude Code audition. It SHALL leave `workspace` unset.

#### Scenario: The OpenAI actor's file
- **WHEN** a person runs `troupe init --audition --runner openai`
- **THEN** config's `actors.lead` holds runner `openai`, runtime `openai`, the model, options with `maxTurns` 10 and
  `maxTotalTokens` 100000, `effects.write: ["**"]` and `expect: []`, and no `workspace`
- **AND** `.troupe/actors/lead.yaml` names the runner (its runtime, model and effects reach the file with #288)
- **AND** `.troupe/actors/lead.md` holds the character

#### Scenario: What init prints for it
- **WHEN** a person runs `troupe init --audition --runner openai`
- **THEN** the perform step's note says the `openai` runtime's key must be set in `OPENAI_API_KEY`, and that a run
  costs money, within the actor's token budget

### Requirement: The Anthropic audition can edit files on a small budget
The Anthropic example actor SHALL have `runner: anthropic`, `runtime: anthropic`, a `model` naming Claude's cheapest
current model that calls tools over the Messages API, named in one place in core, options with `maxTurns` of 10 and
`maxTotalTokens` of 100000, `effects` with `write: ["**"]`, an empty `expect`, and the same short character as the
Claude Code audition. It SHALL leave `workspace` unset.

#### Scenario: The Anthropic actor's file
- **WHEN** a person runs `troupe init --audition --runner anthropic`
- **THEN** config's `actors.lead` holds runner `anthropic`, runtime `anthropic`, the model, options with `maxTurns` 10
  and `maxTotalTokens` 100000, `effects.write: ["**"]` and `expect: []`, and no `workspace`
- **AND** `.troupe/actors/lead.md` holds the character

#### Scenario: What init prints for it
- **WHEN** a person runs `troupe init --audition --runner anthropic`
- **THEN** the perform step's note names the `troupe-run[anthropic]` extra, says the `anthropic` runtime's key must be
  set in `ANTHROPIC_API_KEY`, and says a run costs money, within the actor's token budget

### Requirement: The mistralrs audition can edit files with a model on this machine
The mistralrs example actor SHALL have `runner: mistralrs`, `runtime: mistralrs`, no `model`, since its model is the
GGUF file the person points `TROUPE_RUNTIME_MISTRALRS_MODEL` at, options with `maxTurns` of 10, `effects` with
`write: ["**"]`, an empty `expect`, and the same short character as the Claude Code audition. It SHALL leave
`workspace` unset.

#### Scenario: The mistralrs actor's file
- **WHEN** a person runs `troupe init --audition --runner mistralrs`
- **THEN** config's `actors.lead` holds runner `mistralrs`, runtime `mistralrs`, options with `maxTurns` 10,
  `effects.write: ["**"]` and `expect: []`, and no `model` or `workspace`
- **AND** `.troupe/actors/lead.md` holds the character

#### Scenario: What init prints for it
- **WHEN** a person runs `troupe init --audition --runner mistralrs`
- **THEN** the perform step's note names the `troupe-run[mistralrs]` extra, says to set
  `TROUPE_RUNTIME_MISTRALRS_MODEL` to the absolute path of a GGUF model file that can call tools, that the model runs
  inside the runner on this machine, and that on macOS troupe is installed on a uv-managed Python
  (`uv tool install --managed-python`)

### Requirement: Each runner's audition has a reviewer like its lead
For every runner troupe has except `scripted`, the example actor `reviewer` SHALL have the same runner, runtime, model,
options, effects and `expect` as that runner's `lead`, and a short character of its own that asks it to review the
work before it, fix what's wrong, and say what it checked.

#### Scenario: The Claude Code reviewer
- **WHEN** a person runs `troupe init --audition`
- **THEN** `.troupe/actors/reviewer.yaml` holds what `.troupe/actors/lead.yaml` holds but its character file, and
  `.troupe/actors/reviewer.md` holds non-empty text other than `lead.md`'s

#### Scenario: Every runner's reviewer
- **WHEN** the example actors for each runner troupe has other than `scripted` are compared
- **THEN** `reviewer`'s values are `lead`'s, but for its character

### Requirement: The scripted reviewer rewrites the lead's file
The scripted example `reviewer` SHALL have `runner: scripted`, an inline script that rewrites the file the scripted
`lead` writes, with different content, and reports success, `effects` with `write` naming that file, and an `expect`
naming it too. It SHALL have no character and leave `workspace` unset.

#### Scenario: Both steps change the file
- **WHEN** a person performs the scripted audition's flow `review`
- **THEN** `troupe status` on the performance shows `lead`'s run adding one file and `reviewer`'s run modifying it,
  and `troupe diff` on the performance adds that file with `reviewer`'s content

### Requirement: The audition's review flow ends in an approval step
`troupe init --audition` SHALL define the flow `review`: `start: lead`, then `lead → reviewer → approve`. `approve` is
an `ask` step for `director` whose choices `keep` and `throw-away` route to the ends `land` and `discard`. No actor has
approvers, so the flow waits for the person once, at `approve`.

#### Scenario: The flow's file
- **WHEN** a person runs `troupe init --audition` with any `--runner`
- **THEN** `.troupe/flows/review.yaml` holds `start: lead`, the step `lead` with performer `lead` and `next:
  reviewer`, the step `reviewer` with performer `reviewer`, a non-empty direction and `next: approve`, and the step
  `approve` with tool `ask`, `to: director`, the headline "Keep the flow's work?", a detail naming the diff, and the
  choices `keep` (consequence "applied to your files, unstaged") and `throw-away` (consequence "worktrees removed,
  your files unchanged")
- **AND** `approve`'s `next` routes `keep` to `land` and `throw-away` to `discard`

#### Scenario: The flow waits once, at approve
- **WHEN** a person performs the scripted audition's flow `review` offline, after committing and allowing the local
  stage
- **THEN** `lead`'s run and then `reviewer`'s run succeed with no wait between them, and perform exits 4 with the
  performance waiting at `approve` for `director`

#### Scenario: Keeping the work lands it
- **WHEN** the scripted audition's flow waits at `approve`, and the person runs `troupe answer <performance> keep`
- **THEN** the flow's work lands through the landing check: the file both steps changed is beside the person's files,
  unstaged, and the performance ends `completed`
- **AND** the landing's approvals list `approve`'s exit `keep` by the person in role `director`, and troupe's outcome
  `clean`

#### Scenario: Throwing the work away
- **WHEN** the scripted audition's flow waits at `approve`, and the person answers `throw-away`
- **THEN** the performance ends `rejected`, its worktrees are gone, and the person's files are unchanged

#### Scenario: Performing lead alone lands at once
- **WHEN** a person performs the scripted audition's actor `lead` alone, after committing and allowing the local stage
- **THEN** its run succeeds, its work lands through the landing check with no wait, and perform exits 0
