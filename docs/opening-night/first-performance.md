---
title: Your first performance
description: Running your process once.
status: written
prerelease: true
---

A performance is one run of your process. Your first one runs a small [flow](../the-company/flows.md): two actors,
one after the other, then an [approval](../the-company/approvals-and-decisions.md). `lead` does the work you ask for,
and `reviewer` reviews it, on top of `lead`'s work. Then the flow waits for you once, at its step `approve`, before
anything reaches your files: you look at what they did, and keep it or throw it away. Keep it, and troupe's [landing
check](../the-company/approvals-and-decisions.md#the-landing-check) puts the whole flow's work into your files,
unstaged, so you look at it as you would any change of your own. You see where it is while it runs, and read back who
did what. Performing one actor on its own, and letting the flow land without asking, come after that.

This page runs [Claude Code](https://code.claude.com) on your own code, in a git repository you already have, with a
character you write and a direction you type. You need Claude Code installed and logged in. Without an account, [try
it offline](#try-it-offline-with-no-account) instead.

## Audition a flow

In the directory you want troupe to work in, at the top of your code or anywhere in it:

```sh
troupe init --audition
```

This makes the [theatre](first-theatre.md) and defines two working example actors, `lead` and `reviewer`, and a flow,
`review`, that runs them in turn and then asks you. An actor is config: its runner, the runner's options, and what a run
of it is for. Both actors' runner is `claude-code`, and their options let Claude Code read your files and write them,
with a budget of USD 1 a run. A flow is config too: its steps, by id, the one it starts at, and where each step's exits
go. `review` starts at its step `lead`, performed by the actor `lead`, which goes on to `reviewer`, which goes on to
`approve`. `approve` runs troupe's `ask` tool: it asks the [role](../the-company/roles-and-actors.md#roles) `director`,
built into every theatre, "Keep the flow's work?", and the answer is its exit. Here, you answer it. `keep` goes to
`land`, and `throw-away` to `discard`. troupe writes them to `.troupe/actors/lead.yaml`, `.troupe/actors/reviewer.yaml`
and `.troupe/flows/review.yaml`, so you can read them, and review them as a diff. `troupe init` then prints what to run
next, which is what the rest of this page does.

`troupe init` refuses where there's a theatre already. If you have one, [define your own
actor](#define-your-own-actor) in it instead, and [build a flow](../stagecraft/build-a-flow.md) from your actors.

## Write its character

An actor's **character** is the prompt it runs with: the Claude Code runner adds it to Claude Code's system prompt.
`lead` and `reviewer` each have one to start with, in `.troupe/actors/lead.md` and `.troupe/actors/reviewer.md`.
Open `lead.md` and write your own, such as:

```markdown title=".troupe/actors/lead.md"
You are a technical writer joining this team. Read what's there before you write anything, keep what you write
short and plain, and finish by saying which files you read.
```

That's all: the next troupe command reads your edit back and records it as a change to `lead`'s character. Who
edited a file can't be known, so troupe records the author as unknown rather than guessing. To check it, run:

```sh
troupe config get actors.lead.character
```

It prints your text. See [Hand-edit config safely](../stagecraft/hand-edit-config.md) for what troupe does with
edits to its files.

## Commit

A run works in its own copy of your theatre, made from your latest commit, so commit the theatre:

```sh
git add .troupe
git commit -m 'Add a troupe theatre'
```

## Allow the local stage, once

An actor runs on a [stage](../the-company/performances-and-runs.md#stages). The only stage so far runs it as a
process on your machine, where troupe can't stop it touching files or hosts it shouldn't. So troupe refuses to run
anything there until you say it may, with a policy setting. For now that's an environment variable. Run its line:

```sh
export TROUPE_POLICY_ALLOW_UNENFORCED_LOCAL_STAGE=true
```

Then add the same line to your shell profile, `~/.zshrc` or `~/.bashrc`, once. Every new shell then has it, and it
applies to every theatre you run. On Windows, the line for PowerShell is:

```powershell
$env:TROUPE_POLICY_ALLOW_UNENFORCED_LOCAL_STAGE = "true"
```

and its profile is the file `$PROFILE` names. Each run on the local stage still records that its effects weren't
enforced. When [policy files](https://github.com/troupe-run/troupe/issues/71) arrive, the setting moves to one.

## Perform

Say what this performance is for with `--direction`. This one is an example: type your own.

```sh
troupe perform review --direction "Write NOTES.md: what this code is for, in a few lines"
```

`review` is the flow's name, and troupe takes the rest from config. Add `--rehearse` to see each step as its run
would start, without starting anything.

While it runs, troupe shows its progress on standard error: the
[performance](../the-company/performances-and-runs.md)'s id, then each step by its id as it starts, `step lead`,
with its run's id. Each step's run works in its own git worktree, under
`.troupe/local/worktrees/`, `reviewer`'s on top of `lead`'s work, so your files haven't changed yet: `NOTES.md` is in
a worktree, not beside your files. That's a worktree's whole point: you see what the actors did before any of it is
yours.

When `reviewer` is done, the flow goes on to `approve`, which asks `director` whether to keep the work. troupe writes
the question on standard output, with how to answer it, and exits 4. Exit 4 isn't a failure: both steps succeeded,
and the flow waits for your answer at `approve`. Your files still haven't changed while it waits. A shell or a script
reads any exit but 0 as an error, so check for 4 when you script `troupe perform`. The [exit
codes](../prompt-book/cli.md#exit-codes) list every code.

## Changes the run won't see

A run starts from your latest commit, so it doesn't see what you haven't committed. Your edit to `lead.md` is
committed with `.troupe`, but if you have other changes, troupe tells you, with the notice
`workspace.uncommitted-unseen`, and runs anyway. With one file changed since your last commit, it says:

```text
troupe: 1 path(s) differ from HEAD (3f9c2a1b7d4e), and the run won't see them: it works in its own worktree, made from HEAD. Accepting its changes may conflict with yours.
  fix: Commit or stash your changes first if the run needs them. Otherwise, nothing to do.
```

troupe doesn't commit for you. If the run needs your changes, commit them, or stash them, and perform again.

## See where it is

```sh
troupe status
troupe logs <performance> --follow
```

`troupe status` lists your performances, newest first, each with its runs, and anything waiting for you first of all:
here, the performance waiting at `approve` for an answer from `director`. `troupe logs <performance> --follow` shows
each step's events as troupe records them, and its outcome, and stops when the performance stops running: run it from
another terminal while `troupe perform` is going, or afterwards. Name a performance or a run by its id, or the first 8
characters of it.

## Keep it, or not

```sh
troupe diff <performance>
troupe answer <performance> keep --reason "it reads right"
```

`troupe diff <performance>` shows the flow's work so far, both steps' changes as one diff, before any of it is yours.
`troupe answer` answers `approve`'s question with `keep`, and a reason, which troupe records with who answered. `keep`
goes to `land`: troupe's landing check applies the whole work to your files, all or nothing, unstaged, writes
`performance <id>: run <id> succeeded`, and exits 0. `NOTES.md` is beside your files now: `git status` lists it, and
`git diff` shows any file the flow changed, like a change of your own. To keep it, commit it.

To throw the work away instead, answer `throw-away`: its worktrees are removed, your files are unchanged, and the
performance ends `rejected`. If you've changed the same lines since the run started, `keep` applies nothing: the
landing conflicts, `troupe status` names the files, and the flow waits for `director` again. Settle it with `troupe
accept <performance>` once it applies, or `troupe discard <performance>`.

A worktree catches an actor's mistakes, not its intent: it can still write outside the worktree, and [throwing it away
doesn't undo](../the-company/performances-and-runs.md#workspaces) what it does to git itself.

## Read the lineage

```sh
troupe status <performance>
troupe logs <performance>
```

`troupe status <performance>` shows the performance, `review  completed`, and each of its three steps' runs: who
started it, its runner and stage, whether its changes were declared, the exit it took, and what became of its changes.
`lead`'s went on to `reviewer`, and `reviewer`'s landed, with troupe's landing check recorded as `clean`. `approve`
took the exit `keep`, answered by you as `director`. `troupe logs <performance>` shows the same story as events, in
order, step by step. The landing records its approvals: each exit on the flow's path and who chose it, your `keep` at
`approve` among them, then troupe's landing check, `clean`.

Everything you've seen is recorded in `.troupe/events/`, with who started each run, on which stage, why it was
allowed to run there, and which version of config it used. A run that fails says why in `troupe logs`, such as the
budget it reached, and what it should do next, and a step that fails stops the flow. [Performances and
runs](../the-company/performances-and-runs.md) says what a run records, [Flows](../the-company/flows.md) how a flow
waits and stops, and [Read the lineage](../stagecraft/read-the-lineage.md) how to answer questions from it.

## Perform one actor

A flow's steps are actors, and you can perform any of them alone. One actor alone has no `approve` step, so its work
lands at once, by the landing check, as soon as the run succeeds:

```sh
troupe perform lead --direction "Write TODO.md: three things to look at next"
```

It's one run, of `lead` alone: `TODO.md` is beside your files, unstaged, with no question asked. To undo it, remove
what the run added and restore what it changed: `git clean -f TODO.md` for a new file, `git restore <file>` for one it
changed, or `git stash --include-untracked` to set all of it aside.

## Let it land without asking

When you trust the flow, take its `approve` step out, and its work lands when `reviewer` ends:

```sh
troupe config unset flows.review.steps.approve flows.review.steps.reviewer.next
git add .troupe
git commit -m 'Let review land without asking'
troupe perform review --direction "Write CHANGES.md: what changed lately, in a few lines"
```

With no `next`, `reviewer` is the flow's last step, and its exit `done` goes to `land`. The performance ends
`completed` with its work beside your files, and asks nothing. A landing that conflicts with your changes still waits,
for `director`, as above.

## Try it offline, with no account

The scripted runner plays a script instead of running an agent, and comes with troupe. It needs no
account, costs nothing and works offline, and it's how troupe's own tests run. Try it in a new git repository:

```sh
mkdir troupe-offline
cd troupe-offline
git init
troupe init --audition --runner scripted
git add .troupe
git commit -m 'Add a troupe theatre'
troupe perform review
troupe diff <performance>
troupe answer <performance> keep --reason "it reads right"
```

Allow the local stage first, as above, if this shell doesn't have it. The scripted actors ignore the direction:
`lead` writes `AUDITION.md` in its worktree, and `reviewer` adds a line to it in its own, and troupe checks each did:
each actor's `expect` names the file, and a run that didn't create or change it fails. The flow then waits at
`approve`, and `troupe perform` exits 4. `troupe diff` shows `AUDITION.md`, and once you answer `keep`, the flow lands,
and `AUDITION.md` is beside your files as both steps left it. `troupe status`, `logs` and `perform lead` work as they
do above.

## Try it with a model on your own machine

The Ollama runner runs a model on your own computer through
[Ollama](https://ollama.com). It needs no account and no credential, costs nothing per run, and works offline once
the model is downloaded. You need Ollama 0.12.6 or later, running, and the runner, which comes as the
`troupe-run[ollama]` extra: install it as [Runners that come as extras](install.md#runners-that-come-as-extras)
shows. Try it in a new git repository:

```sh
ollama pull qwen3.5:4b
mkdir troupe-local
cd troupe-local
git init
troupe init --audition --runner ollama
git add .troupe
git commit -m 'Add a troupe theatre'
troupe perform review --direction "Write NOTES.md: what this code is for, in a few lines"
troupe diff <performance>
troupe answer <performance> keep --reason "it reads right"
```

Allow the local stage first, as above, if this shell doesn't have it. The flow runs both actors on the model,
waits at `approve`, and lands once you answer `keep`, as above. The model is about 3.4 GB to download. Each
actor names it (`model`), and the [runtime](../stagecraft/runtimes.md) its runs talk to: `ollama`, troupe's built-in
one for the Ollama on your machine (`http://127.0.0.1:11434`). Point it at an Ollama elsewhere with
`troupe config set runtimes.ollama.endpoint=<url>` for the theatre, or `TROUPE_RUNTIME_OLLAMA_ENDPOINT` for you alone.
The actor's options can give the model a larger context window (`contextLength`, 16384 tokens unless you set it). A
small local model is less reliable at using tools than Claude Code: troupe's effects and audit still decide what a run
may change, and a run that outgrows its context window fails rather than carrying on with its direction cut off,
unless the actor opts in to compaction (`onContextFull: compact`), when troupe removes old tool results to make room
([When the context fills](../the-company/performances-and-runs.md#when-the-context-fills)). The
[Ollama runner's README](https://github.com/troupe-run/troupe/blob/main/plugins/runner-ollama/README.md) lists every
option.

## Try it on OpenAI

The OpenAI runner runs an OpenAI model through its Responses API, with troupe's own tool loop. It comes as an extra, `troupe-run[openai]`, so install that first
([Runners that come as extras](install.md#runners-that-come-as-extras)). It needs an OpenAI API key in
`OPENAI_API_KEY`, and **a run costs money**, on your OpenAI account. troupe never writes the key down: config only
names the variable it's in. Set the key first.
Try it in a new git repository:

```sh
mkdir troupe-openai
cd troupe-openai
git init
troupe init --audition --runner openai
git add .troupe
git commit -m 'Add a troupe theatre'
troupe perform review --direction "Write NOTES.md: what this code is for, in a few lines"
troupe diff <performance>
troupe answer <performance> keep --reason "it reads right"
```

Allow the local stage first, as above, if this shell doesn't have it. The flow waits at `approve`, and lands once you
answer `keep`, as above. Both actors run on the built-in `openai` runtime with a small, cheap model, and a small budget:
a run stops after 10 requests, or once it has used 100,000 tokens, and the flow is two runs. Each response is counted
whole, so a run can end a little over. A run that stops says which option to raise (`maxTurns`, `maxTotalTokens`). When
you define your own actor on it, start with lower limits still, such as `maxTurns` 5 and `maxTotalTokens` 20,000, and
raise them once it behaves. [Point actors at a service](../stagecraft/runtimes.md) says how to use another model,
another key, or another service that serves the Responses API. The [OpenAI runner's
README](https://github.com/troupe-run/troupe/blob/main/plugins/runner-openai/README.md) lists every option.

## Try it on Claude's API

The Anthropic runner runs a Claude model through the Messages API, with troupe's own tool loop. It comes as an extra,
`troupe-run[anthropic]`, so install that first ([Runners that come as extras](install.md#runners-that-come-as-extras)).
It needs a Claude API key in `ANTHROPIC_API_KEY`, and **a run costs money**, on your Claude account. troupe never
writes the key down: config only names the variable it's in. Set the key first. Try it in a new git repository:

```sh
mkdir troupe-anthropic
cd troupe-anthropic
git init
troupe init --audition --runner anthropic
git add .troupe
git commit -m 'Add a troupe theatre'
troupe perform review --direction "Write NOTES.md: what this code is for, in a few lines"
troupe diff <performance>
troupe answer <performance> keep --reason "it reads right"
```

Allow the local stage first, as above, if this shell doesn't have it. The flow waits at `approve`, and lands once you
answer `keep`, as above. Both actors run on the built-in `anthropic` runtime, Claude's API, with Claude's cheapest
model, `claude-haiku-5-5`, and a small budget: a run stops after 10 requests, or once it has used 100,000 tokens, and
the flow is two runs. A run that stops says which option to raise (`maxTurns`, `maxTotalTokens`). The same runner
reaches a local engine that serves the Messages API, such as LM Studio, through a runtime you define: [Point actors at a
service](../stagecraft/runtimes.md) says how. The [Anthropic runner's
README](https://github.com/troupe-run/troupe/blob/main/plugins/runner-anthropic/README.md) lists every option.

## Try it in-process with mistral.rs

The mistralrs runner loads a GGUF model inside its own process with [mistral.rs](https://github.com/EricLBuehler/mistral.rs):
no server, no account, no network once you have the model. It comes as an extra, `troupe-run[mistralrs]`
([Runners that come as extras](install.md#runners-that-come-as-extras)); on a Mac, install it on a uv-managed Python,
as that section says. It never downloads a model: you give it a file, by its absolute path, in
`TROUPE_RUNTIME_MISTRALRS_MODEL`. Use one that can call tools, such as Qwen's own GGUF of Qwen3-0.6B, about 640 MB.
The first two lines download it and point the variable at it.
Try it in a new git repository:

```sh
curl -LO https://huggingface.co/Qwen/Qwen3-0.6B-GGUF/resolve/main/Qwen3-0.6B-Q8_0.gguf
export TROUPE_RUNTIME_MISTRALRS_MODEL="$PWD/Qwen3-0.6B-Q8_0.gguf"
mkdir troupe-mistralrs
cd troupe-mistralrs
git init
troupe init --audition --runner mistralrs
git add .troupe
git commit -m 'Add a troupe theatre'
troupe perform review --direction "Write NOTES.md: what this code is for, in a few lines"
troupe diff <performance>
troupe answer <performance> keep --reason "it reads right"
```

Allow the local stage first, as above, if this shell doesn't have it. The flow waits at `approve`, and lands once you
answer `keep`, as above. Both actors run on the built-in `mistralrs` runtime, which has no endpoint: the model runs in
the runner's own process, on this machine. `troupe init --audition` warms the engine up before the first run, which on a
Mac compiles mistral.rs's GPU code once, in 15 to 20 seconds, and says if this Python can't run the model. A run stops
after 10 requests (`maxTurns`). A small model is less reliable at using tools than Claude Code: troupe's effects and
audit still decide what a run may change. The [mistralrs runner's
README](https://github.com/troupe-run/troupe/blob/main/plugins/runner-mistralrs/README.md) lists every option.

## Define your own actor

`troupe init --audition` is one way to define an actor. `troupe config set` is the other, and works in any theatre.
Write the actor's options, which set its budget and the tools it may use besides editing, and its character:

```json title="claude.json"
{"allowedTools": ["Read", "Glob", "Grep"], "maxBudgetUsd": 1}
```

```markdown title="critic.md"
You are a critic. Read the change you're asked about, say what's wrong with it and why, and change nothing but the
file you're asked to write.
```

Then set all of it in one change, commit, and perform:

```sh
troupe config set actors.critic.runner=claude-code actors.critic.options=@claude.json actors.critic.character=@critic.md 'actors.critic.expect=[]' 'actors.critic.effects.write=["REVIEW.md"]'
git add .troupe
git commit -m 'Add the critic actor'
troupe perform critic --direction "Review the last commit, and write what you found in REVIEW.md"
```

`expect` is what a run is for: the paths it must create or change, or `[]` when no file has to, so any direction can
succeed. `effects` is what a run may change: here, only `REVIEW.md`.

- **What the agent may change is up to its effects.** troupe turns `effects.write` into Claude Code's own permission
  rules, so the critic can write `REVIEW.md` and nothing else. With nothing declared, it may read but not write.
  The run reports each tool it was denied, rather than doing nothing silently, and troupe checks afterwards that
  nothing changed outside what's declared ([Effects](../the-company/performances-and-runs.md#effects)).
- **Every run has a budget:** `maxBudgetUsd`, or USD 5 when it isn't set. Claude Code stops when it's spent.
- **Claude Code doesn't compact the conversation.** Left to itself, Claude Code replaces earlier turns with a
  summary when the conversation fills the model's context, and carries on from it. troupe turns that off, so a run
  never works from a summary without saying so. A run whose conversation grows too long for the model fails instead,
  and `troupe logs` shows `error (context-length)`. Split a long task into smaller directions, or let the actor
  compact with `onContextFull: compact`, and Claude Code compacts again, with each compaction recorded
  ([When the context fills](../the-company/performances-and-runs.md#when-the-context-fills)).
- **Claude Code uses your existing login,** or `CLAUDE_CODE_OAUTH_TOKEN` or `ANTHROPIC_API_KEY` when one is set. It
  doesn't load your Claude Code settings, hooks or MCP servers, or the theatre's, or its `CLAUDE.md`: a run doesn't
  depend on whose machine it's on. The option `settingSources` loads them again.

The [Claude Code runner's README](https://github.com/troupe-run/troupe/blob/main/plugins/runner-claude-code/README.md)
lists every option.
