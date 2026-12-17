# Changelog

## [0.4.0](https://github.com/troupe-run/troupe/compare/troupe-stage-local-v0.3.0...troupe-stage-local-v0.4.0) (2026-12-17)


### ⚠ BREAKING CHANGES

* Python 3.14 is no longer supported. Installing or syncing troupe on it is refused, naming the ">=3.15,<3.16" bound.

### Features

* support Python 3.15 only ([358c65b](https://github.com/troupe-run/troupe/commit/358c65b4f39e5503c81303586e5b007f146e37d3))

## [0.3.0](https://github.com/troupe-run/troupe/compare/troupe-stage-local-v0.2.0...troupe-stage-local-v0.3.0) (2026-12-04)


### ⚠ BREAKING CHANGES

* Python 3.12 and 3.13 are no longer supported. Installing or syncing troupe on them is refused, naming the bound. uv tool install downloads a supported Python.

### Features

* support Python 3.14 and 3.15, the current release and one before ([ee03749](https://github.com/troupe-run/troupe/commit/ee037496e0d4a45f6ecb4489f2f42c7aa2edcb22)), closes [#593](https://github.com/troupe-run/troupe/issues/593)

## [0.2.0](https://github.com/troupe-run/troupe/compare/troupe-stage-local-v0.1.0...troupe-stage-local-v0.2.0) (2026-11-19)


### Features

* audit every run's changes against its declared effects ([3f5e31e](https://github.com/troupe-run/troupe/commit/3f5e31e85ef2d2b4f421a75d4fd918cd7ee7ffb4))

## 0.1.0 (2026-11-01)


### Features

* **stages:** add the stage port and a local stage that refuses unless policy allows it ([9908c0c](https://github.com/troupe-run/troupe/commit/9908c0c15ba6170edd623ba519c1469b4108558f))
