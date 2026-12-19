"""Projecting sources to files: a sources value that isn't a group makes no file, and a stray file
is refused with a fix that names a source's file (spec: sources, config-files)."""

from pathlib import Path

import pytest

from config_files_shared import CONFIG, _theatre
from troupe.core.config.projection import flush, render
from troupe.core.errors import TroupeError


def test_sources_that_arent_a_group_make_no_file() -> None:
    assert render({"sources": "github"}) == {}


def test_a_stray_files_fix_names_every_kind_of_config_file_a_source_included(
    tmp_path: Path,
) -> None:
    theatre = _theatre(tmp_path)
    (theatre / ".troupe" / "sources").mkdir()
    (theatre / ".troupe" / "sources" / "notes.txt").write_text("mine", encoding="utf-8")
    with pytest.raises(TroupeError) as caught:
        flush(theatre, CONFIG, {})
    assert caught.value.problem == (
        ".troupe/sources/notes.txt: no kind of config file is named like this, so troupe doesn't "
        "know what it is."
    )
    assert caught.value.fix == (
        "Move it out of .troupe/, or delete it. Config files are written by troupe config set; an "
        "actor is actors/<name>.yaml, with actors/<name>.md for its character, a runtime "
        "runtimes/<name>.yaml, a flow flows/<name>.yaml, a source sources/<name>.yaml, a role "
        "roles/<name>.yaml, and a person people/<handle>.yaml."
    )
