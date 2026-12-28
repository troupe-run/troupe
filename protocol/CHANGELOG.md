# Changelog

## [0.8.0](https://github.com/troupe-run/troupe/compare/protocol-v0.7.0...protocol-v0.8.0) (2026-12-28)


### ⚠ BREAKING CHANGES

* **runs:** a flow's steps may form cycles; Performance.Started records each step's visits, step.json and perform's started update carry visit, and Run.Exited may carry visitLimit. An open performance whose start records no visit limits is refused with performance.recorded-before; troupe discard settles it.
* **runs:** an actor's `approvers` are refused. Run.GatePassed, Run.CueRaised, Run.ChangesApproved and Run.ChangesRejected are gone, and Run.LandingConflicted is new; Run.ChangesAccepted and Run.ChangesDiscarded carry `role` and `holder` when they settle a landing conflict; Run.Started and Performance.Started record no approvers. An approval is an exit's or troupe's landing entry, with `landing` and no `holder`. The client protocol's approve and reject requests go; a run's changes states are pending, went-on, conflicted, accepted, discarded, none, uncaptured and forked, with a run's `landing` in place of its gate and approvers; status's `cues` are landing conflicts. An init result's flow steps carry their `exits`, and a tool step its `tool`. The gate.* error codes and run.waiting-at-gate go, and cli.removed is new.
* **flows:** an ask or wait-for step's onTimeout is refused: its deadline takes the step's timeout exit, routed with `troupe config set flows.FLOW.steps.STEP.next.timeout TO`, where TO is a step or an end. An unrouted timeout ends the performance timed-out rather than failed. land is a reserved name, so no actor, role, flow or step can take it.
* **flows:** a flow's `steps` is a map by id with `start`, and a step names its actor as `performer`; the list form, and a step's `id`, `actor` and `approvers`, are refused. Run.Started records `step` as an id with `seq` and `came_from`; Run.Exited is new; Performance.Started records `start` and `steps` as a map with `next` and `exits`. The client messages name steps by id (perform-update, perform-result's rehearsal `start`, `exits` and each step's `next`, run, status, question and init results); errors' `details.step` is an id; step.json holds `step`, `seq`, `performer` or `tool`, and `exit`.
* **config:** config holding an actor and a role with one name, or an actor or flow named troupe, discard, stop or director, refuses every config change and perform of that name until one is renamed with troupe config mv, as the error says.
* **protocol:** troupe config set's path=value with no = is usage.invalid-value, exit 2 (was config.invalid, exit 1). perform's --input with no = is usage.invalid-value (was performance.input-refused). config.path-malformed exits 2 (was 1). usage.invalid-value's details.value is optional, absent when the value may hold a secret. A run's worktree directory that can't be deleted is the new error workspace.not-removed, details worktree and reason (was vcs.failed).

### Features

* **config:** actors, roles and flows share one set of names ([c9b9b8e](https://github.com/troupe-run/troupe/commit/c9b9b8e74b7172281efe408f3b91a2b49e7ef232))
* **flows:** a flow is a map of steps, each with a performer and next ([ee73f99](https://github.com/troupe-run/troupe/commit/ee73f99fa2160b24e9b3ad11624e21ca5c16e25a)), refs [#896](https://github.com/troupe-run/troupe/issues/896) [#591](https://github.com/troupe-run/troupe/issues/591)
* **flows:** agents hold roles and do the steps that name them ([9a63aa5](https://github.com/troupe-run/troupe/commit/9a63aa5a93d9750b82d6248aeea1eff33a101404))
* **flows:** route a step's named exits to steps and built-in ends ([67325c4](https://github.com/troupe-run/troupe/commit/67325c4c418a9d5d80169e8cba20fd12c2a414ce)), refs [#897](https://github.com/troupe-run/troupe/issues/897)
* **runs:** let a person do a flow's step and finish it with troupe done ([0c3b268](https://github.com/troupe-run/troupe/commit/0c3b26893b043d50ed29c7f499e90c3c83f89955)), refs [#901](https://github.com/troupe-run/troupe/issues/901)
* **runs:** loop through a step's exits, with a visit limit ([53eddd4](https://github.com/troupe-run/troupe/commit/53eddd46a7b30dd53c7cd52d3c1e3fefb15da123)), refs [#899](https://github.com/troupe-run/troupe/issues/899)
* **runs:** remove gates; troupe's keep is the landing check ([70c7483](https://github.com/troupe-run/troupe/commit/70c7483c45c534dffdfb6ce4a8a57a0c2d865c51))


### Bug Fixes

* **config:** say a step's role may be one no agent holds ([f026bb3](https://github.com/troupe-run/troupe/commit/f026bb34e8a51e3e1dfa5c7c964da3eb51874da3)), refs [#955](https://github.com/troupe-run/troupe/issues/955)
* **protocol:** name a usage error or a failed delete by its own code ([9d7a394](https://github.com/troupe-run/troupe/commit/9d7a39474fc55441174f5fab31dedf907b92dba1)), refs [#815](https://github.com/troupe-run/troupe/issues/815) [#817](https://github.com/troupe-run/troupe/issues/817) [#890](https://github.com/troupe-run/troupe/issues/890)

## [0.7.0](https://github.com/troupe-run/troupe/compare/protocol-v0.6.0...protocol-v0.7.0) (2026-12-21)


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

## [0.6.0](https://github.com/troupe-run/troupe/compare/protocol-v0.5.0...protocol-v0.6.0) (2026-12-17)


### ⚠ BREAKING CHANGES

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
* **flows:** flow inputs, step ids and references in a tool's with ([d9aab31](https://github.com/troupe-run/troupe/commit/d9aab31dfbd59222c4a9a856f0f9a2d826968e15)), closes [#649](https://github.com/troupe-run/troupe/issues/649)
* let an agent ask a role a question mid-step ([9c4c5fa](https://github.com/troupe-run/troupe/commit/9c4c5facdf6438a7de95dd1444878d48cec86040)), closes [#654](https://github.com/troupe-run/troupe/issues/654)
* limit a wait-for through the theatre's and an actor's waitFor ([42d38d9](https://github.com/troupe-run/troupe/commit/42d38d982b319d0750a56d2d3c45d9f76f8d13cc)), closes [#657](https://github.com/troupe-run/troupe/issues/657)
* **protocol:** add the signal source contract and its SDK types ([1748b9a](https://github.com/troupe-run/troupe/commit/1748b9a1f097482d5c39a13f9e79f2db5464a5a4)), closes [#656](https://github.com/troupe-run/troupe/issues/656)
* **protocol:** give agents Steps and Output, and actors outputs ([36372c7](https://github.com/troupe-run/troupe/commit/36372c735d408540dec4de1d3961fc36d82d8791))
* **questions:** give a question a time limit, set in config ([bac233f](https://github.com/troupe-run/troupe/commit/bac233fdf429c2dca2932b1487fdb37a88a9e342)), closes [#652](https://github.com/troupe-run/troupe/issues/652)
* **runners:** pause an agent's run on a pausing tool mid-step ([9c42f09](https://github.com/troupe-run/troupe/commit/9c42f099bf606f47a1cc4affd4f42919793b61ac))
* **runs:** answer a flow's question through the client protocol ([ed2754c](https://github.com/troupe-run/troupe/commit/ed2754cc9d10d9b699f232a40bc97dd6626f8845)), closes [#651](https://github.com/troupe-run/troupe/issues/651)
* **runs:** ask steps pause a flow on a question for a role ([7585380](https://github.com/troupe-run/troupe/commit/7585380e1d894537447feee657996f68e2ff8136)), closes [#651](https://github.com/troupe-run/troupe/issues/651)
* **runs:** carry an agent's paused run on as the same run ([e30090e](https://github.com/troupe-run/troupe/commit/e30090eaa811a44e8c00925972f92fdee26af0df)), closes [#653](https://github.com/troupe-run/troupe/issues/653)
* **runs:** let people set a run's limits, starting with its timeout ([688213d](https://github.com/troupe-run/troupe/commit/688213dca8688e27cc673abf72fa570481f60fc2)), closes [#753](https://github.com/troupe-run/troupe/issues/753)
* **runs:** pass an actor's named variables through to its runner ([e9037c4](https://github.com/troupe-run/troupe/commit/e9037c467525851e04e09fce9c8e3014302d4dc9)), closes [#754](https://github.com/troupe-run/troupe/issues/754)
* **runs:** record an agent's mid-step pause and run it in parts ([3c17e09](https://github.com/troupe-run/troupe/commit/3c17e09ef3fc9a454c33f2722e039d1b0cf129f4)), closes [#653](https://github.com/troupe-run/troupe/issues/653)
* **runs:** rehearse every cue, tool steps included ([3a1781a](https://github.com/troupe-run/troupe/commit/3a1781a3b71d81212f51edc9638b126cc301eddc)), closes [#673](https://github.com/troupe-run/troupe/issues/673)
* **runs:** show an agent's mid-step pause in status and logs ([a46fda3](https://github.com/troupe-run/troupe/commit/a46fda395ba5900b3867d2e18d0270b690300d40))
* **runs:** tool steps, the wait tool, and troupe resume ([dd1d018](https://github.com/troupe-run/troupe/commit/dd1d0188f0c75c2d7cb4d753360cd2b9681d8a9f)), closes [#647](https://github.com/troupe-run/troupe/issues/647)
* **sdk:** typed values, with their protocol schema ([#646](https://github.com/troupe-run/troupe/issues/646)) ([8e2eafd](https://github.com/troupe-run/troupe/commit/8e2eafd6b5b1f9f7a9f8eb06f31edd53a17e92a0))
* **sources:** resolve, check and conformance-test signal sources ([d820a2c](https://github.com/troupe-run/troupe/commit/d820a2c38b4dfdeb5e856c7025f3dd555f8c384e)), closes [#656](https://github.com/troupe-run/troupe/issues/656)
* **tools:** wait-until, a zone value type and the machine's zone ([aaae4b6](https://github.com/troupe-run/troupe/commit/aaae4b6424d7aa8f4fcfca1e7dfaa4ed1a6d5542))
* wait for a pull request transition with wait-for ([ada4ab3](https://github.com/troupe-run/troupe/commit/ada4ab3e6f856c93f2760351c63021ab7eb188e5)), closes [#657](https://github.com/troupe-run/troupe/issues/657)


### Bug Fixes

* **protocol:** describe what each recorded value holds ([819c47b](https://github.com/troupe-run/troupe/commit/819c47be9d32b886c89548f4d582b81e1e36bf44)), closes [#747](https://github.com/troupe-run/troupe/issues/747)
* **protocol:** drop design references from run event descriptions ([eb5e397](https://github.com/troupe-run/troupe/commit/eb5e39792d8aa6900aae62478eafbdc5b58fe081)), closes [#746](https://github.com/troupe-run/troupe/issues/746)
* **runs:** read a run forked by a merge as forked, not last settle ([9dbab58](https://github.com/troupe-run/troupe/commit/9dbab58c23792fd12e8e333b459ffdf0ed1f624b))

## [0.5.0](https://github.com/troupe-run/troupe/compare/protocol-v0.4.0...protocol-v0.5.0) (2026-12-04)


### ⚠ BREAKING CHANGES

* **init:** audition a review flow, and perform it on the first run
* **events:** event segments are record format 2; format 1 segments are refused, with no migration. run.recorded-before-performances is gone from the catalogue.
* **runs:** a performance's outcome may be split, with ends, and its state split, with open (run.schema.json's openRun); the error and notice performance.split are new; discard's result may leave out worktree when no worktree was left, and may list every run it settled (discarded), with the worktree removed with each.
* **runs:** approve, reject, accept, discard and diff of a performance are refused outside its home with performance.elsewhere; status's performance summaries gain settle.
* **runs:** status's result requires performances; perform's started update requires steps; logs updates may be a step's start; performance.several-runs is gone from the catalogue; and perform exits 1, not 0, when a run succeeded but its performance failed.
* **runs:** perform's performance-started update requires steps, its started update requires actor, Performance.Started's performed kind may be flow with any number of steps, and a run's changes may be in the new state approved, which the error catalogue's run.changes-settled and gate.no-cue details name; a pending or waiting run's changes may hold sofar, the flow's work so far, instead of diff.
* **runs:** the protocol's lineage gains `performance`, required on run and performance events and refused on config events. Run.Started gains a required `step`. Two new event topics are added: Performance.Started and Performance.Ended. The client's run summary and perform's `started` update gain `performanceId` and `step`, and perform sends a new `performance-started` update. Runs recorded before this change aren't read, and aren't migrated.

### Features

* **config:** add flows, a config kind of steps that name actors ([bbcc94a](https://github.com/troupe-run/troupe/commit/bbcc94ae80e84fa017238283c702356b36046cec)), closes [#124](https://github.com/troupe-run/troupe/issues/124)
* **events:** chain each performance's events, check records first ([3876e20](https://github.com/troupe-run/troupe/commit/3876e20dc858ccb5f01cd0a3bd6cc2ba83f69def)), closes [#124](https://github.com/troupe-run/troupe/issues/124)
* **init:** audition a review flow, and perform it on the first run ([bf0535a](https://github.com/troupe-run/troupe/commit/bf0535ac0641990b9766bba88aab91ccba7f9464))
* **runs:** answer and settle a performance only in its home ([8227dbd](https://github.com/troupe-run/troupe/commit/8227dbd74a0d269b0772e12a6fe7a1e1c71807d5)), closes [#124](https://github.com/troupe-run/troupe/issues/124)
* **runs:** carry a flow on, settle it whole, and read it back ([1f7e582](https://github.com/troupe-run/troupe/commit/1f7e582ff2452e03a992c3e9ba7d514285920da5)), closes [#124](https://github.com/troupe-run/troupe/issues/124)
* **runs:** every perform records a performance, named in lineage ([82cb5f6](https://github.com/troupe-run/troupe/commit/82cb5f648d296ef2b9c2def22660d90db5a54023))
* **runs:** perform a flow's steps in order as one performance ([ba942f8](https://github.com/troupe-run/troupe/commit/ba942f8665b734ef84a9f78c0784a50edae1ec9f)), closes [#124](https://github.com/troupe-run/troupe/issues/124)
* **runs:** read a performance whose history isn't one line as split ([1829403](https://github.com/troupe-run/troupe/commit/182940351f20d676dd95431a511321f67236a244)), closes [#124](https://github.com/troupe-run/troupe/issues/124)
* **workspaces:** build a worktree on earlier steps' work ([84978a0](https://github.com/troupe-run/troupe/commit/84978a06617cd377c65535e419eecaf11a536f56)), closes [#124](https://github.com/troupe-run/troupe/issues/124)


### Bug Fixes

* **protocol:** split the error catalogue into one file per family ([4d67c40](https://github.com/troupe-run/troupe/commit/4d67c40895ac258624f8b28ca5f2a18786dde04a))
* **runs:** end a performance left open when its run is settled ([7e10fb7](https://github.com/troupe-run/troupe/commit/7e10fb7e853348a5b931e69c8129faf3ccb01cf0))
* **runs:** fail a performance whose run's changes weren't captured ([dce9faa](https://github.com/troupe-run/troupe/commit/dce9faaf65738a6f999de58d1ee5f84895be950b))

## [0.4.0](https://github.com/troupe-run/troupe/compare/protocol-v0.3.0...protocol-v0.4.0) (2026-11-27)


### Features

* **config:** give actors approvers, and every audition director ([795a2cb](https://github.com/troupe-run/troupe/commit/795a2cba9d8475da1705e222b20785710a241a7d))
* **lineage:** add the system actor and the approvers' rules ([50f56d8](https://github.com/troupe-run/troupe/commit/50f56d8a2dc82ed077ec5753b21b703e6695b8ea))
* **runs:** gate a worktree run's work, with approve and reject ([5b4a12e](https://github.com/troupe-run/troupe/commit/5b4a12e99fb318f84a4ed3913f7e6f5e0310c1e6))

## [0.3.0](https://github.com/troupe-run/troupe/compare/protocol-v0.2.0...protocol-v0.3.0) (2026-11-24)


### ⚠ BREAKING CHANGES

* **config:** troupe sync replaces troupe flush, and the client protocol's flush method and flush-* schemas become sync and sync-*, whose result adds the edits it recorded. There is no alias.

### Features

* **cli:** status and logs follow a renamed actor ([505fe47](https://github.com/troupe-run/troupe/commit/505fe470d3ec80aa481a013a52f63c69821942ac))
* **cli:** troupe config mv renames an actor or runtime ([cdf68fb](https://github.com/troupe-run/troupe/commit/cdf68fbc610009e8915e21cfe238680d819c5936))
* **config:** keep or drop an abandoned hand edit ([46f622a](https://github.com/troupe-run/troupe/commit/46f622a0786424e0bdd820b9898d766bb58d41d0))
* **config:** read a config file's values for the hand-edit sweep ([032c93c](https://github.com/troupe-run/troupe/commit/032c93c153176bc3750879cc28c3842bdfa70c3d)), closes [#119](https://github.com/troupe-run/troupe/issues/119)
* **config:** read files moved by hand as a rename ([8376f53](https://github.com/troupe-run/troupe/commit/8376f53b0f3e2077d653d09796390fb586509b36))
* **config:** sweep hand edits before every command; troupe sync ([86337d7](https://github.com/troupe-run/troupe/commit/86337d7e86ad9337b2c70b875dadf0bab54011dd)), closes [#119](https://github.com/troupe-run/troupe/issues/119)
* **config:** sweep hand edits to the config files into changes ([728d5c5](https://github.com/troupe-run/troupe/commit/728d5c547bf2f836b4649e62a17d13b12d2fee39)), closes [#119](https://github.com/troupe-run/troupe/issues/119)
* **config:** write changes back into a person's config file surgically ([db42f78](https://github.com/troupe-run/troupe/commit/db42f78a23b92dddc894f6fc39a8c680d7643d0b)), closes [#119](https://github.com/troupe-run/troupe/issues/119)
* **protocol:** a config change can rename an actor or runtime ([4afd7b5](https://github.com/troupe-run/troupe/commit/4afd7b580b32402d81368a51636235d629dde2b6))
* **protocol:** a run summary carries its result's usage and cost ([54ce0ab](https://github.com/troupe-run/troupe/commit/54ce0ab0affb9cc0761b91bbaba8fb9f0afd1a46))
* **protocol:** let a runtime name the engine that serves it ([f0b126f](https://github.com/troupe-run/troupe/commit/f0b126f48ead3842b8f88ef34986f839a95c1fd4))


### Bug Fixes

* **config:** drop only what's safe, and never race a run's start ([ad04b5d](https://github.com/troupe-run/troupe/commit/ad04b5d2673569099ce76bdd0a76884d52cde71c))
* **protocol:** make a rename entry its own shape in the schema ([743d4e1](https://github.com/troupe-run/troupe/commit/743d4e1b5bd10702e32ae62ad347b5b75779190c))

## [0.2.0](https://github.com/troupe-run/troupe/compare/protocol-v0.1.0...protocol-v0.2.0) (2026-11-19)


### ⚠ BREAKING CHANGES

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
* **cli:** init names the extra an audition's runner comes with ([7083013](https://github.com/troupe-run/troupe/commit/7083013781cf477f1468320815391c46ca3b32cd)), closes [#333](https://github.com/troupe-run/troupe/issues/333)
* **cli:** troupe init, and init --audition for an example actor ([fc34264](https://github.com/troupe-run/troupe/commit/fc342642ac4ec34ef08369688b925cbda3c00fcf))
* **config:** read and show config paths with brackets for any key ([d2e2bd6](https://github.com/troupe-run/troupe/commit/d2e2bd65fee97daeed93afa8eb380766fcbeffcf))
* **init:** warm a runner's engine before its first run ([23662dc](https://github.com/troupe-run/troupe/commit/23662dc55a76e351ede838b9bdd1772b0d955062))
* **protocol:** a run that hasn't ended has nothing from its end ([81db7f0](https://github.com/troupe-run/troupe/commit/81db7f054e201428a9fbd649a129022fa7b0eba9)), closes [#313](https://github.com/troupe-run/troupe/issues/313)
* **protocol:** estimate a run's cost from a price troupe resolves ([b809b61](https://github.com/troupe-run/troupe/commit/b809b61b451cd5aeac6154eaa0cd16ab8f5b4ba9))
* **protocol:** refuse a runner that isn't installed, naming its extra ([a81a3fb](https://github.com/troupe-run/troupe/commit/a81a3fb2b9c13478c763cc93ea9995648d9a40d4)), closes [#333](https://github.com/troupe-run/troupe/issues/333)
* **protocol:** require the fields troupe always writes ([1222e08](https://github.com/troupe-run/troupe/commit/1222e08981ebc1c06d978a5f200c5ff670b71726)), closes [#305](https://github.com/troupe-run/troupe/issues/305)
* **runner-anthropic:** add a runner for the Anthropic Messages API ([0d3bd99](https://github.com/troupe-run/troupe/commit/0d3bd995def2ce4d24be238614864170fb109465))
* **runner-ollama:** talk to Ollama and check what it requires ([#277](https://github.com/troupe-run/troupe/issues/277)) ([8893bae](https://github.com/troupe-run/troupe/commit/8893baef1b7a6055235fd1a0da79ea59f216d140))
* **runner-protocol:** a context event for content lost mid-run ([66a0127](https://github.com/troupe-run/troupe/commit/66a012776a1b8aa37ff544397b9d5096b6ef63ce))
* **runner-protocol:** a failed result says why, in a reason ([3dcfe3f](https://github.com/troupe-run/troupe/commit/3dcfe3f344d1621109761bedbe5eda5ed773b5a7)), closes [#296](https://github.com/troupe-run/troupe/issues/296)
* **runner-protocol:** report the model that served a run ([409a5f9](https://github.com/troupe-run/troupe/commit/409a5f9c82361e8134d88816010d98e47419defc)), closes [#295](https://github.com/troupe-run/troupe/issues/295)
* **runner-protocol:** run/start says whether the run may compact ([21851c3](https://github.com/troupe-run/troupe/commit/21851c36e6b9e74a5cf7715325580119fe6b8cf1))
* **runner-protocol:** say when a retry wasn't safe ([0dda581](https://github.com/troupe-run/troupe/commit/0dda58103d34b1aece6cf01c9c8636776dd36168)), closes [#378](https://github.com/troupe-run/troupe/issues/378)
* **runner-protocol:** transcript records can say what kind they are ([a0c3fd4](https://github.com/troupe-run/troupe/commit/a0c3fd4d6b13778e4c47833e2cf2c4f062ada922))
* **runners:** remove the LM Studio runner before 0.2.0 ([26e9b7a](https://github.com/troupe-run/troupe/commit/26e9b7ac949237f3844a45513473525b63169b75))
* **runs:** actors opt in to compaction; policy can allow or forbid it ([27c8f6f](https://github.com/troupe-run/troupe/commit/27c8f6f53ddef172961180fd8f7db8bf2096253a))
* **runs:** audit every started run and record what it found ([ac99c89](https://github.com/troupe-run/troupe/commit/ac99c8938a494fff2f14bfa89dfd708e67427107))
* **runs:** keep the notices a run raises in its history ([2ceae43](https://github.com/troupe-run/troupe/commit/2ceae432c1934a15318e88b6d60832b8a00bca23))
* **runs:** perform runs the Ollama runner by name ([#277](https://github.com/troupe-run/troupe/issues/277)) ([d50be0c](https://github.com/troupe-run/troupe/commit/d50be0c411cf9b1d87510e17ca8f403de6769e79))
* **runs:** refuse a runtime the environment makes unfit for its runner ([f722217](https://github.com/troupe-run/troupe/commit/f7222172dd2c68925dd8d9d6d8da55e2637fb253))
* **runtimes:** add an in-process runtime with no endpoint ([3e9ecbd](https://github.com/troupe-run/troupe/commit/3e9ecbdd7e34458cccb6b620b02ae68f87bf6411))
* **runtimes:** fit a built-in runtime only to the runner it's for ([6e1df8e](https://github.com/troupe-run/troupe/commit/6e1df8e385a45ccd027aafeccfe235b5d96327b5)), closes [#291](https://github.com/troupe-run/troupe/issues/291)
* **runtimes:** judge the lm-studio runner's fit, https included ([4f07f83](https://github.com/troupe-run/troupe/commit/4f07f836c03c1ee890288d3f7d49b8e0d1b5ad70)), closes [#291](https://github.com/troupe-run/troupe/issues/291)
* **runtimes:** name runtimes in config and hand runs their credential ([5e14751](https://github.com/troupe-run/troupe/commit/5e14751ac70c364326dedd44a2e6b8c8186cb05c))
* **runtimes:** refuse a credential holding whitespace in core ([cac94eb](https://github.com/troupe-run/troupe/commit/cac94ebbed4a886a4aaf4119b16c5e9f9a015df9))
* **vcs:** say whether a directory is in a repository ([09abe93](https://github.com/troupe-run/troupe/commit/09abe93e078ef6635ab10a4e240ca79ddc6a852e))


### Bug Fixes

* act on the review of [#338](https://github.com/troupe-run/troupe/issues/338) ([76457e4](https://github.com/troupe-run/troupe/commit/76457e4de9fa3327d1cf5093e0aa532e85eac35a)), closes [#333](https://github.com/troupe-run/troupe/issues/333)
* **cli:** never repeat a value config set can't type ([cf16bd2](https://github.com/troupe-run/troupe/commit/cf16bd270562c5129525a5812d37a288f05ff1c0))
* **config:** cut a malformed path at a bracket it failed in ([fd47af2](https://github.com/troupe-run/troupe/commit/fd47af2e8df512dbf180f765bb8980a43f183db9))
* **config:** price a model whose name holds a dot in brackets ([3a77deb](https://github.com/troupe-run/troupe/commit/3a77deb1891beb00eb7749077de96b5046efbc6c))
* **config:** show a credential name from the environment by its setter ([7924383](https://github.com/troupe-run/troupe/commit/7924383dd0c43ada4dbdf7a9ac73a0e6797e976a))
* **protocol:** say a malformed path's offset can pass its text ([77a0825](https://github.com/troupe-run/troupe/commit/77a08258a830b5daff9abc6fddd0153174ed187e))
* **protocol:** say what the actor schema's $schema holds ([2894f36](https://github.com/troupe-run/troupe/commit/2894f3617b2c061ce2f8be684f14d97404e88f6c))
* **runner-mistralrs:** act on the review of [#422](https://github.com/troupe-run/troupe/issues/422) ([417a843](https://github.com/troupe-run/troupe/commit/417a843a5849cdc06d41d7533b28a75c828ee113))
* **runner-protocol:** act on the slice reviews of record kinds ([87d51d8](https://github.com/troupe-run/troupe/commit/87d51d83149f7547852f81721a84a2e9d627daef)), closes [#294](https://github.com/troupe-run/troupe/issues/294)
* **runner-protocol:** say a retry can name five reasons ([723516f](https://github.com/troupe-run/troupe/commit/723516f2c7fec4bbc7cc881325471e642cb160e5))
* **runner-protocol:** say usage.inputTokens leaves out cache tokens ([f6d80b5](https://github.com/troupe-run/troupe/commit/f6d80b50f51845773243bcf22ebbfadbbc985da5))
* **runners:** refuse a second initialize with already-initialized ([ad1769b](https://github.com/troupe-run/troupe/commit/ad1769bd880fbb996b1fc94fafcfdd7aad89923e))
* **runs:** drop an unpriced cost estimate with a notice, not a crash ([a6fa0d2](https://github.com/troupe-run/troupe/commit/a6fa0d23630513d904aca5b93d55dae97f3edd39))
* **runs:** store a dropped estimate's oversized result as a message ([0c11825](https://github.com/troupe-run/troupe/commit/0c11825a6208e270882e61821ab2557f0b2a2207))
* **runtimes:** never echo a refused runtime variable's value ([610096d](https://github.com/troupe-run/troupe/commit/610096d9e03d08379a6db6c81e1928f1343beba7))
* **runtimes:** never repeat a credential's variable name from the env ([0cabf18](https://github.com/troupe-run/troupe/commit/0cabf18e98fd6ed23863a983658652a79fbd6bfb))
* **runtimes:** the actor's model beats TROUPE_RUNTIME_&lt;NAME&gt;_MODEL ([782d068](https://github.com/troupe-run/troupe/commit/782d068afe831a98ea6348e54d9a1b06023a76ec))
* **store:** read the order log as it is now before numbering events ([5292580](https://github.com/troupe-run/troupe/commit/52925800bf2db990755136a714c78d80c37da9d6))
* **vcs:** name an unborn branch as git will once it's born ([f60d21d](https://github.com/troupe-run/troupe/commit/f60d21db6c4946bf32729219abc576f65dbc3e4b)), closes [#388](https://github.com/troupe-run/troupe/issues/388)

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

* **cli:** a structured code for each usage shape, naming the command ([c0161a5](https://github.com/troupe-run/troupe/commit/c0161a5246f98ce535723b34007bc27615fd2032)), closes [#53](https://github.com/troupe-run/troupe/issues/53)
* **client:** define perform, status and logs as client protocol messages, and one dispatcher ([3063cb5](https://github.com/troupe-run/troupe/commit/3063cb52e50ea9fdfb7d1435263c4419b1fcc2ae))
* **cli:** troupe config set, unset and get, and troupe flush ([#60](https://github.com/troupe-run/troupe/issues/60)) ([5741671](https://github.com/troupe-run/troupe/commit/5741671364541c3b4825f7ab668162786d540904))
* **config:** an actor's workspace, worktree by default or theatre to run in place ([#51](https://github.com/troupe-run/troupe/issues/51)) ([fdf718c](https://github.com/troupe-run/troupe/commit/fdf718c26e3ffab8cec6571ebd81f11691b6dcba))
* **config:** build a command's change from its values, and check config before recording it ([#60](https://github.com/troupe-run/troupe/issues/60)) ([b53ce3a](https://github.com/troupe-run/troupe/commit/b53ce3a800a0e48892b4c147012d08428a46c39a))
* **config:** mark a rewritten conflicted config file resolved ([2684390](https://github.com/troupe-run/troupe/commit/2684390f1dc17ee9c54abe869ed9a98f4877e41a))
* **config:** project config to files under .troupe/, replacing only the files troupe wrote ([#60](https://github.com/troupe-run/troupe/issues/60)) ([e2ac5c1](https://github.com/troupe-run/troupe/commit/e2ac5c1693bcac370fa7e5d0c6560f70456f5fa2))
* **config:** rewrite a config file git merged from troupe's versions ([#141](https://github.com/troupe-run/troupe/issues/141)) ([a16b65e](https://github.com/troupe-run/troupe/commit/a16b65e9fe772db63e4f3b7bbbbdade823840fc7))
* **config:** the actor and Config.Changed schemas, with pydantic models generated from them ([#60](https://github.com/troupe-run/troupe/issues/60)) ([a33468d](https://github.com/troupe-run/troupe/commit/a33468d6074c46ddf173c601b7b282922cbd6c35))
* **config:** work out config across branches by each line's net change, and settle with the next write ([#60](https://github.com/troupe-run/troupe/issues/60)) ([c207cb2](https://github.com/troupe-run/troupe/commit/c207cb2de1bf52cd868876d9eaefd29b863bff82))
* **core:** derive run outcomes, check effects, and read JSON strictly ([610b5b5](https://github.com/troupe-run/troupe/commit/610b5b51ffeb0c544e9eb4c9040904e05bd04088))
* **docs:** generate the CLI, exit-code, event and config reference from their sources ([5870168](https://github.com/troupe-run/troupe/commit/587016883052236b5a99514a1fcee265e373b2b5)), closes [#123](https://github.com/troupe-run/troupe/issues/123)
* **event-store:** give each event troupe records a payload schema by topic ([12b1275](https://github.com/troupe-run/troupe/commit/12b1275fc20b17daec38c204c9b874abb6760039))
* **events:** name the protocol that wrote a segment in its header, and report it in --version ([#140](https://github.com/troupe-run/troupe/issues/140)) ([ddf0c0b](https://github.com/troupe-run/troupe/commit/ddf0c0bba65fe5ba80e5a1bdac1c30d83b1a6af9))
* **events:** record the stage and whether effects were enforced in lineage ([0bbcdde](https://github.com/troupe-run/troupe/commit/0bbcdde064afa6e354714a556ece5b6fb30994c0))
* **lineage:** leave absent lineage fields out instead of null ([0f3e59c](https://github.com/troupe-run/troupe/commit/0f3e59c42b413a49c6beadec6459c8c46efd60e5)), closes [#76](https://github.com/troupe-run/troupe/issues/76)
* **perform:** take the actor's runner, options, effect check and character from config ([#60](https://github.com/troupe-run/troupe/issues/60)) ([514c788](https://github.com/troupe-run/troupe/commit/514c78811cf42f00e491403c114e56139ce685eb))
* **protocol:** catalogue every error and notice code with closed details ([36f8241](https://github.com/troupe-run/troupe/commit/36f824164ede66cba5128ab7f79c2fb25a7af7c0))
* **protocol:** define lineage and event records as JSON Schema ([04efe9c](https://github.com/troupe-run/troupe/commit/04efe9c72ff5258a27264e5230ebd76cb6833494))
* **protocol:** define the runner contract as JSON Schema ([f3b8043](https://github.com/troupe-run/troupe/commit/f3b8043ae911bdebfe05d6c6f66e88f1054bb6cc))
* **protocol:** mark the JSON-RPC error id as the one null ([5244b9a](https://github.com/troupe-run/troupe/commit/5244b9afdf440bd42c48f8841513b90715b0636b)), closes [#76](https://github.com/troupe-run/troupe/issues/76)
* **protocol:** read the protocol version troupe carries from its one record ([#140](https://github.com/troupe-run/troupe/issues/140)) ([f7a86cd](https://github.com/troupe-run/troupe/commit/f7a86cd5b5e86677b2ab7af7fc7ad0708712028f))
* **protocol:** require UUID run ids and negotiate capabilities ([b254355](https://github.com/troupe-run/troupe/commit/b2543554254dbc2393891aee10713ac8cc4a73c9))
* **runner-protocol:** close run events, results and runner errors ([613ca5b](https://github.com/troupe-run/troupe/commit/613ca5bfc2f7af4519adb47f98d9a50c6826e0db))
* **runner-protocol:** runner options are an extension point the runner fills ([84b46c3](https://github.com/troupe-run/troupe/commit/84b46c3e251cfcf29e1702fc77bcb00e02760d04))
* **runner:** run/start carries the run's direction and the actor's character ([#60](https://github.com/troupe-run/troupe/issues/60)) ([7eece31](https://github.com/troupe-run/troupe/commit/7eece31b55367f2ec6b7a2b022b2aeffed361500))
* **runners:** the runner contract is version 0, the draft ([69d6c27](https://github.com/troupe-run/troupe/commit/69d6c276db144bd47bdfb39e69d2ac3e03bc6144))
* **runs:** perform in a worktree by default, and diff, accept or discard its changes ([#51](https://github.com/troupe-run/troupe/issues/51)) ([564f0cc](https://github.com/troupe-run/troupe/commit/564f0cc31f630c7ddb1a7a7d8bdca9a575a0b6c0))
* **runs:** read a run's reported runner from its init, and clones from WorktreeMade ([d191a01](https://github.com/troupe-run/troupe/commit/d191a013bdf6bedd056be7b5584e4728467d7c08))
* **runs:** record a run's workspace and captured changes, and accepting or discarding them ([#51](https://github.com/troupe-run/troupe/issues/51)) ([264cb92](https://github.com/troupe-run/troupe/commit/264cb927244ac8991f42ac6aaaec4bd5a43496ce))
* **runs:** record a worktree's clone mechanisms in Run.WorktreeMade ([c71c758](https://github.com/troupe-run/troupe/commit/c71c7581aa7319248785bf09d0198ae8c57f3ffd))
* **runs:** record and report runs without nulls ([9cc2f37](https://github.com/troupe-run/troupe/commit/9cc2f37cfc11cbf19c5c96504278def720a7e030)), closes [#76](https://github.com/troupe-run/troupe/issues/76)
* **schemas:** troupe carries the protocol's schemas, and reads a runner's from the installed runner ([#60](https://github.com/troupe-run/troupe/issues/60)) ([5ea49b2](https://github.com/troupe-run/troupe/commit/5ea49b24d218e5c0c7ebbb849dbab45a6f7950d0))
* **settings:** add a settings seam and mark_merges_resolved ([f078b46](https://github.com/troupe-run/troupe/commit/f078b46c392d43b0d99db140d7aa35ee991c385f))
* **vcs:** make, fill, diff, apply and remove a run's worktree, and snapshot shared git state ([#51](https://github.com/troupe-run/troupe/issues/51)) ([6ba3ac5](https://github.com/troupe-run/troupe/commit/6ba3ac5c3381014ba7abe5c2b5ee1b77729885cc))


### Bug Fixes

* **cli:** leave a usage error's command out before any command ([1471634](https://github.com/troupe-run/troupe/commit/1471634ed624aa21233835eb3cffb879288258db)), closes [#76](https://github.com/troupe-run/troupe/issues/76)
* **cli:** take dash-leading text with a space as an option's value ([b045773](https://github.com/troupe-run/troupe/commit/b045773b89f10ca102083847dd6f8fb34c7a6896)), closes [#53](https://github.com/troupe-run/troupe/issues/53)
* **event-store:** stopping a subscription waits for its thread, bounded ([1ecd201](https://github.com/troupe-run/troupe/commit/1ecd201eca7ed8d60ae8e7a1a5a51a09e793201e))
* **protocol:** catalogue events.subscription-polling from [#74](https://github.com/troupe-run/troupe/issues/74) ([6da20b8](https://github.com/troupe-run/troupe/commit/6da20b81ba4fb27663fe72b0941f49b0279803c6))
* **vcs:** don't refuse a theatre whose commit holds a file git would normalise ([#51](https://github.com/troupe-run/troupe/issues/51)) ([526682b](https://github.com/troupe-run/troupe/commit/526682b9e0d9425960d795a0ac8dc45d6f8d1caa))
