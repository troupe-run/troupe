"""The release workflow pins the bundle after each release (spec: releases; release-each-package
design D6). A workflow can't import pin_bundle.py or read the release config, so these tests keep
its copies of the branch and the bot's identity the same as theirs, and pin what the job may do."""

import json
from typing import Any

import yaml
from conftest import LOWEST, REPO

import bundle_gate
import guard
import pin_bundle
import release_config

WORKFLOW = ".github/workflows/release.yml"


def jobs() -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load((REPO / WORKFLOW).read_text(encoding="utf-8"))
    found: dict[str, Any] = loaded["jobs"]
    return found


def step(job: str, name: str) -> dict[str, Any]:
    steps: list[dict[str, Any]] = jobs()[job]["steps"]
    [found] = [s for s in steps if s.get("name") == name]
    return found


def test_release_please_exposes_whether_it_released() -> None:
    job = jobs()["release-please"]
    assert job["outputs"]["releases_created"] == (
        "${{ steps.release-please.outputs.releases_created }}"
    )
    named = "Open or update the release pull request, or release a merged one"
    assert step("release-please", named)["id"] == "release-please"


def test_the_pins_move_only_after_a_release() -> None:
    job = jobs()["pin-bundle"]
    assert job["needs"] == "release-please"
    assert job["if"] == "${{ needs.release-please.outputs.releases_created == 'true' }}"


def test_the_job_runs_in_the_release_environment_with_only_contents_and_pull_requests() -> None:
    job = jobs()["pin-bundle"]
    assert job["environment"] == "release"
    token = step("pin-bundle", "Mint the release App's token")["with"]
    assert {k for k in token if k.startswith("permission-")} == {
        "permission-contents",
        "permission-pull-requests",
    }
    assert token["permission-contents"] == token["permission-pull-requests"] == "write"


def test_it_runs_the_pinning_step_and_opens_a_pull_request_only_when_a_pin_moved() -> None:
    moved = step("pin-bundle", "Move the pins")
    assert "uv run scripts/pin_bundle.py --message" in moved["run"]
    assert moved["id"] == "pin"
    assert step("pin-bundle", "Open or update the pinning pull request")["if"] == (
        "${{ steps.pin.outputs.moved == 'true' }}"
    )


def test_the_branch_is_pin_bundles_and_the_guard_exempts_it_by_name() -> None:
    env = step("pin-bundle", "Open or update the pinning pull request")["env"]
    assert env["BRANCH"] == pin_bundle.BRANCH
    assert pin_bundle.BRANCH.startswith(guard.RELEASE_BRANCH_PREFIX)
    assert guard.reserved_release_branch(pin_bundle.BRANCH, "troupe-run/troupe")


def test_it_commits_as_the_bot_the_config_signs_off_as() -> None:
    """DCO needs the author to match the message's sign-off, which pin_bundle.py takes from the
    config's signoff."""
    env = step("pin-bundle", "Open or update the pinning pull request")["env"]
    signoff = json.loads((REPO / "release-please-config.json").read_text(encoding="utf-8"))[
        "signoff"
    ]
    assert f"{env['BOT_NAME']} <{env['BOT_EMAIL']}>" == signoff


def test_the_token_isnt_left_in_the_checkout_while_the_script_runs() -> None:
    [checkout] = [
        s for s in jobs()["pin-bundle"]["steps"] if s.get("uses", "").startswith("actions/checkout")
    ]
    assert checkout["with"]["persist-credentials"] is False


def test_the_tag_check_runs_after_release_please_even_when_it_failed() -> None:
    """A release-please that fails partway is a case the check must catch
    (release-missing-components design D3)."""
    job = jobs()["release-tags"]
    assert job["needs"] == "release-please"
    assert job["if"] == "${{ !cancelled() }}"


def test_the_tag_check_reads_with_github_token_outside_the_release_environment() -> None:
    job = jobs()["release-tags"]
    assert "environment" not in job
    assert job["permissions"] == {"contents": "read"}
    steps: list[dict[str, Any]] = job["steps"]
    assert not any("create-github-app-token" in s.get("uses", "") for s in steps)


def test_the_tag_check_reads_main_as_release_please_left_it() -> None:
    [checkout] = [
        s
        for s in jobs()["release-tags"]["steps"]
        if s.get("uses", "").startswith("actions/checkout")
    ]
    assert checkout["with"]["ref"] == "main"
    assert checkout["with"]["persist-credentials"] is False


def test_the_tag_check_pipes_every_tag_ref_into_the_script() -> None:
    check = step("release-tags", "Check every recorded version has its tag")
    # Read through .strip() so ruff's S105 doesn't take the token's expression for a password.
    assert check["env"]["GH_TOKEN"].strip() == "${{ github.token }}"
    command = " ".join(check["run"].split())
    assert (
        'gh api --paginate "repos/$GITHUB_REPOSITORY/git/matching-refs/tags" --jq '
        f"'.[].ref' | uv run --no-config --no-project --python {LOWEST} scripts/release_tags.py"
    ) in command
    assert "set -o pipefail" in check["run"]


def test_the_notes_check_runs_after_release_please_even_when_it_failed() -> None:
    """Bad notes stay a failure until they're repaired (release-notes-non-ascii design D3, D5)."""
    job = jobs()["release-notes"]
    assert job["needs"] == "release-please"
    assert job["if"] == "${{ !cancelled() }}"


def test_the_notes_check_reads_with_github_token_outside_the_release_environment() -> None:
    job = jobs()["release-notes"]
    assert "environment" not in job
    assert job["permissions"] == {"contents": "read"}
    steps: list[dict[str, Any]] = job["steps"]
    assert not any("create-github-app-token" in s.get("uses", "") for s in steps)


def test_the_notes_check_reads_main_as_release_please_left_it() -> None:
    [checkout] = [
        s
        for s in jobs()["release-notes"]["steps"]
        if s.get("uses", "").startswith("actions/checkout")
    ]
    assert checkout["with"]["ref"] == "main"
    assert checkout["with"]["persist-credentials"] is False


def test_the_notes_check_pipes_every_release_into_the_script() -> None:
    check = step("release-notes", "Check every recorded version's notes match its changelog")
    # Read through .strip() so ruff's S105 doesn't take the token's expression for a password.
    assert check["env"]["GH_TOKEN"].strip() == "${{ github.token }}"
    command = " ".join(check["run"].split())
    assert (
        'gh api --paginate "repos/$GITHUB_REPOSITORY/releases" --jq '
        "'.[] | [.tag_name, .body, .draft] | @json' | uv run --no-config --no-project "
        f"--python {LOWEST} scripts/release_notes.py"
    ) in command
    assert "set -o pipefail" in check["run"]


def gate_steps() -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = jobs()["bundle-gate"]["steps"]
    return steps


def index_of(name: str) -> int:
    return next(i for i, s in enumerate(gate_steps()) if s.get("name") == name)


FIND = "Find the release pull request"
GATE = "Would it release the bundle at pins that lag?"
DEFER = "Rebuild the release pull request without the bundle"
BUILD = "Open or update the release pull request, or release a merged one"
MINT = "Mint the release App's token"


def test_the_gate_judges_the_pull_request_release_please_just_built() -> None:
    """bundle-stale-pins design D1, D2: the main config first, then the gate, then the deferring
    run only when the gate says so."""
    job = jobs()["bundle-gate"]
    assert job["needs"] == "release-please"
    assert index_of(MINT) < index_of(FIND) < index_of(GATE) < index_of(DEFER)
    found = step("bundle-gate", FIND)
    assert found["env"]["BRANCH"] == "release-please--branches--main"
    assert found["env"]["GH_TOKEN"].strip() == "${{ steps.app-token.outputs.token }}"
    assert "--state open --json headRefOid" in found["run"]
    assert '"head=$head" >> "$GITHUB_OUTPUT"' in found["run"]


def test_a_gate_that_cant_judge_doesnt_stop_the_pins_moving() -> None:
    """Review of #639: the gate runs on the push that merges a release pull request too. In
    release-please's job, its failure skipped pin-bundle, so components released and were never
    pinned. In a job of its own, pin-bundle keys off release-please alone, and the gate still runs
    after a failed release-please, which may have rewritten the pull request first."""
    found = jobs()
    assert found["pin-bundle"]["needs"] == "release-please"
    assert "bundle-gate" not in json.dumps(found["pin-bundle"])
    assert found["bundle-gate"]["if"] == "${{ !cancelled() }}"
    names = [s.get("name") for s in found["release-please"]["steps"]]
    assert BUILD in names
    assert not {FIND, GATE, DEFER} & set(names)


def test_the_gate_job_mints_the_token_release_please_uses() -> None:
    gate, build = jobs()["bundle-gate"], jobs()["release-please"]
    assert gate["environment"] == build["environment"] == "release"
    assert step("bundle-gate", MINT) == step("release-please", MINT)


def test_the_gate_checks_out_the_pull_requests_commit_with_its_parent() -> None:
    steps = gate_steps()
    [checkout] = [s for s in steps if s.get("uses", "").startswith("actions/checkout")]
    assert index_of(FIND) < steps.index(checkout) < index_of(GATE)
    assert checkout["with"] == {
        "ref": "${{ steps.release-pr.outputs.head }}",
        "fetch-depth": 2,
        "persist-credentials": False,
    }
    assert checkout["if"] == "${{ steps.release-pr.outputs.head != '' }}"


def test_the_gate_judges_against_the_parent_and_defers_only_on_exit_1() -> None:
    gate = step("bundle-gate", GATE)
    assert gate["id"] == "gate"
    assert gate["if"] == "${{ steps.release-pr.outputs.head != '' }}"
    assert (
        f"uv run --no-config --no-project --python {LOWEST} scripts/bundle_gate.py --base HEAD^1"
    ) in gate["run"]
    assert bundle_gate.STALE == 1
    assert '1) echo "defer=true" >> "$GITHUB_OUTPUT" ;;' in gate["run"]
    assert '*) exit "$code" ;;' in gate["run"]


def test_the_deferring_run_uses_the_deferring_config_and_makes_no_releases() -> None:
    defer = step("bundle-gate", DEFER)
    build = step("release-please", BUILD)
    assert defer["if"] == "${{ steps.gate.outputs.defer == 'true' }}"
    assert defer["uses"] == build["uses"]
    assert defer["with"] == {
        "token": "${{ steps.app-token.outputs.token }}",
        "config-file": release_config.DEFERRED_CONFIG,
        "manifest-file": build["with"]["manifest-file"],
        "skip-github-release": True,
    }
    assert build["with"]["config-file"] == release_config.CONFIG
    assert "id" not in defer


def test_pin_bundle_still_keys_off_the_first_release_please_run() -> None:
    job = jobs()["release-please"]
    assert job["outputs"] == {
        "releases_created": "${{ steps.release-please.outputs.releases_created }}"
    }
    assert step("release-please", BUILD)["id"] == "release-please"
