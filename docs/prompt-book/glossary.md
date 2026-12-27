---
title: Glossary
description: The words troupe uses, and what each one means.
status: written
prerelease: false
---

| Term | Meaning |
|---|---|
| theatre | A project directory with troupe config |
| role | A job in your process, such as product owner, engineer or reviewer |
| person | Someone who works in the theatre, listed in config by a handle, with the emails that are them and the roles they hold. Only an email identifies a person |
| actor | Whoever holds a role: an agent or a person |
| character | Who an actor is, in its own words: its standing prompt, kept in its config |
| direction | What a run of an actor is asked to do: given when it's performed |
| system | troupe acting by itself, recorded as an actor of kind `system`. A source's checks are recorded by one named for the source and the machine, such as `github@build-01`: what a wait-for saw a pull request do, such as merge, and who did it |
| cast | The actors assigned to a performance |
| performance | One run of your process: every `troupe perform` records one, and each of its steps is a run |
| flow | A map of steps by id, each an actor's, a tool's or a person's for a role, kept in config: performing one runs its steps from its `start`, each going on to the step its `next` names, each actor built on the work before it |
| step | One place in a performance, run as one run, and named by its id: a flow's steps are its map's keys, and an actor performed alone has one step, named for the actor. A step names its performer or its tool, and the step its `done` exit goes on to. A step whose performer is a role only people hold is a person's step: troupe stops at it on a branch of its own, and whoever holds the role finishes it with `troupe done` ([Do a step yourself](../stagecraft/do-a-step-yourself.md)) |
| performer | Who performs a flow's actor step: an actor, by its name in config, or a role, set as the step's `performer`. A role one agent holds runs that agent; a role only people hold, or nobody does while no people are configured, makes it a person's step |
| exit | How a step's run ended, recorded with its end, and the way the flow goes on from it. Every step has troupe's `failed` (it failed, crashed or couldn't start) and `timeout` (its time ran out); a step's own is `done`, or the exits its `next` names, such as `approve` and `amend`, which its agent chooses with the Finish tool, a person with `troupe done`, or an ask's answer chooses. Each goes on to a step or to an end: `land`, `discard` or `stop`. An unrouted `failed` or `timeout` ends the performance `failed` or `timed-out`. A cancelled run takes no exit. An exit may lead back to an earlier step: a loop |
| visit | One run of a step: a step that a loop brings the work back to runs again, as its next visit, numbered from 1 and named from its second, `write (visit 2)`. Every step has a visit limit, `TROUPE_SETTING_STEP_VISITS` (10 by default) or its own lower `visits`; the visit past it doesn't run, and the step that routed there exits `failed`. See [Loop until approved](../stagecraft/loop-until-approved.md) |
| tool | Something a flow's step runs instead of an actor, built into troupe: `wait` waits for a duration, `wait-until` until a time, `ask` asks a role a question, and `wait-for` waits for a pull request to be opened, ready, blocked, merged or closed, asking its source when it starts and on each `troupe resume`. A tool's step changes no files; it passes the work before it on. An agent can call the same tools in its own step, when its actor's tools lists them: its run pauses on the tool's cue, unless it's already due or done, and carries on with the tool's result |
| output | A typed value a step hands on to later steps, by name: a tool's, or one its actor declares and its agent sets with the Output tool. A later tool step's input can name one, `{step: <id>, output: <name>}` |
| step tools | The tools troupe gives an agent besides its file tools, through a runner that offers them: `Steps` reads every earlier step of its performance, and `Output` sets its actor's declared outputs |
| rehearsal | A dry run: any command that changes something, run with --rehearse, checks everything, shows what it would do, and changes nothing |
| audition | What troupe init --audition writes: working example actors and a flow, Claude Code by default, ready to perform or edit. Not a rehearsal, which is a dry run (--rehearse) |
| stage | Where an actor runs: on the host, in a container, or elsewhere |
| runner | What runs an agent for an actor, named in the actor's config, such as claude-code or ollama. Some come with troupe, and others as extras of troupe-run |
| runtime | The service a runner talks to, or for an in-process runner the model file it loads: where it is, which model, and the variable its key is in, never the key itself. troupe has built-in ones, and config can define more |
| engine | What runs the model itself, such as Claude's API, Ollama or mistral.rs. A runtime says how a runner reaches one |
| notes | What a run teaches, fed into the next one |
| gate | Gone in 0.8.0: there's no wait after a run any more. Where work waits for a decision is an approval, a step of the flow, and troupe's own keep is the landing check: see [Approvals and decisions](../the-company/approvals-and-decisions.md) |
| approval | A flow's step whose exits are its outcomes, such as an ask step for director whose choices keep and throw-away route to land and discard. Its performer's choice is recorded as the step's exit, and the landing lists every exit chosen on its path |
| landing check | What troupe does when a flow lands: it applies the whole of the flow's work to your files, unstaged, all or nothing, and records the outcome as its own, clean, or conflict with the files. A conflict waits for director, settled by troupe accept or troupe discard |
| approver | Whoever chooses an approval step's exit: the step's performer, or a person who holds the role an ask step asks. An actor has no approvers: one that sets them is refused, with a fix that says to write a flow whose step approves |
| escalation | An agent asking a question mid-step, to get a decision it can't make itself: an agent whose actor lists the ask tool asks a role, and its run waits for the answer. troupe defines no research steps: an agent's instructions can tell it to research before asking. A flow's ask step asks a question between steps instead |
| question | A cue addressed to a role, carrying a brief: what it's about, what an answer is, and a recommendation. A flow's ask step asks one, or an agent mid-step with the ask tool; troupe question shows it and troupe answer answers it. [Walk a flow through every cue](../stagecraft/walk-through-every-cue.md) shows one asked and answered |
| cue | What lets a waiting performance carry on: the time a wait is due, a question for a role, a pull request transition a wait-for waits on, a person's step waiting for whoever holds its role, or a landing conflict waiting for director. A paused tool step, an agent paused mid-step, or a person's step waits on one. The name is provisional. [Walk a flow through every cue](../stagecraft/walk-through-every-cue.md) stops at each kind |
| waiting | A performance stopped until something answers it: its question (`troupe answer`), its paused tool step's or agent's cue (`troupe resume`), its person's step (`troupe done`, or `troupe resume` once the step's deadline has passed), or a landing that conflicts with your files (`troupe accept` once it applies, or `troupe discard`). troupe perform exits 4 when it leaves one waiting. [Walk a flow through every cue](../stagecraft/walk-through-every-cue.md) shows each way a performance waits |
| lineage | The record of who made each change, who approved it, and when |
| guest | An installable pack that adds to troupe |
| source | A plugin troupe asks whether something has happened outside it, such as a pull request merging. troupe comes with `github`; a wait-for names the one it asks |
| the house | The long-lived local process that runs troupe on your machine |
