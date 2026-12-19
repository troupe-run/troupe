## ADDED Requirements

### Requirement: Status names the holders of each waiting item's role
`troupe status` without a run SHALL follow the role of each open question and open cue with its holders, as the
people spec defines them: `(held by sam)`, or `(held by you, sam)` when the reader holds it, `you` first and then the
other holders in handle order. When nobody holds the role it SHALL say `(nobody holds <role>)`. With no people
configured, an item for `director` SHALL be shown as before, with nothing after its role, and an item for any other
role SHALL say nobody holds it.

#### Scenario: Another person's question
- **WHEN** ada holds `director`, a flow asks `director` "Keep the v1 flag?", and sam runs `troupe status`
- **THEN** it lists `01JD9  review  step 1/2 asks director (held by ada): "Keep the v1 flag?"`

#### Scenario: A question you hold with someone else
- **WHEN** ada and sam hold `qa`, a flow asks `qa` "Ship 2.1?", and sam runs `troupe status`
- **THEN** its line reads `asks qa (held by you, ada): "Ship 2.1?"`

#### Scenario: A role nobody holds
- **WHEN** people are configured, nobody holds `qa`, and a flow asks `qa`
- **THEN** its line reads `asks qa (nobody holds qa): ...`

#### Scenario: An open cue's holders
- **WHEN** sam holds `qa`, and a run of `writer` waits at its gate for `qa`
- **THEN** its cue's line reads `waiting: run <run> of writer for qa (held by sam), since ...`

#### Scenario: No people configured
- **WHEN** config declares no people, a flow asks `director`, and another asks `qa`
- **THEN** the first line reads `asks director: ...` as before, and the second `asks qa (nobody holds qa): ...`

### Requirement: Status lists what's yours first, and marks it
The open questions and cues for roles the reader holds SHALL be listed first: their questions, then their cues, then
the other questions, then the other cues, each group newest first. When the reader holds the role as a person config lists, each SHALL start with `→ ` and every other open question's and
cue's line with two spaces. Nothing SHALL be left out because it isn't the reader's. With no people configured,
nothing SHALL be marked.

#### Scenario: The issue's example
- **WHEN** sam holds `qa` and ada holds `director`, flow release asks `qa` "Ship 2.1?" at step 2 of 3, flow review
  asks `director` "Keep the v1 flag?" at step 1 of 2, and sam runs `troupe status`
- **THEN** it lists `→ 01JD6  release  step 2/3 asks qa (held by you): "Ship 2.1?"`, then
  `  01JD9  review  step 1/2 asks director (held by ada): "Keep the v1 flag?"`

#### Scenario: Nothing yours
- **WHEN** people are configured, the reader maps to no person, and a flow asks `director`
- **THEN** the question is listed, unmarked

#### Scenario: No people configured
- **WHEN** config declares no people, and a flow asks `director`
- **THEN** its line starts with the performance, with no mark

### Requirement: Status --mine lists only what's yours
`troupe status --mine` SHALL list only the open questions and cues for roles the reader holds, in the order and with
the marks status gives them, and no runs. When none is open it SHALL print `Nothing waits for you.` `--mine` SHALL
NOT be given with a run or with `--limit`: the request is refused as invalid, saying that `--mine` lists what waits
for you, not runs.

#### Scenario: Only yours
- **WHEN** sam holds `qa`, a flow asks `qa` and another asks `director`, which ada holds, and sam runs
  `troupe status --mine`
- **THEN** it lists the question for `qa` alone, and no runs

#### Scenario: Nothing waits for you
- **WHEN** nothing open is for a role sam holds, and sam runs `troupe status --mine`
- **THEN** it prints `Nothing waits for you.` and exits 0

#### Scenario: No people configured
- **WHEN** config declares no people, a flow asks `director` and another asks `qa`, and a person runs
  `troupe status --mine`
- **THEN** it lists the question for `director` alone

#### Scenario: With a run
- **WHEN** a person runs `troupe status 01JD6 --mine`
- **THEN** it is refused as an invalid request, and nothing is listed

### Requirement: Status's JSON says who holds each waiting item's role
In `troupe status --json`, each open question and each open cue SHALL hold `holders`, the handles of its role's
holders in handle order (empty when nobody holds it, and with no people configured), and `yours`, whether the reader
holds its role. The result SHALL hold `you`, the handle of the person the reader's identity maps to, only when it maps
to one.

#### Scenario: Holders and yours
- **WHEN** sam lists `sam@example.com` and holds `qa`, a flow asks `qa`, and sam runs `troupe status --json`
- **THEN** the question holds `holders: ["sam"]` and `yours: true`, and the result holds `you: "sam"`

#### Scenario: No people configured
- **WHEN** config declares no people, a flow asks `director`, and a person runs `troupe status --json`
- **THEN** the question holds `holders: []` and `yours: true`, and the result holds no `you`

### Requirement: Status lists everything when it can't tell who's reading
When troupe can't tell who the reader is, status SHALL still list every open question and cue. Once people are
configured, nothing SHALL be theirs; with no people configured, items for `director` SHALL still be theirs, as before.

#### Scenario: Nobody can be identified
- **WHEN** people are configured, the identity chain resolves nobody, and a person runs `troupe status --json`
- **THEN** it lists every open question and cue, each with `yours: false`, and no `you`

#### Scenario: Nobody can be identified, with no people configured
- **WHEN** config declares no people, the identity chain resolves nobody, a flow asks `director`, and a person runs
  `troupe status`
- **THEN** its line reads `asks director: ...` as before, and its JSON holds `yours: true`

### Requirement: Troupe question names the holders of the role it's for
`troupe question` SHALL follow the role it's for, and where that came from, with its holders as status names them:
`For: qa (the actor's questions.to); held by you, sam`, or `; nobody holds qa`. With no people configured, a question
for `director` SHALL be shown as before. Its `--json` result SHALL hold `holders` and `yours`, and `you` as status's
does.

#### Scenario: A question someone else holds
- **WHEN** sam holds `qa`, a flow's step asks `qa`, and ada runs `troupe question 01JD6`
- **THEN** it shows `For: qa (the step's with.to); held by sam`

#### Scenario: No people configured
- **WHEN** config declares no people, and a flow asks `director` by default
- **THEN** `troupe question` shows `For: director (default)`, as before

### Requirement: Perform names the holders of the role it stops for
When `perform`, `answer` or `resume` stops at a question or at a gate waiting for a role, its message SHALL name the
role's holders as status does: `waiting for an answer from qa (held by sam)`, and `its work waits at its gate for qa
(held by sam)`. Its result SHALL hold `waits`, the role it stopped for with its `holders` and `yours`, and `you` as
status's does. With no people configured, a stop for `director` SHALL be worded as before.

#### Scenario: Stopping at a question
- **WHEN** sam holds `qa`, and ada runs `troupe perform release`, whose step 2 asks `qa`
- **THEN** standard output says `step 2/3 ask: waiting for an answer from qa (held by sam)`, and it exits 4

#### Scenario: Stopping at a gate
- **WHEN** sam holds `qa`, and ada performs a worktree actor whose approvers are `[qa]`, and its run changes a
  file
- **THEN** perform says the run's work waits at its gate for `qa (held by sam)`, and it exits 4

#### Scenario: Nobody holds the role
- **WHEN** people are configured, nobody holds `qa`, and a flow stops at a question for `qa`
- **THEN** perform says `waiting for an answer from qa (nobody holds qa)`

#### Scenario: No people configured
- **WHEN** config declares no people, and a flow stops at a question for `director`
- **THEN** perform says `waiting for an answer from director`, as before
