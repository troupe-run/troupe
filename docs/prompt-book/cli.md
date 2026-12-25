---
title: CLI
description: Every command and option.
status: written
prerelease: false
---

The command line is a thin client. Every command it offers is a command or query in troupe's core, which the run
server and UIs will also call, so nothing here behaves differently from any other surface.

Pre-alpha. The conventions below apply to every subcommand.

## Commands

Every command but `init` runs in a **theatre**: the nearest directory, from where you are upwards, that holds
`.troupe/`. `troupe init` makes one; without one, every other command fails with `theatre.not-found`.

- **`troupe init`** makes a theatre in the directory you're in, which must be in a git repository and have no theatre in
  it or above it. It writes `.troupe/.gitignore` and `.troupe/.gitattributes`, and without `--audition` records nothing.
  `--audition` also defines working example actors, `lead` and `reviewer`, and a flow, `review`, that runs `lead` then
  `reviewer` and then asks `director` whether to keep the work, recorded as one config change, and prints what to run
  next: commit, allow the local stage, and `troupe perform review` with an example direction. The flow stops once, at
  its `approve` step, and `troupe answer <performance> keep --reason TEXT` lands the work.
  The actors run Claude Code, each with a USD 1 budget and a character in `.troupe/actors/<name>.md`, which you change
  by editing the file. `--runner` gives them another runner: `anthropic`, `claude-code`, `mistralrs`, `ollama`, `openai`
  or `scripted`, which runs offline with no account. A runner that comes as an
  [extra](../opening-night/install.md#runners-that-come-as-extras) and isn't installed is refused with
  `runner.not-installed`, naming the extra. For `mistralrs`, `init` then prepares the runner's engine, so the first run
  starts quickly. The notice `runner.warming-up` says it has started; then `runner.warmed-up` says it's done,
  `runner.warm-up-cut-off` that it took longer than two minutes and the first run will finish it, or
  `runner.warm-up-failed` why the runner can't run here.
- **`troupe perform`** runs one actor, as config defines it, and records the run as the one step of a new
  performance; given a [flow](../the-company/flows.md), it runs its steps one after another as one performance,
  from its `start`, naming each step by its id as it starts (`step review: run …`); a one-actor perform's line names
  no step. Progress goes to standard error, starting with the
  performance's id and then the run's; on success,
  standard output gets `performance <id>: run <id> succeeded`, and when a run fails, standard error gets why, with
  its id. Wherever a command takes a run, its performance's id works too. It exits by its performance's outcome: 0
  when the run succeeded and nothing waits, 4 when the flow paused at a tool step, an agent
  paused its run mid-step with a pausing tool, the flow reached a person's step, or its landing conflicts with your
  files, 130
  cancelled with Ctrl-C, and 1
  otherwise, including a performance that failed though its last run succeeded, which standard output explains.
  Where it stops for a role, it names who holds it: `step confirm (ask): waiting for an answer from qa (held by
  sam)`, or `(nobody holds qa)`; with no people configured, a stop for `director` reads as before. At a person's
  step it says who does it, where to work and how to finish: `step review: waits for a person who holds editor (held
  by sam) to do it`, then the worktree and branch, and the `troupe done` command ([Do a step
  yourself](../stagecraft/do-a-step-yourself.md)). `answer`, `resume` and `done` say the same where they stop, and
  the JSON
  result's `waits` gives the role, its `holders` and whether it's `yours`.
- **`troupe status`** lists every open question first, as
  `01JD6…  review  step confirm asks qa (held by sam): "<headline>"`,
  whether a flow's ask step or an agent mid-step asked it (its JSON names the agent's actor), and every landing that conflicts,
  as `01JD6…  review  waiting for director: the landing conflicts in NOTES.md`, and every person's step waiting to
  be done, as `3f2a9c1e  publish  step review waits for a person who holds editor to do it (held by sam)`, each
  naming who holds its role, or `(nobody holds qa)`. The ones for roles you hold come first, marked `→`
  ([Configure people and roles](../stagecraft/configure-roles.md#see-whats-yours)); `--mine` lists only those, and no
  runs. With no people configured, a person's step is anyone's, so it's yours. Its JSON gives each question, step and
  landing `holders` and `yours`, and `you`, your person's handle. Then come the most
  recent performances, newest first, each line starting with the performance's
  id and then its run's first 8 characters, with its cost when it has one; a flow's line says where it is
  by its step's id (`failed at step test`, or, paused at a tool step, `step morning (wait-until): waiting until
  2026-12-07 09:00` and then `due since 2026-12-07 09:00`, the date left off when it's today, or, its agent paused
  mid-step, `step test: tester called wait: waiting until 14:32`, or, for an actor performed alone, `writer called
  ask: waiting for an answer from director`, or, waiting for a pull request, `step merge (wait-for): waiting for PR
  #12 to merge (open, checked 10:42)`, the last check troupe made, read without asking the source again) with its
  runs under it. A tool step's tool is in brackets only when its id isn't the tool's name: a step `wait` that runs
  `wait` reads `step wait: ...`. A performance an older troupe recorded, before 0.8.0, is marked
  `recorded by an older troupe`, and only `troupe discard` ends one still open. Given a flow's performance, it shows
  every step; given a run, it
  shows that run, with its performance,
  the tokens it used and its cost, what the audit of its changes found beside its outcome, and the notices troupe
  raised while it went. A run that paused mid-step lists each part's transcript and standard error, as
  `part 1 of 2` and on. A cost says whether the service reported it or it's estimated from the runtime's
  price (`~$0.0136, estimated`); a figure the runner didn't report isn't shown.
- **`troupe logs`** shows a run's events and the notices troupe raised while it went, in order, with the tokens and
  cost on the result's line, then its outcome and its audit; a run that paused mid-step shows each pause and resume
  among its events (`paused on wait c7 until 14:32`, then who resumed it), and an agent's question and its answer
  (`paused on ask c3: asked director: "<headline>"`, then `answered drop by ada@example.com, as director, at …:
  <reason>`), what a wait-for's source saw at each check, by its system actor (`github@build-01 saw PR #12 open,
  not merged yet`), and each part's files at the end; `--follow` waits for more until the run ends. Given a
  flow's performance, it shows every step's log in order, each headed by its step, and `--follow` goes on from step
  to step until the flow ends or waits.
- **A run keeps the name its actor ran under.** When the actor has been renamed since (`troupe config mv`, or its
  files moved by hand), `troupe status` shows it as `tester (now qa)`, following every rename to the name it has
  now, and `troupe logs` adds the line `actor: tester (now qa)` after the outcome. `troupe perform tester` after the
  rename is refused, and its fix names `qa`.
- **`troupe diff`** shows what a run in its own worktree changed, as git's binary diff, byte for byte, so you can
  pipe it to `git apply`. Given a flow's performance, it shows the flow's work so far, every step's changes as one
  diff.
- **`troupe approve`** and **`troupe reject`** went in 0.8.0. Each is refused with `cli.removed`, exit 2, sending
  nothing: an approval is a flow's step now, so `troupe answer` answers its question, and `troupe accept` or `troupe
  discard` settles held work ([Approvals and decisions](../the-company/approvals-and-decisions.md)).
- **`troupe accept`** applies the changes of held work to your files, unstaged, all or nothing, then removes its
  worktree: a run that didn't succeed, a flow that stopped part-way, or a landing that conflicted, once it applies.
  If they don't apply cleanly it changes nothing and names the files. Anyone may settle a landing conflict, with no
  `--override`, recorded in the role `director` with whether they hold it.
- **`troupe discard`** removes a worktree run's worktree. It removes files, not git state: branches, tags, stashes,
  config, hooks or pushes the run made stay. A person's step's own branch, `troupe/<performance>/<step>-<visit>`, is
  troupe's, and discarding or landing deletes it with the worktree when that's safe ([What happens to the
  branch](../stagecraft/do-a-step-yourself.md#what-happens-to-the-branch)): `troupe discard` then prints `deleted
  branch troupe/<performance>/<step>-<visit>`, and its JSON result lists each such branch in `branches`, deleted or
  kept.
- **`troupe resume`** carries on a performance that waits on a tool step's cue, or on its agent's mid-step pause,
  and runs the rest of it in the foreground, printing and exiting as `perform` does. Before a wait is due it's
  refused with `performance.not-due`, naming when it's due; `--now --reason TEXT` cuts the wait short and records
  why. A `wait-for` isn't cut short: each resume asks its source once, and carries on only once troupe sees the pull
  request's transition, otherwise it's refused, saying what the source saw. A question isn't resumed but answered,
  unless its time limit has passed, and a person's step isn't resumed but done, unless its deadline has passed: then
  `resume` takes the step's `timeout` exit.
- **`troupe question`** shows the question a performance waits on, whole: what it's about, what an answer is, the
  recommendation, the role it's for and who holds it (`For: qa (the step's with.to); held by sam`), who asked (a
  flow's `ask` step, or an agent mid-step), and how to answer it.
- **`troupe answer`** answers that question, with `--reason`, in the role it's addressed to, and carries the
  performance on as `resume` does: a flow's `ask` step ends and later steps can read the answer, or the agent that
  asked carries on with it. Give the answer as typed (`yes`, `12.5`, `2026-12-12`), as `--choice` labels or
  `--other` text for a choice, or take the recommendation with `--recommended`. An answer that doesn't fit is refused
  with `question.invalid-answer`, naming what's valid, and the question still waits. [Walk a flow through every
  cue](../stagecraft/walk-through-every-cue.md) shows all three.
  Answering for a role you don't hold is refused with `question.not-held` unless you pass `--override` ([Answer for a
  role you don't hold](../stagecraft/configure-roles.md#answer-for-a-role-you-dont-hold)).
- **`troupe done`** finishes a person's step a performance waits at, for a role you hold: `--commit` names the commit
  holding your work, which builds on the step's branch, `--exit` the exit it takes (needed when it has more than one)
  and `--message` what you did. It carries the performance on as `resume` does. Doing a step for a role you don't
  hold is refused with `step.not-held` unless you pass `--override`, and `--rehearse` shows the steps that would run,
  recording nothing ([Do a step yourself](../stagecraft/do-a-step-yourself.md)).
- **A flow that stopped is settled whole.** When a flow's step fails or is cancelled, `troupe accept <performance>`
  keeps the flow's work so far, and `troupe discard <performance>` removes it. Naming one of its runs is refused with
  `performance.settled-whole`, since each step builds on the ones before.
- **`troupe config set`**, **`config unset`** and **`config get`** change and show config. Each change is recorded
  with who made it and why (`--reason`), and troupe writes the files under `.troupe/` from config.
- **`troupe config mv`** renames a whole actor, runtime, flow, role or person, such as `troupe config mv
  actors.tester actors.qa`, as one change. Its files move as they are, a runtime's actors, an actor's flows and a
  role's holders are pointed at its new name in the same change, and changes made to the old name on another branch
  follow it when the branches merge. It's refused for anything but a whole actor, runtime, flow, role or person, a
  name config doesn't hold, a new name config already holds, a built-in runtime's name, and the built-in role
  `director`. If you've already moved the files by hand, it records the rename and writes only what the rename
  changes: a runtime's actors' `runtime` lines, an actor's flows' steps, or a role's holders' `roles` lines.
- **`troupe sync`** records your hand edits to the config files, each as a change by an unknown author, then makes
  every file say what config says. Every command that uses config does it first. `--rehearse` shows what it would
  record and write; `--force` replaces a file troupe can't read as config, keeping a copy.
- **`troupe config drop`** and **`config keep`** answer the notice `config.edit-abandoned`, which says a file you
  edited is back to what it was. `drop` removes the changes that left behind, if nothing has used them yet; `keep`
  keeps them and stops troupe asking. [Undoing an edit](../stagecraft/hand-edit-config.md#undoing-an-edit) says
  when each works.

A run is named by its full id, its performance's, or the first 8 or more characters of either. [Performances and
runs](../the-company/performances-and-runs.md) describes runs, their states and what is recorded.

**`perform` names an actor, and config says the rest:** its runner (`anthropic`, `claude-code`, `mistralrs`,
`ollama`, `openai` or `scripted`), the runner's options, the runtime and model it uses, if its runner takes one, its
effects, its effect check (`expect`: the files a run must create or change, relative to the theatre's root, where
`[]` means no check), its character, its workspace, and what it does when its context is full (`onContextFull`).
`--direction` says what this run is asked to do. [Point actors at a service](../stagecraft/runtimes.md) says how a
runtime is chosen and set.

**`--timeout <duration>` gives every actor run of this performance more, or less, time** (`troupe perform coder
--timeout 3h`), whatever the step's, the actor's or the theatre's `runs.timeout` or `TROUPE_SETTING_RUN_TIMEOUT` says.
A flow carried on by `troupe answer` or `troupe resume` keeps it. It's a duration such as `90s`, `10m`, `1h30m` or
`2d`; anything else is refused with `performance.timeout-refused` before anything is recorded. [Performances and
runs](../the-company/performances-and-runs.md#a-runs-limits) lists every run limit and how to change it.

**`--input <name>=<value>` gives a flow its inputs**, once for each input the flow declares, the name up to the first
`=`. Each value is parsed by its input's type when the perform starts (`troupe perform release --input pr=12`), and a
choice that takes several takes `--input` once for each label. A missing input, one the flow doesn't declare, one
given twice and a value its type refuses are refused with `performance.input-refused` before anything is recorded,
naming the input and its type, never the value. An `--input` with no `=` is refused with `usage.invalid-value`,
naming it by its position (`--input 2`), since it may be a value typed after a space. An actor takes no inputs. A
datetime without an offset, a time and a `today` bound are read in this machine's zone: `TZ` when it's set, which must
then name an IANA zone, otherwise the zone your system is set to, and `environment.zone-unknown` when troupe can't
name it. [Build a flow](../stagecraft/build-a-flow.md#inputs-and-references) shows inputs in use.

**A run works in its own git worktree** by default, made from your latest commit: your files change only when its
work lands, through troupe's landing check, when it applies cleanly, or by `troupe accept` once a conflict is fixed.
`perform` exits 4 when the landing conflicts. An actor with `workspace: theatre` works in your files directly
instead. See [Workspaces](../the-company/performances-and-runs.md#workspaces) and
[Approvals and decisions](../the-company/approvals-and-decisions.md).

**A config value on the command line is typed by its schema.** A string field takes the text as given, a number or
boolean is parsed strictly (`true`, never `yes`), and a list or a group is JSON. `<path>=@<file>` reads a value
from a file: a string field gets the file's text exactly, anything else the file's JSON or YAML.

**A config path is keys joined by dots, and any key can be written in square brackets.** Nothing inside brackets
splits, so a key that holds a dot, such as a model's name, goes in them: `runtimes.openai.prices[gpt-4.1].input`.
Inside brackets, `\]` is a `]` and `\\` is a `\`. A key that holds `=` goes in brackets too, since `config set`
reads the path up to the first `=` outside them. Every config command reads paths this way, and troupe shows them
this way, so a path in its output or in an error can be typed back as it is. Brackets were chosen over quotes or
backslashes because no shell drops them without saying so. In zsh an unquoted `[` starts a pattern and stops the
command with "no matches found", so quote the argument there:

```text
troupe config unset 'runtimes.openai.prices[gpt-4.1]'
```

A backslash outside brackets (`gpt-4\.1`) is refused rather than read, as is an unclosed `[` or an empty key, with
`config.path-malformed` naming where it went wrong and the text up to there, never what follows, which in `config set`
can be the value.

**`--rehearse`** on any command that changes anything runs its checks, shows what it would do, and changes nothing.
It exits 3 when it would change something, 0 when there's nothing to do, and with the refusal's own code when the
command would be refused.
`troupe perform <flow> --rehearse` shows the step the flow starts at (`start: write`), then each step an exit reaches,
by its id, with each of its exits and where it goes (`exits: done → review, failed → ends failed, timeout → ends
timed-out`, `done → land` on a step that ends the flow, or `approve → land, amend → rewrite, reject → discard`), and
each tool step with what it would work out as it starts: an ask's
role and time limit, and a wait-for's time limit, source, repository and credential (never its value), asking no source
([Build a flow](../stagecraft/build-a-flow.md#rehearse-a-flow)).

The local stage runs an actor only when policy allows it (`TROUPE_POLICY_ALLOW_UNENFORCED_LOCAL_STAGE=true`; see
[Policy](../the-company/performances-and-runs.md#policy)).

```text
troupe config set actors.tester.runner=scripted actors.tester.options=@hello.json 'actors.tester.expect=["out/hello.txt"]' 'actors.tester.effects.write=["out/**"]'
troupe perform tester --direction "write the hello file"
troupe logs 1a2b3c4d --follow        # from another terminal, while it runs
troupe status 1a2b3c4d
troupe diff 1a2b3c4d | less
troupe accept 1a2b3c4d --reason "looks right"    # when its landing conflicted, once it applies
```

**Ctrl-C** during `perform` cancels the run, records it as `cancelled`, and exits 130. Pressing it again only says
troupe is already cancelling: the run is stopped within its grace period either way.

**`--json`** on `status`, `logs`, `diff` and `config get` prints the query's result exactly in its protocol shape
([`protocol/schemas/client/`](https://github.com/troupe-run/troupe/tree/main/protocol/schemas/client/)). With
`--follow`, each update is printed on its own line first.

<!-- generated: cli (from troupe.cli.COMMANDS and the global options; regenerate with `uv run scripts/docs_reference.py`) -->
### `troupe init`

Make a theatre here, and with --audition, a working example flow.

```text
troupe init [--audition] [--runner <runner>] [--rehearse]
```

| Argument | Required | What it is |
|---|---|---|
| `--audition` | No | Also define working example actors, lead and reviewer, and a flow, review (Claude Code unless --runner says) |
| `--runner <runner>` | No | The example actors' runner, such as scripted (only with --audition) |
| `--rehearse` | No | Run every check and make nothing: show what would be made |

### `troupe perform`

Run an actor, or a flow's steps in order, and record it as a new performance.

```text
troupe perform <actor> [--direction <direction>] [--timeout <duration>] [--input <name=value>] [--rehearse]
```

| Argument | Required | What it is |
|---|---|---|
| `<actor>` | Yes | An actor's or a flow's name, as config defines it |
| `--direction <direction>` | No | What the actor is asked to do in this run |
| `--timeout <duration>` | No | How long each actor run may go on, such as 3h or 1h30m, whatever config or TROUPE_SETTING_RUN_TIMEOUT says |
| `--input <name=value>` | No | One of a flow's inputs, parsed by its type; once for each input, and once for each label of a choice that takes several. Repeatable |
| `--rehearse` | No | Run every check and start nothing: show what would run |

### `troupe status`

Show the most recent performances, or one run.

```text
troupe status [<run>] [--limit <limit>] [--mine] [--json]
```

| Argument | Required | What it is |
|---|---|---|
| `<run>` | No | A run's id, or its performance's, or at least the first 8 characters of either |
| `--limit <limit>` | No | How many performances to list, newest first |
| `--mine` | No | List only what waits for roles you hold, and no runs |
| `--json` | No | Print the result as JSON |

### `troupe logs`

Show a run's events and notices in order.

```text
troupe logs <run> [--follow] [--json]
```

| Argument | Required | What it is |
|---|---|---|
| `<run>` | Yes | A run's id, or its performance's, or at least the first 8 characters of either |
| `--follow` | No | Wait for new events and notices until the run ends |
| `--json` | No | Print updates and the result as JSON |

### `troupe diff`

Show the changes a worktree run captured.

```text
troupe diff <run> [--json]
```

| Argument | Required | What it is |
|---|---|---|
| `<run>` | Yes | A run's id, or its performance's, or at least the first 8 characters of either |
| `--json` | No | Print the result as JSON |

### `troupe accept`

Apply a worktree run's changes to your files, unstaged, all or nothing.

```text
troupe accept <run> [--reason <reason>] [--rehearse]
```

| Argument | Required | What it is |
|---|---|---|
| `<run>` | Yes | A run's id, or its performance's, or at least the first 8 characters of either |
| `--reason <reason>` | No | Why, recorded in the lineage |
| `--rehearse` | No | Check that the changes apply cleanly and name the files, changing nothing |

### `troupe discard`

Remove a worktree run's worktree, keeping nothing it wrote. It removes files, not git state: branches, tags, stashes, config, hooks or pushes the run made in git stay. A person's step's own branch, troupe/<performance>/<step>-<visit>, is troupe's: it's deleted with the worktree when that's safe.

```text
troupe discard <run> [--reason <reason>] [--rehearse]
```

| Argument | Required | What it is |
|---|---|---|
| `<run>` | Yes | A run's id, or its performance's, or at least the first 8 characters of either |
| `--reason <reason>` | No | Why, recorded in the lineage |
| `--rehearse` | No | Name the worktree that would be removed, and whether a person's step's branch would be deleted or kept, and why, removing nothing |

### `troupe resume`

Carry on a performance paused at a tool step, or by its agent mid-step, once its cue is due, or now with a reason, running the rest of its run and its remaining steps. A question is carried on once its time limit has passed, taking its recommendation or failing the step, as the limit says. A wait-for asks its source once, and carries on only if troupe sees the pull request's transition; otherwise resume is refused, saying what it saw. A person's step is carried on once its deadline has passed, taking its timeout exit; until then only troupe done ends it.

```text
troupe resume <run> [--reason <reason>] [--rehearse] [--now]
```

| Argument | Required | What it is |
|---|---|---|
| `<run>` | Yes | A run's id, or its performance's, or at least the first 8 characters of either |
| `--reason <reason>` | No | Why, recorded in the lineage |
| `--rehearse` | No | Check it may go on, and show the steps that would run, recording nothing |
| `--now` | No | Carry it on before its cue is due, cutting the wait short (needs --reason); a question isn't cut short: answer it, and nor is a wait-for: resume checks it |

### `troupe question`

Show the question a performance asks, whole: what it's about, what an answer is, the recommendation, who it's for, who asked (a flow's ask step, or an agent mid-step) and how to answer it.

```text
troupe question <run> [--json]
```

| Argument | Required | What it is |
|---|---|---|
| `<run>` | Yes | The performance, or one of its runs, by id or unique prefix |
| `--json` | No | Print the result as JSON |

### `troupe answer`

Answer the question a performance asks, with a reason, and carry it on: a flow's ask step ends and the next step is told the answer, or the agent that asked mid-step carries on with it; then its remaining steps run.

```text
troupe answer <run> [<value>] [--choice <label>] [--other <text>] [--recommended] --reason <text> [--rehearse] [--override]
```

| Argument | Required | What it is |
|---|---|---|
| `<run>` | Yes | The performance, or one of its runs, by id or unique prefix |
| `<value>` | No | The answer as typed, such as yes, 12.5 or 2026-12-12 |
| `--choice <label>` | No | An option of a choice, by its label; repeat it for several, when the question allows. Repeatable |
| `--other <text>` | No | Your own answer to a choice, when the question allows it |
| `--recommended` | No | Take the question's recommendation as the answer |
| `--reason <text>` | Yes | Why, recorded with the answer |
| `--rehearse` | No | Check the answer, and show the steps that would run, recording nothing |
| `--override` | No | Answer for the role though you don't hold it: anyone may, and it's recorded as an override |

### `troupe done`

Finish the step a performance waits for you to do, for a role you hold: name the commit holding your work (or none, when the step changed nothing), the exit it takes and what you did; then its remaining steps run.

```text
troupe done <run> [--commit <commit>] [--exit <exit>] --message <text> [--rehearse] [--override]
```

| Argument | Required | What it is |
|---|---|---|
| `<run>` | Yes | The performance, or one of its runs, by id or unique prefix |
| `--commit <commit>` | No | The commit holding the step's work: a commit, or a branch such as the step's own; it must build on the step's branch. Leave it out when the step changed nothing |
| `--exit <exit>` | No | The exit the step takes, one of those troupe status shows; needed when it has more than one |
| `--message <text>` | Yes | What you did, recorded as the reason; it can't be blank |
| `--rehearse` | No | Check it all, the branch included, and show the steps that would run, recording nothing |
| `--override` | No | Do the step though you don't hold its role: anyone may, and it's recorded as an override |

### `troupe config set`

Set config values, as one change.

```text
troupe config set <path=value> [--reason <reason>] [--json] [--rehearse]
```

| Argument | Required | What it is |
|---|---|---|
| `<path=value>` | Yes | A value to set, such as actors.tester.runner=scripted; path=@file reads it from a file. A key that holds a dot goes in brackets: prices[gpt-4.1] |
| `--reason <reason>` | No | Why, recorded with the change |
| `--json` | No | Read every value as JSON, whatever its schema says |
| `--rehearse` | No | Change nothing: show what would be recorded and written |

### `troupe config unset`

Remove config values or groups, as one change.

```text
troupe config unset <path> [--reason <reason>] [--rehearse]
```

| Argument | Required | What it is |
|---|---|---|
| `<path>` | Yes | A value or a group to remove, such as actors.tester. A key that holds a dot goes in brackets: prices[gpt-4.1] |
| `--reason <reason>` | No | Why, recorded with the change |
| `--rehearse` | No | Change nothing: show what would be recorded and written |

### `troupe config mv`

Rename an actor, runtime, flow, role or person, as one change, keeping its history.

```text
troupe config mv <old> <new> [--reason <reason>] [--rehearse]
```

| Argument | Required | What it is |
|---|---|---|
| `<old>` | Yes | The actor, runtime, flow, role or person, such as actors.tester |
| `<new>` | Yes | Its new name, such as actors.qa |
| `--reason <reason>` | No | Why, recorded with the change |
| `--rehearse` | No | Change nothing: show what would be recorded and written |

### `troupe config get`

Show config, or the value or group at a path.

```text
troupe config get [<path>] [--json] [--resolved]
```

| Argument | Required | What it is |
|---|---|---|
| `<path>` | No | A value or group, such as actors.tester. A key that holds a dot goes in brackets: prices[gpt-4.1] |
| `--json` | No | Print the result as JSON |
| `--resolved` | No | Show runtimes as troupe resolves them, from its built-in ones, config and your environment, each value with where it came from |

### `troupe config drop`

Drop an abandoned edit: remove the changes a file going back left behind.

```text
troupe config drop <change> [--rehearse]
```

| Argument | Required | What it is |
|---|---|---|
| `<change>` | Yes | The change id the notice about the abandoned edit names |
| `--rehearse` | No | Change nothing: show what would be dropped |

### `troupe config keep`

Keep an abandoned edit's changes, and stop troupe asking about them.

```text
troupe config keep <change> [--rehearse]
```

| Argument | Required | What it is |
|---|---|---|
| `<change>` | Yes | The change id the notice about the abandoned edit names |
| `--rehearse` | No | Change nothing: show what would be kept |

### `troupe sync`

Record hand edits to the config files, and make every file say what config says.

```text
troupe sync [--force] [--rehearse]
```

| Argument | Required | What it is |
|---|---|---|
| `--force` | No | Replace files troupe can't read as config, keeping a copy of each |
| `--rehearse` | No | Change nothing: show the hand edits it would record and the files it would write |

### Global flags

| Flag | What it does |
|---|---|
| `--version` | Show the version, and the protocol version it carries |
| `-h`, `--help` | Show this help |
<!-- end generated: cli -->

`--version` prints troupe's version and the version of the
[protocol](https://github.com/troupe-run/troupe/tree/main/protocol) it carries, such as
`troupe 0.4.0 (protocol 0.2.1)`. It needs no theatre, identity or daemon. Global flags work anywhere on the line,
before or after the subcommand. Flags can't be abbreviated: `--vers` is an unknown flag, not `--version`.

## Values that start with `-`

A value that starts with `-` (such as `-5` or `-.inf`) has to come after `--`. Without it, troupe can't tell a
value from an option, so it refuses rather than guessing:

```console
$ troupe -5
troupe: `-5` starts with `-`, so it is read as an option, not a value.
  fix: Put `--` before values that start with `-`, for example `-- -5`.
```

## Errors

Every error names the problem and the fix, and the path when one is involved. Errors go to standard error, and
standard output stays empty, so a failing command never prints something that looks like a result.

```console
$ troupe verison
troupe: `verison` is not a troupe command.
  fix: Did you mean `--version`?
```

```console
$ troupe --bogus
troupe: `--bogus` is not a troupe option.
  fix: Run `troupe --help` to see the commands and options. If `--bogus` is a value, put `--` before it.
```

A command's usage errors name the command and point at its own help:

```console
$ troupe perform
troupe: `troupe perform` needs <actor>.
  fix: Run `troupe perform --help` to see its options.
```

Behind the text, each error is structured data with a stable `code` (for example `usage.unknown-command`), the problem,
the fix, and an optional path and details. Its shape is defined once, in
[`protocol/schemas/error.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error.schema.json),
which lists every code with what its details hold, so other surfaces can show the same error in their own words.
[Error codes](error-codes.md) lists every code, what it means and what its details hold, and
[Notice codes](notice-codes.md) lists the notices.

## Exit codes

Every exit code `troupe` can return. When a command fails, standard output is empty and standard error says what
went wrong and how to fix it.

<!-- generated: exit-codes (from troupe.core.exit_codes.ExitCode; regenerate with `uv run scripts/docs_reference.py`) -->
| Code | Name | Meaning |
|---|---|---|
| 0 | `OK` | The command completed. |
| 1 | `FAILURE` | The command could not complete, or the performance it ran or carried on ended without landing its work: `failed`, `timed-out`, `stopped`, or `rejected` at an exit that goes to `discard`. The error, or the performance's last line, says why and what to do. |
| 2 | `USAGE` | The command line was not understood: an unknown command or flag, or a malformed value. |
| 3 | `WOULD_CHANGE` | A rehearsal (`--rehearse`) found that the command would succeed and change something: record a change, write a file, or start a run. A rehearsal with nothing to do exits 0, and one that would be refused exits with the refusal's own code, so CI can tell the three apart. |
| 4 | `WAITING` | The performance waits: its landing conflicts with your files, so its work waits for director (see it with `troupe diff`, then `troupe accept` it once it applies, or `troupe discard` it), or a flow paused at a tool step: a `wait` (carry it on with `troupe resume`) or an `ask` (answer it with `troupe answer`), or an agent paused its run mid-step with a pausing tool (carry it on with `troupe resume`), or a flow reached a person's step (whoever holds its role finishes it with `troupe done`). Its changes aren't in your files yet, so a script that goes on only once the work is kept can tell. |
| 130 | `CANCELLED` | You cancelled the command with Ctrl-C, and it stopped cleanly: `troupe perform` records the run as `cancelled`. 130 is the shell's code for an interrupt (128 + SIGINT), and troupe uses it on every platform. |
<!-- end generated: exit-codes -->
