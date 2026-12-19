"""The config.person-unmatched notice in each config command's result, in this process, over a
theatre with the files version control (spec: people, "A person with no emails is told they can't
be matched"; people-config design D4). The same commands against a git theatre are in
integration/test_config_people_integration.py."""

from pathlib import Path

import pytest

from config_commands_shared import Theatre, files_by_name, operation
from troupe.core.client import messages as m
from troupe.core.config import commands

UNMATCHED = "config.person-unmatched"
ONLY_ROLES = [operation(["people", "lee", "roles"], ["director"])]


@pytest.fixture
def theatre(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Theatre:
    files_by_name(monkeypatch)
    return Theatre(tmp_path / "theatre")


def _codes(result: m.ConfigSetResult | m.SyncResult) -> list[str]:
    return [notice.code for notice in result.notices]


def test_config_set_of_a_person_with_only_roles_gives_the_notice(theatre: Theatre) -> None:
    result = theatre.call(commands.config_set, m.ConfigSetRequest(operations=ONLY_ROLES))
    assert result.change is not None
    assert _codes(result) == [UNMATCHED]


def test_a_rehearsed_config_set_gives_the_same_notice(theatre: Theatre) -> None:
    request = m.ConfigSetRequest(operations=ONLY_ROLES, rehearse=True)
    assert _codes(theatre.call(commands.config_set, request)) == [UNMATCHED]
    assert theatre.events() == []


def test_sync_of_a_hand_written_person_with_no_emails_gives_the_notice(theatre: Theatre) -> None:
    theatre.file("people").mkdir()
    theatre.file("people/zed.yaml").write_text("roles: [director]\n", encoding="utf-8")
    result = theatre.call(commands.sync_files_method, m.SyncRequest())
    assert UNMATCHED in _codes(result)
