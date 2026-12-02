"""Config files git merged, driven through the command line against real git merges (spec:
config-files, "A file git merged from troupe's versions is rewritten from the merged config" and
"Only an explicit command rewrites a file git merged"; config-projection-conflicts design D4 to D7).

Each rewritten file is checked against what the merged config renders, and against both sides, so
the file says what the merge of the two histories says, never what either side's text said.
"""

import json
import subprocess

import pytest

from cli_config_merges_shared import (
    BASE,
    STEPS,
    YAML,
    _merge,
    cli,
    ok,
    repo_fixture,  # noqa: F401
)
from gitrepo import Repo
from troupe.core.config.projection import file_hash, render
from troupe.core.errors import CODES

MD = ".troupe/actors/tester.md"
CHARACTER = "First paragraph.\n\nSecond paragraph.\n\nThird paragraph.\n"


def _branches(repo: Repo, base: list[str], feature: list[str], main: list[str]) -> None:
    """Set ``base`` and commit it on main, then ``feature`` on a branch from it and ``main`` on
    main, each committed; ends on main, unmerged."""
    ok("config", "set", *base)
    repo.commit_all("base")
    repo.git("switch", "-q", "-c", "feature")
    ok("config", "set", *feature)
    repo.commit_all("feature")
    repo.git("switch", "-q", "main")
    ok("config", "set", *main)
    repo.commit_all("main")


def _sides(repo: Repo, path: str) -> tuple[bytes, bytes]:
    return tuple(  # type: ignore[return-value]  # two sides
        subprocess.run(
            ["git", "show", f"{ref}:{path}"],  # noqa: S607
            cwd=repo.path,
            env=repo.env,
            capture_output=True,
            check=True,
        ).stdout
        for ref in ("main", "feature")
    )


def _merged_config() -> dict[str, object]:
    value = json.loads(ok("config", "get", "--json"))["value"]
    assert isinstance(value, dict)
    return value


def _kept(repo: Repo, kept: str) -> bytes:
    return (repo.path / ".troupe/local/artifacts/sha256" / kept[7:9] / kept[7:]).read_bytes()


def _events(repo: Repo) -> int:
    return sum(
        len(path.read_bytes().splitlines()) for path in (repo.path / ".troupe/events").iterdir()
    )


def _unmerged(repo: Repo) -> list[str]:
    return repo.git("diff", "--name-only", "--diff-filter=U").split()


def _yaml_conflicted(repo: Repo) -> None:
    _branches(repo, BASE, [STEPS % 1], ['actors.tester.expect=["out/other.txt"]'])
    assert _merge(repo) != 0
    assert _unmerged(repo) == [YAML]


# Requirement: A file git merged from troupe's versions is rewritten from the merged config


def test_sync_writes_a_conflicted_file_from_the_merged_config_keeps_it_and_leaves_git_unmerged(
    repo: Repo,
) -> None:
    _yaml_conflicted(repo)
    ours, theirs = _sides(repo, YAML)
    conflicted = (repo.path / YAML).read_bytes()
    code, out, err = cli("sync")
    assert code == 0, err
    written = (repo.path / YAML).read_bytes()
    assert written == render(_merged_config())["actors/tester.yaml"]
    assert written not in (ours, theirs)
    assert b"exit: 1" in written  # feature's change
    assert b"out/other.txt" in written  # main's change
    assert "git left it conflicted, from versions troupe wrote" in out
    assert f"git add {YAML} and commit the merge" in err
    assert file_hash(conflicted) in err
    assert _kept(repo, file_hash(conflicted)) == conflicted
    assert _unmerged(repo) == [YAML]  # with mark_merges_resolved unset, the index is left alone
    assert "TROUPE_SETTING_MARK_MERGES_RESOLVED=true" in err


def test_removed_on_one_side_and_changed_on_the_other_is_written_as_resolved_with_no_copy(
    repo: Repo,
) -> None:
    ok("config", "set", *BASE, "actors.tester.character=Old.")
    repo.commit_all("base")
    repo.git("switch", "-q", "-c", "feature")
    ok("config", "set", "actors.tester.character=New.")
    repo.commit_all("feature")
    repo.git("switch", "-q", "main")
    ok("config", "unset", "actors.tester.character")
    repo.commit_all("main")
    assert _merge(repo) != 0
    assert _unmerged(repo) == [MD]
    # git leaves the side that kept the file in place: a version troupe wrote, so it's replaced
    # as any older version is.
    assert (repo.path / MD).read_bytes() == b"New."
    code, _, err = cli("config", "set", "actors.tester.character=Kept.")
    assert code == 0, err
    assert (repo.path / MD).read_bytes() == b"Kept."
    assert not (repo.path / ".troupe/local/artifacts").exists()  # no copy was needed


def test_a_clean_line_merge_of_two_character_edits_is_rewritten_by_the_resolving_config_set(
    repo: Repo,
) -> None:
    edited_first = CHARACTER.replace("First", "Edited first")
    edited_third = CHARACTER.replace("Third", "Edited third")
    _branches(
        repo,
        [*BASE, f"actors.tester.character={CHARACTER}"],
        [f"actors.tester.character={edited_first}"],
        [f"actors.tester.character={edited_third}"],
    )
    assert _merge(repo) == 0  # git merged the text and committed the merge
    merged_text = (repo.path / MD).read_bytes()
    assert b"Edited first" in merged_text
    assert b"Edited third" in merged_text
    code, _, err = cli("config", "set", "actors.tester.character=Both.")
    assert code == 0, err
    assert (repo.path / MD).read_bytes() == b"Both."
    assert "git merged it from versions troupe wrote" in err
    assert _kept(repo, file_hash(merged_text)) == merged_text


# Requirement: Only an explicit command rewrites a file git merged


def test_perform_refuses_a_conflicted_file_naming_sync_and_starts_no_run(repo: Repo) -> None:
    _yaml_conflicted(repo)
    conflicted = (repo.path / YAML).read_bytes()
    code, _, err = cli("perform", "tester")
    assert code == CODES["config.file-not-troupes"]
    assert "git merged it from versions troupe wrote" in err
    assert "Run troupe sync" in err
    assert (repo.path / YAML).read_bytes() == conflicted
    assert cli("status") == (0, "No runs yet.\n", "")


def test_the_config_set_resolving_a_conflict_rewrites_a_merged_file_its_change_doesnt_write(
    repo: Repo,
) -> None:
    # Found by the merge property test: config conflicts in tester.md's character, and git also
    # conflicts tester.yaml. The resolving config set writes only tester.md, and troupe flush can't
    # run until config is resolved, so this config set must rewrite tester.yaml too.
    _branches(
        repo,
        BASE,
        [STEPS % 1, "actors.tester.character=One."],
        ['actors.tester.expect=["out/other.txt"]', "actors.tester.character=Two."],
    )
    assert _merge(repo) != 0
    assert sorted(_unmerged(repo)) == [MD, YAML]
    conflicted = (repo.path / YAML).read_bytes()
    code, _, err = cli("config", "set", "actors.tester.character=Both.")
    assert code == 0, err
    assert (repo.path / MD).read_bytes() == b"Both."
    assert (repo.path / YAML).read_bytes() == render(_merged_config())["actors/tester.yaml"]
    assert _kept(repo, file_hash(conflicted)) == conflicted


def test_a_config_set_that_doesnt_write_the_file_is_refused_naming_sync_and_records_nothing(
    repo: Repo,
) -> None:
    _yaml_conflicted(repo)
    events = _events(repo)
    code, _, err = cli(
        "config",
        "set",
        "actors.reviewer.runner=scripted",
        "actors.reviewer.expect=[]",
        STEPS.replace("tester", "reviewer") % 0,
    )
    assert code == CODES["config.file-not-troupes"]
    assert "Run troupe sync" in err
    assert _events(repo) == events
    assert not (repo.path / ".troupe/actors/reviewer.yaml").exists()


# With mark_merges_resolved unset, git's index is left alone (mark-config-resolved task 1.1).


def _index(repo: Repo) -> str:
    return repo.git("ls-files", "-s")


def _hand_edited_side(repo: Repo) -> None:
    """tester.yaml conflicted, with feature's side edited by hand and committed."""
    ok("config", "set", *BASE)
    repo.commit_all("base")
    repo.git("switch", "-q", "-c", "feature")
    yaml = repo.path / YAML
    yaml.write_bytes(yaml.read_bytes().replace(b"exit: 0", b"exit: 7"))
    repo.commit_all("feature, by hand")
    repo.git("switch", "-q", "main")
    ok("config", "set", 'actors.tester.expect=["out/other.txt"]')
    repo.commit_all("main")
    assert _merge(repo) != 0
    assert _unmerged(repo) == [YAML]


def test_sync_with_no_merge_leaves_the_index_byte_identical(repo: Repo) -> None:
    ok("config", "set", *BASE)
    repo.commit_all("base")
    yaml = repo.path / YAML
    older = yaml.read_bytes()
    ok("config", "set", STEPS % 1)
    repo.commit_all("newer")
    yaml.write_bytes(older)  # an older version troupe wrote, so flush rewrites it
    index = _index(repo)
    code, out, err = cli("sync")
    assert code == 0, err
    assert YAML in out
    assert _index(repo) == index


# Requirement: A rewritten unmerged file is marked resolved when the setting is on, and Policy can
# forbid marking a file resolved (mark-config-resolved design D3, D6, D7)

SETTING = "TROUPE_SETTING_MARK_MERGES_RESOLVED"
POLICY = "TROUPE_POLICY_ALLOW_MARK_MERGES_RESOLVED"


@pytest.fixture
def marking(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(SETTING, "true")


def _staged(repo: Repo, path: str) -> bytes:
    return subprocess.run(
        ["git", "show", f":0:{path}"],  # noqa: S607
        cwd=repo.path,
        env=repo.env,
        capture_output=True,
        check=True,
    ).stdout


@pytest.mark.usefixtures("marking")
def test_sync_marks_a_conflicted_file_resolved_and_the_merge_commits_with_no_git_add(
    repo: Repo,
) -> None:
    _yaml_conflicted(repo)
    code, out, err = cli("sync")
    assert code == 0, err
    written = (repo.path / YAML).read_bytes()
    assert written == render(_merged_config())["actors/tester.yaml"]
    assert _unmerged(repo) == []
    assert _staged(repo, YAML) == written
    assert "marked it resolved in git" in out
    assert "Commit the merge: troupe marked" in err
    repo.git("commit", "-q", "--no-edit")
    assert repo.git("show", f"HEAD:{YAML}").encode() == written


@pytest.mark.usefixtures("marking")
def test_the_config_set_resolving_config_removes_a_modify_delete_file_and_drops_its_entry(
    repo: Repo,
) -> None:
    ok("config", "set", *BASE, "actors.tester.character=Old.")
    repo.commit_all("base")
    repo.git("switch", "-q", "-c", "feature")
    ok("config", "set", "actors.tester.character=New.")
    repo.commit_all("feature")
    repo.git("switch", "-q", "main")
    ok("config", "unset", "actors.tester.character")
    repo.commit_all("main")
    assert _merge(repo) != 0
    assert _unmerged(repo) == [MD]
    code, out, err = cli("config", "unset", "actors.tester.character")
    assert code == 0, err
    assert not (repo.path / MD).exists()
    assert repo.git("ls-files", "-s", "--", MD) == ""
    assert "marked it resolved in git" in out


@pytest.mark.usefixtures("marking")
def test_only_the_rewritten_config_file_is_staged(repo: Repo) -> None:
    ok("config", "set", *BASE, "actors.tester.character=Old.")
    repo.write("src.txt", "a\n")
    repo.commit_all("base")
    repo.git("switch", "-q", "-c", "feature")
    ok("config", "set", STEPS % 1, "actors.tester.character=New.")
    repo.write("src.txt", "b\n")
    repo.commit_all("feature")
    repo.git("switch", "-q", "main")
    ok("config", "set", 'actors.tester.expect=["out/other.txt"]')
    repo.write("src.txt", "c\n")
    repo.commit_all("main")
    assert _merge(repo) != 0
    assert sorted(_unmerged(repo)) == [YAML, "src.txt"]
    others = [line for line in _index(repo).splitlines() if YAML not in line]
    code, _, err = cli("sync")
    assert code == 0, err
    assert _unmerged(repo) == ["src.txt"]
    assert [line for line in _index(repo).splitlines() if YAML not in line] == others


@pytest.mark.usefixtures("marking")
def test_policy_forbidding_it_rewrites_the_file_leaves_it_unmerged_and_names_the_policy(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(POLICY, "false")
    _yaml_conflicted(repo)
    conflicted = (repo.path / YAML).read_bytes()
    code, _, err = cli("sync")
    assert code == 0, err
    assert (repo.path / YAML).read_bytes() == render(_merged_config())["actors/tester.yaml"]
    assert _kept(repo, file_hash(conflicted)) == conflicted
    assert _unmerged(repo) == [YAML]
    assert f"git add {YAML}" in err
    assert f"{POLICY}=false" in err


def test_a_malformed_setting_fails_sync_and_writes_and_stages_nothing(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    _yaml_conflicted(repo)
    monkeypatch.setenv(SETTING, "yes")
    conflicted = (repo.path / YAML).read_bytes()
    index = _index(repo)
    code, _, err = cli("sync")
    assert code == CODES["settings.invalid-value"]
    assert SETTING in err
    assert (repo.path / YAML).read_bytes() == conflicted
    assert _index(repo) == index
