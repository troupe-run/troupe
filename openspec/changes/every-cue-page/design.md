# Design: every-cue-page

## Context

`test_user_docs_pages_integration.py` runs `opening-night/first-performance.md` line by line. It reads each `sh`
block's lines with `sh_lines`, asserts they equal a list in the test, and runs each one: troupe in process through
`troupe.cli.main`, git as git, and an `export` as the variable it sets. A page's titled blocks (`title="critic.md"`)
are the files a reader saves, and the test writes them from the page. This design follows that pattern. See
proposal.md for why.

A prototype of the walkthrough, run before this design, recorded what each command prints. It found one bug,
troupe-run/troupe#767, and nothing else that differs from the specs or docs.

## Goals / Non-Goals

**Goals:**
- Every command on the page runs in the docs check, on all three platforms, with no account, model or network.
- Every line of output the page shows is checked against what troupe printed.

**Non-Goals:**
- `--rehearse`, which #673 covers.
- `wait-until`, and an agent asking or using `wait-for` mid-step. They raise the same kinds of cue the page already
  shows (a time a wait is due, a question, a pull request transition). The page links to where `build-a-flow.md`
  covers each.
- Fixing #767.

## Decisions

### D1. The scripted runner, with actors and the flow set from files

The page's actors run on the scripted runner, as the first run's offline path does, so a reader can follow it with
nothing to install. The reader saves three files from the page: `writer.yaml` and `reviewer.yaml`, each a whole actor
with its script, and `release.yaml`, the flow. One command sets all three:

```sh
troupe config set actors.writer=@writer.yaml actors.reviewer=@reviewer.yaml flows.release=@release.yaml
```

`config set` reads a group from a YAML file, so the page shows the flow as YAML, the way `build-a-flow.md` writes
flows.

*Alternatives:* writing the flow straight into `.troupe/flows/release.yaml` makes the next command print the
hand-edit sweep's notice ("a change by an unknown author"), which would distract from the walkthrough. Setting each
field with `config set` makes lines too long to read.

The reader then commits everything with `git add .`, so the theatre has no uncommitted paths and perform prints no
uncommitted-changes notice. After `troupe approve`, the page commits the work it kept before performing again.

### D2. The pull request is the flow's input; the repository is written in the flow

`wait-for`'s `pr` takes a reference, so the flow declares an input `pr` (a number) and the reader passes theirs with
`--input pr=12`. `repo` doesn't take a reference. The flow writes it out as `octo-org/my-app`, and the page tells the
reader to put their own repository there. Without `repo`, troupe would use the theatre's `origin` remote, which a new
repository doesn't have.

### D3. The GitHub source answers from a stand-in

The test serves `graphql_stand_in` (from `plugins/source-github/tests`, as `test_wait_for_example_end_to_end.py`
does) and sets `TROUPE_SOURCE_GITHUB_ENDPOINT` to it, with a made-up `GITHUB_TOKEN`. The real `github` source plugin
runs as its own process and asks the stand-in, so the whole source path runs. It answers "open" until the test
switches it to "merged by ada", between the page's two `troupe resume` lines. That stands for the reader merging the
pull request on GitHub, which the page says to do at that point.

### D4. Shown output is checked line by line, with ids and times masked

A `text` block straight after an `sh` block is what the last command in that `sh` block printed. The test checks
that the non-blank lines of the `text` block are lines of that command's standard output or standard error, in the
order it printed them, though not necessarily next to each other. Before comparing, it reads each performance's own
id as the one the page shows for it. Then it masks, in both, every other id: a whole run id as `<id>`, its first 8
characters as `<short>`. It also masks clock times (`10:10`, `2026-12-15 00:05`, a timestamp) as `<time>`. So a page
that names a run where troupe names the performance fails, and so does any other word that differs.

Checking a subset of lines, not the whole output, lets the page leave out the scripted runner's event lines and the
"follow it from another terminal" lines, which would make it hard to read. The test still runs every command.

*Alternative:* pinning the clock, as `pin_clock` does. A `wait-for`'s check time comes from the source plugin's own
process, which a pinned in-process clock doesn't reach. Masking treats every time the same way.

### D5. The zone is UTC in the test

`troupe resume`'s wait-for refusal names the zone (`checked 03:21 UTC`). The test sets `TZ=UTC`, which troupe reads
on every platform, so the shown line matches. The page doesn't tell the reader to set it.

### D6. Exit codes are part of the page

The page says which commands exit 4 (perform, the first resume, answer, the mid-step pause and the final resume all
leave the flow waiting) and which are refused with exit 1. The test asserts each code.

### D7. The page is `prerelease: true`

It describes 0.6.0 behaviour, which isn't in a release yet, as `build-a-flow.md` and `sources.md` do.

### D8. Its own test file

The test goes in `packages/troupe/tests/integration/test_user_docs_every_cue_integration.py`, marked `docs`, with
the page's name and command list in `user_docs_pages_shared.py`. `test_user_docs_pages_integration.py` is already
650 lines long, and this test needs the GitHub stand-in, which nothing else there uses.

## Risks / Trade-offs

- [The test's runtime: two performances of five steps, with a source plugin process at each `wait-for` check] →
  scripted runs take well under a second each. The prototype ran the whole page in seconds.
- [A shown line goes stale when troupe's wording changes] → that's the point: the docs check fails and names the line.
- [Masking hides a wrong time] → the masks replace only the time's form. The text around it, such as `waiting until`
  and `checked`, is still compared, and the test reads the two waits' lengths (10 and 15 minutes) from `troupe logs`.
