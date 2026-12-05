# troupe-source-github

troupe's GitHub source: a signal source that reports what happens to a pull request on GitHub, or GitHub Enterprise.
It speaks the [source contract](../../contributing/sources.md) over standard input and output, builds on the
[plugin SDK](../../packages/troupe-plugin-sdk/README.md) and imports nothing else from troupe, and talks to GitHub's
GraphQL API with the standard library. It comes with troupe-run's base install.

```console
python -m troupe_source_github
```

troupe starts it when it checks the source `github` (`sources.github` in config; see
[Signal sources](../../docs/stagecraft/sources.md)). It emits every transition the contract names:

| Transition | Reached when | `at`, `by` |
|---|---|---|
| `opened` | The pull request exists | when it was created, its author |
| `ready` | It's out of draft, or left draft after the last check's state and went back | the last ready-for-review event; for one never a draft, when it was created and its author |
| `blocked` | It's open and GitHub won't merge it for a conflict, a failing required check or a missing required review | none: GitHub doesn't say when |
| `merged` | It's merged | when, and who merged it |
| `closed` | It's closed without merging, or was closed after the last check's state and reopened | the last close event, its actor |

A pending check, a branch that's behind, or a merge queue rule isn't `blocked`.

## The repository

A check names the repository as `owner/name`, or gives the theatre's remote: an HTTPS, `ssh://` or `git@host:` URL
on the endpoint's web host (`github.com` for `https://api.github.com`), with or without `.git`. A remote on another
host is `source.repo-unknown`.

## Talking to GitHub

One GraphQL query per check (plus one per further 100 of the last commit's checks, up to 500), sent to the endpoint with
`/graphql` added (for GitHub Enterprise's `https://<host>/api/v3`, `https://<host>/api/graphql`). The credential, from
`TROUPE_SOURCE_CREDENTIAL`, goes only there, as a bearer token. GitHub's GraphQL API needs one even for a public
repository. No redirect is followed. A proxy the environment names (`HTTPS_PROXY`, `NO_PROXY` and the rest) is used,
except for an endpoint on this machine (`localhost` or a literal loopback address, such as `127.0.0.1` or `[::1]`),
which is reached directly. HTTP 401 is `source.credential-refused`, a repository or pull request GitHub can't find is
`source.subject-not-found`, and anything else, including an answer missing a field the source reads, is
`source.unavailable`.

## Tests

The tests check every transition against canned GraphQL answers, and run troupe's source conformance suite against
the source pointed at a stand-in for GitHub's GraphQL API.
