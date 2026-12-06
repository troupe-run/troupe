"""The machine's clock and zone, as an answer is read in (spec: questions, "Troupe answer records an
answer checked against its type"; questions design D5, D10). The zone is the machine's, as
``troupe.core.zones.machine_zone`` names it (troupe#648)."""

from troupe.core.client.session import Session
from troupe.core.zones import machine_zone
from troupe_plugin_sdk import values


def machine_recording(session: Session) -> values.Recording:
    """The SDK's recording for now, in the machine's zone: ``environment.zone-unknown`` when no
    zone can be named, never UTC in its place (owner, 2026-12-06)."""
    return values.Recording(session.clock(), machine_zone(session))
