# Changelog

## [0.4.0](https://github.com/troupe-run/troupe/compare/troupe-runner-mistralrs-v0.3.0...troupe-runner-mistralrs-v0.4.0) (2026-12-25)


### ⚠ BREAKING CHANGES

* **flows:** an ask or wait-for step's onTimeout is refused: its deadline takes the step's timeout exit, routed with `troupe config set flows.FLOW.steps.STEP.next.timeout TO`, where TO is a step or an end. An unrouted timeout ends the performance timed-out rather than failed. land is a reserved name, so no actor, role, flow or step can take it.

### Features

* **flows:** route a step's named exits to steps and built-in ends ([67325c4](https://github.com/troupe-run/troupe/commit/67325c4c418a9d5d80169e8cba20fd12c2a414ce)), refs [#897](https://github.com/troupe-run/troupe/issues/897)

## [0.3.0](https://github.com/troupe-run/troupe/compare/troupe-runner-mistralrs-v0.2.0...troupe-runner-mistralrs-v0.3.0) (2026-12-17)


### ⚠ BREAKING CHANGES

* Python 3.14 is no longer supported. Installing or syncing troupe on it is refused, naming the ">=3.15,<3.16" bound.
* **protocol:** the runner contract gains the step-tools capability, run/start's outputs and zone, and the result event's outputs; actor config gains outputs; new error codes run.step-tools-unsupported, run.output-missing, run.output-refused and performance.runner-lacks-step-tools; value.schema.json now defines fieldName, which tool/declaration.schema.json refers to.

### Features

* **protocol:** give agents Steps and Output, and actors outputs ([36372c7](https://github.com/troupe-run/troupe/commit/36372c735d408540dec4de1d3961fc36d82d8791))
* **runners:** pause and carry on mid-step in every API runner ([fc6c4b2](https://github.com/troupe-run/troupe/commit/fc6c4b21df6bd83d7194ac334ca806d33bc400b6))
* support Python 3.15 only ([358c65b](https://github.com/troupe-run/troupe/commit/358c65b4f39e5503c81303586e5b007f146e37d3))

## [0.2.0](https://github.com/troupe-run/troupe/compare/troupe-runner-mistralrs-v0.1.0...troupe-runner-mistralrs-v0.2.0) (2026-12-04)


### ⚠ BREAKING CHANGES

* Python 3.12 and 3.13 are no longer supported. Installing or syncing troupe on them is refused, naming the bound. uv tool install downloads a supported Python.

### Features

* support Python 3.14 and 3.15, the current release and one before ([ee03749](https://github.com/troupe-run/troupe/commit/ee037496e0d4a45f6ecb4489f2f42c7aa2edcb22)), closes [#593](https://github.com/troupe-run/troupe/issues/593)


### Bug Fixes

* **protocol:** split the error catalogue into one file per family ([4d67c40](https://github.com/troupe-run/troupe/commit/4d67c40895ac258624f8b28ca5f2a18786dde04a))

## 0.1.0 (2026-11-19)


### Features

* **init:** warm a runner's engine before its first run ([23662dc](https://github.com/troupe-run/troupe/commit/23662dc55a76e351ede838b9bdd1772b0d955062))
* **runner-mistralrs:** add the in-process runner's package and engine ([50518ab](https://github.com/troupe-run/troupe/commit/50518abcf64487da09a7a1f0131272e6e454915b))
* **runner-mistralrs:** run the conversation, with tests and docs ([096e135](https://github.com/troupe-run/troupe/commit/096e135cc0c099600146355d63cebab06d6c9daf))
* **runners:** end every runner through the SDK's exit_now, so coverage can save ([217e083](https://github.com/troupe-run/troupe/commit/217e083b5bc9d36dea3b2ccc84277e9e20889b9a)), closes [#443](https://github.com/troupe-run/troupe/issues/443)


### Bug Fixes

* **runner-mistralrs:** act on the review of [#422](https://github.com/troupe-run/troupe/issues/422) ([417a843](https://github.com/troupe-run/troupe/commit/417a843a5849cdc06d41d7533b28a75c828ee113))
* **runner-mistralrs:** check the answer comes before the load ([2f7e3e5](https://github.com/troupe-run/troupe/commit/2f7e3e5e4a71f6170938190a2ab729c106eebec2))
* **runner-mistralrs:** refuse a huge integer temperature as invalid ([55902b2](https://github.com/troupe-run/troupe/commit/55902b25132b3147c5713fd3c35af8aa8abba48e))
* **runners:** clean a tool call's id and OpenAI's non-stream body ([45ab433](https://github.com/troupe-run/troupe/commit/45ab433c4f9fd08ee3c0b2d8c21c5e4dd229381f))
* **runners:** record each lone surrogate replaced, in a context event ([ae9f7a6](https://github.com/troupe-run/troupe/commit/ae9f7a6f3abe27c9d7863c1f5c56a38b23a64cea))
* **runners:** refuse a second initialize with already-initialized ([ad1769b](https://github.com/troupe-run/troupe/commit/ad1769bd880fbb996b1fc94fafcfdd7aad89923e))
* **runners:** write lone surrogates as U+FFFD, never as an escape ([fef4bd5](https://github.com/troupe-run/troupe/commit/fef4bd5c222b1c13014b8e14bf3692d130624d83))
