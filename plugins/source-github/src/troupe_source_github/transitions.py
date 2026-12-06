"""What each transition means on GitHub, read from one GraphQL answer about a pull request (spec:
github-source; signal-sources design D4, D5).

GitHub's answer is read strictly: a field that's missing, or holds something the query can't return,
is source.unavailable, naming the field, rather than a state guessed from part of an answer.
"""

from collections.abc import Mapping
from typing import Any

from troupe_plugin_sdk import source as s
from troupe_source_github.repository import Repository

FAILED_CONCLUSIONS = frozenset(
    {"FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE"}
)
"""A check run's conclusions, and a commit status's states, that mean it failed (design D5)."""

CONTEXTS_PAGE = 100
"""How many of the last commit's checks one query reads (``contexts(first: 100)``)."""

MAX_CHECK_PAGES = 5
"""The most pages of the last commit's checks the source reads, CONTEXTS_PAGE each, one request a
page. A commit with more is source.unavailable, never a state read from part of its checks. Five
pages keeps a check to a few requests, inside troupe's limit for one when GitHub answers promptly;
pages slow enough to pass it end the check as source.timeout (owner, 2026-12-06)."""

MISSING_REVIEW = frozenset({"REVIEW_REQUIRED", "CHANGES_REQUESTED"})
"""Review decisions that hold a merge for a review (design D5)."""


class _Reader:
    """Reads GitHub's answer, naming the field when one is missing or the wrong type."""

    def __init__(self, data: object, path: str) -> None:
        self.data = data
        self.path = path

    def _missing(self, key: str, wanted: str) -> s.SourceError:
        return s.SourceError(
            s.UNAVAILABLE,
            f"GitHub's answer has no {wanted} {key} at {self.path}, so the GitHub source can't say "
            "what state the pull request is in.",
            "Try again later. If it keeps happening, GitHub's API may have changed: report it to "
            "troupe.",
        )

    def _get(self, key: str, kind: type, wanted: str, *, null: bool) -> Any:  # noqa: ANN401 - a JSON value
        if not isinstance(self.data, Mapping) or key not in self.data:
            raise self._missing(key, wanted)
        value = self.data[key]
        if value is None and null:
            return None
        # JSON's true and false are Python ints too, so only a flag may be one.
        if not isinstance(value, kind) or (isinstance(value, bool) and kind is not bool):
            raise self._missing(key, wanted)
        return value

    def text(self, key: str, *, null: bool = False) -> str | None:
        value: str | None = self._get(key, str, "text", null=null)
        return value

    def flag(self, key: str) -> bool:
        value: bool = self._get(key, bool, "true or false", null=False)
        return value

    def instant(self, key: str, *, null: bool = False) -> str | None:
        value = self.text(key, null=null)
        if value is not None and not s.INSTANT_PATTERN.match(value):
            raise self._missing(key, "time")
        return value

    def object(self, key: str, *, null: bool = False) -> _Reader | None:
        value = self._get(key, dict, "object", null=null)
        return None if value is None else _Reader(value, f"{self.path}.{key}")

    def items(self, key: str) -> list[_Reader]:
        value: list[object] = self._get(key, list, "list", null=False)
        return [_Reader(item, f"{self.path}.{key}[{index}]") for index, item in enumerate(value)]


def _actor(reader: _Reader | None, key: str) -> s.Actor | None:
    """The account at ``key``, or None when GitHub names nobody (a deleted account)."""
    if reader is None:
        return None
    account = reader.object(key, null=True)
    if account is None:
        return None
    login = account.text("login")
    return s.Actor(name=login) if login else None


def _last_event(pull: _Reader, key: str) -> tuple[str, s.Actor | None] | None:
    """The time and actor of the last timeline item at ``key`` (queried with ``last: 1``)."""
    timeline = pull.object(key)
    nodes = timeline.items("nodes") if timeline is not None else []
    if not nodes:
        return None
    node = nodes[-1]
    at = node.instant("createdAt")
    return (at or "", _actor(node, "actor"))


def _failed_required_check(pull: _Reader) -> bool:
    commits = pull.object("commits")
    for commit_node in commits.items("nodes") if commits is not None else []:
        commit = commit_node.object("commit")
        rollup = commit.object("statusCheckRollup", null=True) if commit is not None else None
        if rollup is None:
            continue
        contexts = rollup.object("contexts")
        page = contexts.object("pageInfo") if contexts is not None else None
        if page is not None and page.flag("hasNextPage"):
            # Part of the checks isn't a state: a failing required one may be on a page not read.
            raise s.SourceError(
                s.UNAVAILABLE,
                f"The pull request's last commit has more than {CONTEXTS_PAGE * MAX_CHECK_PAGES} "
                "checks, more than the GitHub source reads, so it can't say whether a required one "
                "failed.",
                "Check the pull request on GitHub. Report it to troupe if this keeps happening.",
            )
        for context in contexts.items("nodes") if contexts is not None else []:
            kind = context.text("__typename")
            if kind == "CheckRun":
                outcome = context.text("conclusion", null=True)
            elif kind == "StatusContext":
                outcome = context.text("state")
            else:
                continue
            if outcome in FAILED_CONCLUSIONS and context.flag("isRequired"):
                return True
    return False


def _blocked_by(pull: _Reader) -> list[s.Reason]:
    reasons: list[s.Reason] = []
    if pull.text("mergeable") == "CONFLICTING":
        reasons.append("conflict")
    if _failed_required_check(pull):
        reasons.append("failing-check")
    if pull.text("reviewDecision", null=True) in MISSING_REVIEW:
        reasons.append("missing-review")
    return reasons


def _after(at: str, last: s.State | None) -> bool:
    """Whether ``at`` is after the last state's time (instants in one format compare as text)."""
    return last is not None and at > last.observed_at


def answer(
    params: s.CheckParams, repo: Repository, data: object, observed_at: str
) -> s.CheckResult:
    """The answer to ``params`` from ``data``, GraphQL's ``data`` for the query in
    troupe_source_github.api, seen at ``observed_at``."""
    root = _Reader(data, "data")
    repository = root.object("repository", null=True)
    pull = repository.object("pullRequest", null=True) if repository is not None else None
    if repository is None or pull is None:
        raise not_found(params, repo)
    full_name = repository.text("nameWithOwner") or repo.full_name
    subject = s.ResolvedSubject(number=params.subject.number, repo=full_name)

    created_at = pull.instant("createdAt") or ""
    author = _actor(pull, "author")
    merged = pull.flag("merged")
    github_state = pull.text("state")
    if github_state not in ("OPEN", "CLOSED", "MERGED"):
        raise _Reader(None, "data.repository.pullRequest")._missing("state", "known")
    draft = pull.flag("isDraft")
    status: s.Status = (
        "merged"
        if merged
        else "closed"
        if github_state == "CLOSED"
        else "draft"
        if draft
        else "open"
    )
    open_now = status in ("open", "draft")
    reasons = _blocked_by(pull) if open_now else []
    state = s.State(status=status, observed_at=observed_at, blocked_by=reasons or None)

    event = _event(params, pull, status, draft, reasons, created_at, author)
    if event is None:
        return s.not_yet(subject, state)
    return s.reached(subject, state, event)


def _event(
    params: s.CheckParams,
    pull: _Reader,
    status: s.Status,
    draft: bool,
    reasons: list[s.Reason],
    created_at: str,
    author: s.Actor | None,
) -> s.Event | None:
    transition = params.transition
    if transition == "opened":
        return s.Event(transition="opened", at=created_at, by=author)
    if transition == "merged":
        if status != "merged":
            return None
        return s.Event(
            transition="merged", at=pull.instant("mergedAt"), by=_actor(pull, "mergedBy")
        )
    if transition == "blocked":
        return s.Event(transition="blocked", reasons=reasons) if reasons else None
    if transition == "ready":
        ready = _last_event(pull, "readyEvents")
        # isDraft, not the status: a draft closed without leaving draft was never ready.
        if not draft:
            at, by = ready if ready is not None else (created_at, author)
            return s.Event(transition="ready", at=at, by=by)
        if ready is not None and _after(ready[0], params.last):
            return s.Event(transition="ready", at=ready[0], by=ready[1])
        return None
    # closed: closed without merging now, or closed since the last check and reopened
    closed = _last_event(pull, "closeEvents")
    if status == "closed":
        at, by = closed if closed is not None else (pull.instant("closedAt") or created_at, None)
        return s.Event(transition="closed", at=at, by=by)
    if status != "merged" and closed is not None and _after(closed[0], params.last):
        return s.Event(transition="closed", at=closed[0], by=closed[1])
    return None


def not_found(params: s.CheckParams, repo: Repository) -> s.SourceError:
    return s.SourceError(
        s.SUBJECT_NOT_FOUND,
        f"GitHub has no pull request {params.subject.number} in {repo.full_name} that this "
        "source can see.",
        "Check the number and the repository. If the repository is private, give the source a "
        "credential that can read it (GITHUB_TOKEN, or gh auth login).",
    )
