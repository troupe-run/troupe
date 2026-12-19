# Proposal

## Why

When one line of history renames an entity and another line, concurrently, adds a reference to its old name, the
merge records no conflict (troupe-run/troupe#855). Merged config then names something that doesn't exist, and every
command that checks config refuses it, with nothing to resolve. A removal on one line and a new reference on the
other is a conflict already; a rename should be one too. The roles slices of 0.7.0 (an approver, a holder and a
question's `to` naming a role) each meet this the first time a role is renamed on one line and named on another.

## What Changes

- When merged config breaks a rule that spans another entity, a rename since the split counts as touching both its
  old name and its new one. A rename on one line and a reference to the old name on the other, or an entity made on
  the other line under the rename's new name where names are shared (flows and actors), are in conflict, shown and
  resolved like any other.
- A rename still changes none of its own entity's values: a value the other line broke alone is still that line's,
  and a rename with a change elsewhere still merges cleanly.
- A validation conflict lists its changes in the history's order.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `config-renames`: "Renames that can't both hold are a conflict" covers a rename and a reference to the old name
  made on another line.

## Impact

- `packages/troupe/src/troupe/core/config/merge.py` (`merge`, `_invalid`, a new `_moves`).
- Tests in a new `packages/troupe/tests/unit/test_config_merge_rename_references.py`, with the history helpers
  moved from `test_config_merge_renames.py` to a new `packages/troupe/tests/config_merge_histories_shared.py`.
- No protocol, schema, setting or event change. A history that merged with no conflict and broken config now shows
  the conflict; nothing that merged validly changes.
