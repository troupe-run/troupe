# Design

## Context

perform's wait line comes from `troupe.cli.commands` (the `paused` update), and status's from
`render_performance_line`. Both call `cue_said(cue)` in `troupe.cli.render` with no `now`, so `_reader_now(None)`
reads the real clock in the machine's zone, and `when_text` shows `HH:MM` when the cue's `until` falls on that
day, else `YYYY-MM-DD HH:MM` (pause-and-resume D11).

The cue's `until` is set when tester calls `wait`: `core/tools/wait.py`'s `start(inputs, now)` adds the duration to
`now`, which is the session's clock (`session.clock()`). The command line builds its session in
`troupe.cli.commands._session()`, with the default clock, `utc_now`, the real clock.

So both the wait's end and the reader's day come from the real clock. A 15-minute wait that starts after 23:45 in
the machine's zone ends tomorrow there, and the line rightly shows its date. The two tests expect a bare `HH:MM`
(the pause test by `\d\d:\d\d\.`, the status test by formatting `until` with `%H:%M`), so they fail in that window.

Other tests that render a wait, a deadline or an overdue question (`test_cli_resume_unit.py`,
`test_cli_status_questions_unit.py`, `test_cli_question_unit.py`, `test_flows_resume.py`, `test_flows_wait_until.py`)
pass a fixed `now`. The rest (`test_flows_pause_end_to_end.py`, `test_cli_resume_unit.py`'s perform lines, the second
resume in `test_mid_step_resume.py`, the question-timeout end-to-end tests) check only the line's start, which both
forms share. None of them needs a change.

## Goals / Non-Goals

**Goals:** the two tests pass at every hour, in every machine zone; the dated form is checked on purpose, by a case
that runs just before midnight; the tests still fail if the line's form is wrong.

**Non-Goals:** no change to how perform or status reads its clock, or how it shows a time (the issue: fix the tests,
not perform).

## Decisions

### D1: Pin both clocks the line depends on

A helper in `cli_runs_shared.py`, `pin_clock(monkeypatch, at)`, pins:

- the command line's session clock: `troupe.cli.commands._session` is wrapped to return its session with
  `clock=lambda: at`, so the wait's `until` is `at` plus the wait;
- the reader's clock: `troupe.cli.render._reader_now` returns `at` when no `now` is given, so the line is read on
  `at`'s day, in UTC.

`at` is aware and in UTC, so the reader's zone is UTC whatever the machine's is. The two tests pin `NOW`,
2026-12-11 06:00 UTC: the wait ends at 06:15 the same day, and the pause test asserts the exact line,
`waiting until 06:15.`, rather than a pattern. The status test checks `cue["until"]` is `NOW` plus 15 minutes and
expects `waiting until 06:15`.

Pinning one clock without the other doesn't work: with only the session pinned, the reader's real day differs from
the pinned one, and every run shows the date; with only the reader pinned, the wait's end is real.

A scratch pytest plugin doing exactly this made the pause test pass at 06:00 under `TZ=ZZZ+07:48` (where the real
local time was 23:55), and show `waiting until 2026-12-12 00:05.` at 23:50.

Alternatives considered:

- *Accept both forms* (the issue's other option). It stops the flake but checks less: a line with the wrong date, or
  with a date on the same day, would pass. Pinning keeps an exact assertion.
- *Patch `troupe.core.client.session.utc_now`*, as #732 did. `Session.clock` binds it as a field default when the
  class is defined, so patching the module function doesn't reach the session, and it doesn't reach the reader's
  clock, which is `datetime.now()` in `render`.
- *`TZ=UTC`.* The reader's midnight is then UTC midnight, which is when CI failed. It moves the window, not closes it.
- *Give `cue_said` a clock the command line passes in.* A runtime change only for tests; the issue asks for a test
  fix.

### D2: A just-before-midnight case, in the pause test's file

`test_a_mid_step_wait_ending_after_midnight_is_shown_with_its_date` pins `2026-12-11 23:50 UTC`, has tester wait
15 minutes, and asserts perform's line is exactly `troupe: step 1/1 tester called wait: waiting until 2026-12-12
00:05.`. It checks the dated form on purpose, independent of when the suite runs.

## Risks / Trade-offs

- The helper patches two private names, `troupe.cli.commands._session` and `troupe.cli.render._reader_now`. If either
  is renamed, `monkeypatch.setattr` with a dotted string raises, so the tests fail loudly rather than silently reading
  the real clock again. The helper's docstring names both, and why.
- With the session pinned, the run's events are still stamped by the event store's own clock (real time). The two
  tests don't compare event timestamps with the cue, so this doesn't matter to them;
  `test_a_mid_step_wait_is_due_from_when_it_s_called`, which does, is left on the real clock.
