# Tasks

## 1. The link and the line

- [x] 1.1 Make the router's link with `ln -s ../../.agents/skills/openspec .claude/skills/openspec`. Verify: git
  records it as a symlink (`git ls-tree` shows mode 120000) whose target is `../../.agents/skills/openspec`, and
  `.claude/skills/openspec/SKILL.md` resolves.
- [x] 1.2 Add `skillsScope: project` to `openspec/config.yaml`, after `schema:`, where
  `openspec init --scope project` writes it. Verify: the diff of `openspec/config.yaml` is that one added line.

## 2. Check

- [x] 2.1 `npx --yes @fission-ai/openspec@2.4.1 update --dry-run --json` reports `"asks": false` and no change.
  Verify: it prints `{"changes": [], "notes": [], "failures": [], "asks": false}`. Without the line it asked
  (`"asks": true`) and offered to write every skill to `~/.agents/skills/`.
- [x] 2.2 `npx --yes @fission-ai/openspec@2.4.1 validate --all --strict` passes. Verify: 70 passed, 0 failed.
- [x] 2.3 The guard's `skill-links` rule finds the link: `skill_links` passes with no pending note, and passes with
  `SKILL_LINKS_PENDING` emptied, as infrastructure#579 will. Verify: on the staged tree both return no rule and no
  note. On `origin/main` the first notes the link as pending and the second refuses with `skill-links`
  ("openspec: .claude/skills/openspec is missing").
- [x] 2.4 `uv run scripts/check.py` passes in full, with the slot, through the commit's guard. Verify: the commit
  lands: 435daa09, the check passed in 593s (13231 passed, 22 skipped).
