# Design

## Context

`troupe init --audition` (init-and-audition, #232 and the runner changes since) records one config change defining
`lead` for the chosen runner, with `approvers: [director]`, and prints commit, allow and `troupe perform lead`. Flows
(#124, PR #553) added the config kind `flows.<name>.steps`, each step an `actor` with an optional `direction` and
`approvers`, and `troupe perform <flow>`. Approvers resolve step, then actor, then the default `[troupe, director]`.

A scripted prototype of the target (`lead`, then `reviewer`, set by `troupe config set`) performed as intended on main:
step 1 was approved by troupe, step 2 waited for `director`, perform exited 4, `troupe logs <perf> --follow` returned at
once on the waiting performance, `troupe diff <perf>` showed the flow's whole work, and `troupe approve <perf>` landed
it and completed the performance. Nothing in flows needs to change.

## Goals / Non-Goals

**Goals:** the audition defines a two-step flow on every runner it supports; init's output and the first-run page
perform it; each runner's docs check performs it end to end, stopping at the reviewer's gate and landing on approve.

**Non-Goals:** changing how flows behave; roles beyond `director` (#148); a `reviewer` in a separate audition flag
(the flow is always part of an audition).

## Decisions

**D1. Approvers on the flow's steps, not by dropping the actors'.** Both actors keep `approvers: [director]` (config
spec, "Every audition's actor waits for a person"), so performing either alone still waits, as the page's single-actor
section needs. The flow's `lead` step sets `[troupe, director]`, which lets troupe pass its work on when it applies, and
its `reviewer` step sets `[director]`. `reviewer`'s step value equals its actor's, but is written on the step so the
flow file shows where it stops without reading another file. Alternative: no approvers on `lead`'s actor. Rejected: the
single-actor walkthrough would no longer wait, and "Every audition's actor waits" would have to go.

**D2. `reviewer` copies `lead`'s values, with its own character.** For every runner but scripted, `reviewer` is built
from the same function as `lead` and differs only in `character` (a reviewer's: read what the step before changed, fix
what's wrong, say what it checked). One place per runner keeps the two from drifting; a test compares them. Its
`expect` is `[]`, so a review that changes nothing still succeeds; the flow's last gate is passed with the performance's
diff anyway (flows spec), so the flow still stops for the person.

**D3. The scripted reviewer rewrites `AUDITION.md`.** The scripted runner plays a fixed script, so `reviewer` writes
`AUDITION.md` again with content that adds a reviewed line. Its run modifies the file, its effects and `expect` name
it, and the performance's diff adds it with the reviewer's content. This shows a step building on the one before
without a second file.

**D4. The step direction.** `reviewer`'s step has the direction "Review what the step before changed: fix anything
wrong or unclear, and say what you checked." It doesn't name `AUDITION.md`, because with a real runner the person's own
direction decides what `lead` changes. It's a constant in `troupe.core.audition`.

**D5. The `init` protocol names actors and the flow (BREAKING, pre-1.0).** `InitResult.actor` becomes `actors`
(a list of `InitActor`, in the flow's order) and gains `flow` (`InitFlow`: `name`, and `steps`, each an `actor` and
the `approvers` its gate tries). The steps carry their approvers so a surface can say what each gate does from the
result, rather than assume troupe passes the earlier steps on (deep review of #594, finding 2).
`PerformStep.actor` becomes `name`, what `troupe perform` is given, here `review`. Keeping `actor` and adding fields
beside it would leave a field naming one actor of two. The CLI looks up the runner's values (model, runtime,
`maxTotalTokens`) for its notes from the first actor in `actors`, since both share them.

**D6. Init's text.** It prints "Defined the actors lead and reviewer, with the <runner> runner, and the flow review:
lead, then reviewer.", one character line per character file written, and the perform step
`troupe perform review --direction "<audition DIRECTION>"`. The perform note says what each gate does, from the
result's step approvers: troupe passes on the work of a step whose approvers start with `troupe`, and the work of any
other step waits for the role first named (`you` for `director`), with `troupe diff`, `troupe approve` and
`troupe reject` when any step waits. A one-step flow reads as one run. It ends saying `troupe perform lead` runs lead
alone.

**D7. The page.** Order: audition, character, commit, allow, perform the flow, changes the run won't see, follow it
(`troupe status`, `troupe logs <performance> --follow`), look at the work (`troupe diff <performance>`), answer the gate
(`troupe approve <performance>`, `troupe reject <performance>`), read the lineage (`troupe status <performance>`,
`troupe logs <performance>`), perform one actor (`troupe perform lead`, then dropping the wait), then each runner's
section, then defining your own actor. Each runner section performs `troupe perform review --direction "..."` with
init's printed direction, so it runs as written, and refers to the sections above for diff and approve. The "Define
your own actor" example is renamed `critic`, since `reviewer` now exists in an audition's theatre.

**D8. The docs checks.** Each runner's walkthrough test feeds its stand-in a write at each step (the OpenAI and
Anthropic stand-ins' `write_reply`, the Ollama fake's `tool_call` to Write, the mistralrs engine stand-in's script with
a tool call, and the stand-in `claude`'s `write`), asserts exit 4 at reviewer's gate, then runs the page's
`troupe approve <performance>` and asserts the file is in the theatre. The stand-in `claude` writes the same content at
both steps, so `reviewer`'s run changes nothing and its gate is still passed with the flow's diff, as the flows spec
says. The Claude Code requirement's text is aligned with what the page and its test already do: the character is
written into `lead.md`, not set with `troupe config set`.

## Risks / Trade-offs

- [A real model as `reviewer` may rewrite more than it should] → its effects are `lead`'s (`write: ["**"]`), and the
  person sees the whole flow's diff before anything lands.
- [The first flow costs two runs on paid runners] → each run keeps the audition's small limits; the page says a run
  costs money per run, and the flow is two.
- [Protocol rename breaks a client reading `actor`] → pre-1.0; the only client is the CLI, changed in the same commit.
