# Changelog

## [0.3.0](https://github.com/troupe-run/troupe/compare/troupe-identity-local-v0.2.0...troupe-identity-local-v0.3.0) (2026-12-17)


### ⚠ BREAKING CHANGES

* Python 3.14 is no longer supported. Installing or syncing troupe on it is refused, naming the ">=3.15,<3.16" bound.

### Features

* support Python 3.15 only ([358c65b](https://github.com/troupe-run/troupe/commit/358c65b4f39e5503c81303586e5b007f146e37d3))

## [0.2.0](https://github.com/troupe-run/troupe/compare/troupe-identity-local-v0.1.0...troupe-identity-local-v0.2.0) (2026-12-04)


### ⚠ BREAKING CHANGES

* Python 3.12 and 3.13 are no longer supported. Installing or syncing troupe on them is refused, naming the bound. uv tool install downloads a supported Python.

### Features

* support Python 3.14 and 3.15, the current release and one before ([ee03749](https://github.com/troupe-run/troupe/commit/ee037496e0d4a45f6ecb4489f2f42c7aa2edcb22)), closes [#593](https://github.com/troupe-run/troupe/issues/593)

## 0.1.0 (2026-11-01)


### Features

* **identity:** resolve who is acting through an ordered chain of sources ([c6ab0fb](https://github.com/troupe-run/troupe/commit/c6ab0fbc358309316a522e3e4bddbac6cb8722f3))
* **workspace:** add the event-store adapter packages and their import contracts ([6746785](https://github.com/troupe-run/troupe/commit/67467850696f4da6df5330c47e78133cdae4a38f))
