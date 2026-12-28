# Changelog

## [0.5.0](https://github.com/troupe-run/troupe/compare/troupe-vcs-git-v0.4.0...troupe-vcs-git-v0.5.0) (2026-12-28)


### ⚠ BREAKING CHANGES

* **protocol:** troupe config set's path=value with no = is usage.invalid-value, exit 2 (was config.invalid, exit 1). perform's --input with no = is usage.invalid-value (was performance.input-refused). config.path-malformed exits 2 (was 1). usage.invalid-value's details.value is optional, absent when the value may hold a secret. A run's worktree directory that can't be deleted is the new error workspace.not-removed, details worktree and reason (was vcs.failed).

### Features

* **runs:** let a person do a flow's step and finish it with troupe done ([0c3b268](https://github.com/troupe-run/troupe/commit/0c3b26893b043d50ed29c7f499e90c3c83f89955)), refs [#901](https://github.com/troupe-run/troupe/issues/901)
* **vcs:** make, read and delete a person step's branch ([1e6a808](https://github.com/troupe-run/troupe/commit/1e6a8083bcff711e5e067da70da34242af924857))


### Bug Fixes

* **protocol:** name a usage error or a failed delete by its own code ([9d7a394](https://github.com/troupe-run/troupe/commit/9d7a39474fc55441174f5fab31dedf907b92dba1)), refs [#815](https://github.com/troupe-run/troupe/issues/815) [#817](https://github.com/troupe-run/troupe/issues/817) [#890](https://github.com/troupe-run/troupe/issues/890)

## [0.4.0](https://github.com/troupe-run/troupe/compare/troupe-vcs-git-v0.3.0...troupe-vcs-git-v0.4.0) (2026-12-17)


### ⚠ BREAKING CHANGES

* Python 3.14 is no longer supported. Installing or syncing troupe on it is refused, naming the ">=3.15,<3.16" bound.

### Features

* **runs:** carry an agent's paused run on as the same run ([e30090e](https://github.com/troupe-run/troupe/commit/e30090eaa811a44e8c00925972f92fdee26af0df)), closes [#653](https://github.com/troupe-run/troupe/issues/653)
* **sources:** resolve, check and conformance-test signal sources ([d820a2c](https://github.com/troupe-run/troupe/commit/d820a2c38b4dfdeb5e856c7025f3dd555f8c384e)), closes [#656](https://github.com/troupe-run/troupe/issues/656)
* support Python 3.15 only ([358c65b](https://github.com/troupe-run/troupe/commit/358c65b4f39e5503c81303586e5b007f146e37d3))

## [0.3.0](https://github.com/troupe-run/troupe/compare/troupe-vcs-git-v0.2.0...troupe-vcs-git-v0.3.0) (2026-12-04)


### ⚠ BREAKING CHANGES

* Python 3.12 and 3.13 are no longer supported. Installing or syncing troupe on them is refused, naming the bound. uv tool install downloads a supported Python.
* **runs:** approve and reject while a flow is driven, or going on in another clone, are refused with performance.running, and a refusal on a flow names its performance.
* **runs:** status's result requires performances; perform's started update requires steps; logs updates may be a step's start; performance.several-runs is gone from the catalogue; and perform exits 1, not 0, when a run succeeded but its performance failed.

### Features

* **runs:** carry a flow on, settle it whole, and read it back ([1f7e582](https://github.com/troupe-run/troupe/commit/1f7e582ff2452e03a992c3e9ba7d514285920da5)), closes [#124](https://github.com/troupe-run/troupe/issues/124)
* **runs:** decide a performance's commands with the flow decider ([5d1d133](https://github.com/troupe-run/troupe/commit/5d1d133d5c0b70a6ec406902f1ef0a0cb64cd724)), closes [#124](https://github.com/troupe-run/troupe/issues/124)
* support Python 3.14 and 3.15, the current release and one before ([ee03749](https://github.com/troupe-run/troupe/commit/ee037496e0d4a45f6ecb4489f2f42c7aa2edcb22)), closes [#593](https://github.com/troupe-run/troupe/issues/593)
* **workspaces:** build a worktree on earlier steps' work ([84978a0](https://github.com/troupe-run/troupe/commit/84978a06617cd377c65535e419eecaf11a536f56)), closes [#124](https://github.com/troupe-run/troupe/issues/124)


### Bug Fixes

* **vcs:** make git's per-call limit a 60 s hang guard ([#613](https://github.com/troupe-run/troupe/issues/613)) ([4a01167](https://github.com/troupe-run/troupe/commit/4a011678280e6df7f542fdc8de3fa20668cfde1b))


### Performance Improvements

* ask git each question once per command ([#604](https://github.com/troupe-run/troupe/issues/604)) ([a0a44ef](https://github.com/troupe-run/troupe/commit/a0a44efbed7eaf6d085edacf250ba9c3e4af3a25))

## [0.2.0](https://github.com/troupe-run/troupe/compare/troupe-vcs-git-v0.1.0...troupe-vcs-git-v0.2.0) (2026-11-19)


### Features

* audit every run's changes against its declared effects ([3f5e31e](https://github.com/troupe-run/troupe/commit/3f5e31e85ef2d2b4f421a75d4fd918cd7ee7ffb4))
* **vcs:** say whether a directory is in a repository ([09abe93](https://github.com/troupe-run/troupe/commit/09abe93e078ef6635ab10a4e240ca79ddc6a852e))


### Bug Fixes

* **vcs-git:** stat the branch's ref before the read that names it ([b4a017b](https://github.com/troupe-run/troupe/commit/b4a017b8b201ecfcca84bb3d9d45e4ade1ddbc18))
* **vcs:** judge root names only as far as the walk needs them ([14e5c1a](https://github.com/troupe-run/troupe/commit/14e5c1a4eeaf57c6260b126509e42a4c47a2e406)), closes [#388](https://github.com/troupe-run/troupe/issues/388)
* **vcs:** name an unborn branch as git will once it's born ([f60d21d](https://github.com/troupe-run/troupe/commit/f60d21db6c4946bf32729219abc576f65dbc3e4b)), closes [#388](https://github.com/troupe-run/troupe/issues/388)
* **vcs:** watch refs sharing the branch's name in the token ([a2ab9cb](https://github.com/troupe-run/troupe/commit/a2ab9cba27ef32861ce224eff67e7224e05c1395))


### Performance Improvements

* **vcs-git:** re-read the branch and HEAD in one git process ([5f5420a](https://github.com/troupe-run/troupe/commit/5f5420a5ab0b1f1a06077cce4927a867cf47a77f))

## 0.1.0 (2026-11-01)


### ⚠ BREAKING CHANGES

* **protocol:** error and notice detail keys that were snake_case are now camelCase (exitCode, limitBytes, waitedSeconds and the rest), and events.unknown-format's format detail is JSON text. Nothing outside this repository reads them.

### Features

* **config:** project config to files under .troupe/, replacing only the files troupe wrote ([#60](https://github.com/troupe-run/troupe/issues/60)) ([e2ac5c1](https://github.com/troupe-run/troupe/commit/e2ac5c1693bcac370fa7e5d0c6560f70456f5fa2))
* **protocol:** catalogue every error and notice code with closed details ([36f8241](https://github.com/troupe-run/troupe/commit/36f824164ede66cba5128ab7f79c2fb25a7af7c0))
* **vcs:** cache the branch and HEAD behind a token that sees every move ([#75](https://github.com/troupe-run/troupe/issues/75)) ([cceeee4](https://github.com/troupe-run/troupe/commit/cceeee41e40d618031ef6818922977bf1d4d0b72))
* **vcs:** make, fill, diff, apply and remove a run's worktree, and snapshot shared git state ([#51](https://github.com/troupe-run/troupe/issues/51)) ([6ba3ac5](https://github.com/troupe-run/troupe/commit/6ba3ac5c3381014ba7abe5c2b5ee1b77729885cc))
* **vcs:** mark a merged path resolved through the VCS port ([eabe7a1](https://github.com/troupe-run/troupe/commit/eabe7a12eccaba026fd7b8af1fb2268cb2747590))
* **vcs:** read branch, HEAD and what is committed through a VCS port ([4729252](https://github.com/troupe-run/troupe/commit/4729252008441c7fe66abb20330ca8e9f8f1e686))
* **vcs:** read the branch and HEAD again just after a change ([#75](https://github.com/troupe-run/troupe/issues/75)) ([54d9a94](https://github.com/troupe-run/troupe/commit/54d9a941dfe8c207d687522e3d31be30262a2d6e))
* **vcs:** report the sides a merge combined into a path ([#141](https://github.com/troupe-run/troupe/issues/141)) ([dbc699f](https://github.com/troupe-run/troupe/commit/dbc699f0c3043e07e65f5a110e948e899016f63d))
* **workspace:** add the event-store adapter packages and their import contracts ([6746785](https://github.com/troupe-run/troupe/commit/67467850696f4da6df5330c47e78133cdae4a38f))


### Bug Fixes

* **vcs:** don't refuse a theatre whose commit holds a file git would normalise ([#51](https://github.com/troupe-run/troupe/issues/51)) ([526682b](https://github.com/troupe-run/troupe/commit/526682b9e0d9425960d795a0ac8dc45d6f8d1caa))
* **vcs:** mark a path that holds only its base stage resolved ([0b69d7c](https://github.com/troupe-run/troupe/commit/0b69d7cc460d45f1f229144c77c4eb7cb27c88a3))
