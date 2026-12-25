# Changelog

## [0.5.0](https://github.com/troupe-run/troupe/compare/troupe-runner-scripted-v0.4.0...troupe-runner-scripted-v0.5.0) (2026-12-25)


### ⚠ BREAKING CHANGES

* **flows:** an ask or wait-for step's onTimeout is refused: its deadline takes the step's timeout exit, routed with `troupe config set flows.FLOW.steps.STEP.next.timeout TO`, where TO is a step or an end. An unrouted timeout ends the performance timed-out rather than failed. land is a reserved name, so no actor, role, flow or step can take it.
* **flows:** a flow's `steps` is a map by id with `start`, and a step names its actor as `performer`; the list form, and a step's `id`, `actor` and `approvers`, are refused. Run.Started records `step` as an id with `seq` and `came_from`; Run.Exited is new; Performance.Started records `start` and `steps` as a map with `next` and `exits`. The client messages name steps by id (perform-update, perform-result's rehearsal `start`, `exits` and each step's `next`, run, status, question and init results); errors' `details.step` is an id; step.json holds `step`, `seq`, `performer` or `tool`, and `exit`.

### Features

* **flows:** a flow is a map of steps, each with a performer and next ([ee73f99](https://github.com/troupe-run/troupe/commit/ee73f99fa2160b24e9b3ad11624e21ca5c16e25a)), refs [#896](https://github.com/troupe-run/troupe/issues/896) [#591](https://github.com/troupe-run/troupe/issues/591)
* **flows:** route a step's named exits to steps and built-in ends ([67325c4](https://github.com/troupe-run/troupe/commit/67325c4c418a9d5d80169e8cba20fd12c2a414ce)), refs [#897](https://github.com/troupe-run/troupe/issues/897)
* **runner-scripted:** add waitForFile and writeTime steps for tests ([61c9146](https://github.com/troupe-run/troupe/commit/61c91464865f095bbbea219c6a1cc56166901e24)), refs [#888](https://github.com/troupe-run/troupe/issues/888)

## [0.4.0](https://github.com/troupe-run/troupe/compare/troupe-runner-scripted-v0.3.0...troupe-runner-scripted-v0.4.0) (2026-12-17)


### ⚠ BREAKING CHANGES

* Python 3.14 is no longer supported. Installing or syncing troupe on it is refused, naming the ">=3.15,<3.16" bound.
* **protocol:** the runner contract gains the step-tools capability, run/start's outputs and zone, and the result event's outputs; actor config gains outputs; new error codes run.step-tools-unsupported, run.output-missing, run.output-refused and performance.runner-lacks-step-tools; value.schema.json now defines fieldName, which tool/declaration.schema.json refers to.

### Features

* let an agent ask a role a question mid-step ([9c4c5fa](https://github.com/troupe-run/troupe/commit/9c4c5facdf6438a7de95dd1444878d48cec86040)), closes [#654](https://github.com/troupe-run/troupe/issues/654)
* **protocol:** give agents Steps and Output, and actors outputs ([36372c7](https://github.com/troupe-run/troupe/commit/36372c735d408540dec4de1d3961fc36d82d8791))
* **runners:** pause an agent's run on a pausing tool mid-step ([9c42f09](https://github.com/troupe-run/troupe/commit/9c42f099bf606f47a1cc4affd4f42919793b61ac))
* **runners:** pause and carry on mid-step in every API runner ([fc6c4b2](https://github.com/troupe-run/troupe/commit/fc6c4b21df6bd83d7194ac334ca806d33bc400b6))
* support Python 3.15 only ([358c65b](https://github.com/troupe-run/troupe/commit/358c65b4f39e5503c81303586e5b007f146e37d3))
* wait for a pull request transition with wait-for ([ada4ab3](https://github.com/troupe-run/troupe/commit/ada4ab3e6f856c93f2760351c63021ab7eb188e5)), closes [#657](https://github.com/troupe-run/troupe/issues/657)

## [0.3.0](https://github.com/troupe-run/troupe/compare/troupe-runner-scripted-v0.2.0...troupe-runner-scripted-v0.3.0) (2026-12-04)


### ⚠ BREAKING CHANGES

* Python 3.12 and 3.13 are no longer supported. Installing or syncing troupe on them is refused, naming the bound. uv tool install downloads a supported Python.

### Features

* support Python 3.14 and 3.15, the current release and one before ([ee03749](https://github.com/troupe-run/troupe/commit/ee037496e0d4a45f6ecb4489f2f42c7aa2edcb22)), closes [#593](https://github.com/troupe-run/troupe/issues/593)


### Bug Fixes

* **protocol:** split the error catalogue into one file per family ([4d67c40](https://github.com/troupe-run/troupe/commit/4d67c40895ac258624f8b28ca5f2a18786dde04a))

## [0.2.0](https://github.com/troupe-run/troupe/compare/troupe-runner-scripted-v0.1.0...troupe-runner-scripted-v0.2.0) (2026-11-19)


### ⚠ BREAKING CHANGES

* **runner-protocol:** a runner that predates this rejects run/start's new onContextFull field. The contract is version 0, and every runner is in this repository.
* **runner-protocol:** say when a retry wasn't safe
* **runner-protocol:** a runner's result with status error must carry a reason from the contract's list, and an ok result must not; troupe refuses either as a protocol violation, and run.error-result's details now require the reason. Every runner that speaks the contract is in this repository and is updated here; there are no recorded theatres to migrate.
* **runner-protocol:** a Run.Ended outcome with a transcript but no transcriptFormat no longer validates, so ends recorded before this change don't read back (pre-1.0: there are no theatres in use). the OpenAI runner's transcript records are the bytes themselves with the contract's kinds, not its own JSON objects with kind request, response, stream, body or dropped, and the request URL is no longer recorded.

### Features

* carry declared effects and a scratch directory to runners ([ce62005](https://github.com/troupe-run/troupe/commit/ce6200565f60b7a1b6661f2061aa7994cedb7d86))
* **protocol:** estimate a run's cost from a price troupe resolves ([b809b61](https://github.com/troupe-run/troupe/commit/b809b61b451cd5aeac6154eaa0cd16ab8f5b4ba9))
* **runner-protocol:** a context event for content lost mid-run ([66a0127](https://github.com/troupe-run/troupe/commit/66a012776a1b8aa37ff544397b9d5096b6ef63ce))
* **runner-protocol:** a failed result says why, in a reason ([3dcfe3f](https://github.com/troupe-run/troupe/commit/3dcfe3f344d1621109761bedbe5eda5ed773b5a7)), closes [#296](https://github.com/troupe-run/troupe/issues/296)
* **runner-protocol:** report the model that served a run ([409a5f9](https://github.com/troupe-run/troupe/commit/409a5f9c82361e8134d88816010d98e47419defc)), closes [#295](https://github.com/troupe-run/troupe/issues/295)
* **runner-protocol:** run/start says whether the run may compact ([21851c3](https://github.com/troupe-run/troupe/commit/21851c36e6b9e74a5cf7715325580119fe6b8cf1))
* **runner-protocol:** say when a retry wasn't safe ([0dda581](https://github.com/troupe-run/troupe/commit/0dda58103d34b1aece6cf01c9c8636776dd36168)), closes [#378](https://github.com/troupe-run/troupe/issues/378)
* **runner-protocol:** transcript records can say what kind they are ([a0c3fd4](https://github.com/troupe-run/troupe/commit/a0c3fd4d6b13778e4c47833e2cf2c4f062ada922))
* **runners:** end every runner through the SDK's exit_now, so coverage can save ([217e083](https://github.com/troupe-run/troupe/commit/217e083b5bc9d36dea3b2ccc84277e9e20889b9a)), closes [#443](https://github.com/troupe-run/troupe/issues/443)
* **runtimes:** name runtimes in config and hand runs their credential ([5e14751](https://github.com/troupe-run/troupe/commit/5e14751ac70c364326dedd44a2e6b8c8186cb05c))
* **scripted:** a tool step that runs calls through the SDK's tools ([949996a](https://github.com/troupe-run/troupe/commit/949996a22aeaa537ab821abebb752af75c74c5d5))


### Bug Fixes

* **runner-protocol:** act on the slice reviews of record kinds ([87d51d8](https://github.com/troupe-run/troupe/commit/87d51d83149f7547852f81721a84a2e9d627daef)), closes [#294](https://github.com/troupe-run/troupe/issues/294)
* **runners:** record each lone surrogate replaced, in a context event ([ae9f7a6](https://github.com/troupe-run/troupe/commit/ae9f7a6f3abe27c9d7863c1f5c56a38b23a64cea))
* **runners:** refuse a second initialize with already-initialized ([ad1769b](https://github.com/troupe-run/troupe/commit/ad1769bd880fbb996b1fc94fafcfdd7aad89923e))
* **runners:** write lone surrogates as U+FFFD, never as an escape ([fef4bd5](https://github.com/troupe-run/troupe/commit/fef4bd5c222b1c13014b8e14bf3692d130624d83))

## 0.1.0 (2026-11-01)


### ⚠ BREAKING CHANGES

* **runners:** the runner contract is version 0, the draft
* **runner-protocol:** a run event carrying native is a protocol violation. Only this repository's scripted runner and fixtures used it.

### Features

* **plugins:** add the scripted runner ([297fd72](https://github.com/troupe-run/troupe/commit/297fd7281ff7880549c5ceae3d53d354e87e7a07))
* **protocol:** mark the JSON-RPC error id as the one null ([5244b9a](https://github.com/troupe-run/troupe/commit/5244b9afdf440bd42c48f8841513b90715b0636b)), closes [#76](https://github.com/troupe-run/troupe/issues/76)
* **runner-protocol:** close run events, results and runner errors ([613ca5b](https://github.com/troupe-run/troupe/commit/613ca5bfc2f7af4519adb47f98d9a50c6826e0db))
* **runner-protocol:** runner options are an extension point the runner fills ([84b46c3](https://github.com/troupe-run/troupe/commit/84b46c3e251cfcf29e1702fc77bcb00e02760d04))
* **runner:** run/start carries the run's direction and the actor's character ([#60](https://github.com/troupe-run/troupe/issues/60)) ([7eece31](https://github.com/troupe-run/troupe/commit/7eece31b55367f2ec6b7a2b022b2aeffed361500))
* **runners:** the runner contract is version 0, the draft ([69d6c27](https://github.com/troupe-run/troupe/commit/69d6c276db144bd47bdfb39e69d2ac3e03bc6144))
* **schemas:** troupe carries the protocol's schemas, and reads a runner's from the installed runner ([#60](https://github.com/troupe-run/troupe/issues/60)) ([5ea49b2](https://github.com/troupe-run/troupe/commit/5ea49b24d218e5c0c7ebbb849dbab45a6f7950d0))
* **scripts:** declare which paths need which part of the check ([e9f7db5](https://github.com/troupe-run/troupe/commit/e9f7db51ac9395253c9752815a8d85621431e7e8))


### Bug Fixes

* **runner-scripted:** play a script's instant steps before answering troupe ([0e6ac17](https://github.com/troupe-run/troupe/commit/0e6ac17f45daa5038555f38d5794e4e61ac0e212))
