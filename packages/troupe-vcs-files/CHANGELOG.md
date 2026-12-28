# Changelog

## [0.5.0](https://github.com/troupe-run/troupe/compare/troupe-vcs-files-v0.4.0...troupe-vcs-files-v0.5.0) (2026-12-28)


### Features

* **runs:** let a person do a flow's step and finish it with troupe done ([0c3b268](https://github.com/troupe-run/troupe/commit/0c3b26893b043d50ed29c7f499e90c3c83f89955)), refs [#901](https://github.com/troupe-run/troupe/issues/901)
* **vcs:** make, read and delete a person step's branch ([1e6a808](https://github.com/troupe-run/troupe/commit/1e6a8083bcff711e5e067da70da34242af924857))

## [0.4.0](https://github.com/troupe-run/troupe/compare/troupe-vcs-files-v0.3.0...troupe-vcs-files-v0.4.0) (2026-12-17)


### ⚠ BREAKING CHANGES

* Python 3.14 is no longer supported. Installing or syncing troupe on it is refused, naming the ">=3.15,<3.16" bound.

### Features

* **runs:** carry an agent's paused run on as the same run ([e30090e](https://github.com/troupe-run/troupe/commit/e30090eaa811a44e8c00925972f92fdee26af0df)), closes [#653](https://github.com/troupe-run/troupe/issues/653)
* **sources:** resolve, check and conformance-test signal sources ([d820a2c](https://github.com/troupe-run/troupe/commit/d820a2c38b4dfdeb5e856c7025f3dd555f8c384e)), closes [#656](https://github.com/troupe-run/troupe/issues/656)
* support Python 3.15 only ([358c65b](https://github.com/troupe-run/troupe/commit/358c65b4f39e5503c81303586e5b007f146e37d3))

## [0.3.0](https://github.com/troupe-run/troupe/compare/troupe-vcs-files-v0.2.0...troupe-vcs-files-v0.3.0) (2026-12-04)


### ⚠ BREAKING CHANGES

* Python 3.12 and 3.13 are no longer supported. Installing or syncing troupe on them is refused, naming the bound. uv tool install downloads a supported Python.
* **runs:** approve and reject while a flow is driven, or going on in another clone, are refused with performance.running, and a refusal on a flow names its performance.

### Features

* **runs:** decide a performance's commands with the flow decider ([5d1d133](https://github.com/troupe-run/troupe/commit/5d1d133d5c0b70a6ec406902f1ef0a0cb64cd724)), closes [#124](https://github.com/troupe-run/troupe/issues/124)
* support Python 3.14 and 3.15, the current release and one before ([ee03749](https://github.com/troupe-run/troupe/commit/ee037496e0d4a45f6ecb4489f2f42c7aa2edcb22)), closes [#593](https://github.com/troupe-run/troupe/issues/593)
* **workspaces:** build a worktree on earlier steps' work ([84978a0](https://github.com/troupe-run/troupe/commit/84978a06617cd377c65535e419eecaf11a536f56)), closes [#124](https://github.com/troupe-run/troupe/issues/124)


### Performance Improvements

* ask git each question once per command ([#604](https://github.com/troupe-run/troupe/issues/604)) ([a0a44ef](https://github.com/troupe-run/troupe/commit/a0a44efbed7eaf6d085edacf250ba9c3e4af3a25))

## [0.2.0](https://github.com/troupe-run/troupe/compare/troupe-vcs-files-v0.1.0...troupe-vcs-files-v0.2.0) (2026-11-19)


### Features

* audit every run's changes against its declared effects ([3f5e31e](https://github.com/troupe-run/troupe/commit/3f5e31e85ef2d2b4f421a75d4fd918cd7ee7ffb4))
* **vcs:** say whether a directory is in a repository ([09abe93](https://github.com/troupe-run/troupe/commit/09abe93e078ef6635ab10a4e240ca79ddc6a852e))

## 0.1.0 (2026-11-01)


### Features

* **vcs:** make, fill, diff, apply and remove a run's worktree, and snapshot shared git state ([#51](https://github.com/troupe-run/troupe/issues/51)) ([6ba3ac5](https://github.com/troupe-run/troupe/commit/6ba3ac5c3381014ba7abe5c2b5ee1b77729885cc))
* **vcs:** mark a merged path resolved through the VCS port ([eabe7a1](https://github.com/troupe-run/troupe/commit/eabe7a12eccaba026fd7b8af1fb2268cb2747590))
* **vcs:** read branch, HEAD and what is committed through a VCS port ([4729252](https://github.com/troupe-run/troupe/commit/4729252008441c7fe66abb20330ca8e9f8f1e686))
* **vcs:** report the sides a merge combined into a path ([#141](https://github.com/troupe-run/troupe/issues/141)) ([dbc699f](https://github.com/troupe-run/troupe/commit/dbc699f0c3043e07e65f5a110e948e899016f63d))
* **workspace:** add the event-store adapter packages and their import contracts ([6746785](https://github.com/troupe-run/troupe/commit/67467850696f4da6df5330c47e78133cdae4a38f))


### Bug Fixes

* **vcs:** don't refuse a theatre whose commit holds a file git would normalise ([#51](https://github.com/troupe-run/troupe/issues/51)) ([526682b](https://github.com/troupe-run/troupe/commit/526682b9e0d9425960d795a0ac8dc45d6f8d1caa))
