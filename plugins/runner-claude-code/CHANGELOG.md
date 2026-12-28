# Changelog

## [0.5.0](https://github.com/troupe-run/troupe/compare/troupe-runner-claude-code-v0.4.0...troupe-runner-claude-code-v0.5.0) (2026-12-28)


### ⚠ BREAKING CHANGES

* **flows:** an ask or wait-for step's onTimeout is refused: its deadline takes the step's timeout exit, routed with `troupe config set flows.FLOW.steps.STEP.next.timeout TO`, where TO is a step or an end. An unrouted timeout ends the performance timed-out rather than failed. land is a reserved name, so no actor, role, flow or step can take it.
* **flows:** a flow's `steps` is a map by id with `start`, and a step names its actor as `performer`; the list form, and a step's `id`, `actor` and `approvers`, are refused. Run.Started records `step` as an id with `seq` and `came_from`; Run.Exited is new; Performance.Started records `start` and `steps` as a map with `next` and `exits`. The client messages name steps by id (perform-update, perform-result's rehearsal `start`, `exits` and each step's `next`, run, status, question and init results); errors' `details.step` is an id; step.json holds `step`, `seq`, `performer` or `tool`, and `exit`.

### Features

* **flows:** a flow is a map of steps, each with a performer and next ([ee73f99](https://github.com/troupe-run/troupe/commit/ee73f99fa2160b24e9b3ad11624e21ca5c16e25a)), refs [#896](https://github.com/troupe-run/troupe/issues/896) [#591](https://github.com/troupe-run/troupe/issues/591)
* **flows:** route a step's named exits to steps and built-in ends ([67325c4](https://github.com/troupe-run/troupe/commit/67325c4c418a9d5d80169e8cba20fd12c2a414ce)), refs [#897](https://github.com/troupe-run/troupe/issues/897)
* **runs:** let a person do a flow's step and finish it with troupe done ([0c3b268](https://github.com/troupe-run/troupe/commit/0c3b26893b043d50ed29c7f499e90c3c83f89955)), refs [#901](https://github.com/troupe-run/troupe/issues/901)

## [0.4.0](https://github.com/troupe-run/troupe/compare/troupe-runner-claude-code-v0.3.0...troupe-runner-claude-code-v0.4.0) (2026-12-17)


### ⚠ BREAKING CHANGES

* Python 3.14 is no longer supported. Installing or syncing troupe on it is refused, naming the ">=3.15,<3.16" bound.
* **runs:** Run.Started gains passthrough on every actor run; the error catalogue gains the runner-env family, policy.runner-env-forbidden and policy.runner-env-unmasked; the notices gain run.passthrough-unset; a perform rehearsal gains passthrough.
* **protocol:** the runner contract gains the step-tools capability, run/start's outputs and zone, and the result event's outputs; actor config gains outputs; new error codes run.step-tools-unsupported, run.output-missing, run.output-refused and performance.runner-lacks-step-tools; value.schema.json now defines fieldName, which tool/declaration.schema.json refers to.

### Features

* **protocol:** give agents Steps and Output, and actors outputs ([36372c7](https://github.com/troupe-run/troupe/commit/36372c735d408540dec4de1d3961fc36d82d8791))
* **runner-claude-code:** pause on wait and carry the session on ([2260047](https://github.com/troupe-run/troupe/commit/22600471e59d5fc7b890137158f499fcd8bb6854)), closes [#655](https://github.com/troupe-run/troupe/issues/655)
* **runners:** pause and carry on mid-step in every API runner ([fc6c4b2](https://github.com/troupe-run/troupe/commit/fc6c4b21df6bd83d7194ac334ca806d33bc400b6))
* **runs:** pass an actor's named variables through to its runner ([e9037c4](https://github.com/troupe-run/troupe/commit/e9037c467525851e04e09fce9c8e3014302d4dc9)), closes [#754](https://github.com/troupe-run/troupe/issues/754)
* support Python 3.15 only ([358c65b](https://github.com/troupe-run/troupe/commit/358c65b4f39e5503c81303586e5b007f146e37d3))
* wait for a pull request transition with wait-for ([ada4ab3](https://github.com/troupe-run/troupe/commit/ada4ab3e6f856c93f2760351c63021ab7eb188e5)), closes [#657](https://github.com/troupe-run/troupe/issues/657)

## [0.3.0](https://github.com/troupe-run/troupe/compare/troupe-runner-claude-code-v0.2.0...troupe-runner-claude-code-v0.3.0) (2026-12-04)


### ⚠ BREAKING CHANGES

* Python 3.12 and 3.13 are no longer supported. Installing or syncing troupe on them is refused, naming the bound. uv tool install downloads a supported Python.

### Features

* support Python 3.14 and 3.15, the current release and one before ([ee03749](https://github.com/troupe-run/troupe/commit/ee037496e0d4a45f6ecb4489f2f42c7aa2edcb22)), closes [#593](https://github.com/troupe-run/troupe/issues/593)


### Bug Fixes

* **protocol:** split the error catalogue into one file per family ([4d67c40](https://github.com/troupe-run/troupe/commit/4d67c40895ac258624f8b28ca5f2a18786dde04a))

## [0.2.0](https://github.com/troupe-run/troupe/compare/troupe-runner-claude-code-v0.1.0...troupe-runner-claude-code-v0.2.0) (2026-11-19)


### ⚠ BREAKING CHANGES

* **runner-protocol:** a runner that predates this rejects run/start's new onContextFull field. The contract is version 0, and every runner is in this repository.
* **claude-code:** a Claude Code run whose context fills now ends with an error result instead of compacting. A long run that got through by compacting fails until its task is split or its actor opts in ([#310](https://github.com/troupe-run/troupe/issues/310)).
* **runner-protocol:** a runner's result with status error must carry a reason from the contract's list, and an ok result must not; troupe refuses either as a protocol violation, and run.error-result's details now require the reason. Every runner that speaks the contract is in this repository and is updated here; there are no recorded theatres to migrate.

### Features

* carry declared effects and a scratch directory to runners ([ce62005](https://github.com/troupe-run/troupe/commit/ce6200565f60b7a1b6661f2061aa7994cedb7d86))
* **claude-code:** capture fixtures through the runner's own rules ([2e25dce](https://github.com/troupe-run/troupe/commit/2e25dce0494625c266e59da14c113fb9c888f60d))
* **claude-code:** Claude Code compacts when the run says compact ([dbd05a2](https://github.com/troupe-run/troupe/commit/dbd05a2afb9e05d1dc4d9dcda811ccc26e77595e))
* **claude-code:** map Claude Code's context limit to context-length ([daa5baa](https://github.com/troupe-run/troupe/commit/daa5baa20c232941a42aefa9dd82b7788a9481f0))
* **claude-code:** translate declared effects into permission rules ([7ed5cf1](https://github.com/troupe-run/troupe/commit/7ed5cf1e6ec9596af2fafde03e392a6084546b46))
* **claude-code:** turn off Claude Code's automatic compaction ([d2524d0](https://github.com/troupe-run/troupe/commit/d2524d01cc119a4e15860559ba74b8a6d3e26548))
* **lm-studio:** stop at the context limit, and warn it won't compact ([a45df7b](https://github.com/troupe-run/troupe/commit/a45df7b2516f79aa9c7c11bcc439ebb10c1d6df6))
* **runner-protocol:** a failed result says why, in a reason ([3dcfe3f](https://github.com/troupe-run/troupe/commit/3dcfe3f344d1621109761bedbe5eda5ed773b5a7)), closes [#296](https://github.com/troupe-run/troupe/issues/296)
* **runner-protocol:** report the model that served a run ([409a5f9](https://github.com/troupe-run/troupe/commit/409a5f9c82361e8134d88816010d98e47419defc)), closes [#295](https://github.com/troupe-run/troupe/issues/295)
* **runner-protocol:** run/start says whether the run may compact ([21851c3](https://github.com/troupe-run/troupe/commit/21851c36e6b9e74a5cf7715325580119fe6b8cf1))
* **runners:** end every runner through the SDK's exit_now, so coverage can save ([217e083](https://github.com/troupe-run/troupe/commit/217e083b5bc9d36dea3b2ccc84277e9e20889b9a)), closes [#443](https://github.com/troupe-run/troupe/issues/443)


### Bug Fixes

* **claude-code:** note a replaced surrogate in the effects server ([96bc001](https://github.com/troupe-run/troupe/commit/96bc00102f8478f4d7c0b528bf46716ff58e912b))
* **runners:** clean a tool call's id and OpenAI's non-stream body ([45ab433](https://github.com/troupe-run/troupe/commit/45ab433c4f9fd08ee3c0b2d8c21c5e4dd229381f))
* **runners:** record each lone surrogate replaced, in a context event ([ae9f7a6](https://github.com/troupe-run/troupe/commit/ae9f7a6f3abe27c9d7863c1f5c56a38b23a64cea))
* **runners:** refuse a second initialize with already-initialized ([ad1769b](https://github.com/troupe-run/troupe/commit/ad1769bd880fbb996b1fc94fafcfdd7aad89923e))
* **runners:** write lone surrogates as U+FFFD, never as an escape ([fef4bd5](https://github.com/troupe-run/troupe/commit/fef4bd5c222b1c13014b8e14bf3692d130624d83))
* **sdk:** walk messages for lone surrogates without recursion ([79800e2](https://github.com/troupe-run/troupe/commit/79800e2da2777ce65cad058e86c2278cb461be6f))

## 0.1.0 (2026-11-01)


### Features

* **runner-claude-code:** build Claude Code's command line from fixed flags and private files ([#55](https://github.com/troupe-run/troupe/issues/55)) ([3d51844](https://github.com/troupe-run/troupe/commit/3d51844e5ccc2989f7516e5ff58405fa3c2fa6eb))
* **runner-claude-code:** map Claude Code's stream-json onto run events ([#55](https://github.com/troupe-run/troupe/issues/55)) ([08ec6d6](https://github.com/troupe-run/troupe/commit/08ec6d692a76d1ca041b10c485aaf4297960866c))
* **runner-claude-code:** publish and check the runner's options ([#55](https://github.com/troupe-run/troupe/issues/55)) ([fbefd70](https://github.com/troupe-run/troupe/commit/fbefd7064cf8f3510b9c0172f54dedc63cf99d8a))
* **runner-claude-code:** run Claude Code through the runner contract ([#55](https://github.com/troupe-run/troupe/issues/55)) ([64acc78](https://github.com/troupe-run/troupe/commit/64acc7896a8476022c91fbe3aaaed6fe0e698528))
* **runner-claude-code:** scaffold the plugin and its OS seam ([#55](https://github.com/troupe-run/troupe/issues/55)) ([d5df603](https://github.com/troupe-run/troupe/commit/d5df60316e74f71202769793f17718092d9e1232))
* **runs:** perform runs the Claude Code runner, with only the variables it needs ([#55](https://github.com/troupe-run/troupe/issues/55)) ([5df903a](https://github.com/troupe-run/troupe/commit/5df903aaab300868c0674f2a8c257c5460fde97a))


### Bug Fixes

* **runner-claude-code:** give the fixtures' results the cache counters the contract maps ([#55](https://github.com/troupe-run/troupe/issues/55)) ([a5f365d](https://github.com/troupe-run/troupe/commit/a5f365df146d27515c8baed20dd305af2d4b79d2))
* **runner-claude-code:** start Claude Code suspended on Windows, so its children are in its job ([#55](https://github.com/troupe-run/troupe/issues/55)) ([9fac2f6](https://github.com/troupe-run/troupe/commit/9fac2f694c17e31b946a09e7177ec0ba5a6c94ba))
* **runner-claude-code:** wait for Claude Code's job to empty after terminating it ([#55](https://github.com/troupe-run/troupe/issues/55)) ([b417db2](https://github.com/troupe-run/troupe/commit/b417db2923382b9fcdc4a18386f2838c10f15778))
* **runner-claude-code:** wait on each of the job's processes after terminating it ([#55](https://github.com/troupe-run/troupe/issues/55)) ([e16d5c8](https://github.com/troupe-run/troupe/commit/e16d5c8a545149f3b3df50c32424e3f5b838bfa6))
