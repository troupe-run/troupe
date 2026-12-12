# Design

## Context

- #755 added run limits: `limit_settings` (the forms), `limit_layers` (resolving through the layers, policy's
  ceilings, how to change a limit), `run_limits` (perform's resolution and its errors), and the checks in
  `run_limit_checks`, `kind_checks`, `policy.read_run_ceilings` and `settings.read_run_limits`.
- Its unit tests check each behaviour's outcome but not every part of it: a refusal's `valid` or its exact problem, a
  value carried through unchanged (the actor, the environment's value), the second problem in a group, a source no test
  resolves to. Each of the 107 survivors here is on such a line.
- The survivor list, with each mutant's diff, is the `pr-report` artifact of mutation run 48967640464.

## Goals / Non-Goals

**Goals:**
- Each of #760's survivors in these seven modules has a unit test that fails for it, or a `# pragma: no mutate` with
  its reason.
- Each test is named for what its body checks.

**Non-Goals:**
- Changing what any command does. A survivor that shows a real bug is raised with the owner before anything changes.
- The survivors in the modules only integration tests reach: the second change.

## Decisions

### D1. A refusal is pinned whole, not by a fragment

Most survivors change a refusal's text or drop its `valid` (`None`, `XX…XX`, upper case). The tests assert the whole
`problem` and `valid` of a `Malformed`, the whole message of `LayerMalformed` and `PolicyExceeded`, and the whole
problem and fix of `run.limit-invalid`, `policy.limit-exceeded`, `policy.invalid-value` and `settings.invalid-value`.
These are what a person reads, and the specs say what each names, so pinning them is the point of the test, not a
side effect. Where a test already matches a fragment, it's widened rather than a second test added.

Alternative: assert only that the text contains the words the spec names. Rejected: every surviving mutant here keeps
those words or drops only a part no fragment checks.

### D2. Equivalent mutants get a pragma saying why

A mutant no input can tell apart gets `# pragma: no mutate` on its line, with a comment above saying why:

- `limit_settings.shown_seconds`, `seconds <= 0` to `<= 1`: 1 shows as `1s` either way.
- `limit_settings.shown_bytes`, `size > 0` to `> 1`: 1 byte divides by no binary unit, so it's `1B` either way.
- `limit_settings._duration`, `never=False` to `True` or `None`: never is refused just above, and only the inner
  `valid` differs, which `_duration` replaces with the field's.
- `limit_settings._duration`, the `TypeError`'s message: `seconds(..., never=False)` never returns None, so it can't be
  raised.
- `policy.read_run_ceilings`, `continue` to `break` after fail-fast: fail-fast is the last of `FIELDS`, so both end the
  loop.

The last depends on `FIELDS`' order; the reason says so, and names the test that pins the order.

A pragma covers its whole line, so it also hides the line's other mutants. Where those are caught (`shown_seconds`'
and `shown_bytes`' conditions), the comment names the tests that pin them, so the line stays tested though the
mutation run no longer checks it.

### D3. What's carried through is asserted on the result

`ResolvedLimits.given`'s and `with_value`'s actor, `with_value`'s environment value, `resolve`'s actor and
`resolved_for`'s caller limits are checked on what each returns: the field equals the one given. `how_to_change` gets
a case for each source it branches on (flag, policy, step, actor, theatre with and without an actor, env, default) and
for a limit that isn't the run timeout, so the `--timeout` clause is absent. `source_details` is checked with and
without a `set_by`.

### D4. Config's checks keep every problem

`runs_problems` is checked with two unknown fields, and with a valid field before a malformed one: both report every
problem (the `continue` to `break` survivors). A boolean given as text (`"true"`) is refused in config, with its
problem and what's valid, though the environment takes it (the boolean branch's survivors). The theatre with a key
troupe writes and a malformed `runs` field reports both (`found += said`).

### D5. What nothing reads is dropped, not exempted

Two survivors pass a value that is never read, and a local run found a function nothing calls:

- `resolve` built its bottom layer with `ResolvedLimits.given(..., layers.actor)`, but only reads that layer's limits;
  the result takes `layers.actor` itself. The argument goes.
- `_capped` gave the ceiling `resolved.env`, but it only reaches that line for a default, the caller's or an earlier
  ceiling, and only a layer a person set (flag, step, actor, theatre) records the environment's value
  (`layers.nearest`); those are refused above. The value is always None, so the argument goes.
- `unknown_fields` is called nowhere (`run_limit_checks` names unknown fields itself), so its two mutants have no
  test at all. It goes.

None of these changes what any function returns. Alternative: a pragma on each. Rejected: each line's other mutants
are caught, and a pragma would hide them; and code nothing calls has no reason to stay.

## Risks / Trade-offs

- [Whole-message assertions break on any rewording] → that's the intent: a rewording is a change a reviewer should
  see in the tests.
- [The policy pragma depends on `FIELDS`' order] → the reason names it.
