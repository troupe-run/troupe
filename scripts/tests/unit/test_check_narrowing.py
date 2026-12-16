"""check.py narrows core's test scopes to the changed test modules, or runs the whole scope and says
why (spec: check-scopes, "A core test scope runs only the changed test files", "A core test scope
runs whole when the change can't be narrowed"; core-test-scopes design D2, D3).

Listing a real working tree's changes, and the plugin in real pytest runs, are in
integration/test_check_narrowing_integration.py."""

from pathlib import Path

import pytest

import check
import guard
import narrow_pytest

DECLARATION = """\
version = 1

[scopes.troupe_unit]
paths = ["core/tests/unit/**"]
tests = ["core/tests/unit/**"]

[scopes.troupe_integration]
paths = ["core/tests/integration/**"]
tests = ["core/tests/integration/**"]

[scopes.store_text]
paths = ["store/**"]
tests = ["core/tests/**", "store/tests/**"]

[scopes.docs]
paths = ["docs/**"]
"""

UNIT = "core/tests/unit"


@pytest.fixture(name="declaration")
def declaration_fixture() -> guard.CheckPaths:
    return guard.check_paths(DECLARATION)


@pytest.fixture(name="root")
def root_fixture(tmp_path: Path) -> Path:
    """A tree holding two unit test modules, one integration module and a golden file."""
    for path in (
        f"{UNIT}/test_policy.py",
        f"{UNIT}/test_cli.py",
        "core/tests/integration/test_host.py",
        f"{UNIT}/golden.json",
    ):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text("", encoding="utf-8")
    return tmp_path


def test_the_narrowed_scopes_are_cores_two_test_scopes() -> None:
    assert frozenset({"troupe_unit", "troupe_integration"}) == check.NARROWED_SCOPES


def test_a_changed_test_module_narrows_its_scope_to_it(
    declaration: guard.CheckPaths, root: Path
) -> None:
    item = check.narrowing("troupe_unit", declaration, (f"{UNIT}/test_policy.py",), root)

    assert item.modules == (f"{UNIT}/test_policy.py",)
    assert item.entries == (f"{UNIT}/**",)
    assert item.describe() == (
        f"narrowing `troupe_unit` to {UNIT}/test_policy.py (the test modules changed against HEAD)"
    )


def test_changes_outside_the_scope_do_not_count(declaration: guard.CheckPaths, root: Path) -> None:
    changed = (f"{UNIT}/test_cli.py", "core/tests/integration/test_host.py", "docs/a.md")

    item = check.narrowing("troupe_unit", declaration, changed, root)

    assert item.modules == (f"{UNIT}/test_cli.py",)


def test_nothing_changed_in_the_scope_runs_the_whole_scope(
    declaration: guard.CheckPaths, root: Path
) -> None:
    item = check.narrowing("troupe_unit", declaration, ("docs/a.md",), root)

    assert item.modules == ()
    assert item.describe() == "running all of `troupe_unit`: nothing in it is changed against HEAD"


def test_a_clean_tree_runs_the_whole_scope(declaration: guard.CheckPaths, root: Path) -> None:
    assert check.narrowing("troupe_unit", declaration, (), root).modules == ()


def test_a_deleted_test_module_runs_the_whole_scope(
    declaration: guard.CheckPaths, root: Path
) -> None:
    changed = (f"{UNIT}/test_policy.py", f"{UNIT}/test_gone.py")

    item = check.narrowing("troupe_unit", declaration, changed, root)

    assert item.modules == ()
    assert f"{UNIT}/test_gone.py changed, and isn't an existing test module" in item.describe()


def test_a_changed_file_that_isnt_a_test_module_runs_the_whole_scope(
    declaration: guard.CheckPaths, root: Path
) -> None:
    changed = (f"{UNIT}/test_policy.py", f"{UNIT}/golden.json")

    item = check.narrowing("troupe_unit", declaration, changed, root)

    assert item.modules == ()
    assert f"{UNIT}/golden.json changed" in item.describe()


def test_a_python_file_not_named_test_runs_the_whole_scope(
    declaration: guard.CheckPaths, root: Path
) -> None:
    (root / UNIT / "helper.py").write_text("", encoding="utf-8")

    assert check.narrowing("troupe_unit", declaration, (f"{UNIT}/helper.py",), root).modules == ()


def test_changes_that_cant_be_listed_run_the_whole_scope_naming_why(
    declaration: guard.CheckPaths, root: Path
) -> None:
    item = check.narrowing("troupe_unit", declaration, "`git diff` failed (not a repo)", root)

    assert item.modules == ()
    assert item.describe() == (
        "running all of `troupe_unit`: the working tree's changes can't be listed: "
        "`git diff` failed (not a repo)"
    )


def test_only_the_narrowed_scopes_are_planned(
    declaration: guard.CheckPaths, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(check, "changed_paths", lambda root: (f"{UNIT}/test_policy.py",))

    plan = check.narrowings(("docs", "store_text", "troupe_unit"), declaration, root, {})

    assert [item.scope for item in plan] == ["troupe_unit"]


def test_scopes_that_dont_narrow_never_list_the_changes(
    declaration: guard.CheckPaths, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(root: Path) -> tuple[str, ...]:
        raise AssertionError("listed the changes for scopes that don't narrow")

    monkeypatch.setattr(check, "changed_paths", refuse)

    assert check.narrowings(("docs", "store_text"), declaration, root, {}) == ()


def test_github_actions_runs_the_whole_scope_without_listing_the_changes(
    declaration: guard.CheckPaths, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(root: Path) -> tuple[str, ...]:
        raise AssertionError("listed the changes on CI")

    monkeypatch.setattr(check, "changed_paths", refuse)

    [item] = check.narrowings(("troupe_unit",), declaration, root, {"GITHUB_ACTIONS": "true"})

    assert item.modules == ()
    assert (
        item.describe()
        == "running all of `troupe_unit`: on GitHub Actions, which runs every scope whole"
    )


def narrowed(modules: tuple[str, ...] = (f"{UNIT}/test_policy.py",)) -> check.Narrowing:
    return check.Narrowing("troupe_unit", (f"{UNIT}/**",), modules, "why")


def test_the_options_name_the_modules_the_entries_and_every_other_scope() -> None:
    options = check.narrow_options(("store_text", "troupe_unit"), (narrowed(),))

    assert options == [
        narrow_pytest.WITHIN,
        f"troupe_unit={UNIT}/**",
        narrow_pytest.OPTION,
        f"troupe_unit={UNIT}/test_policy.py",
        narrow_pytest.BESIDE,
        "store_text",
    ]


def test_a_scope_that_runs_whole_passes_no_options() -> None:
    assert check.narrow_options(("troupe_unit",), (narrowed(()),)) == []


def test_a_scope_that_runs_whole_is_beside_one_that_narrows() -> None:
    whole = check.Narrowing("troupe_integration", ("core/tests/integration/**",), (), "why")

    options = check.narrow_options(("troupe_integration", "troupe_unit"), (whole, narrowed()))

    assert options[-2:] == [narrow_pytest.BESIDE, "troupe_integration"]


def test_a_narrowed_check_runs_every_gate_and_adds_the_options_after_the_marker() -> None:
    full = dict(check.gates())
    plan = (narrowed(),)
    scoped = dict(check.gates(("troupe_unit",), plan=plan))

    assert list(scoped) == list(full)
    for label in full:
        if label != "tests":
            assert scoped[label] == full[label]
    options = check.narrow_options(("troupe_unit",), plan)
    assert scoped["tests"] == [*full["tests"], "-m", "troupe_unit", *options]


def test_without_a_plan_the_scoped_tests_gate_is_unchanged() -> None:
    assert dict(check.gates(("docs",)))["tests"] == [*dict(check.gates())["tests"], "-m", "docs"]


def test_main_prints_each_narrowing_and_passes_the_plan_to_the_tests_gate(
    root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (root / "scripts").mkdir()
    (root / "scripts" / "check-paths.toml").write_text(DECLARATION, encoding="utf-8")
    monkeypatch.setattr(check, "changed_paths", lambda root: (f"{UNIT}/test_policy.py",))
    # Off GitHub Actions, so the changes are listed; and off the coverage leg's variable, which
    # main refuses anywhere but GitHub Actions (CI's coverage leg sets it for this process too).
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv(check.LEG, raising=False)
    recorded: list[list[tuple[str, list[str]]]] = []

    def run_gates(steps: list[tuple[str, list[str]]], *args: object) -> int:
        recorded.append(steps)
        return 0

    monkeypatch.setattr(check, "run_gates", run_gates)

    assert check.main(["--scope", "troupe_unit"], root=root) == 0

    output = capsys.readouterr().out
    assert f"check: narrowing `troupe_unit` to {UNIT}/test_policy.py" in output
    [steps] = recorded
    assert dict(steps)["tests"][-4:] == [
        narrow_pytest.WITHIN,
        f"troupe_unit={UNIT}/**",
        narrow_pytest.OPTION,
        f"troupe_unit={UNIT}/test_policy.py",
    ]
