"""The machine's zone as an IANA name: TZ first, refused when it isn't one, else the OS's, and an
error naming the fix when neither names one (wait-until design D8; owner, #640 Q5 rule 2)."""

from collections.abc import Mapping
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pytest
import tzlocal

from troupe.core import schemas
from troupe.core.client.session import Session
from troupe.core.errors import TroupeError
from troupe.core.zones import machine_zone
from troupe.platform import zones
from troupe.platform.errors import ZoneUnknownError


def _session(**env: str) -> Session:
    return Session(theatre=Path("/nowhere"), env=env)


def test_tz_set_to_an_iana_name_is_the_machines_zone() -> None:
    assert zones.machine_zone({"TZ": "Europe/London"}) == ZoneInfo("Europe/London")


def test_tz_with_posixs_leading_colon_is_read_as_the_name() -> None:
    assert zones.machine_zone({"TZ": ":Australia/Sydney"}) == ZoneInfo("Australia/Sydney")


@pytest.mark.parametrize("tz", ["AEST-10AEDT", "europe/london", "", "Mars/Olympus"])
def test_tz_set_but_not_an_iana_name_is_refused_not_passed_over(
    tz: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(zones, "_os_zone_name", lambda: "Europe/London")
    with pytest.raises(ZoneUnknownError) as caught:
        zones.machine_zone({"TZ": tz})
    assert (caught.value.reason, caught.value.tz) == ("tz-not-a-zone", tz)


def test_without_tz_the_oss_zone_is_the_machines(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(zones, "_os_zone_name", lambda: "Asia/Kolkata")
    assert zones.machine_zone({}) == ZoneInfo("Asia/Kolkata")


@pytest.mark.parametrize("found", [None, "Not/AZone"])
def test_without_tz_or_a_zone_the_os_names_it_is_refused(
    found: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(zones, "_os_zone_name", lambda: found)
    with pytest.raises(ZoneUnknownError) as caught:
        zones.machine_zone({})
    assert caught.value.reason == "not-found"


def test_the_oss_zone_is_the_name_tzlocal_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tzlocal, "get_localzone_name", lambda: "Europe/Paris")
    assert zones._os_zone_name() == "Europe/Paris"


@pytest.mark.parametrize(
    "failure",
    [ZoneInfoNotFoundError("no zone"), ValueError("conflicting zones"), OSError("unreadable")],
    ids=["not found", "conflicting", "unreadable"],
)
def test_tzlocal_failing_to_read_the_oss_zone_names_none(
    failure: Exception, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fails() -> str:
        raise failure

    monkeypatch.setattr(tzlocal, "get_localzone_name", fails)
    assert zones._os_zone_name() is None


def test_this_machines_zone_is_one_the_database_knows() -> None:
    # Every CI machine, on Linux, macOS and Windows, names its zone (wait-until design D8).
    found = zones._os_zone_name()
    assert found is not None
    assert zones.machine_zone({}) == ZoneInfo(found)


def test_a_session_reads_the_zone_its_provider_pins() -> None:
    pinned = Session(theatre=Path("/nowhere"), env={}, zone=lambda env: ZoneInfo("Asia/Tokyo"))
    assert machine_zone(pinned) == ZoneInfo("Asia/Tokyo")


def test_a_sessions_provider_is_given_its_env() -> None:
    seen: list[dict[str, str]] = []

    def provider(env: Mapping[str, str]) -> ZoneInfo:
        seen.append(dict(env))
        return ZoneInfo("UTC")

    machine_zone(Session(theatre=Path("/nowhere"), env={"TZ": "UTC"}, zone=provider))
    assert seen == [{"TZ": "UTC"}]


def test_a_session_by_default_finds_the_zone_from_tz() -> None:
    assert machine_zone(_session(TZ="America/New_York")) == ZoneInfo("America/New_York")


def test_the_core_names_tz_and_the_steps_zone_as_fixes_when_tz_isnt_a_zone() -> None:
    with pytest.raises(TroupeError) as caught:
        machine_zone(_session(TZ="AEST-10AEDT"))
    error = caught.value
    assert error.code == "environment.zone-unknown"
    assert error.details == {"reason": "tz-not-a-zone", "tz": "AEST-10AEDT"}
    assert "zone: Europe/London" in error.fix
    assert "set TZ" in error.fix


def test_the_core_says_the_zone_cant_be_named_when_the_os_names_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(zones, "_os_zone_name", lambda: None)
    with pytest.raises(TroupeError) as caught:
        machine_zone(_session())
    assert caught.value.details == {"reason": "not-found"}


def test_both_refusals_validate_against_the_error_schema(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(zones, "_os_zone_name", lambda: None)
    validator = schemas.validator("https://troupe.run/protocol/error.schema.json")
    for session in (_session(TZ="AEST-10AEDT"), _session()):
        with pytest.raises(TroupeError) as caught:
            machine_zone(session)
        validator.validate(caught.value.to_data())
