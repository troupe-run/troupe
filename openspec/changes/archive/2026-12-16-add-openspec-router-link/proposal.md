# Proposal

## Why

troupe-run/infrastructure#577 moved the OpenSpec pin to 2.4.1 and now delivers OpenSpec's skills from
infrastructure, including the new `/openspec` router skill at `.agents/skills/openspec/`, which is on main. Two
things the delivery can't carry stay in this repository (troupe-run/troupe#811):

- **The router's link.** Claude Code finds a skill through `.claude/skills/<name>`, a symlink to
  `../../.agents/skills/<name>`, like the six `openspec-*` links already here. The delivery writes through GitHub's
  Contents API, which can't write symlinks, so the router has no link yet and Claude Code can't see `/openspec`.
- **`skillsScope: project`** in `openspec/config.yaml`, the line `openspec init --scope project --tools claude`
  writes at 2.4.1. Without it, `openspec update` asks whether to keep the skills in the repository or move them
  global.

Until this lands, the delivered guard's `skill-links` rule accepts the missing link because `SKILL_LINKS_PENDING`
names `openspec`. troupe-run/infrastructure#579, blocked by this and its siblings in the other repositories, then
removes that exception.

## What Changes

- Add the symlink `.claude/skills/openspec` → `../../.agents/skills/openspec`.
- Add `skillsScope: project` to `openspec/config.yaml`.

Nothing else: one link and one line, the diff #577 measured for this repository.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None: no spec-level behaviour changes, so the change sets `skip_specs: true`.

## Impact

- `.claude/skills/openspec` (new symlink) and `openspec/config.yaml` (one line).
- `openspec update` at 2.4.1 no longer asks about the skills' scope, and the guard's `skill-links` rule finds the
  router's link instead of accepting it as pending.
