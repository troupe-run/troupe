# Hunting flaky tests

`scripts/flake_hunt.py` repeats the tests on demand, to find the ones that fail only sometimes. Flaky tests used to
turn up one CI round at a time, mostly on Windows (#100). The hunt finds them in bulk, on your own machine, so each
can be fixed by its kind.

It runs the tests in **rounds**, each a separate pytest process, in several **workers** at once, so the rounds
overlap. It can also keep CPUs busy, because a timing flake rarely shows on an idle machine. Every round gets a
private, empty hypothesis database, so it explores new examples and never replays one saved by an earlier round or
commit. The repository's `.hypothesis/` is left alone.

It doesn't run in PR CI. Its own tests do, on all three platforms.

A test the hunt shows failing under load alone earns the `timing_sensitive` marker, so a local check re-runs its single
failures instead of refusing the commit, and its re-runs are recorded: see
[timing-sensitive tests](testing.md#timing-sensitive-tests).

## On a shared machine

When several worktrees share one machine, as troupe's agent sessions do, a hunt keeps to these limits. They're
stated here and nowhere else:

- **`--load 2`, never more than 4.**
- **One hunt at a time** across troupe's worktrees. A campaign counts as one.
- **Only while holding the full-check slot**, the one heavy run allowed at a time on the machine. How to ask for it
  is in [CLAUDE.md, "Several worktrees at once"](../CLAUDE.md#several-worktrees-at-once); the slot itself is
  described in infrastructure's
  [pull-requests.md, "Working on a pull request"](https://github.com/troupe-run/infrastructure/blob/main/docs/pull-requests.md#working-on-a-pull-request).
- **Never make load by hand**: no busy loops, and no loops of parallel processes to stress a test. The hunt's
  `--load` is the only way, because it stops its load when the hunt ends, however it ends.

**Why:** on 2026-11-12 one worker made its own load, twenty busy loops, which pushed the machine's load to 214, and
every other session's guard hooks timed out.

## The campaign: the agreed hunt, in one command

`scripts/flake_campaign.py` runs the hunt #100 agreed as "done", one hunt after another: `--workers auto` × 10
rounds, without load and with `--load 2`, on every supported Python version (`scripts/python_versions.py`, whose
check keeps them equal to CI's matrix).
With `--docker` it then runs the same hunts in the Linux container, and with `--docker-only` it runs only those. It hunts the OS-sensitive tests below unless you
pass `--all` (the whole suite) or test paths.

```console
uv run scripts/flake_campaign.py              # direct only
uv run scripts/flake_campaign.py --docker       # direct, then in Docker
uv run scripts/flake_campaign.py --docker-only  # only in Docker: the Linux hunts
```

The same commands work in PowerShell on Windows, where `--docker` and `--docker-only` use Docker Desktop's Linux
containers.

- **Each Python version gets its own environment**, `.venvs/<version>`, the one `scripts/on.py` uses, synced before
  its hunts. `.venv` is never touched, whatever Python it holds.
- **Workers:** `auto` by default: three quarters of the CPUs the hunt may use, less the load. On 8 logical CPUs that's
  6 workers without load, and 4 workers plus 2 busy CPUs with load, so the load adds to the same share of the
  machine instead of oversubscribing it. In Docker, each hunt counts the container's own CPUs. The report shows the
  number each hunt used.
- **With `--docker` or `--docker-only`, commit first.** The image is built from the commit, so the campaign refuses
  to start over uncommitted changes, and lists them. Otherwise the direct and Docker hunts would hunt different code.
- **How long:** each hunt takes about 10 rounds of the selection. That's roughly 25 minutes on a laptop for the
  OS-sensitive tests. With two supported Pythons and two loads, that's 4 hunts: about 1.75 hours direct, about 1.75
  with `--docker-only`, and about 3.5 with `--docker`. Leave it running. Ctrl-C (or Ctrl-Break) stops the running hunt
  cleanly, runs no more, and still writes the report.
- **The report** is written after every hunt, to `report.md` (Markdown, ready to paste on #100) and `campaign.json`,
  in the directory printed at the start, by default `flake-campaign/<timestamp>` under the system temp directory.
  It names the commit, the machine, each hunt with its result, and every failing test with its runs, failures and
  first traceback. Each hunt's own results are in a subdirectory named after it, such as `direct-<version>-load2`.
- The campaign exits 0 only when every hunt was clean, 1 when one failed or didn't run, 2 when it refused to start,
  and 130 when it was stopped.

Options: `--workers`, `--rounds`, `--loads 0,2` and `--pythons <version>,<version>` change the plan. Change it only to
try something out. The agreed campaign is the default.

The campaign keeps to the [limits on a shared machine](#on-a-shared-machine) as it is: its hunts run one after
another, and its loads are 0 and 2. Run it under the full-check slot, and keep any `--loads` you pass to 4 or less.

## Options

| Option | Meaning | Default |
|---|---|---|
| `--workers N` | Rounds run at once: a number, or `auto` for three quarters of the CPUs the hunt may use, less the load | 1 |
| `--rounds N` | Rounds each worker runs, back to back | 1 |
| `--load N` | CPUs to keep busy for the whole hunt (at most the CPUs it may use) | 0 |
| `--round-timeout SECONDS` | A round running longer is stopped and reported as hung | 1200 |
| `--stall SECONDS` | A single test running longer has every thread's stack written to the round's output, so a hung round names its test | `faulthandler_timeout` in `pyproject.toml` (300) |
| `--out DIR` | Where the results go | a new directory under the system temp directory |
| `-k EXPRESSION` | Passed to pytest's `-k` | none |
| `PATH ...` | Test files, directories or ids | the whole suite |

A malformed option is refused before anything runs, naming the option, the value and what's allowed.

**The selection used on #100**, the tests that depend on time, processes, signals or file watching. The campaign
hunts these by default: its `SELECTION` names them as patterns that match both `unit/` and `integration/`, so a new
`test_platform_*.py` file joins on its own, and a file moving between the kinds stays hunted.

```
packages/troupe/tests/*/test_platform_*.py packages/troupe/tests/*/test_run_host.py
packages/troupe/tests/*/test_cli_runs.py packages/troupe-store-text/tests packages/troupe-vcs-git/tests
plugins/runner-scripted/tests
```

It takes about 2 minutes a round on a laptop. The whole suite takes about 4.

## What it reports

Each round is printed as it ends:

```
w1r3 failed in 131.2s, 390 tests: packages/troupe/tests/integration/test_run_host.py::test_a_quiet_runner_is_announced_as_silent
```

At the end, a summary names the platform, the interpreter, the workers, rounds and load, and the load average where
the platform has one. For every test that failed in any round, it gives the number of rounds that ran it, the number
that failed, and the first failure's message and traceback. A round that ended without a test report (pytest crashed,
collected nothing, or the round hung) is listed with the end of its output.

The hunt exits 0 when no round failed, 1 when one did, 2 for a refused option, and 130 when it was stopped.

The output directory holds the evidence:

| File | What |
|---|---|
| `summary.json` | The summary, as data |
| `results.jsonl` | One record per round, appended as each round ends, so a stopped hunt keeps what finished |
| `rounds/w<worker>r<round>.log` | The round's whole output, byte for byte |
| `rounds/w<worker>r<round>.xml` | pytest's JUnit report for the round |
| `hypothesis/w<worker>r<round>/` | The round's hypothesis database, holding any failing example it found |
| `load.json` | The load processes' pids |

**Stopping:** Ctrl-C (or Ctrl-Break on Windows) stops the running rounds and the load, then prints the summary of the
rounds that finished. Stopping a round stops everything it started, including a process whose parent has already
exited. On Windows that holds even if the hunt itself is killed. The load ends with the hunt on every platform, even
when the hunt is killed outright: on macOS and Linux each load process checks for its parent every
`LOAD_CHECK_SECONDS` and exits once it's gone.

## macOS and Linux

```console
uv run scripts/flake_hunt.py --workers auto --rounds 10 <selection>
uv run scripts/flake_hunt.py --workers auto --rounds 10 --load 2 <selection>
```

`--workers auto` picks three quarters of the CPUs the hunt may use, less the load.

To hunt on another supported Python without touching the environment you develop in, run it through `scripts/on.py`,
which gives each version its own environment in `.venvs/<version>`:

```console
uv run scripts/on.py <version> scripts/flake_hunt.py --workers auto --rounds 10 <selection>
```

## Linux in Docker

The image is built from the committed tree (`git archive HEAD`), so commit what you want to hunt first. The container
works on its own copy: a bind mount from the host would change how file locking and watching behave.

```console
git archive HEAD | docker build -t troupe-hunt -f scripts/flake_hunt.Dockerfile -
docker run --init --name hunt troupe-hunt --workers auto --rounds 10 <selection>
docker cp hunt:/home/hunter/out ./flake-hunt-out
docker rm hunt
```

That builds on the lowest supported Python. For another, build with `--build-arg PY=<version>` and tag it
`troupe-hunt:<version>`. Options after the image name go to the hunt, and its results go to `/home/hunter/out` in the
container.

- **`--init` is needed.** Without an init process as PID 1, killed processes' orphans are never reaped. They stay
  zombies, which read as running, and the kill-the-whole-tree tests fail for a reason no CI runner has (#100).
- **The image runs as an ordinary user**, as CI does, because root changes what `chmod` and `kill(pid, 0)` do.
- **One test fails in every container round:** `test_pid_1_which_the_os_refuses_to_let_us_signal_reads_as_running`.
  In a container, PID 1 belongs to the hunt's own user, so the refusal the test depends on doesn't happen. That's
  the container, not a flake.

## Windows

You need [uv](https://docs.astral.sh/uv/) and [Git for Windows](https://gitforwindows.org/) on the `PATH`. Run the hunt
from PowerShell, at the repository root:

```powershell
uv run scripts/flake_hunt.py --workers auto --rounds 10 <selection>
uv run scripts/flake_hunt.py --workers auto --rounds 10 --load 2 <selection>
```

For another supported Python, in its own environment:

```powershell
uv run scripts/on.py <version> scripts/flake_hunt.py --workers auto --rounds 10 <selection>
```

- **Use Windows Terminal**, or don't click in the console window during a hunt. A classic console window has
  QuickEdit mode: a click starts a selection, which pauses everything that writes to the window, the hunt included,
  until you press a key.
- **Note whether Microsoft Defender real-time protection is on.** It slows file operations, so it's part of the
  evidence. Don't turn it off just for the hunt: troupe's users have it on.
- Ctrl-C or Ctrl-Break stops the hunt.
- A traceback the console's code page can't show still prints, with those characters escaped. The JSON files hold
  them unchanged.

## Tests that tolerate a slow runner

Most flakes a hunt finds are tests that fail on a slow or loaded machine for timing alone. Fix them to this rule
(troupe-run/troupe#357 and the eleven fixed with it):

- **Wait for the thing you check** (an event, a request, a process, a line of output) **with a bounded wait whose
  limit is a named setting.** Don't use a fixed sleep, or a wall-clock margin measured from before the work starts.
  The setting's docstring says what it bounds and why it's that size. A bound on a step the test doesn't control
  comes from the [shared allowance](testing.md#the-shared-allowance), `TROUPE_TEST_ALLOWANCE`.
- **Where the code under test has a limit of its own, bound the test by that limit plus a margin**, read from the
  code rather than copied (`flake_campaign.STOP_WAIT_SECONDS`). A test that gives up first fails exactly when the
  code would have coped.
- **Don't check an exact list of events that timing can add to.** A slow step raises a notice (`Run.Noticed`):
  allow those, and nothing else.
- **Time a wait with the clock it ends by.** A fake that pauses waits until a `time.monotonic()` deadline rather than
  sleeping. Wherever `time.monotonic()` ticks more coarsely than the sleep's timer (every 15.6 ms on Windows, when
  #352 failed), a 0.3 s sleep can read as 0.297 s by it.
- **The test still fails when the thing never happens**, at its limit, with a message that names what it waited for.
- **A test that gives up on a process stops its whole tree.** In `scripts/tests`, use `stop_tree` and `run_within`
  from `conftest.py`, so a hunt's rounds and load don't outlive it.

## Putting a finding on #100

After a campaign, post its `report.md` on #100 as it is. Then add a line for each new failure, as below.

For each test that failed, add a line to #100's "Found so far" list with:

- the test id, and the platform, Python version, workers, rounds and load from the summary;
- how often it failed (`2 of 30 runs`), and the first failure's message;
- the traceback, or the end of the round's output for a crash or a hang;
- its kind, from #100's table, if you can tell. If it fits no kind, say so.

The output directory has everything else. Attach `summary.json` if the traceback is long.
