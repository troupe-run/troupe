"""A fake signal source for tests: a scripted pull request a test moves on, answering checks as the
GitHub source would, without starting a process or calling GitHub (wait-for design D2). A session
carries it as its checker factory, so every wait-for check in a test reaches it."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from troupe.core import sources
from troupe.core.errors import TroupeError
from troupe.core.sources.observe import Asked, Checked, Checker, CheckFailed, Observation
from troupe_plugin_sdk import source as s

REPO = "troupe-run/troupe"


def instant(at: datetime) -> str:
    """``at`` as the source contract writes an instant: UTC, whole seconds, with ``Z``."""
    return at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class PullRequest:
    """One pull request as the host holds it: its status, and when and by whom each transition
    happened."""

    number: int
    status: s.Status = "open"
    created: tuple[str, str] = ("2026-12-11T08:00:00Z", "writer")
    merged: tuple[str, str] | None = None
    closed: tuple[str, str] | None = None
    ready: tuple[str, str] | None = None
    blocked_by: list[s.Reason] = field(default_factory=list)


_INNER_DETAILS: dict[str, dict[str, Any]] = {
    s.UNSUPPORTED_TRANSITION: {"transitions": ["merged"]},
    s.UNSUPPORTED_VERSION: {"supportedVersions": [0]},
}
"""The details a source's error must carry, for the codes whose schema requires some."""

_DETAILS: dict[str, dict[str, Any]] = {
    "source.unknown": {"source": "gitlab", "known": ["github"]},
    "source.not-installed": {"source": "github", "package": "troupe-source-github"},
    "source.invalid-value": {
        "variable": "TROUPE_SOURCE_GITHUB_ENDPOINT",
        "accepted": ["an http or https URL"],
    },
    "source.credential-invalid": {"source": "github", "from": "GITHUB_TOKEN"},
    "source.insecure-endpoint": {"source": "github"},
    "source.no-remote": {"remote": "origin"},
    "source.timeout": {"source": "github", "step": "source/check", "seconds": 60},
    "source.protocol-violation": {"source": "github"},
}
"""The details each of troupe's own source.* codes carries, as its schema requires."""


def failed(code: str, problem: str = "It failed.", fix: str = "Fix it.") -> TroupeError:
    """troupe's own ``code``, one of the source.* errors it raises, with the details it carries."""
    return TroupeError(code, problem=problem, fix=fix, details=dict(_DETAILS[code]))


def refused(code: str, problem: str = "the source refused it", fix: str = "Fix it.") -> TroupeError:
    """The error troupe raises when a source answers with ``code``."""
    error: dict[str, Any] = {"code": code, "problem": problem, "fix": fix}
    if code in _INNER_DETAILS:
        error["details"] = _INNER_DETAILS[code]
    return TroupeError(
        "source.refused",
        problem=f"The github source refused source/check: {problem}",
        fix=fix,
        details={"source": "github", "error": error},
    )


@dataclass
class FakeSource:
    """Pull requests in ``repo``, the clock a check sees them at, and each check asked of it. A
    test sets ``failure`` to have the next checks fail with that error instead."""

    clock: Callable[[], datetime]
    repo: str = REPO
    pulls: dict[int, PullRequest] = field(default_factory=dict)
    asked: list[Asked] = field(default_factory=list)
    failure: TroupeError | None = None
    remote: str | None = "https://github.com/troupe-run/troupe.git"
    """The theatre's origin remote, as the default checker would find it; None: there's none."""

    def open(self, number: int, by: str = "writer", at: str = "2026-12-11T08:00:00Z") -> None:
        self.pulls[number] = PullRequest(number, created=(at, by))

    def merge(self, number: int, by: str, at: str) -> None:
        pull = self.pulls[number]
        pull.status, pull.merged = "merged", (at, by)

    def close(self, number: int, by: str, at: str) -> None:
        pull = self.pulls[number]
        pull.status, pull.closed = "closed", (at, by)

    def checkers(
        self,
        config: Mapping[str, Any],
        env: Mapping[str, str],
        remote_url: Callable[[str], str | None],
    ) -> Checker:
        """The session's checker factory: every checker it makes asks this source."""
        del config, env, remote_url

        async def check(asked: Asked) -> Checked:
            self.asked.append(asked)
            return self.answer(asked)

        return check

    def answer(self, asked: Asked) -> Checked:
        if asked.source != "github":
            # As the real checker finds it, before any source runs (wait-for design D7).
            try:
                sources.resolve(asked.source, {}, {})
            except TroupeError as unknown:
                return CheckFailed.of(unknown)
            raise ValueError(f"the fake is github, not {asked.source}")
        if self.failure is not None:
            return CheckFailed.of(self.failure)
        if asked.repo is None and self.remote is None:
            return CheckFailed.of(failed("source.no-remote"))
        repo = asked.repo or self.repo
        pull = self.pulls.get(asked.number)
        if pull is None or repo != self.repo:
            return CheckFailed.of(
                refused(
                    s.SUBJECT_NOT_FOUND,
                    f"pull request #{asked.number} isn't in {repo}",
                    "Check the pull request's number and repository.",
                )
            )
        seen = instant(self.clock())
        state: dict[str, Any] = {"status": pull.status, "observedAt": seen}
        if pull.blocked_by and pull.status in ("open", "draft"):
            state["blockedBy"] = list(pull.blocked_by)
        happened = self._happened(pull, asked.transition)
        result: dict[str, Any] = {
            "outcome": "reached" if happened is not None else "not-yet",
            "subject": {"kind": "pull-request", "number": pull.number, "repo": repo},
            "state": state,
        }
        if happened is not None:
            result["event"] = happened
        return Observation.of(asked.source, asked.transition, s.CheckResult.from_data(result))

    @staticmethod
    def _happened(pull: PullRequest, transition: s.Transition) -> dict[str, Any] | None:
        def event(when: tuple[str, str] | None) -> dict[str, Any] | None:
            if when is None:
                return None
            return {"transition": transition, "at": when[0], "by": {"name": when[1]}}

        if transition == "opened":
            return event(pull.created)
        if transition == "merged":
            return event(pull.merged)
        if transition == "closed":
            return event(pull.closed) if pull.status == "closed" else None
        if transition == "ready":
            return event(pull.ready or pull.created) if pull.status != "draft" else None
        if pull.blocked_by and pull.status in ("open", "draft"):
            return {"transition": "blocked", "reasons": list(pull.blocked_by)}
        return None


def raising(
    config: Mapping[str, Any], env: Mapping[str, str], remote_url: Callable[[str], str | None]
) -> Checker:
    """A checker factory for a command that must never ask a source (wait-for design, must-stay
    7): making the checker is allowed, asking it fails the test."""
    del config, env, remote_url

    async def check(asked: Asked) -> Checked:
        raise AssertionError(f"a source was asked {asked}, by a command that never asks one")

    return check
