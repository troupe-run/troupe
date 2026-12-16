"""check.py lists a real working tree's changes, and narrow_pytest deselects in real pytest runs, in
one process and across workers (spec: check-scopes, "A core test scope runs only the changed test
files"; core-test-scopes design D2, D3).

The narrowing's pure parts are in unit/test_check_narrowing.py."""

import re
import subprocess
from pathlib import Path

import pytest

import check
import narrow_pytest

pytest_plugins = ["pytester"]

SCRIPTS = Path(narrow_pytest.__file__).resolve().parent
PASSED = re.compile(r"^PASSED (\S+)$")


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


@pytest.fixture(name="repo")
def repo_fixture(tmp_path: Path) -> Path:
    """A repository with two committed files and a clean working tree."""
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.email", "test@example.invalid")
    git(tmp_path, "config", "user.name", "Test")
    git(tmp_path, "config", "commit.gpgsign", "false")
    for name in ("tests/test_a.py", "tests/test_b.py"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("", encoding="utf-8")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "--no-verify", "-m", "start")
    return tmp_path


def test_a_clean_tree_lists_no_changes(repo: Path) -> None:
    assert check.changed_paths(repo) == ()


def test_staged_unstaged_deleted_and_untracked_changes_are_all_listed(repo: Path) -> None:
    (repo / "tests" / "test_a.py").write_text("x = 1\n", encoding="utf-8")
    git(repo, "add", "tests/test_a.py")
    (repo / "tests" / "test_b.py").unlink()
    (repo / "tests" / "test_new.py").write_text("", encoding="utf-8")
    (repo / "notes with space.md").write_text("", encoding="utf-8")

    assert check.changed_paths(repo) == (
        "notes with space.md",
        "tests/test_a.py",
        "tests/test_b.py",
        "tests/test_new.py",
    )


def test_a_staged_rename_lists_both_paths(repo: Path) -> None:
    git(repo, "mv", "tests/test_a.py", "tests/test_c.py")

    assert check.changed_paths(repo) == ("tests/test_a.py", "tests/test_c.py")


def test_a_directory_that_isnt_a_repository_says_why_the_changes_cant_be_listed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))

    listed = check.changed_paths(tmp_path)

    assert isinstance(listed, str)
    assert listed.startswith("`git diff` failed (")


def test_git_missing_says_why_the_changes_cant_be_listed(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", str(repo / "nowhere"))

    listed = check.changed_paths(repo)

    assert isinstance(listed, str)
    assert listed.startswith("`git diff` couldn't run (")


@pytest.fixture(name="suite")
def suite_fixture(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> pytest.Pytester:
    """Two directories a conftest tags as guard_pytest does, `unit` and `integ`, and a module
    outside both; two tests carry `unit` by hand because they read unit's files, and one carries
    `wide`. Run with narrow_pytest and no other of troupe's plugins."""
    monkeypatch.setenv("PYTHONPATH", str(SCRIPTS))
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    pytester.makeini(
        "[pytest]\ntestpaths = unit integ other\n"
        "addopts = -p narrow_pytest -p no:cacheprovider\n"
        "markers =\n    unit: a narrowed scope\n    integ: a narrowed scope\n"
        "    wide: another scope\n"
    )
    pytester.makeconftest(
        "import pytest\n\n\n"
        "@pytest.hookimpl(tryfirst=True)\n"
        "def pytest_collection_modifyitems(items):\n"
        "    for item in items:\n"
        "        for name in ('unit', 'integ'):\n"
        "            if item.path.parent.name == name:\n"
        "                item.add_marker(name)\n"
    )
    reads_unit = "import pytest\n\n\n@pytest.mark.unit\ndef test_reads():\n    pass\n"
    for path, body in (
        ("unit/test_a.py", "def test_a():\n    pass\n"),
        ("unit/test_b.py", "def test_b():\n    pass\n"),
        ("unit/test_c.py", "import pytest\n\n\n@pytest.mark.wide\ndef test_c():\n    pass\n"),
        ("integ/test_x.py", reads_unit),
        ("integ/test_y.py", "def test_y():\n    pass\n"),
        ("other/test_o.py", reads_unit),
    ):
        pytester.path.joinpath(path).parent.mkdir(exist_ok=True)
        pytester.path.joinpath(path).write_text(body, encoding="utf-8")
    return pytester


def ran(result: pytest.RunResult) -> set[str]:
    return {m[1] for line in result.outlines if (m := PASSED.match(line.strip()))}


A = "unit/test_a.py::test_a"
B = "unit/test_b.py::test_b"
C = "unit/test_c.py::test_c"
X = "integ/test_x.py::test_reads"
Y = "integ/test_y.py::test_y"
OTHER = "other/test_o.py::test_reads"
UNIT_A = ("--narrow-within", "unit=unit/**", "--narrow", "unit=unit/test_a.py")
INTEG_Y = ("--narrow-within", "integ=integ/**", "--narrow", "integ=integ/test_y.py")


def test_without_narrowing_every_test_runs(suite: pytest.Pytester) -> None:
    result = suite.runpytest_subprocess("-rA")

    assert ran(result) == {A, B, C, X, Y, OTHER}


@pytest.mark.parametrize("workers", [(), ("-n", "2")], ids=["one process", "two workers"])
def test_a_narrowed_directory_runs_only_its_named_modules_and_the_scopes_tests_elsewhere(
    suite: pytest.Pytester, workers: tuple[str, ...]
) -> None:
    result = suite.runpytest_subprocess("-rA", "-m", "unit", *UNIT_A, *workers)

    assert result.ret == pytest.ExitCode.OK
    assert ran(result) == {A, X, OTHER}


def test_the_narrowed_out_tests_are_counted_as_deselected(suite: pytest.Pytester) -> None:
    result = suite.runpytest_subprocess("-rA", "-m", "unit", *UNIT_A)

    assert result.parseoutcomes()["deselected"] == 3


def test_two_narrowed_scopes_keep_a_test_one_directory_tags_by_hand_for_the_other(
    suite: pytest.Pytester,
) -> None:
    # integ/test_x.py is in integ's directory, but carries `unit` because it reads unit's files:
    # a change to unit/test_a.py must still run it, though integ narrows to test_y.py.
    result = suite.runpytest_subprocess("-rA", "-m", "unit or integ", *UNIT_A, *INTEG_Y)

    assert ran(result) == {A, X, Y, OTHER}


def test_a_test_with_a_beside_tag_still_runs(suite: pytest.Pytester) -> None:
    result = suite.runpytest_subprocess(
        "-rA", "-m", "unit or wide", *UNIT_A, "--narrow-beside", "wide"
    )

    assert ran(result) == {A, C, X, OTHER}


def test_tests_without_a_narrowed_tag_are_left_alone(suite: pytest.Pytester) -> None:
    result = suite.runpytest_subprocess("-rA", *UNIT_A)

    assert ran(result) == {A, X, Y, OTHER}


@pytest.mark.parametrize(
    "given",
    [
        ("--narrow", "unit=unit/test_a.py"),
        ("--narrow-within", "unit=unit/**"),
        ("--narrow", "unit/test_a.py"),
        ("--narrow-within", "=unit/**"),
    ],
    ids=["modules only", "entries only", "no scope", "empty scope"],
)
def test_a_malformed_narrowing_stops_the_run_before_any_test(
    suite: pytest.Pytester, given: tuple[str, str]
) -> None:
    result = suite.runpytest_subprocess(*given)

    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "narrow_pytest:" in result.stderr.str()
    assert ran(result) == set()
