# Changelog

## [0.5.0](https://github.com/troupe-run/troupe/compare/troupe-store-text-v0.4.1...troupe-store-text-v0.5.0) (2026-12-25)


### ⚠ BREAKING CHANGES

* **runs:** a flow's steps may form cycles; Performance.Started records each step's visits, step.json and perform's started update carry visit, and Run.Exited may carry visitLimit. An open performance whose start records no visit limits is refused with performance.recorded-before; troupe discard settles it.
* **flows:** a flow's `steps` is a map by id with `start`, and a step names its actor as `performer`; the list form, and a step's `id`, `actor` and `approvers`, are refused. Run.Started records `step` as an id with `seq` and `came_from`; Run.Exited is new; Performance.Started records `start` and `steps` as a map with `next` and `exits`. The client messages name steps by id (perform-update, perform-result's rehearsal `start`, `exits` and each step's `next`, run, status, question and init results); errors' `details.step` is an id; step.json holds `step`, `seq`, `performer` or `tool`, and `exit`.

### Features

* **flows:** a flow is a map of steps, each with a performer and next ([ee73f99](https://github.com/troupe-run/troupe/commit/ee73f99fa2160b24e9b3ad11624e21ca5c16e25a)), refs [#896](https://github.com/troupe-run/troupe/issues/896) [#591](https://github.com/troupe-run/troupe/issues/591)
* **runs:** loop through a step's exits, with a visit limit ([53eddd4](https://github.com/troupe-run/troupe/commit/53eddd46a7b30dd53c7cd52d3c1e3fefb15da123)), refs [#899](https://github.com/troupe-run/troupe/issues/899)


### Bug Fixes

* **store:** announce a subscription's stop before it fails ([66d5dde](https://github.com/troupe-run/troupe/commit/66d5dde5215d956a159af696a2759f5ff978583a)), refs [#888](https://github.com/troupe-run/troupe/issues/888)

## [0.4.1](https://github.com/troupe-run/troupe/compare/troupe-store-text-v0.4.0...troupe-store-text-v0.4.1) (2026-12-21)


### Bug Fixes

* **store:** look again after arming a watch on an events/ ancestor ([7933c68](https://github.com/troupe-run/troupe/commit/7933c68c0ae7c7ed0f5c9cfa8be3050974b5ce3f))

## [0.4.0](https://github.com/troupe-run/troupe/compare/troupe-store-text-v0.3.0...troupe-store-text-v0.4.0) (2026-12-17)


### ⚠ BREAKING CHANGES

* Python 3.14 is no longer supported. Installing or syncing troupe on it is refused, naming the ">=3.15,<3.16" bound.
* **runs:** Run.Started requires limits for an actor's run, and Run.Ended's and Run.Paused's limits are each {value, source, set_by?, env?} rather than a bare number. Performance.Started may record timeout; perform's request may carry timeout. run.timeout, run.transcript-too-large and runner.start-timeout details require source; run.limit-invalid, performance.timeout-refused and policy.limit-exceeded are new. Runs recorded before this change aren't read.
* **flows:** Performance.Started requires inputs. The perform request gains inputs, a rehearsal gains references beside its tool, and a tool's Run.Ended may be could-not-start with an error. New error

### Features

* **config:** decide config's change commands with a config decider ([548e7e9](https://github.com/troupe-run/troupe/commit/548e7e961364c6998683674cfa82a842e79aad4e))
* **flows:** flow inputs, step ids and references in a tool's with ([d9aab31](https://github.com/troupe-run/troupe/commit/d9aab31dfbd59222c4a9a856f0f9a2d826968e15)), closes [#649](https://github.com/troupe-run/troupe/issues/649)
* **runs:** let people set a run's limits, starting with its timeout ([688213d](https://github.com/troupe-run/troupe/commit/688213dca8688e27cc673abf72fa570481f60fc2)), closes [#753](https://github.com/troupe-run/troupe/issues/753)
* support Python 3.15 only ([358c65b](https://github.com/troupe-run/troupe/commit/358c65b4f39e5503c81303586e5b007f146e37d3))


### Bug Fixes

* **store:** never build on an append that failed part-way ([c94ee80](https://github.com/troupe-run/troupe/commit/c94ee809a5023f5fb49ada0e8ee92a6491a82ab7)), closes [#588](https://github.com/troupe-run/troupe/issues/588)
* **store:** never hand a reader an order naming unread events ([5a08c03](https://github.com/troupe-run/troupe/commit/5a08c03efe953a0db76178e5c0d0b24dbbb53f03))

## [0.3.0](https://github.com/troupe-run/troupe/compare/troupe-store-text-v0.2.0...troupe-store-text-v0.3.0) (2026-12-04)


### ⚠ BREAKING CHANGES

* Python 3.12 and 3.13 are no longer supported. Installing or syncing troupe on them is refused, naming the bound. uv tool install downloads a supported Python.
* **events:** event segments are record format 2; format 1 segments are refused, with no migration. run.recorded-before-performances is gone from the catalogue.

### Features

* **events:** chain each performance's events, check records first ([3876e20](https://github.com/troupe-run/troupe/commit/3876e20dc858ccb5f01cd0a3bd6cc2ba83f69def)), closes [#124](https://github.com/troupe-run/troupe/issues/124)
* support Python 3.14 and 3.15, the current release and one before ([ee03749](https://github.com/troupe-run/troupe/commit/ee037496e0d4a45f6ecb4489f2f42c7aa2edcb22)), closes [#593](https://github.com/troupe-run/troupe/issues/593)

## [0.2.0](https://github.com/troupe-run/troupe/compare/troupe-store-text-v0.1.1...troupe-store-text-v0.2.0) (2026-11-24)


### Features

* **config:** keep or drop an abandoned hand edit ([46f622a](https://github.com/troupe-run/troupe/commit/46f622a0786424e0bdd820b9898d766bb58d41d0))


### Bug Fixes

* **config:** drop only what's safe, and never race a run's start ([ad04b5d](https://github.com/troupe-run/troupe/commit/ad04b5d2673569099ce76bdd0a76884d52cde71c))

## [0.1.1](https://github.com/troupe-run/troupe/compare/troupe-store-text-v0.1.0...troupe-store-text-v0.1.1) (2026-11-19)


### Bug Fixes

* **store:** never reuse a notification id across an order rebuild ([24e817d](https://github.com/troupe-run/troupe/commit/24e817d5e19cf53fa08793b6c2b1f87dade2f3e8)), closes [#454](https://github.com/troupe-run/troupe/issues/454)
* **store:** read the order log as it is now before numbering events ([5292580](https://github.com/troupe-run/troupe/commit/52925800bf2db990755136a714c78d80c37da9d6))
* **store:** refuse a damaged local line on every read, not once ([1859332](https://github.com/troupe-run/troupe/commit/1859332c783a1ee1df45d9c008b4b66c28cf3110))
* **store:** tell listeners of an order by its last id, not its length ([afe6d27](https://github.com/troupe-run/troupe/commit/afe6d27b427dfa8aa8b173b4f5fbbadec79e4eb2))

## 0.1.0 (2026-11-01)


### ⚠ BREAKING CHANGES

* **events:** segments written before this change have no "protocol" in their header and are refused as malformed records.
* **runs:** segments, run events and client messages no longer carry nulls, and readers refuse them; there are no theatres to migrate.
* **protocol:** error and notice detail keys that were snake_case are now camelCase (exitCode, limitBytes, waitedSeconds and the rest), and events.unknown-format's format detail is JSON text. Nothing outside this repository reads them.

### Features

* **events:** detect forked streams and settle them with an event that names every head ([b33eb25](https://github.com/troupe-run/troupe/commit/b33eb25f5e426e62cc87fc77f5be3fae0df61dc9))
* **events:** let an aggregate read a forked stream whole and settle it with its next change ([#60](https://github.com/troupe-run/troupe/issues/60)) ([6a5696f](https://github.com/troupe-run/troupe/commit/6a5696f17a6f607c0f9584ecd245686487a59744))
* **events:** name the protocol that wrote a segment in its header, and report it in --version ([#140](https://github.com/troupe-run/troupe/issues/140)) ([ddf0c0b](https://github.com/troupe-run/troupe/commit/ddf0c0bba65fe5ba80e5a1bdac1c30d83b1a6af9))
* **events:** subscriptions deliver other writers' events as they're recorded ([f8f9416](https://github.com/troupe-run/troupe/commit/f8f9416b65cb0ccb19a39689572921a00d5f6b68))
* **protocol:** catalogue every error and notice code with closed details ([36f8241](https://github.com/troupe-run/troupe/commit/36f824164ede66cba5128ab7f79c2fb25a7af7c0))
* **runs:** record and report runs without nulls ([9cc2f37](https://github.com/troupe-run/troupe/commit/9cc2f37cfc11cbf19c5c96504278def720a7e030)), closes [#76](https://github.com/troupe-run/troupe/issues/76)
* **schemas:** troupe carries the protocol's schemas, and reads a runner's from the installed runner ([#60](https://github.com/troupe-run/troupe/issues/60)) ([5ea49b2](https://github.com/troupe-run/troupe/commit/5ea49b24d218e5c0c7ebbb849dbab45a6f7950d0))
* **store:** encode and read segment lines with content-hash ids ([955f753](https://github.com/troupe-run/troupe/commit/955f7539a169081c7cbbe127ed673a1ce2d0445a))
* **store:** record events in per-session segments with a local order ([1c82430](https://github.com/troupe-run/troupe/commit/1c82430b82cdd85d70801db2f24a1bb3a1399c58))
* **theatre:** keep troupe's patterns in .gitignore and .gitattributes without touching a person's lines ([#60](https://github.com/troupe-run/troupe/issues/60)) ([ca2b154](https://github.com/troupe-run/troupe/commit/ca2b15489db37bceb6209db21fed368b05226783))
* **vcs:** read the branch and HEAD again just after a change ([#75](https://github.com/troupe-run/troupe/issues/75)) ([54d9a94](https://github.com/troupe-run/troupe/commit/54d9a941dfe8c207d687522e3d31be30262a2d6e))
* **workspace:** add the event-store adapter packages and their import contracts ([6746785](https://github.com/troupe-run/troupe/commit/67467850696f4da6df5330c47e78133cdae4a38f))


### Bug Fixes

* **event-store:** a stopped subscription delivers nothing more ([2b210e8](https://github.com/troupe-run/troupe/commit/2b210e806c170a7c271eb58b576709f5ad1ec3d7))
* **event-store:** stopping a subscription waits for its thread, bounded ([1ecd201](https://github.com/troupe-run/troupe/commit/1ecd201eca7ed8d60ae8e7a1a5a51a09e793201e))
* **events:** don't take a late or pre-watch event for a missed write ([ef2142d](https://github.com/troupe-run/troupe/commit/ef2142d2d853878082bab914d138721332fdcb4c))
* **protocol:** catalogue events.subscription-polling from [#74](https://github.com/troupe-run/troupe/issues/74) ([6da20b8](https://github.com/troupe-run/troupe/commit/6da20b81ba4fb27663fe72b0941f49b0279803c6))
