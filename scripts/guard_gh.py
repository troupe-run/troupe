# Source: troupe-run/infrastructure. Change it there; copies in other repositories are delivered.
"""The gh rules: the reads, writes and owner-only commands gh-allow-list knows, gh api and GraphQL
equivalents, the hold label, help requests, and guard-tamper (spec: development-workflow).

Part of the guard, split from scripts/guard.py to keep each file short enough to review in one read
(#350; split-guard-modules design D1). scripts/guard.py is the entry point the hooks and workflows
run; it imports this module and re-exports what other scripts read. Standard library only, like the
rest of the guard."""

from __future__ import annotations

import re
import urllib.parse
from collections.abc import Sequence
from pathlib import Path

from guard_facts import ALLOW, GUARD_DIR, SHELL_EXPANSION, TAMPER_RULE, Decision
from guard_gh_words import (
    _SEG,
    GH_REPO_GROUPS,
    GH_REPO_VALUE_FLAGS,
    _api_endpoint,
    _api_fields,
    _api_method,
    _api_repository_as_written,
    _gh_repository,
    _graphql_queries,
    _judged_live,
    _positionals,
    _read_named,
    graphql_mutations,
    read_gh,
    throwaway_kind,
)
from guard_pr import review_resolve_decision
from guard_shell import _program

# The gh allow-list (spec: development-workflow, "Agents don't act as the owner" and "Agents' gh
# commands are allow-listed"; refuse-admin-merge design D1-D5). Every gh command in a session is
# classified against this table. Its evidence is a survey of the gh commands agents ran in 13
# earlier sessions (design D4). To allow something new, add it here, by pull request.

GH_READS = frozenset(
    {
        ("pr", "view"), ("pr", "list"), ("pr", "checks"), ("pr", "diff"), ("pr", "status"),
        ("issue", "view"), ("issue", "list"), ("issue", "status"),
        ("run", "list"), ("run", "view"), ("run", "watch"), ("run", "download"),
        ("repo", "view"), ("repo", "list"), ("repo", "clone"),
        ("label", "list"),
        ("project", "view"), ("project", "list"), ("project", "item-list"),
        ("project", "field-list"),
        ("workflow", "list"), ("workflow", "view"),
        ("release", "list"), ("release", "view"),
        ("secret", "list"), ("variable", "list"),
        ("ruleset", "list"), ("ruleset", "view"), ("ruleset", "check"),
        ("auth", "status"),
        # Waits for a pull request's events and prints them. It creates or reuses a subscription on
        # the account, which expires on its own and touches no repository (allow-event-listen
        # design D1; owner, 2026-12-05, #477). gh event subscription stays unlisted.
        ("event", "listen"),
    }
)  # fmt: skip
GH_WORKFLOW_WRITES = frozenset(
    {
        ("pr", "create"), ("pr", "edit"), ("pr", "ready"), ("pr", "close"), ("pr", "reopen"),
        ("pr", "comment"), ("pr", "checkout"),
        ("issue", "create"), ("issue", "comment"), ("issue", "edit"), ("issue", "close"),
        ("issue", "reopen"),
        ("project", "item-add"), ("project", "item-edit"), ("project", "item-archive"),
        ("workflow", "run"), ("run", "rerun"), ("run", "cancel"),
    }
)  # fmt: skip
# What the hook grants, so it runs without a prompt or auto mode's check (guard-grants-gh
# design D1). A grant skips auto mode's classifier entirely, so this is narrower than the
# allow-list: checking out, starting or stopping runs, and reads that write local files anywhere
# keep Claude Code's own check, and so does gh api. Merging isn't an agent's at all (GH_OWNER_ONLY).
GH_NOT_GRANTED = frozenset(
    {("pr", "checkout"), ("workflow", "run"), ("run", "rerun"), ("run", "cancel"),
     ("run", "download"), ("repo", "clone")}
)  # fmt: skip
GH_GRANTED = (GH_READS | GH_WORKFLOW_WRITES) - GH_NOT_GRANTED
GH_OWNER_ONLY = {
    # Any merge, not only --admin: on a pull request blocked by an open review conversation,
    # gh pr merge turns on auto-merge, which lands it later with no look from the owner
    # (review-findings-by-severity design D5a). A throwaway repository's stays exempt.
    ("pr", "merge"): "merge",
    ("secret", "set"): "admin", ("secret", "delete"): "admin",
    ("variable", "set"): "admin", ("variable", "delete"): "admin",
    ("repo", "create"): "admin", ("repo", "edit"): "admin", ("repo", "rename"): "admin",
    ("repo", "archive"): "admin", ("repo", "unarchive"): "admin", ("repo", "delete"): "admin",
    ("repo", "transfer"): "admin",
    ("issue", "transfer"): "admin", ("issue", "delete"): "admin",
    ("label", "create"): "admin", ("label", "edit"): "admin", ("label", "delete"): "admin",
    ("label", "clone"): "admin",
    ("project", "create"): "admin", ("project", "delete"): "admin", ("project", "edit"): "admin",
    ("project", "close"): "admin", ("project", "copy"): "admin", ("project", "link"): "admin",
    ("project", "unlink"): "admin", ("project", "mark-template"): "admin",
    ("project", "field-create"): "admin", ("project", "field-delete"): "admin",
    ("auth", "token"): "credentials", ("auth", "login"): "credentials",
    ("auth", "logout"): "credentials", ("auth", "refresh"): "credentials",
    ("auth", "switch"): "credentials", ("auth", "setup-git"): "credentials",
}  # fmt: skip
_REPO = rf"repos/{_SEG}/{_SEG}"
_WRITES = frozenset({"POST", "PUT", "PATCH", "DELETE"})
GH_API_WORKFLOW_WRITES = tuple(
    (re.compile(pattern), frozenset(methods))
    for pattern, methods in (
        (rf"{_REPO}/issues/{_SEG}/comments", {"POST"}),
        (rf"{_REPO}/issues/{_SEG}/labels(/{_SEG})?", {"POST", "DELETE"}),
        (rf"{_REPO}/issues/{_SEG}/sub_issues", {"POST"}),
        (rf"{_REPO}/issues/{_SEG}/sub_issue", {"DELETE"}),
        (rf"{_REPO}/issues/{_SEG}", {"PATCH"}),
        (rf"{_REPO}/pulls/{_SEG}/comments", {"POST"}),
        (rf"{_REPO}/pulls/{_SEG}/reviews", {"POST"}),
    )
)
GH_API_OWNER_ONLY = tuple(
    (re.compile(pattern), group)
    for pattern, group in (
        (rf"{_REPO}/pulls/{_SEG}/merge", "merge"),
        (rf"{_REPO}/actions/runs/{_SEG}/pending_deployments", "deployment"),
        (rf"({_REPO}|orgs/{_SEG})/rulesets(/.*)?", "gates"),
        (rf"{_REPO}/branches/.+/protection(/.*)?", "gates"),
        (rf"{_REPO}/environments(/.*)?", "gates"),
        (rf"{_REPO}", "admin"),
        (
            rf"{_REPO}/(pages|labels|collaborators|private-vulnerability-reporting|hooks)(/.*)?",
            "admin",
        ),
        (rf"orgs/{_SEG}", "admin"),
        (rf"orgs/{_SEG}/(issue-types|members|teams)(/.*)?", "admin"),
        (r".*/(secrets|variables)(/.*)?", "admin"),
    )
)
# Every everyday write has one way to do it, its gh command, so no GraphQL mutation is allowed
# (guard-issue-mutations design D1). Add one here only for a write gh can't do.
GH_MUTATIONS_ALLOWED: frozenset[str] = frozenset()
# Writes gh can't do, allowed only when the guard has read what they act on. Resolving a review
# conversation has no gh command and no REST endpoint (checked against gh 2.103.3), so this is its
# one way; it's allowed for a nit the review opened, and nothing else (review-findings-by-severity
# design D5). unresolveReviewThread isn't here: reopening a conversation is the owner's.
GH_MUTATIONS_CONDITIONAL = frozenset({"resolveReviewThread"})
# The allowed command that does what a refused mutation does, named in its refusal's fix (design
# D2): its gh command or, for a write gh has no command for, its one gh api call
# (guard-names-thread-reply-route design D1). Only commands the guard allows; a mutation whose gh
# command is refused or owner-only has no entry. Each name was checked against GitHub's GraphQL
# schema on 2026-10-13.
GH_MUTATION_EQUIVALENTS: dict[str, tuple[str, ...]] = {
    "updateIssue": ("gh issue edit <n>", "gh issue close <n>", "gh issue reopen <n>"),
    "updateIssueIssueType": ("gh issue edit <n> --type <name>",),
    # A blocker in another repository is named by its issue URL; gh refuses owner/repo#m
    # (xrepo-blocked-by design D2).
    "addBlockedBy": (
        "gh issue edit <n> --add-blocked-by <m>",
        "gh issue edit <n> -R <owner>/<repo> --add-blocked-by <issue URL>",
    ),
    "removeBlockedBy": (
        "gh issue edit <n> --remove-blocked-by <m>",
        "gh issue edit <n> -R <owner>/<repo> --remove-blocked-by <issue URL>",
    ),
    "addSubIssue": ("gh issue edit <n> --add-sub-issue <m>",),
    "removeSubIssue": ("gh issue edit <n> --remove-sub-issue <m>",),
    "addComment": ("gh issue comment <n>", "gh pr comment <n>"),
    "addProjectV2ItemById": ("gh project item-add <number> --owner <org> --url <url>",),
    "updateProjectV2ItemFieldValue": (
        "gh project item-edit --id <item> --field-id <field> --project-id <project> --text <value>",
    ),
    "addLabelsToLabelable": (
        "gh issue edit <n> --add-label <name>", "gh pr edit <n> --add-label <name>",
    ),
    "removeLabelsFromLabelable": (
        "gh issue edit <n> --remove-label <name>", "gh pr edit <n> --remove-label <name>",
    ),
    "addAssigneesToAssignable": (
        "gh issue edit <n> --add-assignee <login>", "gh pr edit <n> --add-assignee <login>",
    ),
    "removeAssigneesFromAssignable": (
        "gh issue edit <n> --remove-assignee <login>", "gh pr edit <n> --remove-assignee <login>",
    ),
    "closeIssue": ("gh issue close <n>",),
    "reopenIssue": ("gh issue reopen <n>",),
    "createIssue": ("gh issue create --title <title> --body-file <file>",),
    "closePullRequest": ("gh pr close <n>",),
    "reopenPullRequest": ("gh pr reopen <n>",),
    "markPullRequestReadyForReview": ("gh pr ready <n>",),
    "convertPullRequestToDraft": ("gh pr ready <n> --undo",),
    "updatePullRequest": ("gh pr edit <n>",),
    "createPullRequest": ("gh pr create --title <title> --body-file <file>",),
    "addPullRequestReviewThreadReply": (
        "gh api -X POST repos/<owner>/<repo>/pulls/<n>/comments -F in_reply_to=<comment id> "
        "-f body=<text>",
    ),
}  # fmt: skip
# Refused gh api writes that have an allowed way, as (endpoint, methods, the allowed command filled
# in from the endpoint's groups), named in the refusal's fix (guard-names-thread-reply-route
# design D2). Only commands the guard allows.
GH_API_EQUIVALENTS = tuple(
    (re.compile(pattern), frozenset(methods), template)
    for pattern, methods, template in (
        (
            rf"repos/(?P<owner>{_SEG})/(?P<repo>{_SEG})/pulls/(?P<n>{_SEG})/comments/"
            rf"(?P<comment_id>{_SEG})/replies",
            {"POST"},
            "gh api -X POST repos/{owner}/{repo}/pulls/{n}/comments -F in_reply_to={comment_id} "
            "-f body=<text>",
        ),
        # The REST dependencies write names the blocker by its internal id, so the fix can't
        # fill in its URL (xrepo-blocked-by design D2).
        (
            rf"repos/(?P<owner>{_SEG})/(?P<repo>{_SEG})/issues/(?P<n>{_SEG})/dependencies/blocked_by",
            {"POST"},
            "gh issue edit {n} -R {owner}/{repo} --add-blocked-by <issue URL>",
        ),
        (
            rf"repos/(?P<owner>{_SEG})/(?P<repo>{_SEG})/issues/(?P<n>{_SEG})/dependencies/"
            rf"blocked_by/{_SEG}",
            {"DELETE"},
            "gh issue edit {n} -R {owner}/{repo} --remove-blocked-by <issue URL>",
        ),
    )
)
GH_MUTATIONS_OWNER_ONLY = {
    "mergePullRequest": "merge", "enablePullRequestAutoMerge": "merge",
    "enqueuePullRequest": "merge",
    "approveDeployments": "deployment", "rejectDeployments": "deployment",
    "createRepositoryRuleset": "gates", "updateRepositoryRuleset": "gates",
    "deleteRepositoryRuleset": "gates",
    "createBranchProtectionRule": "gates", "updateBranchProtectionRule": "gates",
    "deleteBranchProtectionRule": "gates",
    "updateProjectV2Field": "admin",
}  # fmt: skip

OWNER_ONLY_MESSAGES = {
    "merge": (
        "only the owner merges a pull request, queues it, turns on its auto-merge, or merges past "
        "its rules.",
        "Ask the owner to merge it once every review conversation is resolved, or fix what blocks "
        "it. On a blocked pull request gh pr merge turns on auto-merge, which would land it later "
        "without the owner looking again.",
    ),
    "deployment": (
        "only the owner approves or rejects a deployment.",
        "Tell the owner the run is waiting, with its link.",
    ),
    "gates": (
        "only the owner changes a ruleset, branch protection or an environment.",
        "Change it in troupe-run/infrastructure through a pull request, or ask the owner.",
    ),
    "admin": (
        "only the owner changes the org's or a repository's administration.",
        "Change it in troupe-run/infrastructure through a pull request, or ask the owner.",
    ),
    "hold": (
        "only the owner lifts a hold: removing the `hold` label would let auto-merge queue the "
        "pull request.",
        "Ask the owner to remove the label, with the pull request's link. Adding `hold` is "
        "allowed.",
    ),
    "credentials": (
        "agents don't handle the login's credentials.",
        "Use gh itself; if something needs the token, ask the owner.",
    ),
}
NOT_LISTED_FIX = (
    "Ask the owner, or add it to the list in troupe-run/infrastructure (scripts/guard_gh.py). "
    "A read with fields needs -X GET."
)


def _owner_only(group: str) -> Decision:
    problem, fix = OWNER_ONLY_MESSAGES[group]
    return Decision("owner-only", problem, fix)


def _not_listed(what: str) -> Decision:
    return Decision("gh-allow-list", f"{what} isn't on the guard's gh allow-list.", NOT_LISTED_FIX)


def _not_listed_mutations(names: Sequence[str]) -> Decision:
    """Refuse unlisted GraphQL mutations by name, with the gh command for each that has one."""
    unique = list(dict.fromkeys(names))
    if len(unique) == 1:
        problem = f"GraphQL mutation {unique[0]} isn't on the guard's gh allow-list."
    else:
        problem = f"GraphQL mutations {', '.join(unique)} aren't on the guard's gh allow-list."
    hints = [
        f"For {name}, run {' or '.join(GH_MUTATION_EQUIVALENTS[name])}, which the guard allows."
        for name in unique
        if name in GH_MUTATION_EQUIVALENTS
    ]
    # A write with a way isn't also offered to the list: that would give it a second way
    # (guard-names-thread-reply-route design D3).
    without = [name for name in unique if name not in GH_MUTATION_EQUIVALENTS]
    tail = "the list in troupe-run/infrastructure (scripts/guard_gh.py)."
    if not without:
        return Decision("gh-allow-list", problem, " ".join(hints))
    if not hints:
        return Decision("gh-allow-list", problem, f"Ask the owner, or add it to {tail}")
    ask = f"For {', '.join(without)}, ask the owner, or add it to {tail}"
    return Decision("gh-allow-list", problem, " ".join([*hints, ask]))


def _api_equivalent(endpoint: str, method: str) -> str | None:
    """The allowed command that does what a refused gh api write does, filled in, or None."""
    for pattern, methods, template in GH_API_EQUIVALENTS:
        match = pattern.fullmatch(endpoint)
        if match and method in methods:
            return template.format(**match.groupdict())
    return None


def _classify_api(rest: Sequence[str], cwd: Path) -> tuple[str, str | None, str | None, list[str]]:
    """('allow' | 'owner' | 'unlisted' | 'unreadable', owner group, repository, the unlisted
    GraphQL mutations) for a gh api call."""
    endpoint = _api_endpoint(rest)
    method = _api_method(rest)
    repo_match = re.match(rf"repos/({_SEG}/{_SEG})", endpoint)
    repository = repo_match.group(1) if repo_match else None
    if endpoint == "graphql":
        queries = _graphql_queries(rest, cwd)
        if queries is None:
            return "unreadable", None, None, []
        names: list[str] = []
        for query in queries:
            found = graphql_mutations(query)
            if found is None:
                return "unreadable", None, None, []
            names.extend(found)
        for name in names:
            if name in GH_MUTATIONS_OWNER_ONLY:
                return "owner", GH_MUTATIONS_OWNER_ONLY[name], None, []
        if any(name in GH_MUTATIONS_CONDITIONAL for name in names):
            return "resolve", None, None, names
        unlisted = [name for name in names if name not in GH_MUTATIONS_ALLOWED]
        if not unlisted:
            return "allow", None, None, []
        return "unlisted", None, None, unlisted
    if method in ("GET", "HEAD"):
        return "allow", None, repository, []
    for pattern, group in GH_API_OWNER_ONLY:
        if pattern.fullmatch(endpoint) and method in _WRITES:
            return "owner", group, repository, []
    if api_lifts_hold(endpoint, method, rest, cwd):
        return "owner", "hold", repository, []
    for pattern, methods in GH_API_WORKFLOW_WRITES:
        if pattern.fullmatch(endpoint) and method in methods:
            return "allow", None, repository, []
    return "unlisted", None, repository, []


HOLD_LABEL = "hold"
"""The label that stops auto-merge for one pull request: anyone may add it, only the owner lifts it
(spec: development-workflow; auto-merge design D9)."""


_ISSUE = re.compile(rf"{_REPO}/issues/{_SEG}")
_ISSUE_LABELS = re.compile(rf"{_REPO}/issues/{_SEG}/labels(?:/(?P<name>{_SEG}))?")


def api_lifts_hold(endpoint: str, method: str, rest: Sequence[str], cwd: Path) -> bool:
    """Whether a gh api write could remove `hold` from an issue or pull request: deleting that
    label or every label, or a PATCH of the issue that sets its labels, which replaces them. A
    PATCH whose --input can't be read is judged as setting them (auto-merge design D9)."""
    labels = _ISSUE_LABELS.fullmatch(endpoint)
    if labels is not None and method == "DELETE":
        name = labels.group("name")
        return name is None or urllib.parse.unquote(name).lower() == HOLD_LABEL
    if method != "PATCH" or not _ISSUE.fullmatch(endpoint):
        return False
    if any(re.match(r"labels(\[\])?=", value) for value, _ in _api_fields(rest)):
        return True
    for index, word in enumerate(rest):
        given = rest[index + 1] if word == "--input" and index + 1 < len(rest) else None
        if word.startswith("--input="):
            given = word.partition("=")[2]
        if given is None:
            continue
        text = _read_named(given, cwd)
        if text is None or re.search(r'"labels"\s*:', text):
            return True
    return False


def removed_labels(rest: Sequence[str]) -> set[str]:
    """The labels a gh pr/issue edit removes, lower-cased: --remove-label takes a comma-separated
    list, given as the next word or after =, and may be repeated. One the shell builds counts as
    `hold`."""
    names: list[str] = []
    for index, word in enumerate(rest):
        if word == "--remove-label" and index + 1 < len(rest):
            names.extend(rest[index + 1].split(","))
        elif word.startswith("--remove-label="):
            names.extend(word.removeprefix("--remove-label=").split(","))
    # A name the shell builds ($L, `...`, $(...)) can't be read here, so it may be `hold`, as
    # pr-closes-issue treats a shell-built description (#359's review).
    return {HOLD_LABEL if SHELL_EXPANSION.search(name) else name.strip().lower() for name in names}


def flagged_owner_only(key: tuple[str, str], rest: Sequence[str]) -> str | None:
    """The owner-only group of a workflow command made the owner's by its flags, or None:
    `gh pr merge --admin` merges past the rules, and removing `hold` lifts a hold."""
    if key == ("pr", "merge") and any(
        word == "--admin"
        or (word.startswith("--admin=") and word[8:].lower() not in ("false", "0"))
        for word in rest
    ):
        return "merge"
    if key in (("pr", "edit"), ("issue", "edit")) and HOLD_LABEL in removed_labels(rest):
        return "hold"
    return None


def gh_decision(words: Sequence[str], cwd: Path) -> Decision:
    """Classify one gh command against the allow-list: owner-only first, then gh-allow-list."""
    program, args = _program(words)
    if program != "gh":
        return ALLOW
    read = read_gh(args)
    if read.unread is not None:
        return unread_flag(read.unread)
    if read.help or read.group is None or read.group in ("help", "search"):
        return ALLOW
    if read.group == "api":
        return _gh_api_decision(words, read.rest, cwd)
    return _gh_command_decision(words, read.group, read.sub, read.rest)


def unread_flag(flag: str) -> Decision:
    """A flag before the subcommand that the guard can't step over (read-command-flag-values
    design D2): gh may read the next word as its value, so the command can't be told."""
    return Decision(
        "gh-allow-list",
        f"gh reads `{flag}` before the subcommand as taking the next word as its value, so the "
        "guard can't tell which command runs.",
        f"Write `{flag}` after the subcommand, as in `gh <group> <subcommand> {flag} ...`.",
    )


def _gh_api_decision(words: Sequence[str], call_args: Sequence[str], cwd: Path) -> Decision:
    """gh_decision for `gh api`: its arguments after `api`."""
    verdict, owner_group, repository, mutations = _classify_api(call_args, cwd)
    if verdict == "resolve":
        return review_resolve_decision(call_args, cwd)
    repository = repository or _gh_repository(words, call_args)
    kind = throwaway_kind(repository)
    if verdict == "allow":
        return ALLOW
    if verdict == "unreadable":
        return Decision(
            "gh-allow-list",
            "a GraphQL query read from stdin, from a file that doesn't exist yet, or that "
            "doesn't parse can't be checked.",
            "Pass the query with -f query=..., or write it to a file in an earlier command.",
        )
    if kind is not None:
        endpoint = _api_endpoint(call_args)
        repo_itself = re.fullmatch(_REPO, endpoint) is not None
        if not (kind == "kept" and repo_itself and _api_method(call_args) in _WRITES):
            return ALLOW
    written = _api_repository_as_written(call_args) or repository
    if verdict == "owner" and owner_group is not None:
        return _judged_live(_owner_only(owner_group), written)
    if mutations:
        return _not_listed_mutations(mutations)
    what = f"gh api {_api_method(call_args)} {_api_endpoint(call_args) or '?'}"
    equivalent = _api_equivalent(_api_endpoint(call_args), _api_method(call_args))
    if equivalent is not None:
        return _judged_live(
            Decision(
                "gh-allow-list",
                f"{what} isn't on the guard's gh allow-list.",
                f"Run {equivalent}, which the guard allows.",
            ),
            written,
        )
    return _judged_live(_not_listed(what), written)


def _gh_command_decision(
    words: Sequence[str], group: str, sub: str | None, rest: Sequence[str]
) -> Decision:
    """gh_decision for any gh command but `gh api`: its group and subcommand, and every other
    word, flags written before them included (design D3)."""
    key = (group, sub or "")
    if key == ("auth", "status") and any(
        word in ("-t", "--show-token") or word.startswith("--show-token=") for word in rest
    ):
        return _owner_only("credentials")
    flagged = flagged_owner_only(key, rest)
    if flagged is not None:
        return ALLOW if throwaway_kind(_gh_repository(words, rest)) else _owner_only(flagged)
    if key in GH_READS or key in GH_WORKFLOW_WRITES:
        return ALLOW
    repository = _gh_repository(words, rest)
    if group == "repo" and sub in ("create", "delete", "archive", "unarchive", "edit", "rename"):
        positional = _positionals(rest, GH_REPO_VALUE_FLAGS)
        if positional and sub != "rename":
            repository = positional[0]
    kind = throwaway_kind(repository)
    if kind is not None and group in GH_REPO_GROUPS:
        keeps_record = group == "repo" and sub in ("delete", "archive", "unarchive", "rename")
        if not (kind == "kept" and keeps_record):
            return ALLOW
    if key in GH_OWNER_ONLY:
        return _judged_live(_owner_only(GH_OWNER_ONLY[key]), repository)
    return _judged_live(_not_listed(f"gh {group}{' ' + sub if sub else ''}"), repository)


# Help requests (spec: development-workflow, "Agents' gh commands are allow-listed";
# refuse-substituted-pr-body design D4).

GH_BUILTIN_GROUPS = frozenset(
    {
        "agent-task", "alias", "api", "attestation", "auth", "browse", "cache", "codespace",
        "completion", "config", "copilot", "discussion", "event", "extension", "gist", "gpg-key",
        "issue", "label", "licenses", "org", "pr", "preview", "project", "release", "repo",
        "ruleset", "run", "search", "secret", "skill", "ssh-key", "status", "variable", "workflow",
    }
)  # fmt: skip
"""gh's own command groups, from gh 2.102.0's `gh help` (CORE, GITHUB ACTIONS and ADDITIONAL
COMMANDS), and `event` from gh 2.106.1's (allow-event-listen design D2: neither `listen` nor
`subscription` forwards --help). ALIAS COMMANDS are left out: `co` is an alias, and an alias or
extension runs its own code with --help. When updating this for a new gh, check each new command
for DisableFlagParsing: one that hands its arguments to another program belongs in
GH_HELP_FORWARDED."""
GH_HELP_FORWARDED = frozenset({("extension", "exec")})
"""Built-in commands that pass --help on to another program rather than printing help:
`gh extension exec <name>` runs the extension (gh 2.102.0, pkg/cmd/extension/command.go)."""
HELP_FLAGS = ("--help", "-h")


def gh_help_request(words: Sequence[str]) -> bool:
    """True for `gh <built-in group> [<word> ...] --help|-h`: no word before the help flag is a
    flag, so none can take it as a value, and gh prints help and runs nothing. A command that only
    mentions --help, or a group that isn't gh's own, is judged as the command it is."""
    program, args = _program(words)
    if program != "gh" or len(args) < 2 or args[-1] not in HELP_FLAGS:
        return False
    named = args[:-1]
    if any(word.startswith("-") for word in named) or named[0] not in GH_BUILTIN_GROUPS:
        return False
    return tuple(named[:2]) not in GH_HELP_FORWARDED


TAMPER = Decision(
    TAMPER_RULE,
    "agents can't grant themselves an override or touch the override files.",
    "Ask the owner. Only a person, in their own terminal, can grant an override.",
)


def guard_tamper(words: Sequence[str]) -> Decision:
    """Refuse a command that runs the override, or names a path in the override directory.

    Works on parsed words, so a commit message that merely mentions the override command (one
    quoted word containing spaces) isn't mistaken for running it.
    """
    for index, word in enumerate(words):
        runs_override = word.lower().endswith("guard.py") and words[index + 1 : index + 2] == [
            "override"
        ]
        names_override_path = GUARD_DIR in word.lower() and not re.search(r"\s", word)
        if runs_override or names_override_path:
            return TAMPER
    return ALLOW
