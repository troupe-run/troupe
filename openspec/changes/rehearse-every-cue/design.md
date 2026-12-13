# Design

## Context

`perform` plans every step, types each tool step's written inputs, checks flow inputs and their bounds, and syncs config
as a rehearsal, all before it branches on `--rehearse` (`runs/perform.py`). So every refusal that happens before a step
would start is already shared, and a rehearsal returns before anything is recorded, asked or called. What a tool step
resolves only as it starts lives in its start path (`runs/tool_runs.py`, `tools/ask.py`, `tools/wait_for.py`,
`sources/observe.py`). These are an ask's role (`questions.record.resolve_role`) and limit (`Layers.resolve`), and a
wait-for's limit, source (`sources.resolve`), credential (`sources.credential`) and subject (`sources.default_remote`).
`runs/rehearsals.py` shows a tool step's inputs and references only.

## Goals / Non-Goals

**Goals:**
- Show, per tool step, what the step's start would resolve, by calling the same functions its start calls, minus the
  call to the source and to `gh`.
- Prove with tests that a rehearsal records no event, opens no question and asks no source, and that pre-start
  refusals keep perform's codes.
- Leave an actor's rehearsal, and an actor-only flow's, exactly as on main.

**Non-Goals:**
- An actor step's run limits in a rehearsal: they'd change actor-only output (see Decisions, D4).
- A deadline for an ask or a wait-for: its start time isn't known until the steps before it have run.
- A wait-until's due instant, for the same reason. Its written `until` and its zone are shown, as now.

## Decisions

**D1. Resolve through the start path's own functions.** The rehearsal calls `resolve_role(step to, theatre_to)`,
`step.limits.resolve()`, `sources.resolve(name, step.sources, env)` and `sources.default_remote(vcs.remote_url)`, the
functions a real start calls, so a rehearsal and a start can't disagree. Rejected: reading config again in the
rehearsal, which would be a second copy of each rule.

**D2. A wait-for's would-be failure is shown as the notice the step would carry.** A real start turns a source error
into `CheckFailed` and then into `wait-for.no-such-pr` (the subject isn't there: `source.no-remote`) or
`wait-for.not-checked` (anything else: `source.invalid-value`, `source.credential-invalid`,
`source.insecure-endpoint`). The rehearsal builds the same `CheckFailed` and calls the same `no_such_pr` and
`not_checked`. It shows the notice with `would: fail` or `would: pause`, as a field of the step, and doesn't refuse
the rehearsal. A real perform doesn't refuse either: it records the run and fails or pauses it. The rehearsal's
exit code stays "would change" (3).

**D3. The credential is checked only where no tool is run.** The credential is checked as a real start checks it in
two cases: the source's variable is set (its form, and an insecure endpoint), or no credential can be found. When
the variable is unset and the source names a login tool (`gh`), the rehearsal shows that the credential would come
from the gh login for the endpoint's host, and doesn't run `gh`. Running `gh` would start a process and read a
secret, and a rehearsal asks nothing. The data never holds a credential's value. It holds only the variable's name,
whether it's set, and the login tool. Rejected: calling `gh auth token`. It's slow, it reads a secret, and the issue
asks for no calls.

**D4. Actor rehearsals don't change.** #673 binds the old behaviour of `--rehearse` on actor-only flows to stay the
same. The new fields are on tool steps only, and are absent from an actor's rehearsal. A test checks that an actor's
and an actor-only flow's rehearsal data and CLI lines match output captured on main before this change (a
differential test with frozen golden outputs, since main's code can't be imported beside the branch's). An actor's
run limits in a rehearsal can be a follow-up issue.

**D5. The wire shape.** A rehearsal gains these optional fields, valid only on a tool step:
- `id`: the step's id, when it has one;
- `to`: `{role, source}` for an ask, with source `step`, `theatre` or `default`, which is question.schema.json's
  `toSource` without `call` or `actor` (a flow's step has neither). Required when `tool.name` is `ask`, refused
  otherwise;
- `timeout`: `{timeout, timeoutSource, onTimeout, onTimeoutSource}`, which is question.schema.json's `limit` without
  `until`, for an ask or a wait-for. Absent: no layer sets a limit;
- `source`: for a wait-for, required then and refused otherwise. It holds `name`, `endpoint` (`{value, source}`, as
  `sources.Sourced`), `repository` (`{value, source}`, with source `step` or `remote`, absent when it can't be named),
  `credential` (`{variable, set}` and/or `login`, never a value), and `notice` with `would` (`fail` or `pause`) when
  D2 applies.

`messages.Rehearsal._check` and the schema both enforce the tool-only rule, as they do for `references`. These are
additive optional fields, pre-1.0.

**D6. CLI lines.** Under `would run the tool <name> (...)`, indented as an actor's details are: `id: <id>`;
`to: <role> (<source>)`; `timeout: <duration> (<source>), then <onTimeout> (<source>)` or `timeout: none`;
`source: <name> at <endpoint> (<source>)`; `repository: <value> (<step|origin remote>)`;
`credential: <VAR> (set|not set)[, else the gh login for <host>]`, and, with D2,
`would <fail|pause>: <code>: <problem>`. An ask's answer shows as its type (`answer yes-no`) instead of `None`: the
renderer shows a shaped value holding a declaration as its `type`.

**D7. Proving "nothing recorded, asked or called".** In-process: on the files theatre used by the resume tests, the
store's history is the same before and after, no question is open, and a pinned `session.sources` checker fails the
test if it's ever made or called. End to end: through the CLI, against the GitHub GraphQL stand-in, whose `requests`
stays empty, with the theatre's events directory byte-identical before and after.

## Risks / Trade-offs

- [The rehearsal's credential check is partial (D3)] → It says so in its line ("else the gh login, not asked"). The
  data says which way it would be read.
- [Golden outputs for D4 can go stale if actor rehearsals change on purpose later] → Each golden names this change and
  #673, and a deliberate change updates it in the same commit, as any test's expectation.
- [#672's page may show `--rehearse` output] → Once pushed, the coordinator is told the new lines.
