# Source: troupe-run/infrastructure. Change it there; copies in other repositories are delivered.
"""The pull request rules: pr-closes-issue for gh pr create, the review's tiers, and resolving a
review thread, which only the owner does for a decision or an open must-fix (spec: pr-review).

Part of the guard, split from scripts/guard.py to keep each file short enough to review in one read
(#350; split-guard-modules design D1). scripts/guard.py is the entry point the hooks and workflows
run; it imports this module and re-exports what other scripts read. Standard library only, like the
rest of the guard."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path

from guard_facts import ALLOW, CLOSING, SHELL_EXPANSION, Decision
from guard_gh_words import (
    _api_fields,
    _graphql_queries,
    graphql_mutations,
    pr_create_flags,
    pr_target,
    read_gh,
    remote_urls,
    targets_this_repository,
)
from guard_shell import _program


def pr_closes_issue(words: Sequence[str], cwd: Path) -> Decision:
    program, args = _program(words)
    read = read_gh(args)  # gh's own reading, -R before the group included (#601)
    if program != "gh" or (read.group, read.sub) != ("pr", "create"):
        return ALLOW
    rest = read.rest
    target = pr_target(words, rest)
    if not targets_this_repository(target, remote_urls(cwd) if target is not None else ()):
        return ALLOW
    body: str | None = None
    problem = "the pull request's description doesn't close an issue."
    fix = "Add a line like 'Closes #22' to the description (--body or --body-file)."
    for name, value in pr_create_flags(rest):
        if name in ("-f", "--fill", "--fill-first", "--fill-verbose"):
            body = None
            problem = "--fill writes the description from commits, so it can't be checked."
            fix = "Pass the description with --body or --body-file, including 'Closes #<issue>'."
            break
        if name in ("-b", "--body"):
            body = value or ""
        elif name in ("-F", "--body-file"):
            path = "-" if value is None else value
            if path == "-":
                body = None
                problem = "a description read from stdin can't be checked before it's sent."
                fix = "Write the description to a file and pass it with --body-file."
                break
            file = Path(path) if Path(path).is_absolute() else cwd / path
            if file.is_file():
                body = file.read_text(encoding="utf-8")
            else:
                body = None
                problem = f"the body file '{path}' doesn't exist when the command starts."
                fix = (
                    "Write the file in an earlier, separate command, and name it with a literal "
                    "path: shell variables aren't expanded before the check."
                )
                break
    if body is None and problem.startswith("the pull request's"):
        problem = "the pull request has no description, so it closes no issue."
    if body is not None and CLOSING.search(body):
        return ALLOW
    if body is not None and SHELL_EXPANSION.search(body):
        # Quoting is gone by now, so literal '$HOME' gets this message too: the fix still works
        # (refuse-substituted-pr-body design D1, D2).
        problem = (
            "a description built by the shell ($VAR, $(...) or backticks) can't be checked "
            "before it's sent."
        )
        fix = (
            "Write the description to a file in an earlier, separate command, and pass it with "
            "--body-file and a literal path, including 'Closes #<issue>'."
        )
    return Decision("pr-closes-issue", problem, fix)


# Claude's review labels each finding with a tier, named for who resolves it: the review
# (must-fix), the author (nit) or the owner (decision). The label is the comment's first line, in
# one fixed form; claude-review.yml's prompt shows it, and its resolving step carries a copy of
# this parser, which scripts/tests/test_claude_review_workflow.py holds equal
# (review-findings-by-severity design D1).
REVIEW_TIERS = ("must-fix", "nit", "decision")
# The separator is a middle dot, written as an escape: the guard stays ASCII, so it reads the same
# whatever a platform's default encoding is (cp1252 on Windows before Python 3.15).
REVIEW_LABEL = re.compile(rf"\*\*({'|'.join(map(re.escape, REVIEW_TIERS))})\*\* \u00b7 \S.*")
# How GitHub's GraphQL API names the review App as an author. A person could register the same
# login, so only a Bot of that name is the review (design D5).
REVIEW_BOT = {"__typename": "Bot", "login": "troupe-run-review"}


def review_tier(body: str) -> str | None:
    """The tier a review comment's first line names, or None if it isn't in the fixed form."""
    match = REVIEW_LABEL.fullmatch(body.splitlines()[0] if body else "")
    return match.group(1) if match else None


def is_review_bot(author: object) -> bool:
    return (
        isinstance(author, dict)
        and author.get("__typename") == REVIEW_BOT["__typename"]
        and author.get("login") == REVIEW_BOT["login"]
    )


def conversation_tier(comments: Sequence[Mapping[str, object]]) -> str | None:
    """A conversation's tier: the label on the review's latest labelled comment in it. Only the
    review re-tiers, so a label in anyone else's comment counts for nothing (design D1)."""
    for comment in reversed(comments):
        body = comment.get("body")
        if is_review_bot(comment.get("author")) and isinstance(body, str):
            tier = review_tier(body)
            if tier is not None:
                return tier
    return None


REVIEW_LOOKUP_TIMEOUT_SECONDS = 20.0
"""How long the guard waits to read a review conversation before refusing to resolve it."""
REVIEW_THREAD_QUERY = (
    "query($id: ID!) { node(id: $id) { __typename ... on PullRequestReviewThread { "
    "opened: comments(first: 1) { nodes { author { __typename login } } } "
    "latest: comments(last: 100) { nodes { author { __typename login } body } } } } }"
)
"""Who opened a conversation, and its last 100 comments: the tier is the review's latest label,
so the last 100 is the part that matters (design D5)."""
_THREAD_ID = re.compile(r'\bthreadId\s*:\s*(?:("(?:\\.|[^"\\])*")|\$([A-Za-z_]\w*))')


class ReviewLookupError(Exception):
    """A review conversation couldn't be read, so resolving it is refused."""


def read_review_thread(thread_id: str) -> Mapping[str, object] | None:
    """The conversation's node from GitHub, through the session's own gh: None when the ID names
    nothing, or something that isn't a review conversation."""
    executable = shutil.which("gh")
    if executable is None:
        raise ReviewLookupError("gh wasn't found on PATH")
    try:
        result = subprocess.run(
            [executable, "api", "graphql", "-f", f"query={REVIEW_THREAD_QUERY}",
             "-f", f"id={thread_id}"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
            timeout=REVIEW_LOOKUP_TIMEOUT_SECONDS,
        )  # fmt: skip
    except subprocess.TimeoutExpired:
        raise ReviewLookupError(
            f"gh took more than {REVIEW_LOOKUP_TIMEOUT_SECONDS:g} second(s)"
        ) from None
    if result.returncode != 0:
        raise ReviewLookupError(f"gh exited with {result.returncode}")
    try:
        answer = json.loads(result.stdout)
    except ValueError:
        raise ReviewLookupError("gh's answer isn't JSON") from None
    data = answer.get("data") if isinstance(answer, dict) else None
    if not isinstance(data, dict) or "node" not in data:
        raise ReviewLookupError("GitHub's answer has no node")
    node = data["node"]
    if not isinstance(node, dict) or node.get("__typename") != "PullRequestReviewThread":
        return None
    return node


def _comments(node: Mapping[str, object], key: str) -> list[Mapping[str, object]]:
    connection = node.get(key)
    nodes = connection.get("nodes") if isinstance(connection, dict) else None
    return [n for n in nodes if isinstance(n, dict)] if isinstance(nodes, list) else []


def _resolved_thread_id(rest: Sequence[str], cwd: Path) -> str | None:
    """The one conversation a resolveReviewThread names: a string in the query, or a -f/-F field
    given on the command. None if it names more or less than one, or one it can't read."""
    if any(word.partition("=")[0] == "--input" for word in rest):
        return None
    queries = _graphql_queries(rest, cwd) or []
    found = [m for query in queries for m in _THREAD_ID.finditer(query)]
    if len(found) != 1:
        return None
    literal, variable = found[0].groups()
    if literal is not None:
        value = json.loads(literal)
        return value if isinstance(value, str) else None
    # gh sends the last of a repeated field, so a variable given twice can't be pinned to the one
    # the guard would read: it names no single conversation.
    given = [
        (value, typed)
        for field, typed in _api_fields(rest)
        for key, equals, value in [field.partition("=")]
        if key == variable and equals
    ]
    if len(given) != 1:
        return None
    value, typed = given[0]
    return None if typed and value.startswith("@") else value


def _owner_resolves(problem: str) -> Decision:
    return Decision(
        "gh-allow-list",
        problem,
        "Ask the owner: a decision, an unlabelled finding and a person's conversation are theirs "
        "to resolve.",
    )


def review_resolve_decision(rest: Sequence[str], cwd: Path) -> Decision:
    """resolveReviewThread: allowed for one conversation the review opened, whose tier is nit,
    read from GitHub first; anything else is refused (spec: development-workflow; design D5)."""
    queries = _graphql_queries(rest, cwd) or []
    names = [name for query in queries for name in graphql_mutations(query) or []]
    if names != ["resolveReviewThread"]:
        return Decision(
            "gh-allow-list",
            "resolveReviewThread is allowed only on its own, for one conversation per command.",
            "Resolve each conversation in a command of its own.",
        )
    thread_id = _resolved_thread_id(rest, cwd)
    if thread_id is None:
        return Decision(
            "gh-allow-list",
            "the conversation this resolveReviewThread names can't be read before it runs.",
            'Name it in the query (threadId: "PRRT_...") or with -f <variable>=<id>.',
        )
    # The guard reads the command's text, not the shell's values, so $TID would reach GitHub as
    # the text "$TID" and fail as if the read did (guard-names-thread-reply-route design D4).
    if SHELL_EXPANSION.search(thread_id):
        return Decision(
            "gh-allow-list",
            f"the conversation's id ({thread_id}) is filled in by the shell, so the guard can't "
            "read it before it runs.",
            'Write the conversation\'s id out in the command: threadId: "PRRT_..." in the query, '
            "or a field on the command (-f <variable>=PRRT_...).",
        )
    try:
        node = read_review_thread(thread_id)
    except ReviewLookupError as error:
        return Decision(
            "gh-allow-list",
            f"conversation {thread_id} couldn't be read from GitHub ({error}), so resolving it "
            "can't be checked.",
            "Check gh's login and network, and run it again.",
        )
    if node is None:
        return Decision(
            "gh-allow-list",
            f"{thread_id} isn't a review conversation.",
            "Name a pull request's review conversation (its ID starts PRRT_).",
        )
    opened = _comments(node, "opened")
    if not opened or not is_review_bot(opened[0].get("author")):
        return _owner_resolves(f"the review didn't open conversation {thread_id}.")
    tier = conversation_tier(_comments(node, "latest"))
    if tier == "nit":
        return ALLOW
    if tier == "must-fix":
        return Decision(
            "gh-allow-list",
            f"conversation {thread_id} is a must-fix: only the review resolves it.",
            "Fix it, or reply with your reason; the review resolves it on its next run once it's "
            "addressed. If you still disagree after that, raise it with the owner.",
        )
    if tier == "decision":
        return _owner_resolves(f"conversation {thread_id} is a decision.")
    return _owner_resolves(
        f"conversation {thread_id} has no tier: the review's latest label isn't among its last "
        "100 comments."
    )
