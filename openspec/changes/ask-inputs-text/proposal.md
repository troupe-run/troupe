# Proposal: an ask's inputs read as given wherever they're shown

## Why

An `ask` step's `answer` and `recommendation` inputs read as `None` in `troupe status`, in Steps, and in the brief of
an ask that ended before it paused (#767). They're recorded shaped (`{shape, data}`), and
`troupe_plugin_sdk.value_text` reads a shaped value's data as a typed value (`{type, value}`): a declaration
(`{type: choice, options: [...]}`) and a recommendation (`{answer, rationale}`) have no `value`, so each prints as
`str(None)`. The rehearsal (#673) dodged this with three special cases of its own in `rehearsal_lines.py`, so each
surface reads an ask's inputs differently. An answered ask's brief, what the next agent reads, doesn't say what was
asked for or recommended at all. This ships in 0.6.0 (Cues).

## What Changes

- `value_text` becomes the one renderer for every recorded value, typed or shaped. An answer declaration reads as
  its type, with a choice's option labels (`yes-no`, `choice: ship, hold`); a recommendation as its answer and
  rationale (`ship (it's one line)`, a list of labels joined, other text as `other: "..."`); a question's detail as
  its count (`2 items`). Any other shaped data that isn't text or a typed value reads as compact JSON. A dict never
  reads as `None`.
- `rehearsal_lines.py` drops its three special cases and shows every input with `value_text`. A rehearsal's choice
  answer now reads `choice: ship, hold` rather than `choice`.
- An answered ask's brief says what it asked for and what it recommended:
  `It asked for choice: ship, hold, recommending ship (it's one line).`, before its answer.
- No recorded data changes: only how it's read.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `tools`: a tool step's inputs read as given in status, briefs, Steps and the rehearsal, never as `None`; an ask's
  brief names what it asked for and recommended; the rehearsal shows a choice answer's options.

## Impact

- `packages/troupe-plugin-sdk/src/troupe_plugin_sdk/value_text.py`: shaped values by their shape.
- `packages/troupe/src/troupe/cli/rehearsal_lines.py`: the special cases go.
- `packages/troupe/src/troupe/core/runs/briefs.py`: an ask's brief gains the line saying what it asked.
- Tests: value_text's unit tests; the rehearsal lines' expected lines; an end-to-end test of an ask of each answer
  type through status, the next step's brief and Steps. `docs/stagecraft/build-a-flow.md` and the every-cue
  rehearsal show a yes-no ask, whose line doesn't change; `docs/stagecraft/walk-through-every-cue.md` shows no ask
  inputs. Both are checked.
- Closes #767.
