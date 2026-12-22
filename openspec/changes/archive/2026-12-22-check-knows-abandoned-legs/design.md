# Design

## Context

`check_result.judge` decides `success` and `skipped` itself (the `skipped` rule reads troupe's `scope` answer) and
refused everything outside its own four-value `RESULTS`. The delivered `scripts/runner_capacity.py` now holds the known
results (`RESULTS`, with `abandoned`) and `result_problem(whose, result)`, a clause for any result that isn't a pass,
which refuses unknown values itself (infrastructure `know-abandoned-legs` D1, D5). Its words for `cancelled` and
`abandoned` point at the annotations the `capacity` step in `ci.yml` writes just before, under the same condition
(legs neither `success` nor `skipped`).

## Goals / Non-Goals

**Goals:** one source for the known results and their words; unknown values still refused, named.

**Non-Goals:** changing `runner_capacity.py` (infrastructure owns it), or `ci.yml`.

## Decisions

- **D1. Every non-pass result goes to `result_problem("the legs'", legs)`, with a full stop added.** `judge` keeps its
  `success` and `skipped` branches first, then returns `(False, result_problem(...) + ".")` for anything else, unknown
  and empty included, so `check_result` has no list of its own to drift. Alternative: keep a local check for unknown
  values before calling it; rejected, as that's the second list #581 removes.
- **D2. `import runner_capacity` as a sibling module.** Python puts a script's directory first on `sys.path`, and the
  unit tests already import `scripts/` modules by name (`test_capacity_legs.py` imports `runner_capacity`). It's
  standard library only, so `uv run --no-config --no-project` still installs nothing.
- **D3. Tests assert on the meaning, using `runner_capacity`'s own constants** (`ABANDONED`, `NO_RUNNER`, `RESULTS`)
  where they name the words, so a reworded delivery doesn't break troupe's tests while a lost meaning does: `abandoned`
  names no runner and doesn't say "isn't one GitHub is known to report"; `timed_out` and empty are named.

## Risks / Trade-offs

- [A delivery that renames `result_problem` breaks `check`] → the integration test runs the script as CI does, and a
  delivery runs the full check, so the delivery's own pull request fails first.
