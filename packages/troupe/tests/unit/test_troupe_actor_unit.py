"""troupe's own actor: the core on this host (spec: lineage; manual-gates design D2). The
approvers rules that were here went in remove-gates (design D1): an actor's approvers are refused,
which test_actor_approvers_refused_unit checks."""

import re

import pytest

from event_schemas import is_valid, lineage
from troupe.core.runs import acting
from troupe.platform import processes


def test_troupes_actor_names_the_core_on_this_host_and_fits_the_lineage_schema() -> None:
    actor = acting.troupe_actor()
    assert actor.id == f"core@{processes.host_name()}"
    assert is_valid(lineage(actor=actor.to_data()), "lineage.schema.json")


@pytest.mark.parametrize(
    ("given_name", "expected"),
    [
        ("Build-01.local", "build-01.local"),
        ("my host", "my-host"),
        ("a@b", "a-b"),
        ("  ", "localhost"),
    ],
)
def test_the_host_name_is_lower_case_with_no_space_or_at_sign(
    monkeypatch: pytest.MonkeyPatch, given_name: str, expected: str
) -> None:
    import socket

    monkeypatch.setattr(socket, "gethostname", lambda: given_name)
    assert processes.host_name() == expected
    assert re.fullmatch(r"[^\s@]+", processes.host_name())
