# Design

## Context

The guard's `openspec-strict` rule lives in the delivered `scripts/guard.py` (troupe-run/infrastructure,
guard-strict-openspec). On GitHub, `guard.yml` installs `@fission-ai/openspec@${OPENSPEC_VERSION}` globally and
`guard.py ci` runs `openspec validate --all --strict --json --no-interactive`, reads the JSON report
(`read_openspec_report`), judges the items in scope and refuses with one message naming every failing requirement
(`openspec_refusal`). `openspec_strict(root, scope, run=...)` takes the function that runs OpenSpec as a parameter.

Locally, nothing runs it. `scripts/check.py` is troupe's own (not delivered); the guard's pre-commit hook runs it,
in full or as `--scope <name>...`, and CI's legs run it on Linux, macOS and Windows. `guard.yml` and `guard.py` are
delivered, so neither may change here.

Measured on the owner's Mac (2026-12-13, OpenSpec 2.4.0 on PATH, npm cache warm, troupe's 56 items):

| What | Time |
|---|---|
| `npx --yes @fission-ai/openspec@2.0.0 --version`, first fetch into the cache | 1.5 s |
| the same with `--prefer-offline`, cached | 0.4 s |
| `npx --prefer-offline ...@2.0.0 validate --all --strict --json`, cached | 0.6 s |
| `openspec validate --all --strict --json` on PATH | 0.3 s |
| cached, with npm forced offline (`npm_config_offline=true`) | works, 2.0.0 |
| not cached, offline | exits 1, `ENOTCACHED` |
| a version npm doesn't have (`@9.9.9`) | exits non-zero, `ETARGET`/`notarget` |

## Goals / Non-Goals

**Goals:**

- A change that CI's guard would refuse for OpenSpec's strict validation is refused by the local check first, with
  the same message.
- One pin: the version is read from `guard.yml` on every run.
- Never validate with a version other than the pin, and never skip quietly.
- Keep a commit's check fast, and working offline once the pin is cached.

**Non-Goals:**

- The guard's other GitHub-only rules (`capability-label`, `blocked-by`, `pr-closes-issue`): not asked for.
- Changing `guard.yml` or `guard.py`: delivered. Nothing here needs them changed.
- website's and claude-plugins' checks, which have the same gap: a follow-up, raised with the coordinator.

## Decisions

### D1. A troupe script, reusing the guard's reading and refusal

A new `scripts/openspec_pinned.py` (troupe's own, not delivered) does three things: reads the pin, gets a runner
for exactly that version, and calls `guard.openspec_strict(root, guard.OpenSpecScope(everything=True), run=...)`
with it. So the JSON reading, the cross-check of exit status against the report, and the refusal text are the
guard's own, and a change to them arrives by delivery. `check.py` runs it as a gate,
`("openspec strict", [sys.executable, scripts/openspec_pinned.py])`, placed after `bundle pins` and before `tests`, so it
fails a commit early and cheaply.

Alternative: run `guard.py ci` locally. Rejected: it needs a git range, a token for `capability-label`, and judges
commit messages; it's GitHub's entry point, not a check.

### D2. Everything in scope

Locally the gate validates every main spec and active change (`everything=True`), the scope a push to main gets.
It costs the same as the narrower scope (OpenSpec validates everything either way; the guard filters afterwards),
and main passed in full, so anything that fails is something on this branch.

### D3. Reading the pin

`guard.yml` is read as text, not as YAML (no YAML parser is a dependency of the scripts, and the line's shape is
fixed by delivery): every line matching `^\s*OPENSPEC_VERSION:\s*(.*?)\s*(#.*)?$` is a pin. Exactly one must exist,
its value, with surrounding quotes removed, must match `^\d+\.\d+\.\d+$`. Anything else (no file, unreadable, none,
two, `^2.0.0`, `latest`, empty) fails the gate naming `.github/workflows/guard.yml`, what was found, and that the
file is delivered from troupe-run/infrastructure, so it's fixed there. The path is the guard's own constant,
`guard.OPENSPEC_PIN`, so the two can't name different files.

### D4. Finding the pinned version: PATH first, then npx, offline first

1. If `openspec` is on PATH and `openspec --version` prints exactly the pin, it runs the validation (0.3 s, no
   network). This is the route for anyone who follows the fix and installs the pin globally.
2. Otherwise, if `npx` is on PATH, the validation runs as
   `npx --yes --prefer-offline @fission-ai/openspec@<pin> validate --all --strict --json --no-interactive`, after the
   same command's `--version` has printed exactly the pin. `--prefer-offline` uses npm's cache without asking the
   registry when the exact version is cached; an exact version never changes, so the cache can't be stale.
3. Otherwise, or if npx fails, or the version printed isn't the pin, the gate fails (spec: "The OpenSpec gate
   refuses a version it can't have"). The message names the pin and the fixes: install Node (for npx), or
   `npm install --global @fission-ai/openspec@<pin>`; offline, run the check once online so npm caches it. When npx
   ran and failed, the end of its error output (500 characters, as the guard does) is included.

The version is checked before the report is read, so a later OpenSpec that happens to be on PATH is never judged
as the pin. Every call runs with `OPENSPEC_TELEMETRY=0` and `DO_NOT_TRACK=1`, as the guard's do. `shutil.which`
finds `npx.cmd` and `openspec.cmd` on Windows.

Alternative: only refuse when the installed version differs from the pin (the issue's second option). Rejected as
the only route: it makes every contributor keep a global install in step with each pin move by hand. It survives as
step 1, the fast path.

### D5. Limits

`npx` may download the package on its first run, so its calls get a longer limit than the guard's 60 s: a named
constant, `NPX_TIMEOUT_SECONDS = 180.0`, in `openspec_pinned.py`; a PATH run uses the guard's
`OPENSPEC_TIMEOUT_SECONDS`. A timeout is a failure naming the limit, never a pass.

### D6. CI's legs don't run it

On GitHub Actions (`GITHUB_ACTIONS=true`), the gate prints `openspec strict: not run on CI; the guard job validates
OpenSpec at the same pin` and passes. The guard job is a required check that runs the identical validation with the
identical version, so each leg would repeat it, with a Node it would have to set up per leg (`guard.yml`
chooses one), and a registry fetch each time. The line is printed, so the skip isn't quiet, and the condition is the
same one the coverage leg already relies on.

### D7. What it costs, and where it runs

- **Which checks run it:** every local `scripts/check.py` run, full or `--scope`: so the commit check the guard's
  pre-commit hook runs (whatever scope the staged paths need), and a contributor's own full check. Not
  `--delivery` (infrastructure's check of a delivery written over main judges no OpenSpec), not CI's legs (D6).
  A commit whose staged paths are all `[skip]` runs no check at all, as today; nothing under `openspec/` is
  `[skip]`.
- **Time:** about 0.4–1 s on a warm npm cache (0.3 s with the pin on PATH), against a check that takes minutes in
  full and tens of seconds scoped. The first run after a pin move fetches once (1.5 s measured).
- **npx cache:** npm's own cache (`~/.npm/_npx` and `_cacache`), shared by every worktree and repository on the
  machine; the gate writes nothing in the repository.
- **Offline:** works once the pin is cached; refuses with the fix when it isn't.
- **Scope declaration:** `scripts/openspec_pinned.py` is part of the check, like `check.py`, so it's in no scope in
  `scripts/check-paths.toml` and a change to it runs the full check. `guard.yml` is in no scope either, so a pin
  move runs the full check, and with it this gate at the new pin.

### D8. Its own spec

The gate's requirements are a new spec, `openspec-gate` (`cap:development`), not part of `quality-check`: that spec
was 21 bytes under the size gate's 48 KiB limit, and the owner's rule is to split rather than grant a size exception
(2026-12-13). `quality-check` keeps only the change to which gates read `openspec/`. A new spec's Purpose is recorded
in troupe-run/infrastructure's `oob/troupe-spec-purposes.json` by an infrastructure pull request after this one
merges (`openspec/config.yaml`); the coordinator sets that up.

## Risks / Trade-offs

- **A contributor without Node can no longer commit until they install it, or the pin.** Accepted: the guard
  already needs it on GitHub, and the refusal says exactly what to install. Running the check without it would
  bring back the gap this fixes.
- **npm's cache is cleared or corrupt.** npx fetches again online; offline it refuses with the fix.
- **OpenSpec's JSON report changes shape at a pin move.** The guard's reader refuses an unreadable report, so the
  gate fails rather than passes; the delivery that moves the pin is run over every governed repository first
  (`guard.yml`'s comment).
- **The reused guard functions change signature in a delivery.** mypy and the gate's unit tests run on the delivery
  check (`--delivery` runs mypy on `scripts/` and the `scripts` tests), so infrastructure's delivery would fail
  before it lands.
