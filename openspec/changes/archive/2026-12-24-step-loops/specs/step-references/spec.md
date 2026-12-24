## ADDED Requirements

### Requirement: A reference to a step visited more than once reads its latest visit
A `{step, output}` reference to a step that has run more than once by the time the reading step starts SHALL be
resolved from the latest of those runs: the output its end recorded. Resuming a performance SHALL resolve it the same
way, from the runs recorded before the reading step's run started.

#### Scenario: Published after two drafts
- **WHEN** the flow `post` runs `write` twice round a loop with `review`, then the tool step `publish` with `with:
  {text: {step: write, output: summary}}`
- **THEN** `publish`'s run start records `text` as the `summary` `write`'s second run recorded

#### Scenario: Inside the loop, a step after it is still refused
- **WHEN** `write`, the loop's first step, is a tool step with `with: {notes: {step: review, output: comments}}`, and
  `review` routes `amend` back to `write`
- **THEN** the flow is refused: `review` isn't on every path from `start` to `write`
