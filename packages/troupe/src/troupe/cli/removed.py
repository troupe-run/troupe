"""Commands troupe no longer has, refused with what replaced them until 1.0 (spec: cli, "troupe
approve and troupe reject say what replaced them"; remove-gates design D4).

The list is here and nowhere else. The parser refuses a removed command as soon as the line names
it, whatever comes after it, so nothing reaches the core and nothing is recorded.
"""

from troupe.core.errors import TroupeError

REMOVED: tuple[str, ...] = ("approve", "reject")
"""The commands that went in 0.8.0, when an approval became a flow's step."""


def removed(command: str) -> TroupeError:
    """The refusal of ``troupe <command>``, one of ``REMOVED``."""
    return TroupeError(
        "cli.removed",
        problem=f"troupe {command} went in 0.8.0: an approval is a flow's step now.",
        fix="Answer its question with troupe answer, or settle held work with troupe accept or "
        "troupe discard.",
        details={"command": command},
    )
