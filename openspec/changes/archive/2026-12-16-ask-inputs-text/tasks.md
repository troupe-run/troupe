# Tasks

## 1. Tests that fail on main

- [x] 1.1 Non-goal pins, passing on main before any code changes: a differential property test (hypothesis) that
  `value_text` reads every typed value, shaped typed value and shaped string exactly as main's copy does; the
  every-cue rehearsal's and build-a-flow.md's yes-no ask line unchanged (their existing tests).
- [x] 1.2 Unit tests for `value_text` on an ask's shaped inputs: a declaration of each of the nine types (a choice's
  with its labels), a recommendation whose answer is a string, a number, a list of labels and other text, a detail of
  one and of two items, an unknown shape's dict and list as compact JSON, and an unshaped dict without `value`;
  none reads `None`. A test reads each shape name D1 relies on from `ask.json`. Run on main: they fail.
- [x] 1.3 End to end, input → outcome, against a git theatre: an ask step of each of the nine answer types, each with
  a recommendation, answered with it, then a scripted actor that calls `Steps()`. Check `troupe status`'s tool line
  for the ask's run, the actor's direction (the brief) and its Steps result each show the answer's type and the
  recommendation as given, and no `None`. Run on main: it fails.
- [x] 1.4 Unit test of the brief: an answered ask with and without a recommendation (D6), and an ask that ended
  before pausing, whose inputs read as given. Run on main: it fails.

## 2. The fix

- [x] 2.1 `value_text` reads shaped values by their shape (D1-D5); a dict that isn't a typed value, or a list, reads
  as compact JSON (D2). Tests 1.1 and 1.2 pass.
- [x] 2.2 `rehearsal_lines.py` drops `_input_text` and its three shape constants, showing every input with
  `value_text` (D7); its unit tests' expected lines change for the choice case, and gain one for a choice with a
  recommendation (the spec's new rehearsal scenario).
- [x] 2.3 An answered ask's brief gains `It asked for …` (D6). Tests 1.3 and 1.4 pass.

## 3. Docs and checks

- [x] 3.1 `docs/stagecraft/walk-through-every-cue.md` (#672) and the every-cue rehearsal (#673,
  `docs/stagecraft/build-a-flow.md`, `test_rehearse_every_cue_end_to_end.py`): check none shows `None` or an ask
  line this changes; update any that does, and run their page tests. Neither did: both show a yes-no ask without a
  recommendation, whose line is unchanged; `test_user_docs_every_cue_integration.py` and
  `test_rehearse_every_cue_end_to_end.py` pass. `docs/the-company/flows.md`, which quotes the ask's brief, gains
  the new line.
- [x] 3.2 Docstrings that describe `value_text` and the rehearsal's inputs say what they now do.
- [x] 3.3 `uv run scripts/check.py` passes (with the slot): 12995 passed, all gates, on aec5e90e.
- [x] 3.4 Local mutation run of `value_text.py` (unit tests only, with the slot); survivors on changed lines killed or
  explained. 171 of 175 killed. Three survivors are equivalent: `ensure_ascii=None` is falsy like
  `False`, and `rsplit("/")`'s last part is the same whatever its maxsplit. The fourth is on
  `_typed_text`'s time line, which this change doesn't touch.
