"""The machine's zone for a command, as troupe reads a time of day in it (wait-until design D8;
owner, #640 Q5 rule 2). The platform seam finds it; this turns its failure into an error that
names the problem and the fix."""

import zoneinfo
from collections.abc import Callable
from typing import TYPE_CHECKING

from troupe.core.client.session import Session
from troupe.core.errors import TroupeError

if TYPE_CHECKING:
    from troupe.platform.errors import ZoneUnknownError


def machine_zone(session: Session) -> zoneinfo.ZoneInfo:
    """The zone of the machine the command runs on, as the session's provider finds it: ``TZ``
    from the session's environment, else the OS's. ``environment.zone-unknown`` when neither
    names an IANA zone."""
    from troupe.platform.errors import ZoneUnknownError

    try:
        return session.zone(session.env)
    except ZoneUnknownError as error:
        raise _unknown(error) from None


def zone_of(session: Session) -> Callable[[], zoneinfo.ZoneInfo]:
    """``machine_zone`` for ``session``, asked only when a step needs it."""
    return lambda: machine_zone(session)


def _unknown(error: ZoneUnknownError) -> TroupeError:
    # Read by a wait-until without a zone, an ask's question and an answer (questions design D5),
    # so the fix names TZ first: a wait-until step's own zone is the one fix not every reader has.
    fix = (
        "Set TZ to an IANA zone name, such as Europe/London or UTC. A wait-until step can name its "
        "own zone instead, such as zone: Europe/London."
    )
    if error.reason == "tz-not-a-zone":
        return TroupeError(
            "environment.zone-unknown",
            problem="TZ is set, but not to an IANA zone name troupe knows, so times and dates "
            "can't be read in this machine's zone",
            fix=fix,
            details={"reason": error.reason, "tz": error.tz or ""},
        )
    return TroupeError(
        "environment.zone-unknown",
        problem="this machine's zone can't be named as an IANA zone, so times and dates can't "
        "be read in it",
        fix=fix,
        details={"reason": error.reason},
    )
