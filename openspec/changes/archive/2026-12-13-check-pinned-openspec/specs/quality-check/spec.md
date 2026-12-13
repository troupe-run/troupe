## RENAMED Requirements

- FROM: `### Requirement: Only the size gate reads OpenSpec artifacts`
- TO: `### Requirement: Only two gates read OpenSpec artifacts`

## MODIFIED Requirements

### Requirement: Only two gates read OpenSpec artifacts
Only the size and OpenSpec gates of `scripts/check.py` SHALL read files under `openspec/`, so the `openspec` scope's
check fails only on a file's size or on OpenSpec.

#### Scenario: A badly formatted code block in an OpenSpec artifact
- **WHEN** a Markdown file under `openspec/` holds a Python code block that ruff would reformat
- **THEN** `scripts/check.py`'s format gate passes

#### Scenario: The same block in the documentation
- **WHEN** a Markdown file under `docs/` holds the same code block
- **THEN** the format gate fails, naming the file
