## ADDED Requirements

### Requirement: Status shows a waiting person step in three lines
`troupe status` without a run SHALL list a performance waiting at a person step with the questions and cues, by the
same rules for the reader's own first and marked: a line naming the performance, its flow, the step, its role and the
role's holders; a line saying where to work, the worktree's path and its branch, or a branch of the reader's own from it
(`git switch -c <step> <branch>`); and a line with the `troupe
done` command and the step's exits.

#### Scenario: A step you hold
- **WHEN** sam and ada hold `editor`, a performance waits at `review` with exits `approve` and `amend`, and sam runs
  `troupe status`
- **THEN** it lists, first and marked `→ `, the performance's id, `publish`, `step review waits for you to do it, as
  editor (held by you, ada)`, the worktree's path and `git switch -c review troupe/<performance>/review-1`, and `troupe done
  <performance> --exit approve|amend --message "…"` with `[--commit <commit or branch>]`

### Requirement: Status shows a person step's deadline
`troupe status` SHALL show a waiting person step's deadline when it has one, and once it has passed, that `troupe
resume` takes the step's `timeout` exit and where that exit goes.

#### Scenario: An overdue step
- **WHEN** `review`'s deadline passed at 10:00 and its `timeout` routes to `write`
- **THEN** its lines say it's been overdue since 10:00, and that `troupe resume <performance>` takes its `timeout` exit
  to `write`

### Requirement: Status of a performance at a person step shows its direction and briefs
`troupe status <performance>` waiting at a person step SHALL show the three lines, the step's direction, and the
earlier steps' briefs, and say they're also in the worktree's `.troupe/performance/`.

#### Scenario: What to do
- **WHEN** `review`'s direction is "Check the post reads well", `write` ran before it, and sam runs `troupe status
  <performance>`
- **THEN** it shows the three lines, "Check the post reads well", and `write`'s brief, and names the worktree's
  `.troupe/performance/`

### Requirement: Logs show a person step's start and done
`troupe logs` SHALL show a person step's run as waiting for someone who holds its role, on its branch, then, once done,
who did it, as which role and whether they hold it, the exit and its message, and the commit, or that nothing changed.

#### Scenario: A done step
- **WHEN** sam did `review` with `--commit 4e1f2a7 --exit approve --message "Reads well"`
- **THEN** its logs show it waited for `editor` on `troupe/<performance>/review-1`, then `done by sam, as editor (holds
  it): exit approve ("Reads well"), commit 4e1f2a7`
