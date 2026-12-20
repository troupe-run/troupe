# Design: answering for a role: holders, --override, and the override record

## Context

See proposal.md for why. What exists:

- `troupe.core.people` reads people from a config tree: `declared`, `person_for(config, identity)` (only an email maps
  to a person), `holders(config, role)`. `EventStore.identify()` already gives a human identity the `PersonMatch`
  config maps it to now, before the command's own changes (lineage-person D3, D4).
- A question is answered through the flow decider: `troupe.core.runs.answer` builds `flow.Answer(ref, given,
  recommended, holder, recording, reason)`, and `flow_asking._answer` refuses an agent (`question.not-a-holder`), then
  parses the value and emits `Run.Answered(answer, role, recommended)`.
- A cue is answered through `handling.answer` (approve at the last step, reject at any step) and `carry_on._carry_on`
  (approve before the last step). Both get the identity from `gate._holder(store, role)`, called after the flow
  decision so a refusal of the step's state comes first, which refuses an agent (`gate.not-a-holder`).
- A person's approval is put in lineage by `handling.record`, from the emit's `approved_as` and the command's actor:
  `Approval(actor, role, at)`. A rejection is `Run.ChangesRejected(role)`, its actor in lineage.
- Logs and a run's summary say an answer as `answered yes by <actor>, as qa, at ...: <reason>` (`render.py`'s
  `render_logged_pause` and `_question_and_answer`), and a gate step as `approved by <actor> as qa at ...`
  (`_gate_step`).

## Goals / Non-Goals

**Goals:**
- One lookup, `troupe.core.people.holds(config, identity_id, role) -> bool`, used by every command that checks a
  role, and by #848.
- Refuse, with a fix naming `--override`, before anything is recorded or rehearsed.
- Record `holder` on every answer, approval and rejection, required.

**Non-Goals:**
- Holders in `troupe status`, `troupe question` or `perform`'s stop message (#848).
- Policies that forbid `--override`; verifying identity (#12, #838).
- Telling the ask step's next step whether the answer was an override (its output keeps `answer`, `reason`, `by` and
  `role`); the record has it.

## Decisions

### D1. `holds` lives in `troupe.core.people`, built on `person_for` and `holders`

```python
def holds(config, identity_id, role) -> bool:
    if not declared(config):
        return role == DIRECTOR
    person = person_for(config, identity_id)
    return person is not None and person in holders(config, role)
```

It takes the identity's raw value, never its kind (people spec, "A person's shape doesn't say what kind of actor holds
a role"), so agents holding roles later needs no change here. The no-people rule names `director` by the constant
roles already has (`troupe.core.roles.DIRECTOR`), not a new literal. This is the function #848 shares: whichever
pull request merges second rebases onto the other's and deletes its own copy.
#848 merged first, so this change uses its `holds` and `holders_said`.

Alternative: work it out from the `PersonMatch` `identify()` already put on the identity. Rejected: it's absent for
an agent and for no people, so every caller would rebuild the no-people rule, and #848 needs it for identities
outside a command.

### D2. Config is read when the command resolves who answers, as the person is

The holder check uses config as it stands when the command identifies who is acting, the same config the lineage's
person comes from (lineage-person D3), so an answer can't be recorded with person `ada` and `holder` judged against
another config. Each answering command reads config once more for it (`troupe.core.config.stream.read`); it's one
read per answer, beside the many a command already makes.

### D3. A question's check is in the decider; a cue's is in its answer's identity check

- **Questions:** `flow.Answer` gains `override: bool` and `config` (the config tree read in D2). `flow_asking._answer`
  checks, in order: an agent (`question.not-a-holder`, as today, so `--override` never lets an agent through), then
  `people.holds(config, holder.id, question.to)` unless `override` (`question.not-held`), then the value's parse. The
  decider stays pure: config is data it is given. Since `--rehearse` decides the same command, it makes the same
  check.
- **Cues:** `gate._holder(store, role)` becomes `gate.answerer(store, role, override=...)`, returning the identity and
  whether it holds the role, refusing an agent (`gate.not-a-holder`) and then a non-holder without `override`
  (`gate.not-held`). It's still called after the flow decision, in `handling.answer`'s `who` and in
  `carry_on._carry_on` before anything is prepared, so the order of refusals stays as it is, and rehearsals check it.

Alternative: move the cue's check into the flow decider too, by giving `flow.Approve` and `flow.Reject` the answerer.
Rejected for this slice: approve is decided in several places (status's what-would-go-through checks among them)
that have no answerer, and the identity check already sits at one seam after the decision.

### D4. The refusal names the run or performance, the role and its holders, and `--override`

`question.not-held` and `gate.not-held`, each with details `role` and `holders` (handles, in handle order, possibly
empty), the question's built beside its agent refusal in `flow_asking`, the cue's in `troupe.core.gates`, both from one
function that says the holders (`troupe.core.people.holders_said`):

- problem: `01JD6a2b is for qa (held by sam); you don't hold qa.`, with `held by ada, sam` for two holders and
  `held by ada, lee, sam` for more, listed with commas as #848's status lists them, with `you` first where the reader
  holds it (`held by you, ada`, which a refusal never needs); `(nobody holds qa)` when nobody does. A run's cue says
  `Run 01JD9c3d is for qa ...`. The id is the performance's (a question) or the run's (a cue), shortened to eight
  characters as status shows it.
- fix: `Add --override to answer anyway: roles say whom to ask, and anyone may answer in their place, recorded as an
  override.` (`approve` / `reject` for a cue).

The messages say nothing about later slices or issues.

### D5. `holder` is required on every answer, approval and rejection

- `Run.Answered` gains `holder: bool` (the aggregate's `answer(..., holder=)`), required in
  `events/run-answered.schema.json`.
- `Run.ChangesRejected` gains `holder: bool`, required in `events/run-changes-rejected.schema.json`.
- Lineage's `approval` gains a required `holder: bool`; `troupe.core.events.lineage.Approval` gains the field, its
  validator refuses an approval without one (`events.lineage-invalid`). troupe's own approvals record `holder: true`:
  `troupe` is troupe's own approver, and nothing else approves as it: troupe holds the reserved `troupe` role it
  approves in.
- troupe's own answer to a question whose deadline passed, its recommendation, records no `holder` (owner,
  2026-12-20): it says nothing about holding the role. `Run.Answered` requires `holder` unless its lineage's actor is
  of kind `system` (lineage's `systemActor`), where it's absent, as #844's `person` is absent on an agent. The client's
  pause answer and logged answer follow by `by`, and status and logs say troupe's answer `for director`, with neither
  `as` nor an override.

Pre-1.0 there are no old records (config.yaml), so none of these is optional, apart from troupe's own answer above.
`holder` sits beside the role, and the actor's `person` stays in lineage: the record says whether the actor held the
role, never what kind of actor it is.

The gate's decision is made before the answerer is known (D3), so its emits can't carry `holder` themselves. The
handler fills it in after `answerer`: an emit that records a person's approval or a rejection names it as a value
resolved at record time, as an accept's files already are (`EffectResult`), and the approval's `holder` is taken
the same way. One helper builds the results both recording paths (`handling.answer` and `carry_on`) pass, so
neither can record an approval without it; `handling.record` raises a `TypeError` for an approval whose holder is
missing, a caller's bug.

### D6. An override is shown as `for <role>, as an override`

`render.py`'s three answer lines take the recorded `holder` from the run's client data (`client/run.schema.json`'s
logged answer, pause answer and gate step gain `holder`, required for an answer and an approval or rejection step):

- holder: `answered yes by ada@example.com (person ada), as qa, at ...: <reason>` (as today).
- override: `answered yes by ada@example.com (person ada), for qa, as an override, at ...: <reason>`, and
  `approved by ada@example.com (person ada) for qa, as an override at ...: <reason>`.

One function says the role part (`as qa` or `for qa, as an override`) for all three.

### D7. `--override` on the CLI and in the protocol

`troupe answer`, `troupe approve` and `troupe reject` take `--override` ("answer for the role though you don't hold
it, recorded as an override"). The requests gain `override: boolean`, absent meaning false, like `rehearse`. A holder
who gives `--override` is answered as a holder (`holder: true`): the flag permits, it doesn't claim.

## Risks / Trade-offs

- [#848 adds `holds` at the same time] → one function, one signature, agreed before either started; the second to
  merge deletes its copy when it rebases (task 1.1 says so).
- [An extra config read per answer] → one small read; measured by the existing CLI timing tests, not optimised now.
- [A rehearsal of an answer refused for holding hides the value's own refusal] → the order is fixed (agent, holder,
  value) and specified by the rehearsal scenario; with `--override` the value is checked.

## Migration Plan

None: pre-1.0, no recorded events to carry. The protocol change is breaking (required fields), so the next protocol
release is a minor bump, as for lineage-person.
