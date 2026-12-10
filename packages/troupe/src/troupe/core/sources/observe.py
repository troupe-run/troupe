"""Checking a source for a performance: what wait-for asks, what troupe records of the answer, and
the checker a session carries (spec: wait-for; wait-for design D2).

A check is made only by a command a person runs: a wait-for step's start, an agent's wait-for
call, or ``troupe resume``. Its answer becomes an ``Observation``, recorded as is by the source's
system actor. A check that fails is a ``CheckFailed``: either the subject isn't there (a pull
request or repository the source can't find, or no repository to take it from), which fails a
flow's step or is an error to an agent, or the source couldn't answer, which leaves the step
waiting. The checker is the session's, so tests pin a fake source as they pin the clock.
"""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from troupe.core import sources
from troupe.core.errors import TroupeError
from troupe.core.sources import host
from troupe_plugin_sdk import source as s

SUBJECT_CODES = frozenset({s.SUBJECT_NOT_FOUND, s.REPO_UNKNOWN})
"""The source's own codes that say the subject isn't there."""
SUBJECT_ERRORS = frozenset({"source.no-remote", "source.unknown"})
"""troupe's codes that say there's nothing to check: no repository to take the subject from, or a
source troupe doesn't know (one a recorded cue names, from a newer troupe)."""


@dataclass(frozen=True)
class Asked:
    """What a wait-for asks a source: the pull request, the transition, the repository (None: the
    theatre's origin remote) and the state the run's last observation recorded, if any."""

    source: str
    number: int
    transition: s.Transition
    repo: str | None = None
    last: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class Observation:
    """A source's answer as troupe records it (``Run.Observed``): the source, its outcome, the
    resolved subject, the pull request's state, and the event once reached."""

    source: str
    outcome: s.Outcome
    subject: Mapping[str, Any]
    transition: s.Transition
    state: Mapping[str, Any]
    event: Mapping[str, Any] | None = None

    @property
    def reached(self) -> bool:
        return self.outcome == "reached"

    @property
    def repo(self) -> str:
        return str(self.subject["repo"])

    def to_data(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "source": self.source,
            "outcome": self.outcome,
            "subject": dict(self.subject),
            "transition": self.transition,
            "state": dict(self.state),
        }
        if self.event is not None:
            data["event"] = dict(self.event)
        return data

    @classmethod
    def from_data(cls, data: Mapping[str, Any]) -> Observation:
        event = data.get("event")
        return cls(
            source=str(data["source"]),
            outcome=data["outcome"],
            subject=dict(data["subject"]),
            transition=data["transition"],
            state=dict(data["state"]),
            event=dict(event) if isinstance(event, Mapping) else None,
        )

    @classmethod
    def of(cls, source: str, transition: s.Transition, result: s.CheckResult) -> Observation:
        """The source ``source``'s answer to a check of ``transition``."""
        return cls(
            source=source,
            outcome=result.outcome,
            subject=result.subject.to_data(),
            transition=transition,
            state=result.state.to_data(),
            event=result.event.to_data() if result.event is not None else None,
        )


Failure = Literal["subject", "operational"]


@dataclass(frozen=True)
class CheckFailed:
    """A check the source couldn't answer: the error, and whether it says the subject isn't there
    (``subject``) or the source couldn't be asked or answer (``operational``)."""

    error: TroupeError
    kind: Failure

    @classmethod
    def of(cls, error: TroupeError) -> CheckFailed:
        return cls(error, kind_of(error))


def kind_of(error: TroupeError) -> Failure:
    """Whether ``error`` says the subject isn't there, or the source couldn't answer."""
    if error.code in SUBJECT_ERRORS:
        return "subject"
    if error.code == "source.refused":
        refused = (error.details or {}).get("error") or {}
        if isinstance(refused, Mapping) and refused.get("code") in SUBJECT_CODES:
            return "subject"
    return "operational"


type Checked = Observation | CheckFailed
type Checker = Callable[[Asked], Awaitable[Checked]]
"""Checks one ``Asked`` once."""
type Checkers = Callable[
    [Mapping[str, Any], Mapping[str, str], Callable[[str], str | None]], Checker
]
"""Makes the checker for a performance, given its config (as at its start), the session's
environment, and the theatre's VCS port's ``remote_url``."""


def checker(
    config: Mapping[str, Any],
    env: Mapping[str, str],
    remote_url: Callable[[str], str | None],
) -> Checker:
    """The checker that asks the real source: resolve it from ``config`` and ``env``, find its
    credential, name the subject (``repo``, or the theatre's origin remote), and check it once
    (wait-for design D2). Every refusal on the way is a ``CheckFailed``, never raised."""

    async def check(asked: Asked) -> Checked:
        try:
            resolved = sources.resolve(asked.source, config, env)
            credential = sources.credential(resolved, env)
            subject = (
                s.Subject(number=asked.number, repo=asked.repo)
                if asked.repo is not None
                else s.Subject(number=asked.number, remote=sources.default_remote(remote_url))
            )
            last = s.State.from_data(dict(asked.last)) if asked.last is not None else None
            params = s.CheckParams(subject=subject, transition=asked.transition, last=last)
            result = await host.check(
                asked.source,
                resolved.endpoint.value,
                params,
                command=host.command_for(asked.source, env),
                credential=credential,
            )
        except TroupeError as error:
            return CheckFailed.of(error)
        return Observation.of(asked.source, asked.transition, result)

    return check
