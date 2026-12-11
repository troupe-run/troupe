---
title: Watch GitHub for a flow
description: Signal sources, troupe's built-in GitHub source, its credential, and pointing it at GitHub Enterprise.
status: written
prerelease: true
---

A flow sometimes has to wait for something that happens outside troupe, such as a pull request merging. troupe asks a
**signal source** whether it has happened yet: a plugin that watches an outside system and reports what a pull
request has done, in terms that every source shares. troupe comes with one, `github`, for GitHub and GitHub
Enterprise. A [`wait-for`](build-a-flow.md#wait-for-a-pull-request), a flow's step or an agent's call mid-step, is
what asks one: when it starts, and once on each `troupe resume`, never in the background. `troupe status` and
`troupe logs` read what it last saw without asking again. This page is how to configure a source.

## What the GitHub source reports

The GitHub source says whether a pull request has reached one of five transitions, with the time and the account
GitHub gives:

| Transition | Reached when |
|---|---|
| `opened` | The pull request exists |
| `ready` | It's out of draft (a pull request never a draft is ready from when it was opened) |
| `blocked` | It's open and GitHub won't merge it: a conflict, a required check that failed, or a required review that's missing or has changes requested |
| `merged` | It's merged |
| `closed` | It's closed without merging |

A check that's still running isn't `blocked`, nor is a branch that's behind. A pull request that left draft, or was
closed, and then went back between two checks still counts as `ready` or `closed`.

Name the pull request by its number, and its repository as `owner/name`. Leave the repository out and troupe uses
your theatre's `origin` remote, on GitHub's host (`github.com` for the built-in source).

## The built-in source

troupe defines the `github` source for you:

| Field | Default |
|---|---|
| `endpoint` | `https://api.github.com` |
| `credential.env` | `GITHUB_TOKEN` |
| `credential.login` | `gh` |

The credential is only ever a reference, never the token: config is committed. When troupe checks the source, it reads
the token from `GITHUB_TOKEN` if that's set, and otherwise asks the GitHub CLI for its login's token
(`gh auth token --hostname github.com`). If you've run `gh auth login`, there's nothing to set. With neither, the source
has no token, and GitHub's API refuses to answer even for a public repository (`source.credential-refused`, naming
both ways to give it one). troupe hands the token to the source in the
source's own environment, never writes it anywhere, and shows it as `[credential]` in any error.

A token troupe can't send, such as one with a line ending copied in, is refused (`source.credential-invalid`), naming
where it came from. troupe doesn't fall back to `gh` when `GITHUB_TOKEN` holds a bad one.

## GitHub Enterprise

Point the source at your server's API, and the rest stays as it was. Config records the change, and
`.troupe/sources/github.yaml` shows what you set:

```sh
troupe config set sources.github.endpoint=https://ghe.example.com/api/v3
```

troupe then asks `gh` for its login to `ghe.example.com`, and the source queries
`https://ghe.example.com/api/graphql`. To keep the Enterprise token in a variable of its own:

```sh
troupe config set sources.github.credential.env=GHE_TOKEN
```

An endpoint must be `https`, unless it's on your own machine (`localhost` or a literal loopback address, such as
`127.0.0.1` or `[::1]`): troupe won't send a token over plain `http` to another machine (`source.insecure-endpoint`).

Behind a proxy, the source uses the one your environment names (`HTTPS_PROXY`, `NO_PROXY` and the rest), and the
certificates in `SSL_CERT_FILE` or `SSL_CERT_DIR` when Python's own store doesn't have yours. It reaches an endpoint
on your own machine directly, never through the proxy.

## Override it for yourself

Your environment overrides the theatre's config, field by field, without changing what the theatre shares:

| Variable | Overrides |
|---|---|
| `TROUPE_SOURCE_GITHUB_ENDPOINT` | `endpoint` |
| `TROUPE_SOURCE_GITHUB_CREDENTIAL_ENV` | `credential.env` |
| `TROUPE_SOURCE_GITHUB_CREDENTIAL_LOGIN` | `credential.login` |

An empty variable counts as unset. One set to something its field doesn't accept is refused
(`source.invalid-value`), naming the variable but never its value.

troupe knows only the `github` source for now. Config refuses any other name under `sources`, naming the ones there
are.
