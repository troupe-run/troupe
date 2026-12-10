# troupe

**Your agents need a director.**

troupe runs your development process with a team of agents, asking only when it needs you. Work branches and loops,
decisions go to whoever owns them, and every decision records who made it.

Pre-alpha: you can install it with uv and run an actor with it. See
[troupe.run](https://troupe.run) for the principles, and the [roadmap](https://github.com/orgs/troupe-run/projects/1)
for the open decisions and what's next.

## Install

You need [uv](https://docs.astral.sh/uv/). troupe needs Python 3.14 to 3.15, on Linux, macOS or Windows, and uv
downloads one for it if you don't have one. This installs the latest release:

<!-- x-release-please-start-version -->
```sh
uv tool install --no-sources "git+https://github.com/troupe-run/troupe@troupe-run-v0.5.0#subdirectory=packages/troupe-run"
```
<!-- x-release-please-end -->

It installs `troupe-run`, which is troupe with its adapters and the `claude-code` and `scripted` runners, and puts
`troupe` on your path. The other runners come as extras of `troupe-run`: see [Runners that come as
extras](docs/opening-night/install.md#runners-that-come-as-extras). If your shell can't find `troupe` afterwards,
run `uv tool update-shell` and open a new terminal. Each release is tagged `troupe-run-v<version>`, on the
[releases page](https://github.com/troupe-run/troupe/releases): to install another, put its tag in the command. To
install the latest `main` or a particular commit, put it in place of the tag and leave out `--no-sources`.

- **Upgrade** to a newer release by running the install command again with its tag. `uv tool upgrade troupe-run`
  only moves an install of `main`.
- **Uninstall** with `uv tool uninstall troupe-run`.

[Your first performance](https://troupe.run/docs/opening-night/first-performance/) runs an actor with it.

## Development

You need [uv](https://docs.astral.sh/uv/). It installs the right Python for you. troupe is developed and tested
on Linux, macOS and Windows.

```console
uv sync
uv run scripts/check.py
```

troupe supports the current CPython release and the one before it, exactly the versions CI tests. Every
`pyproject.toml` says so (`requires-python = ">=3.14,<3.16"`), and uv refuses any other version, naming the bound.
Plain `uv run` uses 3.14, the lowest. To run on the other supported version, name it:

```console
uv run scripts/on.py 3.15 scripts/check.py
```

Each version gets its own environment in `.venvs/`, so switching back and forth rebuilds nothing. Delete
`.venvs/` whenever you like. Each October, when a new CPython releases, one change adds it and drops the oldest
([contributing/releasing.md](contributing/releasing.md#supported-python-versions)). `scripts/check.py` fails if the
bound, CI's matrices, the default or these docs move without the others.

`scripts/check.py` runs every gate in order, and stops at the first failure: ruff (lint and format), `mypy --strict`,
the import contracts, complexity, and the tests.

The complexity gate fails a function the work adds or edits whose cyclomatic complexity is over the limit in
`quality-gates.toml` and is new or higher than before: split it first. CI's Linux, Python 3.15 leg also measures each
package's branch coverage against its baseline in `quality-gates.toml`, and audits `uv.lock` when it changed; neither
runs locally. Raise a package's baseline in a pull request when the check says it could be raised. The gates' measures
are `scripts/quality_gates.py`, delivered from troupe-run/infrastructure, whose `docs/development-workflow.md` ("The
merge gates") says more. [The merge gates](contributing/quality-gates.md) says what each one expects of you.

CI runs the same script on all three platforms and every supported Python version. Each push to a pull request runs what
its changed paths need, as a commit does: the scoped check for scoped paths, `openspec/` included, and the full check
otherwise. Its paths are what it changed since the last push whose check passed, or the whole pull request's when no
earlier push passed. `main` runs the full check after every merge. The one required check, `check`, passes when every
platform's run passed, or when none was needed.

The check runs the tests in parallel with pytest-xdist, one worker for each CPU it may use. Set
`PYTEST_XDIST_AUTO_NUM_WORKERS` to change the count. Every run prints its 25 slowest tests, so a slowdown shows in
the log with its cause. Running pytest yourself (`uv run pytest ...`) stays in one
process, which is easier for narrowing to one test or stepping through it in a debugger.

Turn on the repository's git hooks once per clone (Claude Code sessions do this for you):

```console
git config core.hooksPath .githooks
```

They refuse commits on `main`, commits on a branch with no matching OpenSpec change, messages that aren't
Conventional Commits, and commits whose checks fail.

A commit runs only what its staged paths need, as `scripts/check-paths.toml` declares. A commit that changes only
`openspec/` runs every gate, the size gate included, but no tests. One that changes only `docs/` (or the scripted
runner's README) runs every gate, but only the tests that check the docs against the code. One that changes only one
package outside core, or only `scripts/`, runs every gate, but only the test suites that reach what it changed. Anything
else runs the full check, including core, any package's `pyproject.toml`, and `check.py` and the guard files. To run a
scope by hand:

```console
uv run scripts/check.py --scope docs
uv run scripts/check.py --scope store_text
```

Every test run also checks the declaration. A test that reads a scope's path without that scope's tag, or that reads
anything under `openspec/`, fails and is named. A full run also fails when a scope's `tests` aren't exactly the suites
that reach its package; `uv run scripts/check_paths_reach.py` prints the lists to declare. The rules are maintained in `troupe-run/infrastructure`, and
[development-workflow.md](https://github.com/troupe-run/infrastructure/blob/main/docs/development-workflow.md) lists every rule and how an override works.

| Where | What |
|---|---|
| `packages/troupe/` | The `troupe` distribution: the core, the command line and the platform seam |
| `plugins/` | Out-of-process plugins ([why they're separate](plugins/README.md)) |
| `protocol/` | Language-neutral contracts, as JSON Schema ([more](protocol/README.md)) |
| `openspec/` | Specs and changes ([OpenSpec](https://github.com/Fission-AI/OpenSpec)) |
| `docs/` | The user docs, published at [troupe.run/docs](https://troupe.run/docs/): reference for [the command line](docs/prompt-book/cli.md) |
| `contributing/` | For people working on troupe: [config](contributing/config.md), [runs](contributing/runs.md), [commands](contributing/commands.md), [runners](contributing/runners.md), [the platform seam](contributing/platform.md), [the event store](contributing/event-store.md), [releasing](contributing/releasing.md), [the merge gates](contributing/quality-gates.md), [hunting flaky tests](contributing/flake-hunt.md), [writing tests that hold everywhere](contributing/testing.md) and [working on a pull request](contributing/working-on-a-pr.md) |

How work flows, from issue to OpenSpec change to pull request, is in the
[contributing guide](https://github.com/troupe-run/.github/blob/main/CONTRIBUTING.md). Contributions are signed
off under the Developer Certificate of Origin (`git commit -s`).

## Licence

[Apache-2.0](LICENSE). The troupe name, logo and characters are trademarks of HPS.GD PTY LTD, and aren't covered
by the licence.
