---
title: Performances and runs
description: One run of your process.
status: written
prerelease: true
---

A **performance** is one run of your process, through the roles it needs. A **run** is one actor's part in it:
troupe starts the actor through its runner, records everything it reports, and works out how it ended.

Every `troupe perform` records a performance, and each step of a performance is a run. `troupe perform tester` is a
performance whose one run is tester's. Performing a [flow](flows.md) is a performance with a run for each of its
steps, one after another. A **rehearsal** is its dry-run counterpart: `troupe perform --rehearse` checks everything a
performance would, shows what would run, and starts and records nothing.

## A performance

`troupe perform` prints the performance's id at once, then each run's id as it starts, and on success standard
output gets `performance <id>: run <id> succeeded`. It exits by the performance's outcome: a performance that failed
exits 1 even when its last run succeeded, as when that run's changes couldn't be captured, and says so.

Wherever a command takes a run (`status`, `logs`, `diff`, `accept`, `discard`, `approve`, `reject`), the
performance's id works too, or its first 8 characters. `approve` and `reject` act on the step waiting at its gate,
`accept`, `discard` and `diff` on the performance's work as a whole, and `status` and `logs` show every step. A
prefix that matches both a run and a performance is refused, listing both.

A performance is recorded as its own stream of events:

- **`Performance.Started`:** what was performed (an actor or a flow, by name), the step it starts at, its steps by
  id (each step's performer or tool, its `next`, where each of its exits goes, and for a run in its own worktree, its
  approvers and where they came from), the direction, by reference, and the config version. A one-actor
  performance's single step is named for its actor. It's recorded together with its first run's start, so neither
  is ever there without the other.
- **`Performance.Ended`:** how it ended, once nothing more will happen in it: `completed` when its path landed and
  its work was kept, or there was none; `failed` when a step exited `failed` with nothing routed, or its changes
  couldn't be captured; `timed-out` when a step exited `timeout` with nothing routed; `stopped` when an exit went to
  `stop`; `rejected` when its work was turned down at its gate or discarded, or an exit went to `discard`;
  `cancelled` when you cancelled its run. `failed`, `timed-out` and `stopped` hold its work for `troupe accept` or
  `troupe discard`. It's
  recorded together with whatever settled it: the run's end, troupe keeping its work, or your answer at the gate. A
  performance whose work waits for you hasn't ended. If its `troupe perform` stopped before it could end it, your
  `troupe accept` ends it `completed`, and your `troupe discard` ends it `rejected`.

Every event of a performance and of its runs names the performance in its [lineage](lineage.md).

`troupe status` lists the most recent performances, newest first. An actor's performance is one line: the
performance's id, then its run's first 8 characters, then the run. A flow's line names it and where it is, such as
`review  waiting at step review`, with its runs listed under it. `troupe status <run>` shows the run's performance and
its step, and `troupe status <performance>` shows a flow's line and every step.

**Records from before 0.8.0.** A troupe before 0.8.0 numbered a performance's steps instead of naming them. Such a
performance still reads as history: `troupe status` and `troupe logs` show it, its runs, outcome and logs as recorded,
marked `recorded by an older troupe`. One still open can't be carried on: every command that would carry it on or
settle it (`approve`, `reject`, `resume`, `answer`, `accept`, `diff`) refuses with `performance.recorded-before`, and
only `troupe discard <performance>` ends it.

**Records from before 0.5.0.** A troupe before 0.5.0 wrote its events in an older record format, which this troupe
doesn't read: every command refuses with `events.unknown-format`. To go on, start a new history, which drops config's
history too: `git rm -r .troupe/events` and commit, on each branch that has them. Or keep using the troupe that wrote
them.

## A run

`troupe perform <actor>` runs one actor, as config defines it: its runner, the runner's options, the
[runtime](../stagecraft/runtimes.md) and model it uses if its runner takes one, its effect check, its
[effects](#effects) and its character. `--direction` says what this run is asked to do.

1. **Everything that can refuse goes first:** who you are, the policy, whether the stage admits the actor, the
   actor's config (an actor config doesn't have, or config with a [conflict](../stagecraft/hand-edit-config.md#branches),
   is refused), the runner's name, whether the runner is installed (`runner.not-installed` names the extra that
   installs it), and the actor's runtime: that it resolves, that it fits the runner, and that its credential is set
   (`runtime.unfit` and the other `runtime.` refusals say what to change). A refused `perform` runs nothing and
   records nothing.
2. **The config files are made what config says,** as every command that uses config does first.
3. **The run gets an id,** shown at once, so you can follow it from another terminal.
4. **The direction is stored** and referred to by hash, since it can be large or hold what shouldn't be in git.
5. **Each event the runner reports is recorded as it arrives,** and each notice troupe shows you about the run,
   then the run's end, with its outcome.

`troupe perform <actor> --rehearse` makes every check in step 1 and stops there: it shows what would run, and
starts and records nothing.

[Your first performance](../opening-night/first-performance.md) walks through one, and the [CLI](../prompt-book/cli.md)
lists every option.

## What a run's runner gets

A runner doesn't get your whole environment, and nor do the tools its agent runs, such as `Bash(uv run pytest *)`.
That way a secret in your shell, such as `GITHUB_TOKEN`, `AWS_SECRET_ACCESS_KEY` or a `DATABASE_URL`, reaches an
agent only when a pass-through list below names it. This is about variables: a runner that gets your home directory,
as Claude Code's does, can still read files there. troupe starts a runner with only the variables it knows that runner
needs, as the table below lists. On Windows, every runner also gets `SYSTEMROOT`, which a process needs to start
there. A runtime's key goes as `TROUPE_RUNTIME_CREDENTIAL`, never under its own name.

<!-- generated: runner-environment (from troupe.core.interim.RUNNERS; regenerate with `uv run scripts/docs_reference.py`) -->
| Runner | The variables it gets from your environment, each only when it's set |
|---|---|
| `anthropic` | `HTTPS_PROXY`, `HTTP_PROXY`, `NO_PROXY`, `https_proxy`, `http_proxy`, `no_proxy`, `SSL_CERT_FILE`, `SSL_CERT_DIR` |
| `claude-code` | `PATH`, `PATHEXT`, `COMSPEC`, `HOME`, `USER`, `LOGNAME`, `USERPROFILE`, `HOMEDRIVE`, `HOMEPATH`, `USERNAME`, `APPDATA`, `LOCALAPPDATA`, `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `XDG_CACHE_HOME`, `XDG_RUNTIME_DIR`, `CLAUDE_CONFIG_DIR`, `CLAUDE_CODE_OAUTH_TOKEN`, `ANTHROPIC_API_KEY`, `TMPDIR`, `TEMP`, `TMP`, `LANG`, `LC_ALL`, `LC_CTYPE`, `HTTPS_PROXY`, `HTTP_PROXY`, `NO_PROXY`, `https_proxy`, `http_proxy`, `no_proxy`, `NODE_EXTRA_CA_CERTS` |
| `mistralrs` | None |
| `ollama` | None |
| `openai` | `HTTPS_PROXY`, `HTTP_PROXY`, `NO_PROXY`, `https_proxy`, `http_proxy`, `no_proxy`, `SSL_CERT_FILE`, `SSL_CERT_DIR` |
| `scripted` | None |
<!-- end generated: runner-environment -->

So a tool that reads `VIRTUAL_ENV` or a token from the environment won't find it. When an actor's tools need more,
such as your virtual environment or a token for `gh`, list the variables in
its `env`. A run passes each one through to its runner, and so to the tools it runs:

```yaml
# .troupe/actors/coder.yaml
env: [VIRTUAL_ENV, GITHUB_TOKEN]
```

- **Names only.** Config holds the names, and each run takes the values from the environment of whoever performs it.
  A name is letters, digits and underscores, not starting with a digit. `GITHUB_TOKEN=ghp_...` is refused with
  `config.invalid`, which never repeats what you wrote, in case it's a value.
- **The nearest list wins whole.** The actor's `env`, else the theatre's `env` (in `.troupe/theatre.yaml`), else your
  `TROUPE_SETTING_RUNNER_ENV` (names separated by commas), else none. Lists don't merge, so an actor that needs fewer
  than the theatre gives lists just those, and `env: []` passes none. There's no per-run flag: what a run gets is
  part of what the actor is.
- **A name that isn't set is skipped and said.** Config is shared, and not everyone has every variable. A run whose
  list names a variable that isn't set, or is empty, where you perform it starts without it, tells you so with
  `run.passthrough-unset`, and records the name as unset.
- **Values are masked like a key.** troupe masks every value it passes in everything it keeps from the run (its
  events, transcript and standard error) with the one marker `[credential]`, the same as a runtime's key. One marker,
  rather than one per variable, because two values can overlap in a line of output, and then no marker for one of
  them could cover the text without showing part of the other. A value under 8 bytes is refused with
  `runner-env.too-short`, since troupe couldn't tell it apart from ordinary text.
- **Unless you say it isn't secret.** List a variable as `{name: CI, mask: false}` and its value passes unmasked, so
  a short value like `CI=1` can reach the runner: `env: [{name: CI, mask: false}, GITHUB_TOKEN]`. Its value then
  shows wherever the runner or a tool writes it, so keep `mask: false` for values that aren't secret. The run's start
  records the name as unmasked. Policy can forbid it (`allow_unmasked_runner_env`), and then the run is refused
  rather than masked instead. `TROUPE_SETTING_RUNNER_ENV` lists names only, so its values are always masked.
- **Some names are refused,** before anything runs or is recorded: troupe's own `TROUPE_*` variables
  (`runner-env.reserved`), the same name twice in any case (`runner-env.duplicate`), and the variable the actor's
  runtime reads its key from (`runner-env.credential`: the runner already gets the key, as
  `TROUPE_RUNTIME_CREDENTIAL`). Policy can forbid names too (`policy.runner-env-forbidden`, see [Policy](#policy)).
  Each refusal names the list that set the name and how to fix it, and never a value.

`troupe perform --rehearse` shows the list a run would pass, where it came from and which names aren't set, and
refuses what `perform` would. A run paused mid-step that `troupe resume` carries on passes the names its start
recorded, with the values in the environment of the command that resumes it, and is checked against policy again. A
step that `troupe approve` or `troupe resume` starts as a new run resolves its own list, as `perform` does.

## What a run records

A run is recorded as its own stream of [events](../prompt-book/events.md), all sharing one change id:

- **`Run.Started`:** its step, by id, with its `seq` (its place in the order the performance's runs started, from 1)
  and, after the first, the run and exit it came from; the actor, the runner you asked for, the stage and what
  allowed it, the effect check, a reference to the direction, the config version the run used, so what the actor
  was then can always be worked out, where it works, whether it may compact when its context fills, and why, and
  the runtime it talks to, as troupe resolved it, with where each value came from: a credential is named by its
  variable, never its value. For an actor's run, it also records the variables it
  [passes through](#what-a-runs-runner-gets), by name, where the list
  came from and which weren't set, never a value. It's
  recorded before anything else happens, so a run that stops early is still there. You started it, through the
  command line.
- **`Run.WorktreeMade`:** for a run in its own worktree, that the worktree is made, and how its files were copied.
- **`Run.Reported`:** one for each event the runner reports, in order. The first is the runner's `init`, which says
  which runner answered. Where the engine names it, one says which model actually served the run, which
  `troupe logs` shows. The last is the runner's result, with the tokens the run used, and its cost: as the service
  reported it, or, when it reported none, an estimate from the runtime's `prices`, marked as one (see
  [what a run used and cost](#what-a-run-used-and-cost)). The agent reported each event, through its runner.
- **`Run.Noticed`:** one for each notice troupe showed about the run while it went, such as a long silence, a retry,
  a slow worktree, or a scratch directory it couldn't remove, in its place among the run's events. troupe raised it
  for you, so it's yours, through the command line.
- **`Run.Ended`:** the outcome, its error, the runner's result, references to the transcript and standard error, how
  the transcript's lines are written, and the limits the run ran under. For a run in its own worktree, it also holds
  the changes: a reference to the diff, with how many files it adds, modifies and deletes, and any branches, tags,
  config or hooks that changed in git while it ran.
- **`Run.Exited`:** the exit its step took, recorded with its end: `done` when it succeeded, `timeout` when its time
  limit ran out, or `failed`. A cancelled run records none.
- **`Run.GatePassed`:** at the run's gate, troupe couldn't keep its changes, because they conflict with your files,
  so it passed the gate to the next approver.
- **`Run.CueRaised`:** the gate reached a role other than `troupe`, such as `director`, and the run waits for you to
  approve or reject it.
- **`Run.ChangesAccepted`:** the run's changes were kept, and its diff was applied to your files: by troupe at the
  gate, by your approval, or by your accept.
- **`Run.ChangesDiscarded`:** you discarded the run's changes, and its worktree was removed.
- **`Run.ChangesRejected`:** you rejected the run's changes at its gate, and its worktree was removed.
- **`Run.ChangesApproved`:** a [flow](flows.md)'s step before its last was let through its gate, by troupe or by your approval, so its work went on to the next step. When only tool steps follow it, it's approved to be kept when the flow ends, and lands then.
- **`Run.Paused`:** the run paused on its cue: for a `wait` or a `wait-until`, the instant it's due; for an `ask`,
  its question; for a `wait-for`, the pull request and the transition it waits for. A tool step's run pauses at most once. An
  actor's run can pause each time its agent calls a pausing tool mid-step, one call at a time, and the pause names the
  call ([Roles and actors](roles-and-actors.md#actors-today)).
- **`Run.Resumed`:** you carried the paused run on with `troupe resume`, on time or cut short with `--now`, and why.
  An actor's run paused mid-step records one each time `troupe resume` carries it on, before its next part runs. An
  answer to its agent's question carries it on with `Run.Answered` instead.
- **`Run.Answered`:** you answered the question the run paused on, with `troupe answer`: an `ask` step's, or one its
  agent asked mid-step. It holds the answer, the role you answered in, whether it was the recommendation, and why. An
  agent's run then carries on, with the answer as its call's result.
- **`Run.Observed`:** a `wait-for`'s source told troupe what it saw, when the step started or the agent called it,
  and each time you ran `troupe resume`: the pull request's state, when the source looked, and once the transition
  happened, when and who by.
  It's recorded by the source (`github@<host>`), inside your command.

If an event or a notice can't be recorded, troupe stops the run, so the record never has a gap, and still records
the end if it can, saying where recording stopped and why. The transcript is always kept.

**A run's notices stay with it.** What `troupe perform` tells you while a run goes, troupe keeps in the run's
history too, so a run nobody watched still shows them: `troupe status <run>` lists them with when each happened,
`troupe status` counts them on the run's line, and `troupe logs <run>` shows each in its place among the events. The
notices about troupe itself, such as a config file it rewrote before the run, aren't the run's, and aren't kept with
it.

## What a run used and cost

The runner's result says how many tokens the run used, where its engine counts them, and what it cost: as the service
reported it, or, when it reported none and the runtime has a price for the model, an estimate from that price.
`troupe status <run>` shows both after the run's event count, and says which kind of cost it is:

```text
  events: 17
  tokens: 3,410 input, 2,066 output, 21,504 cache read, 0 cache write
  cost: ~$0.0136, estimated from the runtime's price
```

A cost the service reported reads `cost: $0.4213, reported by the service`. `troupe status` adds each run's cost to
the end of its line (`17 events, ~$0.0136 estimated`), and `troupe logs` adds the tokens and cost to the result's
line: `result: ok: Reviewed 3 files. (tokens 3,410 in, 2,066 out, 21,504 cache read, 0 cache write; cost ~$0.0136,
estimated)`. An estimate always has `~` before it.

**A figure the runner didn't report isn't shown,** never as zero. A run on Ollama or mistralrs has no tokens line and
no cost; an OpenAI or Anthropic run with no price shows its tokens and no cost (see
[price a model](../stagecraft/runtimes.md#price-a-model-for-an-estimated-cost)); a cache counter the runner couldn't
count is left out of the line. A cost is shown to four decimal places, and one too small for that reads
`under $0.0001`. `--json` gives the summary's `usage` and `cost`, with `kind` `reported` or `estimated`.

## How a run ends

troupe works out the outcome from everything it saw, never from the runner's exit code alone. A run **succeeds**
only when the runner reports an `ok` result, the effect check passes and the runner exits cleanly. Otherwise it has
failed, was cancelled, timed out, crashed or couldn't start, and the error says which and why.

**When the runner reports a failure,** it says why from one list every runner shares: a refused credential, an
account out of quota, a rate limit, the turn limit, the budget, a conversation too long for the model, and so on.
troupe tells you what to do for that reason, such as checking the runtime's credential or raising the budget in the
actor's options, and `troupe logs` shows it on the result's line, as in `error (turn-limit): …`.

**When the runner held back from retrying,** it says so too. A runner that would have retried a lost connection, but
had already carried out a tool call that a retry could carry out again, ends the run instead, and the result's line
says `error (network, not retried: side-effect): …`. troupe's fix then starts with reviewing what the run changed
before you perform the actor again, since that tool call's changes are already in the run's workspace.

**The effect check** is what the run was for, and what it was allowed to do. The actor's `expect` names each file the
run must create or change, and troupe checks them afterwards; `expect: []` says no file has to change. Then troupe
audits every change the run made against the actor's [effects](#effects), whatever its `expect`.

**Every run is audited, whatever its outcome.** Once a run's runner has ended, troupe audits its changes even when
the run failed, timed out, was cancelled or crashed, and records what it found with the run's end. A run that had
already failed keeps the error it failed with; the audit only adds what it found. `troupe status <run>` and
`troupe logs <run>` show it beside the outcome: each change outside the declaration and the effect it needed, or that
every change was declared. So before you accept or discard a failed run's changes, you can see whether it also
changed files it wasn't allowed to. A run whose runner never started has no audit, and if troupe can't read the
workspace to audit it, it says so, and a run that would otherwise have succeeded fails.

## A run's limits

Every actor's run is held to limits: how long it may run, how much it may write, how long its runner has to start
and to stop. Each one has a default you can change, for every actor, for one actor or for one step of a flow.

| Limit | `runs` field | Default | What happens at it | How to change it |
|---|---|---|---|---|
| Run timeout | `timeout` | 1h | The run is cancelled and ends `timed-out` with `run.timeout` | `runs.timeout`, `TROUPE_SETTING_RUN_TIMEOUT`, or `troupe perform --timeout` for one performance |
| Start timeout | `startTimeout` | 30s | A runner that hasn't said it's ready ends `could-not-start` with `runner.start-timeout` | `runs.startTimeout`, `TROUPE_SETTING_RUN_START_TIMEOUT` |
| Silence announcement | `silenceAnnounce` | 30s | A run that has said nothing for this long is announced as quiet, and goes on | `runs.silenceAnnounce`, `TROUPE_SETTING_RUN_SILENCE_ANNOUNCE` |
| Cancel grace | `cancelGrace` | 10s, and never less | A cancelled runner that hasn't exited by then has its processes killed | `runs.cancelGrace`, `TROUPE_SETTING_RUN_CANCEL_GRACE` |
| Transcript | `transcriptMax` | 1GiB | The run is stopped and fails with `run.transcript-too-large` | `runs.transcriptMax`, `TROUPE_SETTING_RUN_TRANSCRIPT_MAX` |
| Standard error | `stderrMax` | 1MiB | What's kept of the runner's standard error stops there; the run goes on | `runs.stderrMax`, `TROUPE_SETTING_RUN_STDERR_MAX` |
| Fail fast on a refused credential | `failFastOnAuthRetry` | `true` | A runner retrying after its credential was refused is cancelled rather than left to retry | `runs.failFastOnAuthRetry`, `TROUPE_SETTING_RUN_FAIL_FAST_ON_AUTH_RETRY` |

`runs` goes on the theatre, on an actor, or on one of a flow's actor steps. A step's run timeout is its own
`timeout` field, such as `timeout: 30m` beside its `performer`, not `runs.timeout`, which a step refuses:

```yaml
# .troupe/actors/coder.yaml
runs:
  timeout: 3h
  transcriptMax: 2GiB
```

**The nearest one wins, limit by limit.** troupe takes each limit from the first of these that sets it: `troupe
perform --timeout` (the run timeout only), the flow's step, the actor, the theatre, then the environment's
`TROUPE_SETTING_RUN_*`, then the default. So an actor that sets only `timeout` still takes the theatre's
`transcriptMax`. The environment is for one machine, such as a slow laptop that needs a longer start timeout
everywhere; anything in config wins over it.

A duration is a number and a unit, such as `90s`, `10m`, `1h30m` or `2d`, longer than zero. A size is a whole number of
`B`, `KiB`, `MiB` or `GiB`, such as `512MiB`; `MB` and `GB` are refused, naming the binary unit, so it's clear which
you mean. `failFastOnAuthRetry` is `true` or `false`. A value that isn't one of these, or a field `runs` doesn't
take, is refused when you set it (`troupe config set actors.coder.runs.timeout=3h`) and, if a hand edit puts it in a
file, when troupe next reads config. It never falls back to the default.

**A run records the limits it ran under.** Its start records every limit, with its value and where it came from: the
config path, the variable or `--timeout`, or the default. When the environment set a limit that config then
overrode, the start records the environment's value too, so an override is never silent. A paused run keeps the
limits its start recorded when it resumes, whatever config says by then, and its timeout counts only the time it
ran. When a run ends at a limit, the error names the limit, where it came from and how to change it.

**[Policy](#policy) can cap them.** A ceiling, such as `TROUPE_POLICY_MAX_RUN_TIMEOUT=2h`, bounds every layer: a
value you set beyond it, anywhere, is refused with `policy.limit-exceeded`, naming where you set it, the value and
the ceiling, before anything runs. It's never quietly lowered. A default beyond it takes the ceiling, and the run
records that policy set it.

**Fixed timings.** Three more timings are fixed, and aren't settable, since none of them stops or fails a run. When making,
filling, capturing or removing a run's worktree is still going after 2s, troupe says so (`workspace.waiting`), and
carries on. `troupe logs --follow` checks every 1s that the run it follows is still going, so it notices a perform
that stopped without recording an end. `troupe init --audition` gives a runner's warm-up, which runs outside any run,
up to 2m; one cut off keeps what it did, and the first run finishes it.

**Fixed in each runner.** A runner's own network and model-load limits, such as how long it waits for a service to
answer and how often it retries, are fixed in the runner for now, and a run that reaches one fails with the runner's
reason. Making them settable per runtime is planned in [#750](https://github.com/troupe-run/troupe/issues/750).

## When the context fills

A model can only hold so much of a conversation at once: its context window. A long task, or a few large file reads
on a small local model, can fill it. By default the run then **fails**, with `error (context-length)` in `troupe logs`.
Nothing the actor was told is lost, and you can split the task or give the actor a larger window.

An actor can opt in to **compaction** instead, with `onContextFull: compact`:

```sh
troupe config set actors.reviewer.onContextFull=compact
```

The run then makes room and carries on, which changes what the model sees:

- **The Claude Code runner** lets Claude Code compact, which replaces the earlier turns with a summary of them. If
  the actor loads Claude Code settings (`settingSources`) whose `env` turns compaction off, that still wins: the run
  then fails with `context-length`.
- **The Anthropic, mistral.rs, Ollama and OpenAI runners** replace old tool results, oldest first, with a short
  note saying what was removed and to call the tool again if it's still needed. They never touch the actor's
  character, its direction, what the model said, or the results it hasn't read yet, and they make no extra model
  call, so compaction costs no tokens.

Each compaction is recorded with the run's events, as a `context` event saying what happened and how much. When
compaction can't make room, the run fails with `context-length` as it would have. The run's start records whether
the run was allowed to compact, and why: the actor's own setting, the `compaction` [policy](#policy), or the default.

## Effects

An actor's **effects** say what its runs may change. Each is a list of patterns, relative to the theatre:

| Effect | Allows | Example |
|---|---|---|
| `write` | Creating and changing files | `actors.tester.effects.write='["out/**"]'` |
| `delete` | Removing files | `actors.tester.effects.delete='["drafts/*"]'` |
| `move` | Moving or renaming files, where both the old path and the new one match | `actors.tester.effects.move='["docs/**"]'` |

- **Patterns** use `*` within one part of a path, `**` as a whole part for any number of parts, and `?` for one
  character. They're never absolute, never use `..`, and never reach `.git/` or `.troupe/`, which no effect allows.
- **With nothing declared, an actor is read-only.** It can read and search anything in its workspace, and change
  nothing.
- **Deleting and moving are declared on their own,** apart from writing, because they're more destructive, and a
  reviewer should see that they were asked for.
- **Every file in `expect` must be inside `write` or `move`,** or troupe refuses the actor, naming the
  `troupe config set` that declares it.
- **Each runner applies the effects as it can,** and its first event says how. troupe's own runners check each tool
  call before carrying it out, and refuse one that needs an effect the actor doesn't declare, telling the model
  which. The Claude Code runner translates them into Claude Code's permission rules, and offers troupe's own tools
  for deleting and moving.
- **After each run, troupe audits what changed** in its workspace, as git sees it: added or changed files need
  `write`, removed ones `delete`, and a moved file `move` for both ends. Files git ignores, `.git` and `.troupe/`
  are left out. A change outside the declaration fails the run, naming each file and the effect it needed; a run
  that had already failed keeps its error, and records the audit beside it. A run in the theatre counts every
  change made there while it ran, by anyone.
- **Every run gets scratch space:** an empty directory in your system's temporary directory, outside the theatre,
  for temporary files, removed when the run ends. Nothing written there needs an effect or reaches the theatre.

**Effects aren't enforcement.** On the local stage, a run's runner is a process on your machine. troupe's tools and
Claude Code's rules limit what the agent does through them, and the audit checks the workspace afterwards, but a
change a run makes *outside* its workspace, such as to a file in your home directory, is neither prevented nor
detected. Only a stage that enforces effects contains a run, and lineage records the local stage's effects as
`unenforced` whatever the actor declares.

**Ctrl-C** cancels the run: troupe asks the runner to stop, gives it a grace period, then stops it and everything it
started. The run is recorded as `cancelled`, and `perform` exits 130.

## A run's state

A run's state isn't recorded: it's worked out from the events each time you read them.

| State | When |
|---|---|
| `ended` | The run's end is recorded |
| `waiting` | No end, and it's paused on its cue: a tool's run until you resume a `wait` or answer an `ask`, or an actor's run whose agent called a pausing tool, until you resume it ([Roles and actors](roles-and-actors.md#actors-today)) |
| `running` | No end yet, and the `troupe perform` running it is still going in this clone |
| `interrupted` | No end, and the `troupe perform` that ran it in this clone stopped without recording one |
| `unfinished-elsewhere` | No end, and it was started in another clone, which this one can't see |

troupe never records anything on behalf of an interrupted run: how it ended would be a guess. Its events and
transcript show how far it got.

A run is in `troupe status` from the moment `troupe perform` records its start, before its worktree is made and
its runner starts. So however `perform` stops, a run's worktree always belongs to a run you can see, and
`troupe discard <run>` removes it, even one that was only partly made. If something fails after the start and
before the runner starts, such as git failing to make the worktree, the run ends `could-not-start` with that error,
and `perform` fails with it.

## Stages

A **stage** is where an actor runs. Before a run starts, the stage admits the actor or refuses it, and a refused
actor isn't run.

The only stage so far is the **local stage**, which runs the actor as a process on your machine, in the theatre. A
process there can write any file and reach any host you can, so troupe can't enforce what the actor may touch. The
local stage therefore refuses every actor unless policy allows it, and every event the run records says its effects
weren't enforced and which setting allowed it.

Neither the effect check nor an actor's [effects](#effects) is enforcement: they limit what an agent does through
troupe's tools and check the workspace afterwards. A stage that can enforce what an actor may touch, in a
container, is planned ([#65](https://github.com/troupe-run/troupe/issues/65)).

## Workspaces

A run works in its own **git worktree** by default: a second checkout of your theatre, made from your latest commit
for that run alone, under `.troupe/local/worktrees/<run>`. Files that match the commit are cloned copy-on-write
where your file system can (APFS on macOS, Btrfs or XFS on Linux, a Dev Drive on Windows), so a run's copy takes
almost no extra disk space. It still takes about as long to make as a checkout, because git reads every file to
check it matches the commit. Changes you haven't committed aren't in it: troupe tells you when there are some.

When the run ends, troupe captures what it changed as a diff and keeps it. A run that succeeded then passes its
[gate](gates-and-decisions.md): its actor's approvers decide whether its work is kept.

- **By default, clean work is kept.** troupe applies the diff to your files, unstaged and all or nothing, removes the
  worktree, and records that it approved it. If you've changed the same lines since, it changes nothing and passes
  the gate to you.
- **When the gate reaches a role** (`director`, or one your approvers name, such as `qa`), the run waits, with its
  worktree in place: `troupe diff <run>` shows the diff, `troupe approve <run>` keeps it as above, and
  `troupe reject <run>` removes the worktree, leaving your files as they were. An actor whose approvers are `["director"]` always waits for you.
- **A run that didn't succeed** reaches no gate: its changes wait, and `troupe accept <run>` keeps them or
  `troupe discard <run>` removes the worktree.

Keeping work leaves the changes uncommitted, like any edit of your own. The next run starts from your latest commit,
so it won't see them: commit after keeping a run's work when the next run should build on it.

Keeping, rejecting or discarding is recorded with who did it and why, and it's final. Changes the run made under
`.troupe/` are never part of the diff, so a run can't write your history or config through its gate.

**A worktree catches mistakes, not intent.** It contains nothing: the actor can still write outside it or reach the
network, which is why [policy](#policy) still has to allow the local stage. And every worktree shares your
theatre's git data. Branches, tags, stashes, config and hooks an actor makes there are your theatre's own at once,
outside the diff, and discarding doesn't undo them. troupe checks them before and after each run, records what
changed, and warns you, a changed hook first, since it runs the next time git uses it. A push can't be seen at all.

An actor with `workspace: theatre` works in your files directly.

## Policy

Policy decides what troupe may do, whoever asks. No command can loosen it.

| Setting | Default | What it allows |
|---|---|---|
| `allow_unenforced_local_stage` | `false` | Running an actor on a stage that can't enforce its declared effects, such as the local stage |
| `allow_mark_merges_resolved` | `true` | Marking a config file troupe rewrote from a conflicted merge resolved in git, when the setting `mark_merges_resolved` asks for it |
| `compaction` | `actors` | Which actors' runs may compact when their engine's context fills: `actors` leaves it to each actor's `onContextFull`, `all` lets every actor that doesn't say `fail` compact, and `none` lets none, refusing an actor that asks |
| `runner_env_allowed` | any name | The variables an actor's runs may [pass through](#what-a-runs-runner-gets): names, or prefixes ending in `*`, separated by commas, ignoring case |
| `runner_env_forbidden` | none | The variables no run may pass through, in the same form. It wins over `runner_env_allowed` |
| `allow_unmasked_runner_env` | `true` | Listing a variable in an actor's or the theatre's `env` with `mask: false`, so its value passes unmasked; `false` refuses such a list with `policy.runner-env-unmasked` |

Policy can also cap [a run's limits](#a-runs-limits), each ceiling in the form its `runs` field takes:

| Setting | What it caps |
|---|---|
| `max_run_timeout` | The run timeout, such as `2h` |
| `max_start_timeout` | The start timeout |
| `max_silence_announce` | How long a run may be quiet before it's announced |
| `max_cancel_grace` | The cancel grace, at least `10s` |
| `max_transcript` | The transcript, such as `2GiB` |
| `max_stderr` | The standard error kept |
| `require_fail_fast_on_auth_retry` | `true` makes every run fail fast on a refused credential, so no actor can turn it off |

Unset, each sets no ceiling.

Until policy has files of its own ([#71](https://github.com/troupe-run/troupe/issues/71)), you set it with an
environment variable, `TROUPE_POLICY_` and the setting's name in capitals:

```sh
export TROUPE_POLICY_ALLOW_UNENFORCED_LOCAL_STAGE=true
```

A flag's value, `allow_unmasked_runner_env`'s included, must be exactly `true` or `false`, `compaction`'s exactly `actors`, `all` or `none`, and the
`runner_env` lists' names or prefixes such as `AWS_*`. Anything
else, such as `yes` or `1`, fails the command with `policy.invalid-value`, and never falls back to the default. Unset
or empty means the default.

## Settings

Settings are your preferences. Policy bounds them: when policy forbids what a setting asks for, troupe acts as if
the setting were off, and says so.

| Setting | Default | What it does |
|---|---|---|
| `mark_merges_resolved` | `false` | When troupe rewrites a config file git left conflicted, it also marks the file resolved in git, as `git add` would, so you only commit the merge ([merges](../stagecraft/hand-edit-config.md#branches)) |
| `runner_env` | none | The variables every actor's runs [pass through](#what-a-runs-runner-gets) when neither the actor nor the theatre lists any: names separated by commas |

Today you set a setting with an environment variable, `TROUPE_SETTING_` and the setting's name in capitals:

```sh
export TROUPE_SETTING_MARK_MERGES_RESOLVED=true
```

As with policy, a flag's value must be exactly `true` or `false`, and `runner_env`'s well-formed names, each once.
Anything else fails the command with `settings.invalid-value`, which shows a malformed name by its place, never what
it holds. Unset or empty means the default.

A run's limits can be set this way too, for one machine: `TROUPE_SETTING_RUN_TIMEOUT=2h` and the others [a run's
limits](#a-runs-limits) lists. Each takes the form its `runs` field does, a malformed one fails every perform with
`settings.invalid-value` naming the variable, and anything config sets wins over it.

## When the house runs runs

Today a run lasts as long as the `troupe perform` that started it. Once the [house](the-house.md) is built, it
supervises runs, so they carry on beyond the terminal that started them.
