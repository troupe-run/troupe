# Changelog

## [0.8.0](https://github.com/troupe-run/troupe/compare/troupe-v0.7.0...troupe-v0.8.0) (2026-12-28)


### ⚠ BREAKING CHANGES

* **runs:** a flow's steps may form cycles; Performance.Started records each step's visits, step.json and perform's started update carry visit, and Run.Exited may carry visitLimit. An open performance whose start records no visit limits is refused with performance.recorded-before; troupe discard settles it.
* **runs:** an actor's `approvers` are refused. Run.GatePassed, Run.CueRaised, Run.ChangesApproved and Run.ChangesRejected are gone, and Run.LandingConflicted is new; Run.ChangesAccepted and Run.ChangesDiscarded carry `role` and `holder` when they settle a landing conflict; Run.Started and Performance.Started record no approvers. An approval is an exit's or troupe's landing entry, with `landing` and no `holder`. The client protocol's approve and reject requests go; a run's changes states are pending, went-on, conflicted, accepted, discarded, none, uncaptured and forked, with a run's `landing` in place of its gate and approvers; status's `cues` are landing conflicts. An init result's flow steps carry their `exits`, and a tool step its `tool`. The gate.* error codes and run.waiting-at-gate go, and cli.removed is new.
* **flows:** an ask or wait-for step's onTimeout is refused: its deadline takes the step's timeout exit, routed with `troupe config set flows.FLOW.steps.STEP.next.timeout TO`, where TO is a step or an end. An unrouted timeout ends the performance timed-out rather than failed. land is a reserved name, so no actor, role, flow or step can take it.
* **flows:** a flow's `steps` is a map by id with `start`, and a step names its actor as `performer`; the list form, and a step's `id`, `actor` and `approvers`, are refused. Run.Started records `step` as an id with `seq` and `came_from`; Run.Exited is new; Performance.Started records `start` and `steps` as a map with `next` and `exits`. The client messages name steps by id (perform-update, perform-result's rehearsal `start`, `exits` and each step's `next`, run, status, question and init results); errors' `details.step` is an id; step.json holds `step`, `seq`, `performer` or `tool`, and `exit`.
* **config:** config holding an actor and a role with one name, or an actor or flow named troupe, discard, stop or director, refuses every config change and perform of that name until one is renamed with troupe config mv, as the error says.
* **protocol:** troupe config set's path=value with no = is usage.invalid-value, exit 2 (was config.invalid, exit 1). perform's --input with no = is usage.invalid-value (was performance.input-refused). config.path-malformed exits 2 (was 1). usage.invalid-value's details.value is optional, absent when the value may hold a secret. A run's worktree directory that can't be deleted is the new error workspace.not-removed, details worktree and reason (was vcs.failed).

### Features

* **config:** actors, roles and flows share one set of names ([c9b9b8e](https://github.com/troupe-run/troupe/commit/c9b9b8e74b7172281efe408f3b91a2b49e7ef232))
* **config:** let people hold the role a step names ([1d44163](https://github.com/troupe-run/troupe/commit/1d441631cb5666398d32f439820db903cd559acf))
* **flows:** a flow is a map of steps, each with a performer and next ([ee73f99](https://github.com/troupe-run/troupe/commit/ee73f99fa2160b24e9b3ad11624e21ca5c16e25a)), refs [#896](https://github.com/troupe-run/troupe/issues/896) [#591](https://github.com/troupe-run/troupe/issues/591)
* **flows:** agents hold roles and do the steps that name them ([9a63aa5](https://github.com/troupe-run/troupe/commit/9a63aa5a93d9750b82d6248aeea1eff33a101404))
* **flows:** route a step's named exits to steps and built-in ends ([67325c4](https://github.com/troupe-run/troupe/commit/67325c4c418a9d5d80169e8cba20fd12c2a414ce)), refs [#897](https://github.com/troupe-run/troupe/issues/897)
* **runs:** let a person do a flow's step and finish it with troupe done ([0c3b268](https://github.com/troupe-run/troupe/commit/0c3b26893b043d50ed29c7f499e90c3c83f89955)), refs [#901](https://github.com/troupe-run/troupe/issues/901)
* **runs:** loop through a step's exits, with a visit limit ([53eddd4](https://github.com/troupe-run/troupe/commit/53eddd46a7b30dd53c7cd52d3c1e3fefb15da123)), refs [#899](https://github.com/troupe-run/troupe/issues/899)
* **runs:** remove gates; troupe's keep is the landing check ([70c7483](https://github.com/troupe-run/troupe/commit/70c7483c45c534dffdfb6ce4a8a57a0c2d865c51))
* **vcs:** make, read and delete a person step's branch ([1e6a808](https://github.com/troupe-run/troupe/commit/1e6a8083bcff711e5e067da70da34242af924857))


### Bug Fixes

* **config:** say a step's role may be one no agent holds ([f026bb3](https://github.com/troupe-run/troupe/commit/f026bb34e8a51e3e1dfa5c7c964da3eb51874da3)), refs [#955](https://github.com/troupe-run/troupe/issues/955)
* **protocol:** name a usage error or a failed delete by its own code ([9d7a394](https://github.com/troupe-run/troupe/commit/9d7a39474fc55441174f5fab31dedf907b92dba1)), refs [#815](https://github.com/troupe-run/troupe/issues/815) [#817](https://github.com/troupe-run/troupe/issues/817) [#890](https://github.com/troupe-run/troupe/issues/890)
* **runners:** count only the runner's wait as its silence ([edeb3f4](https://github.com/troupe-run/troupe/commit/edeb3f4ef1d5f6332fb30c494fe6e32906626d53))

## [0.7.0](https://github.com/troupe-run/troupe/compare/troupe-v0.6.0...troupe-v0.7.0) (2026-12-21)


### ⚠ BREAKING CHANGES

* **lineage:** lineage's human actor may carry person, a closed object {kind: person, handle} or {kind: none}; an agent, system or unknown actor has none. Readers of lineage, and of the client protocol's actors that refer to it, must accept it.
* troupe_plugin_sdk.questions has no ROLES, and problems() and call_problems() take a required roles argument. A run start's ask must carry its roles as its to input's enum, or the SDK refuses it, naming Pausing.tools[n].inputs.to.

### Features

* ask any declared role, telling the agent what each is for ([93e1734](https://github.com/troupe-run/troupe/commit/93e17348cd5278adca0ebaa5ee7284f7f7faf1fc)), closes [#845](https://github.com/troupe-run/troupe/issues/845)
* **config:** declare roles in config, each with a description ([0233d39](https://github.com/troupe-run/troupe/commit/0233d3930bcf33fce0ed1cb46934f33eab3bf133)), closes [#842](https://github.com/troupe-run/troupe/issues/842)
* **config:** list people, the emails that are them and their roles ([d34dee8](https://github.com/troupe-run/troupe/commit/d34dee895bcf37f197135def6fa2a3f6c2a19bd7)), closes [#843](https://github.com/troupe-run/troupe/issues/843)
* **gates:** let approvers name any declared role ([bf64aeb](https://github.com/troupe-run/troupe/commit/bf64aebd774c48c7bb1468c74361394ef0d169a3)), closes [#846](https://github.com/troupe-run/troupe/issues/846)
* **lineage:** name the person a human identity maps to ([0e55340](https://github.com/troupe-run/troupe/commit/0e553405c1e38cf29194ea03dfe4057a929d9984))
* **runs:** answer for a role as its holder, or with --override ([582d832](https://github.com/troupe-run/troupe/commit/582d832ec28e50134bbc748be0d2df1a52cd94b6))
* **status:** name each waiting role's holders, yours first ([f37a22d](https://github.com/troupe-run/troupe/commit/f37a22dd7a27db0cdd95cfe69a2b07fecf823e50))


### Bug Fixes

* **config:** make a rename and a reference to its old name a conflict ([85735e6](https://github.com/troupe-run/troupe/commit/85735e6af61a197ad434ffb28e5b030aba002c40)), closes [#855](https://github.com/troupe-run/troupe/issues/855)

## [0.6.0](https://github.com/troupe-run/troupe/compare/troupe-v0.5.0...troupe-v0.6.0) (2026-12-17)


### ⚠ BREAKING CHANGES

* Python 3.14 is no longer supported. Installing or syncing troupe on it is refused, naming the ">=3.15,<3.16" bound.
* **runs:** Run.Started requires limits for an actor's run, and Run.Ended's and Run.Paused's limits are each {value, source, set_by?, env?} rather than a bare number. Performance.Started may record timeout; perform's request may carry timeout. run.timeout, run.transcript-too-large and runner.start-timeout details require source; run.limit-invalid, performance.timeout-refused and policy.limit-exceeded are new. Runs recorded before this change aren't read.
* **runs:** Run.Started gains passthrough on every actor run; the error catalogue gains the runner-env family, policy.runner-env-forbidden and policy.runner-env-unmasked; the notices gain run.passthrough-unset; a perform rehearsal gains passthrough.
* **protocol:** the runner contract gains the step-tools capability, run/start's outputs and zone, and the result event's outputs; actor config gains outputs; new error codes run.step-tools-unsupported, run.output-missing, run.output-refused and performance.runner-lacks-step-tools; value.schema.json now defines fieldName, which tool/declaration.schema.json refers to.
* **questions:** a recorded question may carry `limit` (its timeout, deadline, onTimeout and their sources). The flow file's ask step takes `timeout` and `onTimeout`, and the theatre's `questions` takes both. Status's open question may carry `until`, `onTimeout` and `overdue`, all three together. A run paused on an answer may end `failed` with no answer, after a `question.timed-out` notice, a new notice code. `performance.asking`'s details may carry `until`.
* **cli:** status's result requires `questions`, the open questions in this home, each naming its performance, run, flow, step, role, headline and when it was asked.
* **runs:** a tool declaration's field is typed (`value`) or shaped (`shape`), and a tool run's recorded inputs and outputs may be shaped values (`{shape, data}`). A run-paused cue may be an answer cue, a tool's run may end `failed`, and a performance's status cue may be a question. Readers of these payloads must accept the new forms.
* **flows:** Performance.Started requires inputs. The perform request gains inputs, a rehearsal gains references beside its tool, and a tool's Run.Ended may be could-not-start with an error. New error
* **tools:** the value types are nine, not eight, and a tool declaration's input `value` may be a list of types. A consumer that reads value records or tool declarations must accept `zone` and lists.
* **runs:** new events Run.Paused and Run.Resumed; Run.Started, Run.Ended, Run.ChangesApproved and Performance.Started gain tool forms and atEnd; run summaries name an actor or a tool, with state waiting; new client method resume and error codes performance.not-due, performance.not-paused and performance.waiting.

### Features

* **cli:** troupe question and troupe answer, questions in status ([cf32bd8](https://github.com/troupe-run/troupe/commit/cf32bd8fe1a339376b47329181d374853c159eeb)), closes [#651](https://github.com/troupe-run/troupe/issues/651)
* **config:** decide config's change commands with a config decider ([548e7e9](https://github.com/troupe-run/troupe/commit/548e7e961364c6998683674cfa82a842e79aad4e))
* **errors:** give every error code a one-line meaning ([39be588](https://github.com/troupe-run/troupe/commit/39be5886168a3743a35e1a6d064a671ae81c5b68)), closes [#747](https://github.com/troupe-run/troupe/issues/747)
* **flows:** flow inputs, step ids and references in a tool's with ([d9aab31](https://github.com/troupe-run/troupe/commit/d9aab31dfbd59222c4a9a856f0f9a2d826968e15)), closes [#649](https://github.com/troupe-run/troupe/issues/649)
* let an agent ask a role a question mid-step ([9c4c5fa](https://github.com/troupe-run/troupe/commit/9c4c5facdf6438a7de95dd1444878d48cec86040)), closes [#654](https://github.com/troupe-run/troupe/issues/654)
* limit a wait-for through the theatre's and an actor's waitFor ([42d38d9](https://github.com/troupe-run/troupe/commit/42d38d982b319d0750a56d2d3c45d9f76f8d13cc)), closes [#657](https://github.com/troupe-run/troupe/issues/657)
* **protocol:** add the signal source contract and its SDK types ([1748b9a](https://github.com/troupe-run/troupe/commit/1748b9a1f097482d5c39a13f9e79f2db5464a5a4)), closes [#656](https://github.com/troupe-run/troupe/issues/656)
* **protocol:** give agents Steps and Output, and actors outputs ([36372c7](https://github.com/troupe-run/troupe/commit/36372c735d408540dec4de1d3961fc36d82d8791))
* **questions:** give a question a time limit, set in config ([bac233f](https://github.com/troupe-run/troupe/commit/bac233fdf429c2dca2932b1487fdb37a88a9e342)), closes [#652](https://github.com/troupe-run/troupe/issues/652)
* **runner-claude-code:** pause on wait and carry the session on ([2260047](https://github.com/troupe-run/troupe/commit/22600471e59d5fc7b890137158f499fcd8bb6854)), closes [#655](https://github.com/troupe-run/troupe/issues/655)
* **runners:** pause an agent's run on a pausing tool mid-step ([9c42f09](https://github.com/troupe-run/troupe/commit/9c42f099bf606f47a1cc4affd4f42919793b61ac))
* **runners:** pause and carry on mid-step in every API runner ([fc6c4b2](https://github.com/troupe-run/troupe/commit/fc6c4b21df6bd83d7194ac334ca806d33bc400b6))
* **runs:** answer a flow's question through the client protocol ([ed2754c](https://github.com/troupe-run/troupe/commit/ed2754cc9d10d9b699f232a40bc97dd6626f8845)), closes [#651](https://github.com/troupe-run/troupe/issues/651)
* **runs:** ask steps pause a flow on a question for a role ([7585380](https://github.com/troupe-run/troupe/commit/7585380e1d894537447feee657996f68e2ff8136)), closes [#651](https://github.com/troupe-run/troupe/issues/651)
* **runs:** carry an agent's paused run on as the same run ([e30090e](https://github.com/troupe-run/troupe/commit/e30090eaa811a44e8c00925972f92fdee26af0df)), closes [#653](https://github.com/troupe-run/troupe/issues/653)
* **runs:** let people set a run's limits, starting with its timeout ([688213d](https://github.com/troupe-run/troupe/commit/688213dca8688e27cc673abf72fa570481f60fc2)), closes [#753](https://github.com/troupe-run/troupe/issues/753)
* **runs:** pass an actor's named variables through to its runner ([e9037c4](https://github.com/troupe-run/troupe/commit/e9037c467525851e04e09fce9c8e3014302d4dc9)), closes [#754](https://github.com/troupe-run/troupe/issues/754)
* **runs:** record an agent's mid-step pause and run it in parts ([3c17e09](https://github.com/troupe-run/troupe/commit/3c17e09ef3fc9a454c33f2722e039d1b0cf129f4)), closes [#653](https://github.com/troupe-run/troupe/issues/653)
* **runs:** rehearse every cue, tool steps included ([3a1781a](https://github.com/troupe-run/troupe/commit/3a1781a3b71d81212f51edc9638b126cc301eddc)), closes [#673](https://github.com/troupe-run/troupe/issues/673)
* **runs:** show an agent's mid-step pause in status and logs ([a46fda3](https://github.com/troupe-run/troupe/commit/a46fda395ba5900b3867d2e18d0270b690300d40))
* **runs:** tool steps, the wait tool, and troupe resume ([dd1d018](https://github.com/troupe-run/troupe/commit/dd1d0188f0c75c2d7cb4d753360cd2b9681d8a9f)), closes [#647](https://github.com/troupe-run/troupe/issues/647)
* **scripts:** run only the changed modules of core's test directories ([8342a93](https://github.com/troupe-run/troupe/commit/8342a93e62b1e46811e5800ac2008221b78b1b06))
* **sdk:** typed values, with their protocol schema ([#646](https://github.com/troupe-run/troupe/issues/646)) ([8e2eafd](https://github.com/troupe-run/troupe/commit/8e2eafd6b5b1f9f7a9f8eb06f31edd53a17e92a0))
* **source-github:** add the GitHub signal source ([9188c52](https://github.com/troupe-run/troupe/commit/9188c5235b720c94f1e2dce520ce364cd0a725df)), closes [#656](https://github.com/troupe-run/troupe/issues/656)
* **sources:** resolve, check and conformance-test signal sources ([d820a2c](https://github.com/troupe-run/troupe/commit/d820a2c38b4dfdeb5e856c7025f3dd555f8c384e)), closes [#656](https://github.com/troupe-run/troupe/issues/656)
* support Python 3.15 only ([358c65b](https://github.com/troupe-run/troupe/commit/358c65b4f39e5503c81303586e5b007f146e37d3))
* **tools:** wait-until, a zone value type and the machine's zone ([aaae4b6](https://github.com/troupe-run/troupe/commit/aaae4b6424d7aa8f4fcfca1e7dfaa4ed1a6d5542))
* wait for a pull request transition with wait-for ([ada4ab3](https://github.com/troupe-run/troupe/commit/ada4ab3e6f856c93f2760351c63021ab7eb188e5)), closes [#657](https://github.com/troupe-run/troupe/issues/657)


### Bug Fixes

* **protocol:** describe what each recorded value holds ([819c47b](https://github.com/troupe-run/troupe/commit/819c47be9d32b886c89548f4d582b81e1e36bf44)), closes [#747](https://github.com/troupe-run/troupe/issues/747)
* **protocol:** drop design references from run event descriptions ([eb5e397](https://github.com/troupe-run/troupe/commit/eb5e39792d8aa6900aae62478eafbdc5b58fe081)), closes [#746](https://github.com/troupe-run/troupe/issues/746)
* **runs:** read a run forked by a merge as forked, not last settle ([9dbab58](https://github.com/troupe-run/troupe/commit/9dbab58c23792fd12e8e333b459ffdf0ed1f624b))
* **runs:** record perform's timeout when a flow starts with a tool ([f7c9605](https://github.com/troupe-run/troupe/commit/f7c96059c408e591c82f529f6ef391727fe9b8b2))
* **store:** never build on an append that failed part-way ([c94ee80](https://github.com/troupe-run/troupe/commit/c94ee809a5023f5fb49ada0e8ee92a6491a82ab7)), closes [#588](https://github.com/troupe-run/troupe/issues/588)
* **values:** read an ask's shaped inputs as given, never None ([dc1bc46](https://github.com/troupe-run/troupe/commit/dc1bc4655671eb4b19b8b323e56b4e3feb787906))

## [0.5.0](https://github.com/troupe-run/troupe/compare/troupe-v0.4.0...troupe-v0.5.0) (2026-12-04)


### ⚠ BREAKING CHANGES

* Python 3.12 and 3.13 are no longer supported. Installing or syncing troupe on them is refused, naming the bound. uv tool install downloads a supported Python.
* **init:** audition a review flow, and perform it on the first run
* **events:** event segments are record format 2; format 1 segments are refused, with no migration. run.recorded-before-performances is gone from the catalogue.
* **runs:** a performance's outcome may be split, with ends, and its state split, with open (run.schema.json's openRun); the error and notice performance.split are new; discard's result may leave out worktree when no worktree was left, and may list every run it settled (discarded), with the worktree removed with each.
* **runs:** approve, reject, accept, discard and diff of a performance are refused outside its home with performance.elsewhere; status's performance summaries gain settle.
* **runs:** approve and reject while a flow is driven, or going on in another clone, are refused with performance.running, and a refusal on a flow names its performance.
* **runs:** status's result requires performances; perform's started update requires steps; logs updates may be a step's start; performance.several-runs is gone from the catalogue; and perform exits 1, not 0, when a run succeeded but its performance failed.
* **runs:** perform's performance-started update requires steps, its started update requires actor, Performance.Started's performed kind may be flow with any number of steps, and a run's changes may be in the new state approved, which the error catalogue's run.changes-settled and gate.no-cue details name; a pending or waiting run's changes may hold sofar, the flow's work so far, instead of diff.
* **cli:** `troupe perform`'s success line on standard output is now `performance ID: run ID succeeded`, and no longer `run ID succeeded`. Its progress on standard error names the performance before the run. A script that reads the run id from the success line should take the id after `run`. Every command that takes a run id (`status`, `logs`, `diff`, `accept`, `discard`, `approve`, `reject`) also takes a performance id, or its first 8 characters, when the performance has one run. Each `troupe status` line starts with the performance id, then the run's first 8 characters.
* **runs:** the protocol's lineage gains `performance`, required on run and performance events and refused on config events. Run.Started gains a required `step`. Two new event topics are added: Performance.Started and Performance.Ended. The client's run summary and perform's `started` update gain `performanceId` and `step`, and perform sends a new `performance-started` update. Runs recorded before this change aren't read, and aren't migrated.

### Features

* **cli:** say perform records a new performance ([3a0c925](https://github.com/troupe-run/troupe/commit/3a0c9256ae87f62398e035d016a63bb1f4d2bcdb))
* **config:** add flows, a config kind of steps that name actors ([bbcc94a](https://github.com/troupe-run/troupe/commit/bbcc94ae80e84fa017238283c702356b36046cec)), closes [#124](https://github.com/troupe-run/troupe/issues/124)
* **events:** chain each performance's events, check records first ([3876e20](https://github.com/troupe-run/troupe/commit/3876e20dc858ccb5f01cd0a3bd6cc2ba83f69def)), closes [#124](https://github.com/troupe-run/troupe/issues/124)
* **init:** audition a review flow, and perform it on the first run ([bf0535a](https://github.com/troupe-run/troupe/commit/bf0535ac0641990b9766bba88aab91ccba7f9464))
* **runs:** answer and settle a performance only in its home ([8227dbd](https://github.com/troupe-run/troupe/commit/8227dbd74a0d269b0772e12a6fe7a1e1c71807d5)), closes [#124](https://github.com/troupe-run/troupe/issues/124)
* **runs:** carry a flow on, settle it whole, and read it back ([1f7e582](https://github.com/troupe-run/troupe/commit/1f7e582ff2452e03a992c3e9ba7d514285920da5)), closes [#124](https://github.com/troupe-run/troupe/issues/124)
* **runs:** decide a performance's commands with the flow decider ([5d1d133](https://github.com/troupe-run/troupe/commit/5d1d133d5c0b70a6ec406902f1ef0a0cb64cd724)), closes [#124](https://github.com/troupe-run/troupe/issues/124)
* **runs:** every perform records a performance, named in lineage ([82cb5f6](https://github.com/troupe-run/troupe/commit/82cb5f648d296ef2b9c2def22660d90db5a54023))
* **runs:** perform a flow's steps in order as one performance ([ba942f8](https://github.com/troupe-run/troupe/commit/ba942f8665b734ef84a9f78c0784a50edae1ec9f)), closes [#124](https://github.com/troupe-run/troupe/issues/124)
* **runs:** read a performance whose history isn't one line as split ([1829403](https://github.com/troupe-run/troupe/commit/182940351f20d676dd95431a511321f67236a244)), closes [#124](https://github.com/troupe-run/troupe/issues/124)
* support Python 3.14 and 3.15, the current release and one before ([ee03749](https://github.com/troupe-run/troupe/commit/ee037496e0d4a45f6ecb4489f2f42c7aa2edcb22)), closes [#593](https://github.com/troupe-run/troupe/issues/593)
* **workspaces:** build a worktree on earlier steps' work ([84978a0](https://github.com/troupe-run/troupe/commit/84978a06617cd377c65535e419eecaf11a536f56)), closes [#124](https://github.com/troupe-run/troupe/issues/124)


### Bug Fixes

* **protocol:** split the error catalogue into one file per family ([4d67c40](https://github.com/troupe-run/troupe/commit/4d67c40895ac258624f8b28ca5f2a18786dde04a))
* **runs:** end a performance left open when its run is settled ([7e10fb7](https://github.com/troupe-run/troupe/commit/7e10fb7e853348a5b931e69c8129faf3ccb01cf0))
* **runs:** fail a performance whose run's changes weren't captured ([dce9faa](https://github.com/troupe-run/troupe/commit/dce9faaf65738a6f999de58d1ee5f84895be950b))
* **runs:** refuse runs from before performances before perform runs ([ebaa2b6](https://github.com/troupe-run/troupe/commit/ebaa2b67436b697ad3e70e1fe3fb14655479b0e4))
* **vcs:** make git's per-call limit a 60 s hang guard ([#613](https://github.com/troupe-run/troupe/issues/613)) ([4a01167](https://github.com/troupe-run/troupe/commit/4a011678280e6df7f542fdc8de3fa20668cfde1b))


### Performance Improvements

* ask git each question once per command ([#604](https://github.com/troupe-run/troupe/issues/604)) ([a0a44ef](https://github.com/troupe-run/troupe/commit/a0a44efbed7eaf6d085edacf250ba9c3e4af3a25))
* **core:** look up installed plugins once per process ([#607](https://github.com/troupe-run/troupe/issues/607)) ([3800911](https://github.com/troupe-run/troupe/commit/38009116eb26c69b4e8c1572e0f72b60b4ed1948))
* **runs:** check for runs from before performances by their starts ([4e77cc2](https://github.com/troupe-run/troupe/commit/4e77cc2898e6fc9f3feb311bdf93e26f0dca53d4))

## [0.4.0](https://github.com/troupe-run/troupe/compare/troupe-v0.3.0...troupe-v0.4.0) (2026-11-27)


### Features

* **config:** give actors approvers, and every audition director ([795a2cb](https://github.com/troupe-run/troupe/commit/795a2cba9d8475da1705e222b20785710a241a7d))
* **lineage:** add the system actor and the approvers' rules ([50f56d8](https://github.com/troupe-run/troupe/commit/50f56d8a2dc82ed077ec5753b21b703e6695b8ea))
* **runs:** gate a worktree run's work, with approve and reject ([5b4a12e](https://github.com/troupe-run/troupe/commit/5b4a12e99fb318f84a4ed3913f7e6f5e0310c1e6))


### Bug Fixes

* **cli:** say a waiting run succeeded and that exit 4 isn't failure ([412d6f2](https://github.com/troupe-run/troupe/commit/412d6f24307014068ac9f387106b825e31596ae6))
* **config:** contest a fallen-back rename's history in every order ([d0ccd1b](https://github.com/troupe-run/troupe/commit/d0ccd1b5821307cadccf1cb09d8ce4daa42e2428)), closes [#532](https://github.com/troupe-run/troupe/issues/532)
* **config:** name the event and line in merge's missing-parent error ([28decdd](https://github.com/troupe-run/troupe/commit/28decdd02232e4fe2169aefd57b4409b571b2405)), closes [#506](https://github.com/troupe-run/troupe/issues/506)

## [0.3.0](https://github.com/troupe-run/troupe/compare/troupe-v0.2.0...troupe-v0.3.0) (2026-11-24)


### ⚠ BREAKING CHANGES

* **config:** troupe sync replaces troupe flush, and the client protocol's flush method and flush-* schemas become sync and sync-*, whose result adds the edits it recorded. There is no alias.

### Features

* **check:** fail a unit test that reaches outside its process ([1847c05](https://github.com/troupe-run/troupe/commit/1847c054abbd0ad917c9f7621114bea2eff886e4)), closes [#507](https://github.com/troupe-run/troupe/issues/507)
* **cli:** show a run's tokens and cost in status and logs ([fd5406e](https://github.com/troupe-run/troupe/commit/fd5406eec06ba57ec494887611d624b287f5df31))
* **cli:** status and logs follow a renamed actor ([505fe47](https://github.com/troupe-run/troupe/commit/505fe470d3ec80aa481a013a52f63c69821942ac))
* **cli:** troupe config mv renames an actor or runtime ([cdf68fb](https://github.com/troupe-run/troupe/commit/cdf68fbc610009e8915e21cfe238680d819c5936))
* **config:** a change on another line follows a rename ([92f7501](https://github.com/troupe-run/troupe/commit/92f750183181abe3efb3eaf0752179e12e8471cd))
* **config:** keep or drop an abandoned hand edit ([46f622a](https://github.com/troupe-run/troupe/commit/46f622a0786424e0bdd820b9898d766bb58d41d0))
* **config:** read a config file's values for the hand-edit sweep ([032c93c](https://github.com/troupe-run/troupe/commit/032c93c153176bc3750879cc28c3842bdfa70c3d)), closes [#119](https://github.com/troupe-run/troupe/issues/119)
* **config:** read files moved by hand as a rename ([8376f53](https://github.com/troupe-run/troupe/commit/8376f53b0f3e2077d653d09796390fb586509b36))
* **config:** sweep hand edits before every command; troupe sync ([86337d7](https://github.com/troupe-run/troupe/commit/86337d7e86ad9337b2c70b875dadf0bab54011dd)), closes [#119](https://github.com/troupe-run/troupe/issues/119)
* **config:** sweep hand edits to the config files into changes ([728d5c5](https://github.com/troupe-run/troupe/commit/728d5c547bf2f836b4649e62a17d13b12d2fee39)), closes [#119](https://github.com/troupe-run/troupe/issues/119)
* **config:** write changes back into a person's config file surgically ([db42f78](https://github.com/troupe-run/troupe/commit/db42f78a23b92dddc894f6fc39a8c680d7643d0b)), closes [#119](https://github.com/troupe-run/troupe/issues/119)
* **protocol:** a config change can rename an actor or runtime ([4afd7b5](https://github.com/troupe-run/troupe/commit/4afd7b580b32402d81368a51636235d629dde2b6))
* **protocol:** a run summary carries its result's usage and cost ([54ce0ab](https://github.com/troupe-run/troupe/commit/54ce0ab0affb9cc0761b91bbaba8fb9f0afd1a46))
* **protocol:** let a runtime name the engine that serves it ([f0b126f](https://github.com/troupe-run/troupe/commit/f0b126f48ead3842b8f88ef34986f839a95c1fd4))
* **runners:** give the env-driven conformance check a runtime ([8fbd55f](https://github.com/troupe-run/troupe/commit/8fbd55fe4d99f376243d554c651693e5fbe7b81d))


### Bug Fixes

* **cli:** count a sweep's hand edits in config set and unset ([c7d99cf](https://github.com/troupe-run/troupe/commit/c7d99cf43590579a0e39fc95812402fde6970cfd)), closes [#119](https://github.com/troupe-run/troupe/issues/119)
* **cli:** specify the run-start guard, and count one change right ([ea7c411](https://github.com/troupe-run/troupe/commit/ea7c411998a19159fc3c53980c4aca4b26508eda))
* **config:** a portable path in a reading test, and review nits ([fe1948c](https://github.com/troupe-run/troupe/commit/fe1948ca196ec73a9db13f764c444d51364fdbc9)), closes [#119](https://github.com/troupe-run/troupe/issues/119)
* **config:** config mv keeps a moved runtime's actors in line ([d21c0f1](https://github.com/troupe-run/troupe/commit/d21c0f1da1e5bb33189ee5178bd3e39d5da99faf))
* **config:** drop only what's safe, and never race a run's start ([ad04b5d](https://github.com/troupe-run/troupe/commit/ad04b5d2673569099ce76bdd0a76884d52cde71c))
* **config:** keep a renamed actor through its own conflicts ([5881c2b](https://github.com/troupe-run/troupe/commit/5881c2b1e175a6aa12b43840c53da47369950473))
* **config:** keep hand-formatted actors in line through config mv ([4e5e261](https://github.com/troupe-run/troupe/commit/4e5e2612be9ce5355dc7fa0c49d85cadce320db1))
* **config:** merge the same in every arrival order ([ea5ebd9](https://github.com/troupe-run/troupe/commit/ea5ebd9f00579b564d5f4f4c625d7ff49f86dfe1))
* **protocol:** make a rename entry its own shape in the schema ([743d4e1](https://github.com/troupe-run/troupe/commit/743d4e1b5bd10702e32ae62ad347b5b75779190c))
* **runs:** show runs when config's stream can't be read ([f761563](https://github.com/troupe-run/troupe/commit/f76156311ffd1f9ef909bf6077714e1afe1f4920))

## [0.2.0](https://github.com/troupe-run/troupe/compare/troupe-v0.1.0...troupe-v0.2.0) (2026-11-19)


### ⚠ BREAKING CHANGES

* **openai:** the OpenAI runner is troupe-run's openai extra, no longer in the base install; install troupe-run[openai] or [all].
* **runner-ollama:** troupe-run no longer installs the Ollama runner by default; install troupe-run[ollama] (or troupe-run[all]).
* **runs:** Run.Started requires on_context_full, so a run started before this no longer reads. There are no theatres to migrate.
* **runner-protocol:** a runner that predates this rejects run/start's new onContextFull field. The contract is version 0, and every runner is in this repository.
* **protocol:** a run that hasn't ended has nothing from its end
* **runner-protocol:** say when a retry wasn't safe
* **protocol:** records and messages that leave out these fields, or hold runner_reported or a start's clones, no longer validate.
* **runner-protocol:** a runner's result with status error must carry a reason from the contract's list, and an ok result must not; troupe refuses either as a protocol violation, and run.error-result's details now require the reason. Every runner that speaks the contract is in this repository and is updated here; there are no recorded theatres to migrate.
* **runner-protocol:** a Run.Ended outcome with a transcript but no transcriptFormat no longer validates, so ends recorded before this change don't read back (pre-1.0: there are no theatres in use). the OpenAI runner's transcript records are the bytes themselves with the contract's kinds, not its own JSON objects with kind request, response, stream, body or dropped, and the request URL is no longer recorded.

### Features

* audit every run's changes against its declared effects ([3f5e31e](https://github.com/troupe-run/troupe/commit/3f5e31e85ef2d2b4f421a75d4fd918cd7ee7ffb4))
* carry declared effects and a scratch directory to runners ([ce62005](https://github.com/troupe-run/troupe/commit/ce6200565f60b7a1b6661f2061aa7994cedb7d86))
* **claude-code:** capture fixtures through the runner's own rules ([2e25dce](https://github.com/troupe-run/troupe/commit/2e25dce0494625c266e59da14c113fb9c888f60d))
* **claude-code:** translate declared effects into permission rules ([7ed5cf1](https://github.com/troupe-run/troupe/commit/7ed5cf1e6ec9596af2fafde03e392a6084546b46))
* **cli:** config commands read and show bracketed paths ([4d0d039](https://github.com/troupe-run/troupe/commit/4d0d0397be7188acd8bf82bea0fc9a8c8c12d15a))
* **cli:** init names the extra an audition's runner comes with ([7083013](https://github.com/troupe-run/troupe/commit/7083013781cf477f1468320815391c46ca3b32cd)), closes [#333](https://github.com/troupe-run/troupe/issues/333)
* **cli:** init's allow step says to add it to the shell profile once ([7956d0b](https://github.com/troupe-run/troupe/commit/7956d0b5ab017892558e275179f26308a1d111a8))
* **cli:** show a run's audit in status and logs ([3b1f305](https://github.com/troupe-run/troupe/commit/3b1f3056b4f41ba4b85dc7a3818aa80427934518))
* **cli:** troupe init, and init --audition for an example actor ([fc34264](https://github.com/troupe-run/troupe/commit/fc342642ac4ec34ef08369688b925cbda3c00fcf))
* **config:** read and show config paths with brackets for any key ([d2e2bd6](https://github.com/troupe-run/troupe/commit/d2e2bd65fee97daeed93afa8eb380766fcbeffcf))
* **config:** refuse an actor whose runner can't use its runtime ([ed15536](https://github.com/troupe-run/troupe/commit/ed1553634db7689202f6bd9bda6467aba1c89a5f))
* **config:** refuse changes only to an actor whose runner is missing ([1308a17](https://github.com/troupe-run/troupe/commit/1308a1752d907cbc1a22d5f329002da05878f23c)), closes [#333](https://github.com/troupe-run/troupe/issues/333)
* **init:** warm a runner's engine before its first run ([23662dc](https://github.com/troupe-run/troupe/commit/23662dc55a76e351ede838b9bdd1772b0d955062))
* **lm-studio:** stop at the context limit, and warn it won't compact ([a45df7b](https://github.com/troupe-run/troupe/commit/a45df7b2516f79aa9c7c11bcc439ebb10c1d6df6))
* **ollama:** a run told to compact stubs old tool results to fit ([30a4a52](https://github.com/troupe-run/troupe/commit/30a4a52cbcff9203574fbeb1531d9317c49887c4))
* **openai:** a run told to compact stubs old outputs after a refusal ([43a2891](https://github.com/troupe-run/troupe/commit/43a28914cff30c7952889317356d09d851cb0047))
* **openai:** send the OpenAI runner's requests through openai ([3a732a3](https://github.com/troupe-run/troupe/commit/3a732a38830a9f934ca0941d9038e62fa689667c)), closes [#331](https://github.com/troupe-run/troupe/issues/331)
* **protocol:** a run that hasn't ended has nothing from its end ([81db7f0](https://github.com/troupe-run/troupe/commit/81db7f054e201428a9fbd649a129022fa7b0eba9)), closes [#313](https://github.com/troupe-run/troupe/issues/313)
* **protocol:** estimate a run's cost from a price troupe resolves ([b809b61](https://github.com/troupe-run/troupe/commit/b809b61b451cd5aeac6154eaa0cd16ab8f5b4ba9))
* **protocol:** refuse a runner that isn't installed, naming its extra ([a81a3fb](https://github.com/troupe-run/troupe/commit/a81a3fb2b9c13478c763cc93ea9995648d9a40d4)), closes [#333](https://github.com/troupe-run/troupe/issues/333)
* **protocol:** require the fields troupe always writes ([1222e08](https://github.com/troupe-run/troupe/commit/1222e08981ebc1c06d978a5f200c5ff670b71726)), closes [#305](https://github.com/troupe-run/troupe/issues/305)
* **runner-anthropic:** add a runner for the Anthropic Messages API ([0d3bd99](https://github.com/troupe-run/troupe/commit/0d3bd995def2ce4d24be238614864170fb109465))
* **runner-lm-studio:** run actors on LM Studio through lmstudio ([117f688](https://github.com/troupe-run/troupe/commit/117f688024e3d7e39f6c8c1e8e896ac4b0337319)), closes [#291](https://github.com/troupe-run/troupe/issues/291)
* **runner-mistralrs:** add the in-process runner's package and engine ([50518ab](https://github.com/troupe-run/troupe/commit/50518abcf64487da09a7a1f0131272e6e454915b))
* **runner-mistralrs:** run the conversation, with tests and docs ([096e135](https://github.com/troupe-run/troupe/commit/096e135cc0c099600146355d63cebab06d6c9daf))
* **runner-ollama:** install the Ollama runner as troupe-run[ollama] ([0760a38](https://github.com/troupe-run/troupe/commit/0760a383bdb64680106cfa4fcb83d476cadbf875))
* **runner-ollama:** take the endpoint and model from the runtime ([ff86f85](https://github.com/troupe-run/troupe/commit/ff86f85add2bbc545f1a47bb25f36595339c99d2)), closes [#289](https://github.com/troupe-run/troupe/issues/289)
* **runner-ollama:** talk to Ollama and check what it requires ([#277](https://github.com/troupe-run/troupe/issues/277)) ([8893bae](https://github.com/troupe-run/troupe/commit/8893baef1b7a6055235fd1a0da79ea59f216d140))
* **runner-openai:** estimate a run's cost from troupe's price ([5307f14](https://github.com/troupe-run/troupe/commit/5307f147e9aeb7e994ad8b7a655408c376edf9f1))
* **runner-openai:** rename to openai, ship it, and give it an audition ([f4cedac](https://github.com/troupe-run/troupe/commit/f4cedac9f3ce3e90af0b397c62a4910be6f3b997))
* **runner-protocol:** a context event for content lost mid-run ([66a0127](https://github.com/troupe-run/troupe/commit/66a012776a1b8aa37ff544397b9d5096b6ef63ce))
* **runner-protocol:** a failed result says why, in a reason ([3dcfe3f](https://github.com/troupe-run/troupe/commit/3dcfe3f344d1621109761bedbe5eda5ed773b5a7)), closes [#296](https://github.com/troupe-run/troupe/issues/296)
* **runner-protocol:** report the model that served a run ([409a5f9](https://github.com/troupe-run/troupe/commit/409a5f9c82361e8134d88816010d98e47419defc)), closes [#295](https://github.com/troupe-run/troupe/issues/295)
* **runner-protocol:** run/start says whether the run may compact ([21851c3](https://github.com/troupe-run/troupe/commit/21851c36e6b9e74a5cf7715325580119fe6b8cf1))
* **runner-protocol:** say when a retry wasn't safe ([0dda581](https://github.com/troupe-run/troupe/commit/0dda58103d34b1aece6cf01c9c8636776dd36168)), closes [#378](https://github.com/troupe-run/troupe/issues/378)
* **runner-protocol:** transcript records can say what kind they are ([a0c3fd4](https://github.com/troupe-run/troupe/commit/a0c3fd4d6b13778e4c47833e2cf2c4f062ada922))
* **runners:** pass coverage.py's subprocess setting to runners, and nothing else ([ed17ccd](https://github.com/troupe-run/troupe/commit/ed17ccd5fd4138acdb0cfedc69b8f55d1d4970e1))
* **runners:** remove the LM Studio runner before 0.2.0 ([26e9b7a](https://github.com/troupe-run/troupe/commit/26e9b7ac949237f3844a45513473525b63169b75))
* **runs:** actors opt in to compaction; policy can allow or forbid it ([27c8f6f](https://github.com/troupe-run/troupe/commit/27c8f6f53ddef172961180fd8f7db8bf2096253a))
* **runs:** audit every started run and record what it found ([ac99c89](https://github.com/troupe-run/troupe/commit/ac99c8938a494fff2f14bfa89dfd708e67427107))
* **runs:** keep the notices a run raises in its history ([2ceae43](https://github.com/troupe-run/troupe/commit/2ceae432c1934a15318e88b6d60832b8a00bca23))
* **runs:** perform runs the Ollama runner by name ([#277](https://github.com/troupe-run/troupe/issues/277)) ([d50be0c](https://github.com/troupe-run/troupe/commit/d50be0c411cf9b1d87510e17ca8f403de6769e79))
* **runs:** record and show a context event like any run event ([76ccf97](https://github.com/troupe-run/troupe/commit/76ccf97d642d765133c3db593eb18392049f506e))
* **runs:** refuse a runtime the environment makes unfit for its runner ([f722217](https://github.com/troupe-run/troupe/commit/f7222172dd2c68925dd8d9d6d8da55e2637fb253))
* **runtimes:** add an in-process runtime with no endpoint ([3e9ecbd](https://github.com/troupe-run/troupe/commit/3e9ecbdd7e34458cccb6b620b02ae68f87bf6411))
* **runtimes:** add the anthropic built-in runtime for Claude's API ([c66fb97](https://github.com/troupe-run/troupe/commit/c66fb97feb5a03e783a7e388a3ada391ca4acbe1))
* **runtimes:** fit a built-in runtime only to the runner it's for ([6e1df8e](https://github.com/troupe-run/troupe/commit/6e1df8e385a45ccd027aafeccfe235b5d96327b5)), closes [#291](https://github.com/troupe-run/troupe/issues/291)
* **runtimes:** judge the lm-studio runner's fit, https included ([4f07f83](https://github.com/troupe-run/troupe/commit/4f07f836c03c1ee890288d3f7d49b8e0d1b5ad70)), closes [#291](https://github.com/troupe-run/troupe/issues/291)
* **runtimes:** name runtimes in config and hand runs their credential ([5e14751](https://github.com/troupe-run/troupe/commit/5e14751ac70c364326dedd44a2e6b8c8186cb05c))
* **runtimes:** point the built-in lm-studio runtime at LM Studio's root ([15b128e](https://github.com/troupe-run/troupe/commit/15b128eec53671d9f2ac69d4fabd3fa82faaf267)), closes [#291](https://github.com/troupe-run/troupe/issues/291)
* **runtimes:** refuse a credential holding whitespace in core ([cac94eb](https://github.com/troupe-run/troupe/commit/cac94ebbed4a886a4aaf4119b16c5e9f9a015df9))
* **scripted:** a tool step that runs calls through the SDK's tools ([949996a](https://github.com/troupe-run/troupe/commit/949996a22aeaa537ab821abebb752af75c74c5d5))
* **vcs:** say whether a directory is in a repository ([09abe93](https://github.com/troupe-run/troupe/commit/09abe93e078ef6635ab10a4e240ca79ddc6a852e))


### Bug Fixes

* act on the review of [#338](https://github.com/troupe-run/troupe/issues/338) ([76457e4](https://github.com/troupe-run/troupe/commit/76457e4de9fa3327d1cf5093e0aa532e85eac35a)), closes [#333](https://github.com/troupe-run/troupe/issues/333)
* **cli:** init says to change the character with config set ([345b712](https://github.com/troupe-run/troupe/commit/345b71241d84aadcabf283c1351d3cdc68298c38))
* **cli:** let config refuse an option on a missing runner with its path ([f40d8b0](https://github.com/troupe-run/troupe/commit/f40d8b086ab84d9c8f86da821670f7257869eeb8)), closes [#333](https://github.com/troupe-run/troupe/issues/333)
* **cli:** name a config set argument with no = by position ([e7addbb](https://github.com/troupe-run/troupe/commit/e7addbb01f0f78b90ab059ac45b8569c38f122e2))
* **cli:** never repeat a value config set can't type ([cf16bd2](https://github.com/troupe-run/troupe/commit/cf16bd270562c5129525a5812d37a288f05ff1c0))
* **config:** cut a malformed path at a bracket it failed in ([fd47af2](https://github.com/troupe-run/troupe/commit/fd47af2e8df512dbf180f765bb8980a43f183db9))
* **config:** judge fit only for runtimes with no problems of their own ([f7ea12c](https://github.com/troupe-run/troupe/commit/f7ea12c4fa0d60e327d071808e5aa350c186eba1))
* **config:** keep an old Ollama actor's endpoint in the move's fix ([903f817](https://github.com/troupe-run/troupe/commit/903f8170ab4929eeb82c9bc498b13abfb21aeb0c))
* **config:** name an uncovered expect path by position ([f6778e5](https://github.com/troupe-run/troupe/commit/f6778e59e55019651847c89bdeed1e15d6b6dc1c))
* **config:** name the closest alternative's failures, not its oneOf ([f3ef084](https://github.com/troupe-run/troupe/commit/f3ef084f2a089319b4e96f4c6b56f4d480d5481f))
* **config:** never name a key set inside a value ([c5dfa80](https://github.com/troupe-run/troupe/commit/c5dfa807f5da9ab4a33292594c87ac831982f8f2))
* **config:** never name a map key set inside a value ([b86c680](https://github.com/troupe-run/troupe/commit/b86c68030eac781003920170e53193e9f76ddc05))
* **config:** never name the keys leading to a null in a value ([e6710ab](https://github.com/troupe-run/troupe/commit/e6710aba13d319f14e4922f2d629db9435753ba5))
* **config:** never repeat a value core refuses for its shape ([b5a95bd](https://github.com/troupe-run/troupe/commit/b5a95bd9155a76acc3953d42501d0800163f5288))
* **config:** offer only runtimes config would accept, check CredentialName ([7627965](https://github.com/troupe-run/troupe/commit/7627965de2c7f68e5ab0a8750dfb163e54083412))
* **config:** price a model whose name holds a dot in brackets ([3a77deb](https://github.com/troupe-run/troupe/commit/3a77deb1891beb00eb7749077de96b5046efbc6c))
* **config:** refuse actors set to a value rather than crash ([8eeddc7](https://github.com/troupe-run/troupe/commit/8eeddc7b4e126b40332d99b3a291e47d94275824)), closes [#333](https://github.com/troupe-run/troupe/issues/333)
* **config:** show _move_fix's paths through shown after the rebase ([9d80c0f](https://github.com/troupe-run/troupe/commit/9d80c0f8a0330fb5f2d59643347dba23162aedc8))
* **config:** show a credential name from the environment by its setter ([7924383](https://github.com/troupe-run/troupe/commit/7924383dd0c43ada4dbdf7a9ac73a0e6797e976a))
* **config:** show a missing runner's path as main now shows paths ([fcaf8e2](https://github.com/troupe-run/troupe/commit/fcaf8e25a8ffb13b78203f7d7dc9df709348f312)), closes [#333](https://github.com/troupe-run/troupe/issues/333)
* **config:** show hand-built config paths in messages through shown ([d41a538](https://github.com/troupe-run/troupe/commit/d41a53843dc22b46e6e9eca0e6f3bb6a6e53c636))
* **config:** write every actor schema field to the actor's file ([527dee6](https://github.com/troupe-run/troupe/commit/527dee62030a6a85dac1d8bc9a7e3afb5ce53c6a))
* **docs:** keep one audition row, and refuse duplicate glossary terms ([3423843](https://github.com/troupe-run/troupe/commit/34238436c1b20f36a10ab203403ec5aba728c015)), closes [#264](https://github.com/troupe-run/troupe/issues/264)
* **docs:** link a changelog only once it exists ([7a941c2](https://github.com/troupe-run/troupe/commit/7a941c2d5a6069777338f01db88523425ff51e3b)), closes [#366](https://github.com/troupe-run/troupe/issues/366)
* **host:** make keys that mask to one a violation around a record ([0622add](https://github.com/troupe-run/troupe/commit/0622add4a08c03b2cac3a5a95437a43e26ccd1fb))
* **host:** parse a runner's line before masking it ([14245f6](https://github.com/troupe-run/troupe/commit/14245f620ae341248e1df7a7f961d6a2dbe992d0))
* **host:** refuse messages masking can't keep whole; act on review ([516de54](https://github.com/troupe-run/troupe/commit/516de548f61ed10210c5eb0e35bfd0bb9c8ee84f))
* **init:** read only the policy flag init needs ([cce6274](https://github.com/troupe-run/troupe/commit/cce6274656dd43b3f336117bafe0a47e65fd488f))
* **masking:** end record masking when a pass changes nothing ([932ee7c](https://github.com/troupe-run/troupe/commit/932ee7cf2e7a8b77e1c77bad7a2d682216fd4deb))
* **masking:** keep a transcript record that is JSON valid JSON ([c8d2d0b](https://github.com/troupe-run/troupe/commit/c8d2d0b1574250096d9288715388df10ae857626)), closes [#438](https://github.com/troupe-run/troupe/issues/438)
* **platform:** give no namespace token for a part that can't be decoded ([cebc21c](https://github.com/troupe-run/troupe/commit/cebc21c2113d7b913e257e5889dcf722ca447483))
* **platform:** wait for a command that has closed its output to exit ([d1493bc](https://github.com/troupe-run/troupe/commit/d1493bc310c0785107f2cf0e8ba8e6a2169a977f))
* **protocol:** say a malformed path's offset can pass its text ([77a0825](https://github.com/troupe-run/troupe/commit/77a08258a830b5daff9abc6fddd0153174ed187e))
* **protocol:** say what the actor schema's $schema holds ([2894f36](https://github.com/troupe-run/troupe/commit/2894f3617b2c061ce2f8be684f14d97404e88f6c))
* **runner-lm-studio:** end a failed reconnect as network, bound the check ([16917cc](https://github.com/troupe-run/troupe/commit/16917cccf3a029ead6037777396bbaab069adc9e)), closes [#291](https://github.com/troupe-run/troupe/issues/291)
* **runner-mistralrs:** act on the review of [#422](https://github.com/troupe-run/troupe/issues/422) ([417a843](https://github.com/troupe-run/troupe/commit/417a843a5849cdc06d41d7533b28a75c828ee113))
* **runner-mistralrs:** check the answer comes before the load ([2f7e3e5](https://github.com/troupe-run/troupe/commit/2f7e3e5e4a71f6170938190a2ab729c106eebec2))
* **runner-openai:** act on an independent review of unread files ([a00c1aa](https://github.com/troupe-run/troupe/commit/a00c1aa509c357ac3a662e92b3cd61a4f181ef22))
* **runner-openai:** act on the split review of the whole PR ([b3f1910](https://github.com/troupe-run/troupe/commit/b3f191015083b66515900bed2018bbdaa15e3428))
* **runner-protocol:** act on the review of the record kinds ([38b8503](https://github.com/troupe-run/troupe/commit/38b8503d3ce1cfbe403c31f7d80d4e9721deec02)), closes [#294](https://github.com/troupe-run/troupe/issues/294)
* **runner-protocol:** act on the slice reviews of record kinds ([87d51d8](https://github.com/troupe-run/troupe/commit/87d51d83149f7547852f81721a84a2e9d627daef)), closes [#294](https://github.com/troupe-run/troupe/issues/294)
* **runner-protocol:** say a retry can name five reasons ([723516f](https://github.com/troupe-run/troupe/commit/723516f2c7fec4bbc7cc881325471e642cb160e5))
* **runner-protocol:** say usage.inputTokens leaves out cache tokens ([f6d80b5](https://github.com/troupe-run/troupe/commit/f6d80b50f51845773243bcf22ebbfadbbc985da5))
* **runners:** refuse a second initialize with already-initialized ([ad1769b](https://github.com/troupe-run/troupe/commit/ad1769bd880fbb996b1fc94fafcfdd7aad89923e))
* **runs:** drop an unpriced cost estimate with a notice, not a crash ([a6fa0d2](https://github.com/troupe-run/troupe/commit/a6fa0d23630513d904aca5b93d55dae97f3edd39))
* **runs:** keep recording when a run event's waiter is cancelled ([82511b4](https://github.com/troupe-run/troupe/commit/82511b4c300c5ab16b850e8ca7203369d72eb89a))
* **runs:** list run.estimate-dropped with the run host's notices ([977cd80](https://github.com/troupe-run/troupe/commit/977cd808432f71acfbd5a9226d261987179d64f3))
* **runs:** read a held lease whose perform has ended as interrupted ([c6c3300](https://github.com/troupe-run/troupe/commit/c6c3300af6b9884b95df99a5e9fe5444f4775118))
* **runs:** store a dropped estimate's oversized result as a message ([0c11825](https://github.com/troupe-run/troupe/commit/0c11825a6208e270882e61821ab2557f0b2a2207))
* **runs:** trust a lease's ended pid only from the reader's namespace ([8737ddb](https://github.com/troupe-run/troupe/commit/8737ddb0edee8186b5a2bfe5663edec701eba8d2))
* **runtimes:** carry the anthropic runner onto endpointless runtimes ([f5c5316](https://github.com/troupe-run/troupe/commit/f5c53163b412294233593527418fdca5a90734c4))
* **runtimes:** count // as a path, as the Ollama runner does ([9be390c](https://github.com/troupe-run/troupe/commit/9be390c3d293df4d64b9a282df9746347a6e6f38))
* **runtimes:** never echo a refused runtime variable's value ([610096d](https://github.com/troupe-run/troupe/commit/610096d9e03d08379a6db6c81e1928f1343beba7))
* **runtimes:** never repeat a credential's variable name from the env ([0cabf18](https://github.com/troupe-run/troupe/commit/0cabf18e98fd6ed23863a983658652a79fbd6bfb))
* **runtimes:** say an env-named credential variable must hold a name ([2fcbafd](https://github.com/troupe-run/troupe/commit/2fcbafda1a871d3176a5abe6f20597bf10eac387))
* **runtimes:** the actor's model beats TROUPE_RUNTIME_&lt;NAME&gt;_MODEL ([782d068](https://github.com/troupe-run/troupe/commit/782d068afe831a98ea6348e54d9a1b06023a76ec))
* **sdk:** never repeat an endpoint refused in run/start ([8619164](https://github.com/troupe-run/troupe/commit/8619164f89eaccaa594c0e9ada5b3eded280ebda))
* **sdk:** refuse a credential a request header can't carry ([b691e3f](https://github.com/troupe-run/troupe/commit/b691e3fe59177461d02de09fed6fff85329b81d9))
* **store:** never reuse a notification id across an order rebuild ([24e817d](https://github.com/troupe-run/troupe/commit/24e817d5e19cf53fa08793b6c2b1f87dade2f3e8)), closes [#454](https://github.com/troupe-run/troupe/issues/454)
* **store:** read the order log as it is now before numbering events ([5292580](https://github.com/troupe-run/troupe/commit/52925800bf2db990755136a714c78d80c37da9d6))
* **test:** leave git lock files out of a copied theatre ([7deebc0](https://github.com/troupe-run/troupe/commit/7deebc058a909247af937697b66a3ece57501108))
* **test:** make the theatre template directory only when one is built ([8f45cd4](https://github.com/troupe-run/troupe/commit/8f45cd4278f05cd9eb3dc3587590431c0a5ad117))
* **vcs:** name an unborn branch as git will once it's born ([f60d21d](https://github.com/troupe-run/troupe/commit/f60d21db6c4946bf32729219abc576f65dbc3e4b)), closes [#388](https://github.com/troupe-run/troupe/issues/388)


### Performance Improvements

* **cli:** load only what each command needs ([#383](https://github.com/troupe-run/troupe/issues/383)) ([44fb4ca](https://github.com/troupe-run/troupe/commit/44fb4ca99d6756864ae815445350df1544b1f2e4))
* **core:** read runs and config without YAML or schemas ([#383](https://github.com/troupe-run/troupe/issues/383)) ([dc2cf56](https://github.com/troupe-run/troupe/commit/dc2cf56a1a965a9a4d43863c1c6b44e18d460231))
* **masking:** mask large strings a window at a time ([fa11ff4](https://github.com/troupe-run/troupe/commit/fa11ff463b8293919a7f667c9d79554fd0a19067))
* **masking:** replace every span across values in one pass ([cd12fdd](https://github.com/troupe-run/troupe/commit/cd12fdd7b00e21e814da1744535fd5d89b5391e5))
* **platform:** return from run_to_completion when the command ends ([2a7e15a](https://github.com/troupe-run/troupe/commit/2a7e15a4ed2fc737c0211847fda1993480791850))

## 0.1.0 (2026-11-01)


### ⚠ BREAKING CHANGES

* **events:** segments written before this change have no "protocol" in their header and are refused as malformed records.
* **perform:** troupe perform's --runner, --runner-options, --expect and --no-effect-check are removed, with no overrides, and --instructions is now --direction. perform --rehearse shows what would run and exits 3. Run.Started's payload drops instructions and options.
* **runs:** segments, run events and client messages no longer carry nulls, and readers refuse them; there are no theatres to migrate.
* **lineage:** lineage written before this omits nothing and won't validate; there are no theatres to migrate.
* **cli:** usage.invalid and usage.unknown-flag details now carry the command (null before one is chosen). Nothing outside this repo reads them.
* **runners:** the runner contract is version 0, the draft
* **protocol:** error and notice detail keys that were snake_case are now camelCase (exitCode, limitBytes, waitedSeconds and the rest), and events.unknown-format's format detail is JSON text. Nothing outside this repository reads them.
* **runner-protocol:** a run event carrying native is a protocol violation. Only this repository's scripted runner and fixtures used it.

### Features

* **cli:** --rehearse on config set, config unset and flush, exiting 3 when it would change something ([#60](https://github.com/troupe-run/troupe/issues/60)) ([c726dce](https://github.com/troupe-run/troupe/commit/c726dce67bdb4a0b49f68ba6414f3e68e77627cf))
* **cli:** a structured code for each usage shape, naming the command ([c0161a5](https://github.com/troupe-run/troupe/commit/c0161a5246f98ce535723b34007bc27615fd2032)), closes [#53](https://github.com/troupe-run/troupe/issues/53)
* **cli:** add --version, flags anywhere, the -- rule and structured errors ([74cbf20](https://github.com/troupe-run/troupe/commit/74cbf20e801c087bd17e9e0d5038a6a34e182190))
* **cli:** add troupe perform, status and logs ([b691f98](https://github.com/troupe-run/troupe/commit/b691f984dcc39d632293f5c768dbc5c7a2ec36ff))
* **client:** define perform, status and logs as client protocol messages, and one dispatcher ([3063cb5](https://github.com/troupe-run/troupe/commit/3063cb52e50ea9fdfb7d1435263c4419b1fcc2ae))
* **cli:** troupe config set, unset and get, and troupe flush ([#60](https://github.com/troupe-run/troupe/issues/60)) ([5741671](https://github.com/troupe-run/troupe/commit/5741671364541c3b4825f7ab668162786d540904))
* **config:** an actor's workspace, worktree by default or theatre to run in place ([#51](https://github.com/troupe-run/troupe/issues/51)) ([fdf718c](https://github.com/troupe-run/troupe/commit/fdf718c26e3ffab8cec6571ebd81f11691b6dcba))
* **config:** build a command's change from its values, and check config before recording it ([#60](https://github.com/troupe-run/troupe/issues/60)) ([b53ce3a](https://github.com/troupe-run/troupe/commit/b53ce3a800a0e48892b4c147012d08428a46c39a))
* **config:** mark a rewritten conflicted config file resolved ([2684390](https://github.com/troupe-run/troupe/commit/2684390f1dc17ee9c54abe869ed9a98f4877e41a))
* **config:** project config to files under .troupe/, replacing only the files troupe wrote ([#60](https://github.com/troupe-run/troupe/issues/60)) ([e2ac5c1](https://github.com/troupe-run/troupe/commit/e2ac5c1693bcac370fa7e5d0c6560f70456f5fa2))
* **config:** rewrite a config file git merged from troupe's versions ([#141](https://github.com/troupe-run/troupe/issues/141)) ([a16b65e](https://github.com/troupe-run/troupe/commit/a16b65e9fe772db63e4f3b7bbbbdade823840fc7))
* **config:** the actor and Config.Changed schemas, with pydantic models generated from them ([#60](https://github.com/troupe-run/troupe/issues/60)) ([a33468d](https://github.com/troupe-run/troupe/commit/a33468d6074c46ddf173c601b7b282922cbd6c35))
* **config:** work out config across branches by each line's net change, and settle with the next write ([#60](https://github.com/troupe-run/troupe/issues/60)) ([c207cb2](https://github.com/troupe-run/troupe/commit/c207cb2de1bf52cd868876d9eaefd29b863bff82))
* **core:** add a conformance suite any runner can be checked against ([2022a60](https://github.com/troupe-run/troupe/commit/2022a60b9183f244322885c42beefbf07cf0debf))
* **core:** add a content-addressed artifact store ([3ff0ff4](https://github.com/troupe-run/troupe/commit/3ff0ff4bcf8233f1243f2017734ad2f1486f6c3a))
* **core:** add runner limits, error codes and protocol types ([a63228d](https://github.com/troupe-run/troupe/commit/a63228d4549b2d5f9d1aaf7cb682fec4c1d6976c))
* **core:** derive run outcomes, check effects, and read JSON strictly ([610b5b5](https://github.com/troupe-run/troupe/commit/610b5b51ffeb0c544e9eb4c9040904e05bd04088))
* **core:** find the theatre from the working directory, and name runners from an interim table ([5974bc8](https://github.com/troupe-run/troupe/commit/5974bc89f72956288af5c745b919636165af947e))
* **core:** read policy through one seam, with an interim environment source ([1eeed3f](https://github.com/troupe-run/troupe/commit/1eeed3f04e3dc5c3f4e994d64a3e4620f3f4e397))
* **core:** run actors through a supervised runner ([0cfea69](https://github.com/troupe-run/troupe/commit/0cfea69e940d09e5246ca1b705334b1a35d7d607))
* **docs:** generate the CLI, exit-code, event and config reference from their sources ([5870168](https://github.com/troupe-run/troupe/commit/587016883052236b5a99514a1fcee265e373b2b5)), closes [#123](https://github.com/troupe-run/troupe/issues/123)
* **event-store:** give each event troupe records a payload schema by topic ([12b1275](https://github.com/troupe-run/troupe/commit/12b1275fc20b17daec38c204c9b874abb6760039))
* **events:** detect forked streams and settle them with an event that names every head ([b33eb25](https://github.com/troupe-run/troupe/commit/b33eb25f5e426e62cc87fc77f5be3fae0df61dc9))
* **events:** let an aggregate read a forked stream whole and settle it with its next change ([#60](https://github.com/troupe-run/troupe/issues/60)) ([6a5696f](https://github.com/troupe-run/troupe/commit/6a5696f17a6f607c0f9584ecd245686487a59744))
* **events:** name the protocol that wrote a segment in its header, and report it in --version ([#140](https://github.com/troupe-run/troupe/issues/140)) ([ddf0c0b](https://github.com/troupe-run/troupe/commit/ddf0c0bba65fe5ba80e5a1bdac1c30d83b1a6af9))
* **events:** record every event with lineage, correlation and cause ([3bcfe5c](https://github.com/troupe-run/troupe/commit/3bcfe5c2d7b0f7eef8d5b984c609892254868e11))
* **events:** record the stage and whether effects were enforced in lineage ([0bbcdde](https://github.com/troupe-run/troupe/commit/0bbcdde064afa6e354714a556ece5b6fb30994c0))
* **events:** subscriptions deliver other writers' events as they're recorded ([f8f9416](https://github.com/troupe-run/troupe/commit/f8f9416b65cb0ccb19a39689572921a00d5f6b68))
* **identity:** resolve who is acting through an ordered chain of sources ([c6ab0fb](https://github.com/troupe-run/troupe/commit/c6ab0fbc358309316a522e3e4bddbac6cb8722f3))
* **lineage:** leave absent lineage fields out instead of null ([0f3e59c](https://github.com/troupe-run/troupe/commit/0f3e59c42b413a49c6beadec6459c8c46efd60e5)), closes [#76](https://github.com/troupe-run/troupe/issues/76)
* **perform:** take the actor's runner, options, effect check and character from config ([#60](https://github.com/troupe-run/troupe/issues/60)) ([514c788](https://github.com/troupe-run/troupe/commit/514c78811cf42f00e491403c114e56139ce685eb))
* **platform:** add atomic replace, lock-file locks and friendly paths ([8d48325](https://github.com/troupe-run/troupe/commit/8d48325bf3cf2bf8698d35f908be92bbef3572cf))
* **platform:** build child environments from declared policies ([ceb444f](https://github.com/troupe-run/troupe/commit/ceb444fbcf1abd7a10ed4572f32f0bcd91a8bea9))
* **platform:** catch Ctrl-C through one hook on every OS ([8edaa79](https://github.com/troupe-run/troupe/commit/8edaa79804e40c01b1171f25e6b56b59cde8d634))
* **platform:** clone a file copy-on-write, falling back to a plain copy ([#51](https://github.com/troupe-run/troupe/issues/51)) ([4dc3edf](https://github.com/troupe-run/troupe/commit/4dc3edf6fee28f364541616b5edc6b109d0e076b))
* **platform:** decide whether a process has ended from one table per platform ([6a91e57](https://github.com/troupe-run/troupe/commit/6a91e571d722bd09daf8ef4a20897f229d744169))
* **platform:** run a short command to completion within a bound ([a9c00da](https://github.com/troupe-run/troupe/commit/a9c00da093a27fc4e1f93afe71646b34f58085ba))
* **platform:** say whether troupe's kill is what ended a child ([141da77](https://github.com/troupe-run/troupe/commit/141da77a0b9cf42dc6bce656d035970402ffe02e)), closes [#86](https://github.com/troupe-run/troupe/issues/86)
* **platform:** start and kill child processes on all three platforms ([18b988b](https://github.com/troupe-run/troupe/commit/18b988ba7258c1171d1b2480a46557719c1c38ba))
* **platform:** watch a directory for changes on Linux, macOS and Windows ([1d857fe](https://github.com/troupe-run/troupe/commit/1d857fe1940536eb3d2271d961253ab143fbc669))
* **protocol:** catalogue every error and notice code with closed details ([36f8241](https://github.com/troupe-run/troupe/commit/36f824164ede66cba5128ab7f79c2fb25a7af7c0))
* **protocol:** define lineage and event records as JSON Schema ([04efe9c](https://github.com/troupe-run/troupe/commit/04efe9c72ff5258a27264e5230ebd76cb6833494))
* **protocol:** define the runner contract as JSON Schema ([f3b8043](https://github.com/troupe-run/troupe/commit/f3b8043ae911bdebfe05d6c6f66e88f1054bb6cc))
* **protocol:** mark the JSON-RPC error id as the one null ([5244b9a](https://github.com/troupe-run/troupe/commit/5244b9afdf440bd42c48f8841513b90715b0636b)), closes [#76](https://github.com/troupe-run/troupe/issues/76)
* **protocol:** read the protocol version troupe carries from its one record ([#140](https://github.com/troupe-run/troupe/issues/140)) ([f7a86cd](https://github.com/troupe-run/troupe/commit/f7a86cd5b5e86677b2ab7af7fc7ad0708712028f))
* **protocol:** require UUID run ids and negotiate capabilities ([b254355](https://github.com/troupe-run/troupe/commit/b2543554254dbc2393891aee10713ac8cc4a73c9))
* **release:** release the protocol on its own, and record its version in the troupe package ([#140](https://github.com/troupe-run/troupe/issues/140)) ([6a2bcaa](https://github.com/troupe-run/troupe/commit/6a2bcaab7c578487e1cf33e994d7a36c31ff1832))
* **runner-protocol:** close run events, results and runner errors ([613ca5b](https://github.com/troupe-run/troupe/commit/613ca5bfc2f7af4519adb47f98d9a50c6826e0db))
* **runner-protocol:** runner options are an extension point the runner fills ([84b46c3](https://github.com/troupe-run/troupe/commit/84b46c3e251cfcf29e1702fc77bcb00e02760d04))
* **runner:** run/start carries the run's direction and the actor's character ([#60](https://github.com/troupe-run/troupe/issues/60)) ([7eece31](https://github.com/troupe-run/troupe/commit/7eece31b55367f2ec6b7a2b022b2aeffed361500))
* **runners:** the runner contract is version 0, the draft ([69d6c27](https://github.com/troupe-run/troupe/commit/69d6c276db144bd47bdfb39e69d2ac3e03bc6144))
* **runs:** logs --follow subscribes to the store instead of polling ([c7fc057](https://github.com/troupe-run/troupe/commit/c7fc0579e6b41f5a2b4a6e852169a4aa063f3115))
* **runs:** perform in a worktree by default, and diff, accept or discard its changes ([#51](https://github.com/troupe-run/troupe/issues/51)) ([564f0cc](https://github.com/troupe-run/troupe/commit/564f0cc31f630c7ddb1a7a7d8bdca9a575a0b6c0))
* **runs:** perform runs one actor and records the run in its own stream ([351704d](https://github.com/troupe-run/troupe/commit/351704d70f1f52f1d5e543eaab99d8f7622c205a))
* **runs:** perform runs the Claude Code runner, with only the variables it needs ([#55](https://github.com/troupe-run/troupe/issues/55)) ([5df903a](https://github.com/troupe-run/troupe/commit/5df903aaab300868c0674f2a8c257c5460fde97a))
* **runs:** read a run's reported runner from its init, and clones from WorktreeMade ([d191a01](https://github.com/troupe-run/troupe/commit/d191a013bdf6bedd056be7b5584e4728467d7c08))
* **runs:** read runs back with status and logs, from projections ([16a6bc6](https://github.com/troupe-run/troupe/commit/16a6bc61620d4aff749567169c30c9e39250d0c1))
* **runs:** record a run's start before its worktree and runner ([#154](https://github.com/troupe-run/troupe/issues/154)) ([24fc755](https://github.com/troupe-run/troupe/commit/24fc75568b514fbfc69654acced7fd1553203905))
* **runs:** record a run's workspace and captured changes, and accepting or discarding them ([#51](https://github.com/troupe-run/troupe/issues/51)) ([264cb92](https://github.com/troupe-run/troupe/commit/264cb927244ac8991f42ac6aaaec4bd5a43496ce))
* **runs:** record a worktree's clone mechanisms in Run.WorktreeMade ([c71c758](https://github.com/troupe-run/troupe/commit/c71c7581aa7319248785bf09d0198ae8c57f3ffd))
* **runs:** record and report runs without nulls ([9cc2f37](https://github.com/troupe-run/troupe/commit/9cc2f37cfc11cbf19c5c96504278def720a7e030)), closes [#76](https://github.com/troupe-run/troupe/issues/76)
* **runs:** show followed events as they're recorded, and test a real Ctrl-C on Windows ([b751e1b](https://github.com/troupe-run/troupe/commit/b751e1ba951fceac2fb4b3575c9ba8c8e0ea26eb))
* **schemas:** troupe carries the protocol's schemas, and reads a runner's from the installed runner ([#60](https://github.com/troupe-run/troupe/issues/60)) ([5ea49b2](https://github.com/troupe-run/troupe/commit/5ea49b24d218e5c0c7ebbb849dbab45a6f7950d0))
* **scripts:** declare which paths need which part of the check ([e9f7db5](https://github.com/troupe-run/troupe/commit/e9f7db51ac9395253c9752815a8d85621431e7e8))
* **settings:** add a settings seam and mark_merges_resolved ([f078b46](https://github.com/troupe-run/troupe/commit/f078b46c392d43b0d99db140d7aa35ee991c385f))
* **stages:** add the stage port and a local stage that refuses unless policy allows it ([9908c0c](https://github.com/troupe-run/troupe/commit/9908c0c15ba6170edd623ba519c1469b4108558f))
* **store:** encode and read segment lines with content-hash ids ([955f753](https://github.com/troupe-run/troupe/commit/955f7539a169081c7cbbe127ed673a1ce2d0445a))
* **store:** record events in per-session segments with a local order ([1c82430](https://github.com/troupe-run/troupe/commit/1c82430b82cdd85d70801db2f24a1bb3a1399c58))
* **theatre:** keep troupe's patterns in .gitignore and .gitattributes without touching a person's lines ([#60](https://github.com/troupe-run/troupe/issues/60)) ([ca2b154](https://github.com/troupe-run/troupe/commit/ca2b15489db37bceb6209db21fed368b05226783))
* **vcs:** cache the branch and HEAD behind a token that sees every move ([#75](https://github.com/troupe-run/troupe/issues/75)) ([cceeee4](https://github.com/troupe-run/troupe/commit/cceeee41e40d618031ef6818922977bf1d4d0b72))
* **vcs:** make, fill, diff, apply and remove a run's worktree, and snapshot shared git state ([#51](https://github.com/troupe-run/troupe/issues/51)) ([6ba3ac5](https://github.com/troupe-run/troupe/commit/6ba3ac5c3381014ba7abe5c2b5ee1b77729885cc))
* **vcs:** mark a merged path resolved through the VCS port ([eabe7a1](https://github.com/troupe-run/troupe/commit/eabe7a12eccaba026fd7b8af1fb2268cb2747590))
* **vcs:** read branch, HEAD and what is committed through a VCS port ([4729252](https://github.com/troupe-run/troupe/commit/4729252008441c7fe66abb20330ca8e9f8f1e686))
* **vcs:** read the branch and HEAD again just after a change ([#75](https://github.com/troupe-run/troupe/issues/75)) ([54d9a94](https://github.com/troupe-run/troupe/commit/54d9a941dfe8c207d687522e3d31be30262a2d6e))
* **vcs:** report the sides a merge combined into a path ([#141](https://github.com/troupe-run/troupe/issues/141)) ([dbc699f](https://github.com/troupe-run/troupe/commit/dbc699f0c3043e07e65f5a110e948e899016f63d))
* **workspace:** add the event-store adapter packages and their import contracts ([6746785](https://github.com/troupe-run/troupe/commit/67467850696f4da6df5330c47e78133cdae4a38f))


### Bug Fixes

* **cli:** a trailing `--` with nothing after it changes nothing ([fe9a0d9](https://github.com/troupe-run/troupe/commit/fe9a0d97448e6767291ae4d9dd4f86c34c8e8d09))
* **cli:** leave a usage error's command out before any command ([1471634](https://github.com/troupe-run/troupe/commit/1471634ed624aa21233835eb3cffb879288258db)), closes [#76](https://github.com/troupe-run/troupe/issues/76)
* **cli:** print the troupe: prefix once on argparse's usage errors ([f0a639a](https://github.com/troupe-run/troupe/commit/f0a639ab918940f15824559d947d6df96520bdbf)), closes [#53](https://github.com/troupe-run/troupe/issues/53)
* **cli:** take dash-leading text with a space as an option's value ([b045773](https://github.com/troupe-run/troupe/commit/b045773b89f10ca102083847dd6f8fb34c7a6896)), closes [#53](https://github.com/troupe-run/troupe/issues/53)
* **config:** a line whose first writes start from different values is a change ([23e6b37](https://github.com/troupe-run/troupe/commit/23e6b376d87740b0a452e4bdda8fd7663585af69))
* **config:** contest what's beneath a point when nothing at its frontier stays in ([04d7f23](https://github.com/troupe-run/troupe/commit/04d7f23b678470eb4173fd4f9779e070a4e8f674))
* **config:** let the config set resolving a conflict rewrite every merged file ([#141](https://github.com/troupe-run/troupe/issues/141)) ([0316845](https://github.com/troupe-run/troupe/commit/0316845b71523ef854216b53f76a7e58bd62ec5f))
* **config:** show each side's value in a conflict, and say how to take a side of a file git left conflicted ([#60](https://github.com/troupe-run/troupe/issues/60)) ([d8720ef](https://github.com/troupe-run/troupe/commit/d8720ef222caff50031d8c708dc9791e0e055f05))
* **event-store:** stopping a subscription waits for its thread, bounded ([1ecd201](https://github.com/troupe-run/troupe/commit/1ecd201eca7ed8d60ae8e7a1a5a51a09e793201e))
* **events:** pad lineage years to four digits on every platform ([3fb1694](https://github.com/troupe-run/troupe/commit/3fb1694762b044687ca6d6df295266ef1063e592))
* **platform:** a wait that times out has always been announced ([d7c6232](https://github.com/troupe-run/troupe/commit/d7c62322fa5ce3863566175e0ba608dad4a463b8))
* **platform:** a watch wait returns no earlier than its timeout, on every platform ([37c23ff](https://github.com/troupe-run/troupe/commit/37c23ff61df516be9d14372cabeb8cefd55d57d8))
* **platform:** a watched directory removed on Windows is missing, not unwatchable ([a76a4b5](https://github.com/troupe-run/troupe/commit/a76a4b5b87f779857c6d3b60362691e03602260d))
* **platform:** describe Windows error codes of 2**31 and above ([5cb7ad0](https://github.com/troupe-run/troupe/commit/5cb7ad0871734dc9e934144e6aa040c1a7816365))
* **platform:** end waits once children exit; start Windows suspended ([2b43f9a](https://github.com/troupe-run/troupe/commit/2b43f9ad01ec8f1d6692740dcdedbf624582e33e))
* **platform:** is_running says whether a process has ended, on every platform ([7ec3d6a](https://github.com/troupe-run/troupe/commit/7ec3d6ab6ba4683313a26808cd536a0c862295b1)), closes [#92](https://github.com/troupe-run/troupe/issues/92)
* **platform:** retry Windows' brief refusal to read a file mid-replace ([debf713](https://github.com/troupe-run/troupe/commit/debf713285b52332e1a68c23f31eccba5b44964e))
* **platform:** the interrupt test's child counts in its handler, not prints ([b86950b](https://github.com/troupe-run/troupe/commit/b86950bccc1f3cc1a8945bba6289b95b06c5109e))
* **runners:** record a run as killed only when troupe's kill ended it ([749212a](https://github.com/troupe-run/troupe/commit/749212a9fb3de3c654dfed83389bf9253d91d682)), closes [#86](https://github.com/troupe-run/troupe/issues/86)
* **runners:** take a run's exit code from the wait that ended it ([319eb40](https://github.com/troupe-run/troupe/commit/319eb40171eb3250fca5146b6e070d9463f4596a)), closes [#76](https://github.com/troupe-run/troupe/issues/76)
* **runs:** reload a run whose Run.WorktreeMade couldn't be recorded ([dd6189b](https://github.com/troupe-run/troupe/commit/dd6189bc719b2a85b119c43b5c047efe2b598490))
* **schemas:** tell a missing plugin's user how to reinstall, not to uv sync a checkout ([#195](https://github.com/troupe-run/troupe/issues/195)) ([2b42965](https://github.com/troupe-run/troupe/commit/2b42965a88a629806a068eed07930b68d09067eb))
* **vcs:** don't refuse a theatre whose commit holds a file git would normalise ([#51](https://github.com/troupe-run/troupe/issues/51)) ([526682b](https://github.com/troupe-run/troupe/commit/526682b9e0d9425960d795a0ac8dc45d6f8d1caa))
