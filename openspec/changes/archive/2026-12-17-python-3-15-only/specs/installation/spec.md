# Spec Delta

## MODIFIED Requirements

### Requirement: The install command is documented in one form
The README and the user docs' install page SHALL give the install command, with the ref named, and the Python versions
troupe needs. Every copy SHALL match the form the install check runs for its ref: the plain form for `main` or a commit
placeholder, the `--no-sources` form for the bundle's release tag, and with extras, `troupe-run[<extras>] @ ` before the
URL. A copy that differs SHALL fail the docs check, naming the page, the line and the expected command.

#### Scenario: The page and the check agree
- **WHEN** the manifest gives `packages/troupe-run` 0.1.0 and the install page's command is the form the install
  check runs, with `troupe-run-v0.1.0` as the ref
- **THEN** the docs check passes

#### Scenario: A page names another subdirectory
- **WHEN** the README's install command says `#subdirectory=packages/troupe`
- **THEN** the docs check fails, naming `README.md`, the line and the expected command

#### Scenario: A page names core's tag
- **WHEN** the README's install command names `@troupe-v0.1.0`
- **THEN** the docs check fails, naming `README.md`, the line and the expected command

#### Scenario: A tag without --no-sources
- **WHEN** the manifest gives `packages/troupe-run` 0.1.0 and the install page's command names `@troupe-run-v0.1.0`
  without `--no-sources`
- **THEN** the docs check fails, naming `docs/opening-night/install.md`, the line and the command with `--no-sources`

#### Scenario: The Python versions
- **WHEN** someone reads the install page
- **THEN** it says troupe needs Python 3.15, the version every `pyproject.toml`'s bound allows, and that uv provides it

#### Scenario: The extras form
- **WHEN** the manifest gives `packages/troupe-run` 0.1.0 and the install page gives `uv tool install --no-sources
  "troupe-run[all] @ git+https://github.com/troupe-run/troupe@troupe-run-v0.1.0#subdirectory=packages/troupe-run"`
- **THEN** the docs check passes

#### Scenario: An extra the bundle doesn't have
- **WHEN** the install page's command names `troupe-run[gemini]` and `troupe-run` has no extra `gemini`
- **THEN** the docs check fails, naming the page, the line, `gemini` and the extras `troupe-run` has
