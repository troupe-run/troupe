# Source: troupe-run/infrastructure. Change it there; copies in other repositories are delivered.
"""The force-push rules (spec: pull-requests; worker-force-push design D1-D5): an agent
force-pushes only its own pull request's branch, with a lease on its tip, judged against GitHub.

Part of the guard, split from scripts/guard.py to keep each file short enough to review in one read
(#350; split-guard-modules design D1). scripts/guard.py is the entry point the hooks and workflows
run; it imports this module and re-exports what other scripts read. Standard library only, like the
rest of the guard."""

from __future__ import annotations

import json
import re
import shlex
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from guard_facts import ALLOW, Decision, current_branch, git
from guard_gh_words import normalise_repository, throwaway_kind
from guard_pr import REVIEW_LOOKUP_TIMEOUT_SECONDS
from guard_shell import _git_subcommand, _program

# --- force-pushes (spec: pull-requests; worker-force-push design D1-D5) ----------------------

FORCE_RULE = "force-push"
"""Refuses an agent's force-push but one lease on its own pull request's branch (#452)."""
PUSH_FORCE_OPTIONS = ("force", "force-with-lease", "force-if-includes", "mirror")
"""git push's long options that can rewrite a remote branch. git accepts any unambiguous prefix of
a long option, so a prefix of one of these is judged as it (design D1)."""
PUSH_VALUE_OPTIONS = ("repo", "receive-pack", "exec", "push-option")
"""git push's long options that take the next word as their value when given without '='."""
PUSH_SHORT_VALUE_OPTIONS = "o"
"""git push's short options that take a value: -o <option>, the rest of the cluster or the next
word."""
FULL_SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
PUSH_TARGET_QUERY = (
    "query($owner: String!, $name: String!, $qualified: String!, $branch: String!) { "
    "repository(owner: $owner, name: $name) { defaultBranchRef { name } "
    "ref(qualifiedName: $qualified) { target { oid } branchProtectionRule { pattern } "
    "rules(first: 1) { totalCount } } "
    "pullRequests(headRefName: $branch, states: OPEN, first: 20) { "
    "nodes { number headRepository { nameWithOwner } } } } }"
)
"""Everything the allowed force-push depends on, in one read (design D3)."""


class PushLookupError(Exception):
    """What a force-push depends on couldn't be read from GitHub, so it's refused (design D4)."""


@dataclass(frozen=True)
class PushTarget:
    """A branch on GitHub, as the allowed force-push needs it (design D3)."""

    default_branch: str
    tip: str | None
    """The branch's tip commit on GitHub; None when there's no such branch."""
    protected: bool
    """A ruleset or a branch protection rule applies to the branch."""
    pull_requests: tuple[int, ...]
    """Open pull requests from the branch, in the same repository."""


_PUSH_TARGETS: dict[tuple[str, str], PushTarget] = {}
"""What each (repository, branch) read returned in this process, so the refusal check and the grant
read GitHub once between them (design D4)."""


def read_push_target(repository: str, branch: str) -> PushTarget:
    """The branch's tip, protection and open pull requests, and the repository's default branch,
    read through the session's own gh. Any failure raises PushLookupError (design D4)."""
    owner, _, name = repository.partition("/")
    executable = shutil.which("gh")
    if executable is None:
        raise PushLookupError("gh wasn't found on PATH")
    try:
        result = subprocess.run(
            [executable, "api", "graphql", "-f", f"query={PUSH_TARGET_QUERY}",
             "-f", f"owner={owner}", "-f", f"name={name}",
             "-f", f"qualified=refs/heads/{branch}", "-f", f"branch={branch}"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
            timeout=REVIEW_LOOKUP_TIMEOUT_SECONDS,
        )  # fmt: skip
    except subprocess.TimeoutExpired:
        raise PushLookupError(
            f"gh took more than {REVIEW_LOOKUP_TIMEOUT_SECONDS:g} second(s)"
        ) from None
    if result.returncode != 0:
        raise PushLookupError(f"gh exited with {result.returncode}")
    try:
        answer = json.loads(result.stdout)
    except ValueError:
        raise PushLookupError("gh's answer isn't JSON") from None
    data = answer.get("data") if isinstance(answer, dict) else None
    found = data.get("repository") if isinstance(data, dict) else None
    if not isinstance(found, dict):
        raise PushLookupError(f"GitHub's answer has no repository {repository}")
    return _push_target(found, repository)


def _cached_push_target(repository: str, branch: str) -> PushTarget:
    """read_push_target, once per (repository, branch) in this process (design D4)."""
    key = (repository.lower(), branch)
    if key not in _PUSH_TARGETS:
        _PUSH_TARGETS[key] = read_push_target(repository, branch)
    return _PUSH_TARGETS[key]


def _push_target(found: Mapping[str, object], repository: str) -> PushTarget:
    """Read the repository node; anything not in the query's shape raises PushLookupError."""
    default = found.get("defaultBranchRef")
    default_name = default.get("name") if isinstance(default, dict) else None
    if not isinstance(default_name, str):
        raise PushLookupError("GitHub's answer has no default branch")
    ref = found.get("ref")
    tip: str | None = None
    protected = False
    if ref is not None:
        if not isinstance(ref, dict):
            raise PushLookupError("GitHub's answer has a malformed branch")
        commit = ref.get("target")
        oid = commit.get("oid") if isinstance(commit, dict) else None
        rules = ref.get("rules")
        count = rules.get("totalCount") if isinstance(rules, dict) else None
        if not isinstance(oid, str) or not isinstance(count, int):
            raise PushLookupError("GitHub's answer has a malformed branch")
        tip = oid.lower()
        protected = count > 0 or ref.get("branchProtectionRule") is not None
    connection = found.get("pullRequests")
    nodes = connection.get("nodes") if isinstance(connection, dict) else None
    if not isinstance(nodes, list):
        raise PushLookupError("GitHub's answer has no pull requests list")
    numbers: list[int] = []
    for node in nodes:
        if not isinstance(node, dict) or not isinstance(node.get("number"), int):
            raise PushLookupError("GitHub's answer has a malformed pull request")
        head = node.get("headRepository")
        head_name = head.get("nameWithOwner") if isinstance(head, dict) else None
        if isinstance(head_name, str) and head_name.lower() == repository.lower():
            numbers.append(node["number"])
    return PushTarget(default_name, tip, protected, tuple(numbers))


@dataclass(frozen=True)
class _PushWords:
    """A git push read word by word: its options, in order, and its positional words."""

    options: tuple[str, ...]
    positionals: tuple[str, ...]
    forces: bool


def _long_name(option: str) -> str:
    return option[2:].partition("=")[0]


def _is_force_long(name: str) -> bool:
    return bool(name) and any(full.startswith(name) for full in PUSH_FORCE_OPTIONS)


def _is_lease(name: str) -> bool:
    """--force-with-lease, or a prefix git reads as it (--force-w and longer)."""
    return name.startswith("force-w") and "force-with-lease".startswith(name)


def _read_push(rest: Sequence[str]) -> _PushWords:
    """Split git push's arguments into options and positionals, and say whether it can force
    (design D1)."""
    options: list[str] = []
    positionals: list[str] = []
    forces = False
    index = 0
    while index < len(rest):
        word = rest[index]
        if word == "--":
            options.append(word)  # nothing may be added to the allowed shape, -- included (D2)
            positionals.extend(rest[index + 1 :])
            break
        if word.startswith("--"):
            options.append(word)
            name = _long_name(word)
            if not name.startswith("no-") and _is_force_long(name):
                forces = True
            if "=" not in word and name in PUSH_VALUE_OPTIONS and index + 1 < len(rest):
                index += 1
                options.append(rest[index])
        elif word.startswith("-") and word != "-":
            options.append(word)
            for position, letter in enumerate(word[1:]):
                if letter == "f":
                    forces = True
                if letter in PUSH_SHORT_VALUE_OPTIONS:
                    if position == len(word) - 2 and index + 1 < len(rest):
                        index += 1
                        options.append(rest[index])
                    break
        else:
            positionals.append(word)
        index += 1
    if any(word.startswith("+") for word in positionals[1:]):
        forces = True
    return _PushWords(tuple(options), tuple(positionals), forces)


def _push_directory(globals_: Sequence[str], cwd: Path) -> Path:
    """Where git runs: cwd, moved by each -C in turn."""
    directory = cwd
    for index, option in enumerate(globals_):
        if option == "-C" and index + 1 < len(globals_):
            directory = directory / globals_[index + 1]
    return directory


def _remote_repository(directory: Path, remote: str) -> str | None:
    """The owner/name on github.com a remote (by name, or a URL) points at; None otherwise."""
    url = remote
    if normalise_repository(remote) is None or "/" not in remote:
        try:
            url = git(directory, "remote", "get-url", remote, check=False)
        except OSError:
            return None
    named = normalise_repository(url) if url else None
    if named is None or named[0] != "github.com":
        return None
    return f"{named[1]}/{named[2]}"


def _local_default_branch(directory: Path) -> str:
    """origin's default branch as this clone last saw it (origin/HEAD), or main. GitHub's answer
    is checked later; this only names the refusal before any read (design D3)."""
    try:
        head = git(directory, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD",
                   check=False)  # fmt: skip
    except OSError:
        head = ""
    return head.removeprefix("origin/") or "main"


def _branch_of(directory: Path) -> str | None:
    try:
        return current_branch(directory)
    except RuntimeError, OSError:
        return None


def _push_command(directory_words: Sequence[str], branch: str, sha: str) -> str:
    prefix = "git " + " ".join(shlex.quote(word) for word in directory_words)
    return f"{prefix.rstrip()} push --force-with-lease={branch}:{sha} origin {branch}"


def _lease_fix(directory: Path, directory_words: Sequence[str], branch: str) -> str:
    """The allowed command with origin/<branch>'s SHA written out: the tip this clone last fetched,
    never GitHub's live one (design D3)."""
    try:
        sha = git(directory, "rev-parse", "--verify", "--quiet",
                  f"refs/remotes/origin/{branch}^{{commit}}", check=False)  # fmt: skip
    except OSError:
        sha = ""
    if not FULL_SHA.fullmatch(sha):
        return (
            f"Fetch first (git fetch origin {branch}) and look at what's on it, then run "
            f"{_push_command(directory_words, branch, '<the full SHA of origin/' + branch + '>')}."
        )
    return (
        f"Run {_push_command(directory_words, branch, sha)} (the SHA is origin/{branch}, the tip "
        "you last fetched; check that's the one you mean to replace)."
    )


def _force_refusal(problem: str, fix: str) -> Decision:
    return Decision(FORCE_RULE, problem, fix)


def _branch_refusal(directory: Path, checked_out: str | None, refspecs: Sequence[str]) -> Decision:
    """The branch the push rewrites: the checked-out one, never the default (design D3 step 3)."""
    if checked_out is None:
        return _force_refusal(
            "no branch is checked out where this push runs, so there's no pull request branch to "
            "force-push.",
            "Check out your change's branch, or ask the owner.",
        )
    named = None
    if len(refspecs) == 1:
        named = refspecs[0].lstrip("+").partition(":")[2] or refspecs[0].lstrip("+")
        named = named.removeprefix("refs/heads/")
    rewritten = named if named not in (None, "HEAD") else checked_out
    if rewritten == _local_default_branch(directory):
        return _force_refusal(
            f"{rewritten} is the default branch, which changes only through a merged pull request.",
            "Push your work to a branch of its own and open a pull request.",
        )
    if rewritten != checked_out:
        return _force_refusal(
            f"this push rewrites {rewritten}, but a worker force-pushes only the branch it has "
            f"checked out ({checked_out}).",
            "Run the push from that branch's own worktree, or ask the owner.",
        )
    return ALLOW


def _shape_refusal(
    push: _PushWords, extra_globals: bool, branch: str, fix: str
) -> tuple[Decision, str]:
    """The one allowed shape, and the SHA its lease names (design D2)."""
    leases = [option for option in push.options if _is_lease(_long_name(option))]
    if not leases:
        problem = "a force-push without a lease can overwrite commits someone else pushed."
        return _force_refusal(problem, fix), ""
    lease_branch, colon, expected = leases[0].partition("=")[2].partition(":")
    if len(leases) > 1 or not colon or not FULL_SHA.fullmatch(expected.lower()):
        return _force_refusal(
            "a lease without a full SHA written out is checked against the remote-tracking ref, "
            "which any fetch quietly brings up to date, so it doesn't prove you saw the tip you'd "
            "overwrite.",
            fix,
        ), ""
    if lease_branch != branch:
        return _force_refusal(
            f"the lease names {lease_branch or 'no branch'}, but the branch checked out is "
            f"{branch}; a worker force-pushes only that branch.",
            fix,
        ), ""
    remote = push.positionals[0] if push.positionals else "origin"
    if remote != "origin":
        problem = f"this force-push goes to {remote}; the guard checks only a push to origin."
        return _force_refusal(problem, fix), ""
    others = [o for o in push.options if o not in leases and o != "--force-if-includes"]
    exact = _long_name(leases[0]) == "force-with-lease" and not others and not extra_globals
    if not exact or list(push.positionals[1:]) not in ([branch], [f"HEAD:{branch}"]):
        problem = "a force-push is allowed only in one exact shape, with nothing added."
        return _force_refusal(problem, fix), ""
    return ALLOW, expected.lower()


def _github_refusal(repository: str | None, branch: str, expected: str) -> Decision:
    """What GitHub says about the branch (design D3 step 6, D4)."""
    if repository is None:
        return _force_refusal(
            "origin doesn't name a repository on github.com, so the guard can't tell which "
            "repository the push would rewrite.",
            "Ask the owner.",
        )
    try:
        target = _cached_push_target(repository, branch)
    except PushLookupError as error:
        return _force_refusal(
            f"{branch} in {repository} couldn't be read from GitHub ({error}), so the force-push "
            "can't be checked.",
            "Check gh's login and network and run it again, or ask the owner.",
        )
    if branch == target.default_branch:
        return _force_refusal(
            f"{branch} is {repository}'s default branch, which changes only through a merged pull "
            "request.",
            "Push your work to a branch of its own and open a pull request.",
        )
    if target.protected:
        return _force_refusal(
            f"GitHub protects {branch} in {repository} (a ruleset or branch protection), so it "
            "belongs to the App that writes it, or to the owner.",
            "Ask the owner.",
        )
    if not target.pull_requests:
        return _force_refusal(
            f"{branch} has no open pull request in {repository}.",
            "Open the draft pull request first (gh pr create --draft), or ask the owner.",
        )
    if target.tip is None:
        return _force_refusal(
            f"{branch} isn't on GitHub, so there's nothing to force.",
            f"Push it without force: git push -u origin {branch}.",
        )
    if target.tip != expected:
        return _force_refusal(
            f"the lease names {expected[:7]}, but {branch}'s tip on GitHub is {target.tip[:7]}: "
            "someone pushed since.",
            f"Fetch (git fetch origin {branch}), look at what's new "
            f"(git log {expected[:12]}..origin/{branch}), rebase onto it, then run the push again "
            f"with the lease on origin/{branch}'s new SHA (git rev-parse origin/{branch}).",
        )
    return ALLOW


def judge_force_push(words: Sequence[str], cwd: Path) -> tuple[Decision, bool]:
    """A git push that can rewrite a remote branch: allowed only as a lease on the full tip of the
    checked-out branch's own open pull request (spec: pull-requests; design D1-D4). The
    second value is True only for that allowed shape, which may be granted (design D5)."""
    program, args = _program(words)
    globals_, sub, rest = _git_subcommand(args)
    push = _read_push(rest)
    if program != "git" or sub != "push" or not push.forces:
        return ALLOW, False
    directory = _push_directory(globals_, cwd)
    remote = push.positionals[0] if push.positionals else "origin"
    repository = _remote_repository(directory, remote)
    if throwaway_kind(repository) == "deletable":
        return ALLOW, False
    checked_out = _branch_of(directory)
    refused = _branch_refusal(directory, checked_out, push.positionals[1:])
    if refused.refused or checked_out is None:
        return refused, False
    directory_words = list(globals_) if len(globals_) == 2 and globals_[0] == "-C" else []
    fix = _lease_fix(directory, directory_words, checked_out)
    refused, expected = _shape_refusal(
        push, bool(globals_) and not directory_words, checked_out, fix
    )
    if refused.refused:
        return refused, False
    refused = _github_refusal(repository, checked_out, expected)
    return refused, not refused.refused


def force_push(words: Sequence[str], cwd: Path) -> Decision:
    return judge_force_push(words, cwd)[0]
