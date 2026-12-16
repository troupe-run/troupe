"""troupe's declaration scopes each runner plugin and core's two test directories, and the plugin
SDK's scope reaches every runner's suite (spec: check-scopes, "Each package outside core has a
scope", "Core's test directories each have a scope"). Here, not in scripts/tests,
because naming a package's path makes a suite reach it (package-check-scopes design D6)."""

import tomllib
from pathlib import Path

import pytest

import guard

TESTS_ROOT = next(p for p in Path(__file__).resolve().parents if p.name == "tests")
"""This suite's tests directory, found by name so the file can sit at any depth under it."""


def _troupes_declaration() -> guard.CheckPaths:
    return guard.check_paths(
        (TESTS_ROOT.parents[1] / guard.CHECK_PATHS).read_text(encoding="utf-8")
    )


def test_troupes_declaration_scopes_the_ollama_runners_source_to_runner_ollama() -> None:
    declaration = _troupes_declaration()
    paths = ["plugins/runner-ollama/src/troupe_runner_ollama/runner.py"]
    assert guard.check_scope(paths, declaration).names == ("runner_ollama",)


def test_troupes_declaration_scopes_the_anthropic_runners_source_to_runner_anthropic() -> None:
    # Spec: check-scopes, "A commit that changes the Anthropic runner".
    declaration = _troupes_declaration()
    paths = ["plugins/runner-anthropic/src/troupe_runner_anthropic/runner.py"]
    assert guard.check_scope(paths, declaration).names == ("runner_anthropic",)


def test_troupes_declaration_scopes_the_openai_runners_source_to_runner_openai() -> None:
    declaration = _troupes_declaration()
    paths = ["plugins/runner-openai/src/troupe_runner_openai/runner.py"]
    assert guard.check_scope(paths, declaration).names == ("runner_openai",)


def test_the_plugin_sdks_scope_reaches_every_runner_plugins_suite() -> None:
    root = TESTS_ROOT.parents[1]
    text = (root / guard.CHECK_PATHS).read_text(encoding="utf-8")
    sdk_tests = tomllib.loads(text)["scopes"]["plugin_sdk"]["tests"]
    runners = sorted(path.name for path in (root / "plugins").glob("runner-*") if path.is_dir())
    assert "runner-ollama" in runners
    for runner in runners:
        assert f"plugins/{runner}/tests/**" in sdk_tests, runner


# Each kind of commit in core, as the guard answers it from troupe's declaration (spec:
# check-scopes, "Core's test directories each have a scope"; core-test-scopes design D1, D4).
@pytest.mark.parametrize(
    ("paths", "label"),
    [
        (["packages/troupe/tests/unit/test_policy.py"], "troupe_unit"),
        (["packages/troupe/tests/integration/test_run_host.py"], "troupe_integration"),
        (
            [
                "packages/troupe/tests/unit/test_policy.py",
                "packages/troupe/tests/integration/test_run_host.py",
            ],
            "troupe_integration,troupe_unit",
        ),
        (
            ["packages/troupe/tests/unit/test_policy.py", "openspec/changes/x/tasks.md"],
            "openspec,troupe_unit",
        ),
        (
            [
                "packages/troupe/tests/unit/test_policy.py",
                "packages/troupe-store-text/src/troupe_store_text/store.py",
            ],
            "store_text,troupe_unit",
        ),
        (["docs/the-company/theatres.md", "contributing/runs.md"], "docs"),
        # A comment-only change is still a path in no scope: the guard reads paths, not content
        # (troupe-run/infrastructure#593).
        (["packages/troupe/src/troupe/core/policy.py"], "full"),
        (["packages/troupe/src/troupe/cli/parser.py"], "full"),
        (
            ["packages/troupe/tests/storetesting.py", "packages/troupe/tests/unit/test_policy.py"],
            "full",
        ),
        (["packages/troupe/tests/fixtures/mid-step-paused.json"], "full"),
        (["packages/troupe/tests/smoke/test_new.py"], "full"),
        (["packages/troupe/README.md"], "full"),
        (["packages/troupe/pyproject.toml"], "full"),
    ],
    ids=[
        "unit-test",
        "integration-test",
        "unit-and-integration",
        "test-with-openspec",
        "test-with-package-source",
        "docs",
        "comment-only-source",
        "source",
        "test-with-helper",
        "fixtures",
        "new-test-directory",
        "readme",
        "pyproject",
    ],
)
def test_troupes_declaration_answers_each_kind_of_core_commit(paths: list[str], label: str) -> None:
    assert guard.check_scope(paths, _troupes_declaration()).label == label


def test_core_test_scopes_run_their_own_directory() -> None:
    tests = dict(_troupes_declaration().tests)
    for scope, directory in (("troupe_unit", "unit"), ("troupe_integration", "integration")):
        assert tests[scope] == (f"packages/troupe/tests/{directory}/**",)
