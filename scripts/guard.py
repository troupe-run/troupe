# Source: troupe-run/infrastructure. Change it there; copies in other repositories are delivered.
"""Workflow guardrails for every repository the org builds in (spec: development-workflow).

Every rule is a pure function from facts to a Decision. Thin entry points gather the facts, apply
the rules, honour a person-granted override, and refuse or allow:

    guard.py pre-commit              git hook (.githooks/pre-commit)
    guard.py commit-msg FILE         git hook (.githooks/commit-msg)
    guard.py claude-pre-tool-use     Claude Code PreToolUse hook (.claude/settings.json)
    guard.py claude-session-start    Claude Code SessionStart hook
    guard.py pre-push                git hook (.githooks/pre-push)
    guard.py ci                      the same rules on GitHub, for a push or pull request
    guard.py check-scope             CI: what changed paths (stdin) need from scripts/check.py
    guard.py override RULE --reason  a person grants one override, from their own terminal

The rules live in modules beside this file, each short enough to review in one read (#350;
split-guard-modules design D1): guard_facts (rule ids, Decision, git facts), guard_commits
(git-level rules), guard_shell (reading shell commands), guard_gh_words (reading gh commands),
guard_pr (pr-closes-issue, review threads), guard_gh (the gh rules), guard_push (force-pushes),
guard_claude (Bash rules together, grants, edits, overrides), guard_range (a range of commits,
Dependabot), guard_github (the checks run only on GitHub) and guard_wording (the delivered-wording
rule). This file holds the entry points,
and re-exports the names other scripts and the tests read as guard.X.

Standard library only, so it runs under `uv run --no-project` without installing anything.
These guardrails stop honest shortcuts; they are not a security boundary (design D1).

The rules are documented in troupe-run/infrastructure (docs/development-workflow.md). "Design D<n>"
refers to troupe's archived workflow-guardrails change, which holds the reasoning behind each rule.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import TextIO

# The guard's modules are imported, so Python would cache their bytecode in scripts/__pycache__ of
# whichever repository runs the hook. The single guard.py, run as __main__, never wrote one; this
# keeps it that way (split-guard-modules design D1).
sys.dont_write_bytecode = True
# ruff: noqa: E402  (the module imports below have to follow that line)

from guard_claude import GH_FILE_FLAGS as GH_FILE_FLAGS
from guard_claude import consume_override as consume_override
from guard_claude import edit_decision as edit_decision
from guard_claude import first_refusal as first_refusal
from guard_claude import grant_override as grant_override
from guard_claude import grantable as grantable
from guard_claude import grantable_push as grantable_push
from guard_claude import granted_key as granted_key
from guard_claude import shell_decisions as shell_decisions
from guard_commits import AUTOSQUASH_PREFIXES as AUTOSQUASH_PREFIXES
from guard_commits import BREAKING_FOOTER as BREAKING_FOOTER
from guard_commits import CHECK_PATHS as CHECK_PATHS
from guard_commits import CHECK_PATHS_FIX as CHECK_PATHS_FIX
from guard_commits import CHECK_TIMEOUT_SECONDS as CHECK_TIMEOUT_SECONDS
from guard_commits import CHECKED_TREES as CHECKED_TREES
from guard_commits import CHECKED_TREES_KEEP as CHECKED_TREES_KEEP
from guard_commits import CHECKED_TREES_LIMIT as CHECKED_TREES_LIMIT
from guard_commits import DELIVERY_LIST as DELIVERY_LIST
from guard_commits import ENCODING_COMMENT as ENCODING_COMMENT
from guard_commits import FULL_CHECK as FULL_CHECK
from guard_commits import HEAD_UNCHECKED as HEAD_UNCHECKED
from guard_commits import MARKUP as MARKUP
from guard_commits import RESERVED_SCOPES as RESERVED_SCOPES
from guard_commits import SCHEMA_PATHS as SCHEMA_PATHS
from guard_commits import SCOPE_KEYS as SCOPE_KEYS
from guard_commits import SCOPE_NAME as SCOPE_NAME
from guard_commits import STEERING_COMMENT as STEERING_COMMENT
from guard_commits import UNTICKED as UNTICKED
from guard_commits import CheckPaths as CheckPaths
from guard_commits import CheckPathsError as CheckPathsError
from guard_commits import ReadStaged as ReadStaged
from guard_commits import Scope as Scope
from guard_commits import TestReads as TestReads
from guard_commits import UnmatchedTests as UnmatchedTests
from guard_commits import base_comment_test as base_comment_test
from guard_commits import check_paths as check_paths
from guard_commits import check_scope as check_scope
from guard_commits import checked_trees_path as checked_trees_path
from guard_commits import comment_only as comment_only
from guard_commits import comment_test as comment_test
from guard_commits import commit_branch_change as commit_branch_change
from guard_commits import commit_checks as commit_checks
from guard_commits import commit_message as commit_message
from guard_commits import commit_on_main as commit_on_main
from guard_commits import delivered_file_staged as delivered_file_staged
from guard_commits import delivered_paths as delivered_paths
from guard_commits import directory_tags as directory_tags
from guard_commits import head_unchecked as head_unchecked
from guard_commits import marker_expression as marker_expression
from guard_commits import pr_description as pr_description
from guard_commits import pr_title as pr_title
from guard_commits import read_working_tree as read_working_tree
from guard_commits import record_checked_tree as record_checked_tree
from guard_commits import schema_commit_type as schema_commit_type
from guard_commits import schema_files as schema_files
from guard_commits import tag_violations as tag_violations
from guard_commits import unmatched_tests as unmatched_tests
from guard_commits import unticked_archived_tasks as unticked_archived_tasks
from guard_facts import ALLOW as ALLOW
from guard_facts import BLOCKED_RULE as BLOCKED_RULE
from guard_facts import CAPABILITY_LABELS_PATH as CAPABILITY_LABELS_PATH
from guard_facts import CAPABILITY_RULE as CAPABILITY_RULE
from guard_facts import CLOSING as CLOSING
from guard_facts import COMMIT_PATTERN as COMMIT_PATTERN
from guard_facts import COMMIT_TYPES as COMMIT_TYPES
from guard_facts import DELIVERED_WORDING_RULE as DELIVERED_WORDING_RULE
from guard_facts import DEPENDABOT_BRANCH_PREFIX as DEPENDABOT_BRANCH_PREFIX
from guard_facts import EDIT_TOOLS as EDIT_TOOLS
from guard_facts import GUARD_DIR as GUARD_DIR
from guard_facts import GUARD_MODULES as GUARD_MODULES
from guard_facts import HOOKS_PATH as HOOKS_PATH
from guard_facts import OPENSPEC_RULE as OPENSPEC_RULE
from guard_facts import OVERRIDABLE_RULES as OVERRIDABLE_RULES
from guard_facts import RELEASING_TYPES as RELEASING_TYPES
from guard_facts import REPOSITORY_LOCATION_VARIABLES as REPOSITORY_LOCATION_VARIABLES
from guard_facts import RULES as RULES
from guard_facts import SHELL_EXPANSION as SHELL_EXPANSION
from guard_facts import SHELL_TOOLS as SHELL_TOOLS
from guard_facts import SKILL_LINKS_RULE as SKILL_LINKS_RULE
from guard_facts import SKILLS_SCOPE_RULE as SKILLS_SCOPE_RULE
from guard_facts import SOURCE_REPOSITORY as SOURCE_REPOSITORY
from guard_facts import TAMPER_RULE as TAMPER_RULE
from guard_facts import Decision as Decision
from guard_facts import _committing_env as _committing_env
from guard_facts import _git_env as _git_env
from guard_facts import committing_paths as committing_paths
from guard_facts import current_branch as current_branch
from guard_facts import git as git
from guard_facts import hooks_activated as hooks_activated
from guard_facts import matching_change as matching_change
from guard_facts import repo_root as repo_root
from guard_gh import GH_API_EQUIVALENTS as GH_API_EQUIVALENTS
from guard_gh import GH_API_OWNER_ONLY as GH_API_OWNER_ONLY
from guard_gh import GH_API_WORKFLOW_WRITES as GH_API_WORKFLOW_WRITES
from guard_gh import GH_BUILTIN_GROUPS as GH_BUILTIN_GROUPS
from guard_gh import GH_GRANTED as GH_GRANTED
from guard_gh import GH_HELP_FORWARDED as GH_HELP_FORWARDED
from guard_gh import GH_MUTATION_EQUIVALENTS as GH_MUTATION_EQUIVALENTS
from guard_gh import GH_MUTATIONS_ALLOWED as GH_MUTATIONS_ALLOWED
from guard_gh import GH_MUTATIONS_CONDITIONAL as GH_MUTATIONS_CONDITIONAL
from guard_gh import GH_MUTATIONS_OWNER_ONLY as GH_MUTATIONS_OWNER_ONLY
from guard_gh import GH_NOT_GRANTED as GH_NOT_GRANTED
from guard_gh import GH_OWNER_ONLY as GH_OWNER_ONLY
from guard_gh import GH_READS as GH_READS
from guard_gh import GH_WORKFLOW_WRITES as GH_WORKFLOW_WRITES
from guard_gh import HELP_FLAGS as HELP_FLAGS
from guard_gh import HOLD_LABEL as HOLD_LABEL
from guard_gh import NOT_LISTED_FIX as NOT_LISTED_FIX
from guard_gh import OWNER_ONLY_MESSAGES as OWNER_ONLY_MESSAGES
from guard_gh import TAMPER as TAMPER
from guard_gh import _not_listed as _not_listed
from guard_gh import _owner_only as _owner_only
from guard_gh import api_lifts_hold as api_lifts_hold
from guard_gh import flagged_owner_only as flagged_owner_only
from guard_gh import gh_decision as gh_decision
from guard_gh import gh_help_request as gh_help_request
from guard_gh import guard_tamper as guard_tamper
from guard_gh import removed_labels as removed_labels
from guard_gh import unread_flag as unread_flag
from guard_gh_words import GH_API_VALUE_FLAGS as GH_API_VALUE_FLAGS
from guard_gh_words import GH_CODESPACE_VALUE_FLAGS as GH_CODESPACE_VALUE_FLAGS
from guard_gh_words import GH_GROUP_ON_OFF_FLAGS as GH_GROUP_ON_OFF_FLAGS
from guard_gh_words import GH_GROUP_VALUE_FLAGS as GH_GROUP_VALUE_FLAGS
from guard_gh_words import GH_LEAF_COMMANDS as GH_LEAF_COMMANDS
from guard_gh_words import GH_PR_CREATE_BOOLEAN_SHORT_FLAGS as GH_PR_CREATE_BOOLEAN_SHORT_FLAGS
from guard_gh_words import GH_PR_CREATE_VALUE_FLAGS as GH_PR_CREATE_VALUE_FLAGS
from guard_gh_words import GH_REPO_GROUPS as GH_REPO_GROUPS
from guard_gh_words import GH_REPO_VALUE_FLAGS as GH_REPO_VALUE_FLAGS
from guard_gh_words import GH_ROOT_ON_OFF_FLAGS as GH_ROOT_ON_OFF_FLAGS
from guard_gh_words import REPO_PART as REPO_PART
from guard_gh_words import REPO_SCP as REPO_SCP
from guard_gh_words import REPO_URL as REPO_URL
from guard_gh_words import THROWAWAY_DELETABLE as THROWAWAY_DELETABLE
from guard_gh_words import THROWAWAY_KEPT as THROWAWAY_KEPT
from guard_gh_words import THROWAWAY_OWNER as THROWAWAY_OWNER
from guard_gh_words import GhWords as GhWords
from guard_gh_words import graphql_mutations as graphql_mutations
from guard_gh_words import normalise_repository as normalise_repository
from guard_gh_words import pr_create_flags as pr_create_flags
from guard_gh_words import pr_target as pr_target
from guard_gh_words import read_gh as read_gh
from guard_gh_words import remote_urls as remote_urls
from guard_gh_words import targets_this_repository as targets_this_repository
from guard_gh_words import throwaway_kind as throwaway_kind
from guard_github import BLOCKED_TIMEOUT_SECONDS as BLOCKED_TIMEOUT_SECONDS
from guard_github import CAPABILITY_LABELS_TIMEOUT_SECONDS as CAPABILITY_LABELS_TIMEOUT_SECONDS
from guard_github import CAPABILITY_LABELS_URL as CAPABILITY_LABELS_URL
from guard_github import CAPABILITY_LINE as CAPABILITY_LINE
from guard_github import CAPABILITY_REPOSITORIES as CAPABILITY_REPOSITORIES
from guard_github import CAPABILITY_SHAPE as CAPABILITY_SHAPE
from guard_github import CAPABILITY_STANDARD_CHANGE as CAPABILITY_STANDARD_CHANGE
from guard_github import GITHUB_API as GITHUB_API
from guard_github import ISSUE_REFERENCE as ISSUE_REFERENCE
from guard_github import OPENSPEC_ALL_PATHS as OPENSPEC_ALL_PATHS
from guard_github import OPENSPEC_CONFIG as OPENSPEC_CONFIG
from guard_github import OPENSPEC_PIN as OPENSPEC_PIN
from guard_github import OPENSPEC_TIMEOUT_SECONDS as OPENSPEC_TIMEOUT_SECONDS
from guard_github import QUEUE_REF as QUEUE_REF
from guard_github import REQUIREMENT_HEADING as REQUIREMENT_HEADING
from guard_github import REQUIREMENT_INDEX as REQUIREMENT_INDEX
from guard_github import SKILL_LINKS_DIR as SKILL_LINKS_DIR
from guard_github import SKILL_LINKS_PENDING as SKILL_LINKS_PENDING
from guard_github import SKILLS_DIR as SKILLS_DIR
from guard_github import SKILLS_SCOPE as SKILLS_SCOPE
from guard_github import SKILLS_SCOPE_LINE as SKILLS_SCOPE_LINE
from guard_github import SYMLINK_MODE as SYMLINK_MODE
from guard_github import YAML_COMMENT as YAML_COMMENT
from guard_github import CapabilitySpec as CapabilitySpec
from guard_github import MalformedCapabilityLineError as MalformedCapabilityLineError
from guard_github import OpenSpecIssue as OpenSpecIssue
from guard_github import OpenSpecItem as OpenSpecItem
from guard_github import OpenSpecRun as OpenSpecRun
from guard_github import OpenSpecScope as OpenSpecScope
from guard_github import OpenSpecUnavailableError as OpenSpecUnavailableError
from guard_github import UnreadableGitHubError as UnreadableGitHubError
from guard_github import UnreadableLabelsError as UnreadableLabelsError
from guard_github import UnreadableOpenSpecReportError as UnreadableOpenSpecReportError
from guard_github import blocked_by as blocked_by
from guard_github import blocked_by_on_github as blocked_by_on_github
from guard_github import capability_label as capability_label
from guard_github import capability_labels as capability_labels
from guard_github import capability_line as capability_line
from guard_github import capability_specs as capability_specs
from guard_github import closed_issues as closed_issues
from guard_github import declared_labels as declared_labels
from guard_github import github_get as github_get
from guard_github import open_blockers as open_blockers
from guard_github import openspec_refusal as openspec_refusal
from guard_github import openspec_scope as openspec_scope
from guard_github import openspec_strict as openspec_strict
from guard_github import purpose_lines as purpose_lines
from guard_github import queued_pull_request as queued_pull_request
from guard_github import read_openspec_report as read_openspec_report
from guard_github import requirement_name as requirement_name
from guard_github import run_openspec as run_openspec
from guard_github import skill_links as skill_links
from guard_github import skills_scope as skills_scope
from guard_pr import REVIEW_BOT as REVIEW_BOT
from guard_pr import REVIEW_LABEL as REVIEW_LABEL
from guard_pr import REVIEW_LOOKUP_TIMEOUT_SECONDS as REVIEW_LOOKUP_TIMEOUT_SECONDS
from guard_pr import REVIEW_THREAD_QUERY as REVIEW_THREAD_QUERY
from guard_pr import REVIEW_TIERS as REVIEW_TIERS
from guard_pr import ReviewLookupError as ReviewLookupError
from guard_pr import conversation_tier as conversation_tier
from guard_pr import is_review_bot as is_review_bot
from guard_pr import pr_closes_issue as pr_closes_issue
from guard_pr import read_review_thread as read_review_thread
from guard_pr import review_resolve_decision as review_resolve_decision
from guard_pr import review_tier as review_tier
from guard_push import FORCE_RULE as FORCE_RULE
from guard_push import FULL_SHA as FULL_SHA
from guard_push import PUSH_FORCE_OPTIONS as PUSH_FORCE_OPTIONS
from guard_push import PUSH_SHORT_VALUE_OPTIONS as PUSH_SHORT_VALUE_OPTIONS
from guard_push import PUSH_TARGET_QUERY as PUSH_TARGET_QUERY
from guard_push import PUSH_VALUE_OPTIONS as PUSH_VALUE_OPTIONS
from guard_push import PushLookupError as PushLookupError
from guard_push import PushTarget as PushTarget
from guard_push import _cached_push_target as _cached_push_target
from guard_push import _push_target as _push_target
from guard_push import force_push as force_push
from guard_push import judge_force_push as judge_force_push
from guard_push import read_push_target as read_push_target
from guard_range import DELIVERY_AUTHOR_EMAIL as DELIVERY_AUTHOR_EMAIL
from guard_range import DEPENDABOT_BRANCH as DEPENDABOT_BRANCH
from guard_range import DEPENDABOT_BUMPS_LINE as DEPENDABOT_BUMPS_LINE
from guard_range import DEPENDABOT_DOCS as DEPENDABOT_DOCS
from guard_range import DEPENDABOT_KINDS as DEPENDABOT_KINDS
from guard_range import DEPENDABOT_LOCKS as DEPENDABOT_LOCKS
from guard_range import DEPENDABOT_MANIFESTS as DEPENDABOT_MANIFESTS
from guard_range import DEPENDABOT_REPOSITORIES as DEPENDABOT_REPOSITORIES
from guard_range import DEPENDABOT_REQUIREMENT as DEPENDABOT_REQUIREMENT
from guard_range import DEPENDABOT_SHORT_SUBJECT as DEPENDABOT_SHORT_SUBJECT
from guard_range import DEPENDABOT_SPECIFIER as DEPENDABOT_SPECIFIER
from guard_range import DEPENDABOT_SUBJECT as DEPENDABOT_SUBJECT
from guard_range import DEPENDABOT_VERSION as DEPENDABOT_VERSION
from guard_range import DEPENDENCY_FILES as DEPENDENCY_FILES
from guard_range import EXEMPT_UPDATE_TYPES as EXEMPT_UPDATE_TYPES
from guard_range import PACKAGE_NAME_SEPARATORS as PACKAGE_NAME_SEPARATORS
from guard_range import RELEASE_BRANCH_PREFIX as RELEASE_BRANCH_PREFIX
from guard_range import RELEASE_REPOSITORIES as RELEASE_REPOSITORIES
from guard_range import UPDATE_TYPE as UPDATE_TYPE
from guard_range import USES_LINE as USES_LINE
from guard_range import VERSION_NUMBER as VERSION_NUMBER
from guard_range import WORKFLOWS_DIR as WORKFLOWS_DIR
from guard_range import _is_null, _show
from guard_range import bumps_line_versions as bumps_line_versions
from guard_range import changed_paths as changed_paths
from guard_range import commits_in_range as commits_in_range
from guard_range import delivered_changes_by_others as delivered_changes_by_others
from guard_range import dependabot_branch_change as dependabot_branch_change
from guard_range import dependabot_ineligibility as dependabot_ineligibility
from guard_range import dependabot_line_kind as dependabot_line_kind
from guard_range import dependabot_pairs_kind as dependabot_pairs_kind
from guard_range import dependabot_range_kind as dependabot_range_kind
from guard_range import dependabot_short_subject as dependabot_short_subject
from guard_range import dependabot_subject_kind as dependabot_subject_kind
from guard_range import dependabot_update_kind as dependabot_update_kind
from guard_range import lock_move as lock_move
from guard_range import lock_versions as lock_versions
from guard_range import non_dependency_paths as non_dependency_paths
from guard_range import nonconforming_commits as nonconforming_commits
from guard_range import requirement_commit_kind as requirement_commit_kind
from guard_range import requirement_reasons as requirement_reasons
from guard_range import reserved_dependabot_branch as reserved_dependabot_branch
from guard_range import reserved_release_branch as reserved_release_branch
from guard_range import run_ci as run_ci
from guard_range import schema_commit_types as schema_commit_types
from guard_range import short_subject_reasons as short_subject_reasons
from guard_shell import ARRAY_START as ARRAY_START
from guard_shell import ASSIGNMENT as ASSIGNMENT
from guard_shell import CASE_STATEMENT as CASE_STATEMENT
from guard_shell import COMMAND_START as COMMAND_START
from guard_shell import DATA_PROGRAMS as DATA_PROGRAMS
from guard_shell import DOUBLE_QUOTED_SHELL_SYNTAX as DOUBLE_QUOTED_SHELL_SYNTAX
from guard_shell import GIT_FLAG_OPTIONS as GIT_FLAG_OPTIONS
from guard_shell import GIT_INLINE_VALUE_PREFIXES as GIT_INLINE_VALUE_PREFIXES
from guard_shell import GIT_VALUE_OPTIONS as GIT_VALUE_OPTIONS
from guard_shell import HEREDOC_MARK as HEREDOC_MARK
from guard_shell import HEREDOC_OPERATOR as HEREDOC_OPERATOR
from guard_shell import MARKED as MARKED
from guard_shell import MAX_DEPTH as MAX_DEPTH
from guard_shell import OPERATORS as OPERATORS
from guard_shell import POWERSHELL_ASSIGNMENTS as POWERSHELL_ASSIGNMENTS
from guard_shell import POWERSHELL_DATA_PROGRAMS as POWERSHELL_DATA_PROGRAMS
from guard_shell import POWERSHELL_EXPRESSION_START as POWERSHELL_EXPRESSION_START
from guard_shell import POWERSHELL_OPERATORS as POWERSHELL_OPERATORS
from guard_shell import POWERSHELL_SHELLS as POWERSHELL_SHELLS
from guard_shell import POWERSHELL_STRING_COMMANDS as POWERSHELL_STRING_COMMANDS
from guard_shell import POWERSHELL_VALUE_OPTIONS as POWERSHELL_VALUE_OPTIONS
from guard_shell import REDIRECTION as REDIRECTION
from guard_shell import RESERVED_WORDS as RESERVED_WORDS
from guard_shell import SHELL_WRAPPERS as SHELL_WRAPPERS
from guard_shell import SHELLS as SHELLS
from guard_shell import SPAN_MARK as SPAN_MARK
from guard_shell import UNQUOTED_SHELL_SYNTAX as UNQUOTED_SHELL_SYNTAX
from guard_shell import ShellReading as ShellReading
from guard_shell import _program as _program
from guard_shell import commands_run as commands_run
from guard_shell import git_unread_option as git_unread_option
from guard_shell import read_shell as read_shell
from guard_shell import skip_hooks as skip_hooks
from guard_shell import split_command as split_command
from guard_shell import strip_heredocs as strip_heredocs
from guard_wording import WORDING_MIN_WORDS as WORDING_MIN_WORDS
from guard_wording import WORDING_REFUSES as WORDING_REFUSES
from guard_wording import WordingCopy as WordingCopy
from guard_wording import is_test_file as is_test_file
from guard_wording import wording_copies as wording_copies
from guard_wording import wording_decision as wording_decision
from guard_wording import wording_in_commit as wording_in_commit
from guard_wording import wording_in_range as wording_in_range
from guard_wording import wording_warning as wording_warning


def guard_is_reviewed(root: Path, running: Path = Path(__file__)) -> bool:
    """True if the running guard, and each module beside it that it imports, is byte-identical to
    its copy on origin/main, so a guard edited on a branch can refuse but never grant (design D3;
    split-guard-modules design D3). Any doubt, such as a module missing here or there, is False."""
    files = {"scripts/guard.py": running}
    files.update({module: running.parent / Path(module).name for module in GUARD_MODULES})
    for path, on_disk in files.items():
        try:
            here = git(root, "hash-object", "--", str(on_disk))
            reviewed = git(root, "rev-parse", "--verify", "--quiet", f"origin/main:{path}")
        except RuntimeError, OSError:
            return False
        if not here or here != reviewed:
            return False
    return True


# --- entry points ----------------------------------------------------------------------------


def run_pre_push(root: Path, refs: Iterable[str]) -> int:
    """git pre-push hook: stdin lines are '<local ref> <local sha> <remote ref> <remote sha>'."""
    for line in refs:
        parts = line.split()
        if len(parts) != 4:
            continue
        local_ref, local_sha, _, remote_sha = parts
        if _is_null(local_sha):
            continue  # deleting a remote branch sends no commits
        commits = commits_in_range(root, remote_sha, local_sha)
        decisions = [nonconforming_commits(root, commits), schema_commit_types(root, commits)]
        refusal = first_refusal(root, decisions, f"push {local_ref}")
        if refusal is not None:
            print(refusal.text(), file=sys.stderr)
            return 1
    return 0


class UnreadableTitleError(Exception):
    """A pull_request event whose payload has no string title: malformed input, not "no title"."""


class UnreadableHeadRepositoryError(Exception):
    """A pull_request event whose head repository is present but isn't an object with a string
    full_name: malformed input, not "no repository" (open-release-exemption design D2)."""


class UnreadableDescriptionError(Exception):
    """A pull_request event whose payload has no body, or one that's neither a string nor null:
    malformed input, not "no description" (guard-closes-issue design D3)."""


class UnreadableMergeGroupError(Exception):
    """A merge_group event without a string base and head commit, and a base branch ref: malformed
    input, never "no range" (merge-queue design D3)."""


def _merge_group_inputs(payload: dict[str, object]) -> tuple[str, str, str]:
    """A merge group's base on its branch, its head, and the name of the branch it lands on."""
    group = payload.get("merge_group")
    fields = group if isinstance(group, dict) else {}
    base, head, ref = fields.get("base_sha"), fields.get("head_sha"), fields.get("base_ref")
    if not (
        isinstance(base, str)
        and isinstance(head, str)
        and isinstance(ref, str)
        and ref.startswith("refs/heads/")
    ):
        raise UnreadableMergeGroupError(os.environ.get("GITHUB_EVENT_PATH", "no GITHUB_EVENT_PATH"))
    return base, head, ref.removeprefix("refs/heads/")


def _description(pull_request: dict[str, object]) -> str:
    """A pull request's description: GitHub sends null for an empty one, which is "" here."""
    if "body" not in pull_request:
        raise UnreadableDescriptionError(
            os.environ.get("GITHUB_EVENT_PATH", "no GITHUB_EVENT_PATH")
        )
    body = pull_request["body"]
    if body is None:
        return ""
    if not isinstance(body, str):
        raise UnreadableDescriptionError(
            os.environ.get("GITHUB_EVENT_PATH", "no GITHUB_EVENT_PATH")
        )
    return body


def _head_repository(pull_request: dict[str, object]) -> str | None:
    """The repository a pull request's branch lives in: a fork's name for a fork. None when the
    payload names none, as for a deleted fork, whose head.repo is null."""
    head = pull_request.get("head")
    repo = head.get("repo") if isinstance(head, dict) else None
    if repo is None:
        return None
    full_name = repo.get("full_name") if isinstance(repo, dict) else None
    if not isinstance(full_name, str):
        raise UnreadableHeadRepositoryError(
            os.environ.get("GITHUB_EVENT_PATH", "no GITHUB_EVENT_PATH")
        )
    return full_name


def _event_payload() -> dict[str, object]:
    event_path = os.environ.get("GITHUB_EVENT_PATH")
    if event_path and Path(event_path).is_file():
        payload = json.loads(Path(event_path).read_text(encoding="utf-8"))
        if isinstance(payload, dict):
            return payload
    return {}


def _has_commit(root: Path, sha: str) -> bool:
    result = subprocess.run(
        ["git", "cat-file", "-e", f"{sha}^{{commit}}"],
        cwd=root,
        capture_output=True,
        check=False,
        env=_git_env(),
    )
    return result.returncode == 0


def github_ci_inputs(
    root: Path,
) -> tuple[str | None, str, str | None, str | None, str | None, str | None]:
    """The range, branch, pull request title, the branch's repository and the pull request's
    description for this GitHub Actions run (design D11; release-please-prs design D3;
    open-release-exemption design D2; guard-closes-issue design D2). A push has no title or
    description, and its repository is the run's; a pull request's is its head repository. A merge
    group is judged as a push to the branch it lands on, never as the queue's own branch, which
    matches no change: each pull request in it passed the branch rule (merge-queue design D3)."""
    event = os.environ.get("GITHUB_EVENT_NAME", "")
    payload = _event_payload()
    if event == "merge_group":
        group_base, group_head, group_branch = _merge_group_inputs(payload)
        repository = os.environ.get("GITHUB_REPOSITORY") or None
        return group_base, group_head, group_branch, None, repository, None
    head = git(root, "rev-parse", "HEAD")
    if event == "pull_request":
        pull_request = payload.get("pull_request")
        title = pull_request.get("title") if isinstance(pull_request, dict) else None
        if not isinstance(title, str):
            raise UnreadableTitleError(os.environ.get("GITHUB_EVENT_PATH", "no GITHUB_EVENT_PATH"))
        base_branch = os.environ.get("GITHUB_BASE_REF", "main")
        base = git(root, "merge-base", f"origin/{base_branch}", head, check=False) or None
        repository = _head_repository(pull_request) if isinstance(pull_request, dict) else None
        description = _description(pull_request) if isinstance(pull_request, dict) else None
        branch = os.environ.get("GITHUB_HEAD_REF")
        return base, head, branch, title, repository, description
    before = payload.get("before")
    branch = os.environ.get("GITHUB_REF_NAME")
    if not isinstance(before, str) or not before or _is_null(before):
        before = git(root, "merge-base", "origin/main", head, check=False) or None
    elif not _has_commit(root, before):
        # A force push replaced it, and the clone holds only what a ref reaches, so judge the
        # branch from where it left main, as for a first push (minor-corrections design D3).
        base = git(root, "merge-base", "origin/main", head, check=False) or None
        if base is not None:
            print(
                f"guard: the push's previous tip {before[:7]} isn't in this clone (a force "
                f"push?), so the range starts where the branch left main ({base[:7]})."
            )
        before = base
    return before, head, branch, None, os.environ.get("GITHUB_REPOSITORY") or None, None


def run_ci_entry(
    root: Path,
    base: str | None,
    head: str | None,
    branch: str | None,
    title: str | None = None,
    repository: str | None = None,
    read_labels: Callable[[], frozenset[str]] = declared_labels,
    description: str | None = None,
    read_github: Callable[[str], object] | None = None,
) -> int:
    from_github = head is None
    if head is None:
        try:
            base, head, branch, title, repository, description = github_ci_inputs(root)
        except UnreadableTitleError as error:
            refusal = Decision(
                "commit-message",
                f"couldn't read the pull request's title from the event payload ({error}).",
                "Re-run the check. If it fails again, the event payload is malformed: tell the "
                "owner, with the run's URL.",
            )
            print(refusal.text(), file=sys.stderr)
            return 1
        except UnreadableDescriptionError as error:
            refusal = Decision(
                "pr-closes-issue",
                f"couldn't read the pull request's description from the event payload ({error}).",
                "Re-run the check. If it fails again, the event payload is malformed: tell the "
                "owner, with the run's URL.",
            )
            print(refusal.text(), file=sys.stderr)
            return 1
        except UnreadableMergeGroupError as error:
            refusal = Decision(
                "commit-branch-change",
                f"couldn't read the merge group's base, head or branch from the event payload "
                f"({error}).",
                "Re-run the check. If it fails again, the event payload is malformed: tell the "
                "owner, with the run's URL.",
            )
            print(refusal.text(), file=sys.stderr)
            return 1
        except UnreadableHeadRepositoryError as error:
            refusal = Decision(
                "commit-branch-change",
                "couldn't read the pull request's head repository from the event payload "
                f"({error}).",
                "Re-run the check. If it fails again, the event payload is malformed: tell the "
                "owner, with the run's URL.",
            )
            print(refusal.text(), file=sys.stderr)
            return 1
    refusals = run_ci(root, base, head, branch, title, repository, description)
    # After the git-level rules, and outside run_ci, which needs no OpenSpec (design D1).
    scope = openspec_scope(
        changed_paths(root, commits_in_range(root, base, head)),
        branch,
        title is not None,
        lambda path: (root / path).is_dir(),
    )
    notes: list[str] = []
    strict = openspec_strict(root, scope, notes=notes)
    for note in notes:
        print(note)
    if strict.refused:
        refusals.append(strict)
    # The repository the run is in, not the branch's, so a fork is judged against troupe's labels
    # (guard-capability-label-at-proposal design D1).
    label_notes: list[str] = []
    labels = capability_label(
        root, scope, os.environ.get("GITHUB_REPOSITORY") or None, read_labels, notes=label_notes
    )
    for note in label_notes:
        print(note)
    if labels.refused:
        refusals.append(labels)
    # Every skill's link, read from the head's tree (openspec-2-4-1 design D9).
    link_notes: list[str] = []
    links = skill_links(root, head, notes=link_notes)
    for note in link_notes:
        print(note)
    if links.refused:
        refusals.append(links)
    # OpenSpec keeps its skills in the repository (skill-links-strict design D2).
    scope_setting = skills_scope(root, head)
    if scope_setting.refused:
        refusals.append(scope_setting)
    # The repository the run is in resolves a bare #n, as GitHub's own closing keywords do. A
    # release pull request is exempt, as from pr-closes-issue: its body is release-please's
    # changelog, whose words aren't closing lines (#359's review).
    blocked = blocked_by_on_github(
        os.environ.get("GITHUB_EVENT_NAME", "") if from_github else "",
        _event_payload(),
        None if reserved_release_branch(branch, repository) else description,
        os.environ.get("GITHUB_REPOSITORY") or None,
        read_github or github_get,
    )
    if blocked.refused:
        refusals.append(blocked)
    for refusal in refusals:
        print(refusal.text(), file=sys.stderr)
    if not refusals:
        print(f"guard: every rule passes for {branch or 'this range'}.")
    return 1 if refusals else 0


def run_pre_commit(root: Path) -> int:
    branch = current_branch(root)
    staged = committing_paths(root)

    def checks() -> Iterable[Decision]:
        yield commit_on_main(branch)
        yield commit_branch_change(root, branch)
        yield unticked_archived_tasks(staged, ReadStaged(root))
        # The list as committed as well as staged, so a commit can't remove its own protection.
        delivered = delivered_paths(ReadStaged(root)) | delivered_paths(
            lambda path: _show(root, "HEAD", path)
        )
        yield delivered_file_staged(staged, delivered)
        yield wording_in_commit(root, staged, ReadStaged(root), delivered_paths(ReadStaged(root)))

    refusal = first_refusal(root, checks(), f"commit on {branch}")
    if refusal is not None:
        print(refusal.text(), file=sys.stderr)
        return 1
    return 0


def run_check_scope(
    root: Path, paths: Iterable[str], stdout: TextIO | None = None, base: str | None = None
) -> int:
    """CI's entry to the commit hook's decision: `scope=` and `check-args=` for $GITHUB_OUTPUT.

    Reads the declaration from the working tree, which CI has checked out at the head. No paths
    means the full check; a malformed declaration fails and answers nothing (design D6). With
    `base`, a comment-only file is judged against its merge base (cheap-rules-and-comment-scope D4).
    """
    out = sys.stdout if stdout is None else stdout
    text = read_working_tree(root)(CHECK_PATHS)
    test = base_comment_test(root, base)
    try:
        scope = check_scope(paths, None if text is None else check_paths(text), test)
    except CheckPathsError as error:
        print(error.decision().text(), file=sys.stderr)
        return 1
    print(f"scope={scope.label}\ncheck-args={' '.join(scope.args)}", file=out)
    return 0


def _as_git_strips(message: str) -> str:
    """COMMIT_EDITMSG as git's editor cleanup commits it: comment lines, and everything from the
    `git commit -v` scissors line on, dropped. The hook sees it before that cleanup, and can't tell
    an editor from -m, so a -m message's "#" lines are left to the push and GitHub checks."""
    lines = message.split("\n")
    cut = next((i for i, x in enumerate(lines) if "-" * 24 + " >8 " in x), len(lines))
    return "\n".join(x for x in lines[:cut] if not x.startswith("#"))


def run_commit_msg(root: Path, message_file: Path) -> int:
    message = message_file.read_text(encoding="utf-8")
    first = next((line for line in message.splitlines() if line.strip()), "")

    def checks() -> Iterable[Decision]:
        yield commit_message(_as_git_strips(message))
        yield schema_commit_type(message, committing_paths(root))

    refusal = first_refusal(root, checks(), f"commit message: {first}")
    if refusal is None:
        # Last, once every rule that needs no test run has passed: git writes the message only
        # after pre-commit, so the check runs here, judged as the commit it was in pre-commit
        # (cheap-rules-and-comment-scope design D1).
        action = f"commit on {current_branch(root)}"
        refusal = first_refusal(root, [commit_checks(root)], action)
    if refusal is not None:
        print(refusal.text(), file=sys.stderr)
        return 1
    return 0


def _names_override_dir(file_path: str, cwd: Path) -> bool:
    """True if the path, as written or resolved, has the override directory as a part, in any
    repository and any case, as the shell rule refuses the word anywhere (design D11)."""
    target = Path(file_path)
    target = target if target.is_absolute() else cwd / target
    parts = (*target.parts, *target.resolve().parts)
    return any(part.lower() == GUARD_DIR for part in parts)


def _deny(out: TextIO, refusal: Decision) -> int:
    deny = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": refusal.text(),
        }
    }
    print(json.dumps(deny), file=out)
    return 0


def run_claude_pre_tool_use(payload: dict[str, object], stdout: TextIO | None = None) -> int:
    out = sys.stdout if stdout is None else stdout
    tool = str(payload.get("tool_name", ""))
    tool_input = payload.get("tool_input")
    tool_input = tool_input if isinstance(tool_input, dict) else {}
    cwd = Path(str(payload.get("cwd") or os.getcwd()))
    edited = str(tool_input.get("file_path") or tool_input.get("notebook_path") or "")
    if tool in EDIT_TOOLS and edited and _names_override_dir(edited, cwd):
        # Before the repository is looked up: from inside a git directory there's no work tree,
        # and the override files of any repository are off limits (design D11).
        return _deny(out, TAMPER)
    root = repo_root(cwd) if cwd.is_dir() else None
    if root is None:
        return 0
    decisions: list[Decision]
    action: str
    if tool in EDIT_TOOLS:
        file_path = str(tool_input.get("file_path") or tool_input.get("notebook_path") or "")
        if not file_path:
            return 0
        decisions = [edit_decision(root, file_path, current_branch(root))]
        action = f"{tool} {file_path}"
    elif tool in SHELL_TOOLS:
        command = str(tool_input.get("command", ""))
        decisions = shell_decisions(command, cwd, tool)
        action = f"{tool}: {command[:200]}"
    else:
        return 0
    refusal = first_refusal(root, decisions, action)
    if refusal is not None:
        return _deny(out, refusal)
    # A grant comes only after every refusal, never for an override-excused command (grantable
    # re-reads the rules), and only from the reviewed guard (design D4).
    command = str(tool_input.get("command", ""))
    if (
        tool == "Bash"
        and grantable(command, cwd, root)
        and guard_is_reviewed(root)
        and (key := granted_key(shlex.split(command, posix=True))) is not None
    ):
        group, sub = key
        allow = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "allow",
                "permissionDecisionReason": (
                    f"guard: gh {group} {sub} is on the guard's allow-list (granted)."
                ),
            }
        }
        print(json.dumps(allow), file=out)
    elif tool == "Bash" and grantable_push(command, cwd) and guard_is_reviewed(root):
        granted = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "allow",
                "permissionDecisionReason": (
                    "guard: a lease push of this branch's own pull request, on its tip (granted)."
                ),
            }
        }
        print(json.dumps(granted), file=out)
    return 0


WORKFLOW_SUMMARY = (
    "This repository's workflow is enforced by guardrails ("
    f"https://github.com/{SOURCE_REPOSITORY}/blob/main/docs/development-workflow.md): "
    "issue -> OpenSpec change (/openspec-propose) on a branch named after the change -> "
    "/openspec-apply-change -> PR that closes the issue -> act on Claude's review of the last push "
    "(fix or answer each finding; resolve only nits; the review resolves its must-fixes and the "
    "nits a push fixed) -> once it's clean, archive by amending the last commit, push, and mark "
    "the PR ready -> merge -> comment on and close the issue. Conventional Commits; "
    "scripts/check.py passes before every commit. "
    "When a guardrail refuses, follow its fix; don't work around it. Only the owner can grant "
    "an override."
)


def activate_hooks(root: Path) -> str | None:
    """Turn the repository's git hooks on if they aren't; return a notice when it changed them, or
    when git would skip one of them.

    The one place hook activation lives: the session-start hook and scripts/check.py both call it.
    """
    notices = []
    configured = git(root, "config", "--get", "core.hooksPath", check=False)
    if configured != HOOKS_PATH:
        git(root, "config", "core.hooksPath", HOOKS_PATH)
        notices.append(hooks_activated(configured))
    notices += skipped_hook_notices(root)
    return " ".join(notices) or None


def skipped_hook_notices(root: Path) -> list[str]:
    """A notice for each hook git skips because it isn't executable (spec: development-workflow).

    Only a notice: refusing would block a repository whose fix is made elsewhere, and changing the
    mode here would leave a change in the clone. Git for Windows has no executable bit; it runs a
    hook that starts with #!, so there is nothing to report there (executable-hooks design D6).
    """
    hooks = root / HOOKS_PATH
    if os.name == "nt" or not hooks.is_dir():
        return []
    delivered = delivered_paths(read_working_tree(root))
    notices = []
    for hook in sorted(hooks.iterdir()):
        if not hook.is_file() or os.access(hook, os.X_OK):
            continue
        path = f"{HOOKS_PATH}/{hook.name}"
        if path in delivered:
            fix = (
                f"It's delivered from {SOURCE_REPOSITORY}, where the next plan sets its mode; "
                "don't change it here."
            )
        else:
            fix = f"Make it executable: git update-index --chmod=+x {path}, then commit."
        notices.append(f"Git skips {path}: it isn't executable. {fix}")
    return notices


def run_claude_session_start(root: Path, stdout: TextIO | None = None) -> int:
    out = sys.stdout if stdout is None else stdout
    notes: list[str] = []
    activated = activate_hooks(root)
    if activated is not None:
        notes.append(activated)
    branch = current_branch(root)
    change = matching_change(root, branch)
    if change is not None:
        notes.append(
            f"Branch '{branch}' matches the OpenSpec change "
            f"{change.relative_to(root).as_posix()}: edits and commits are allowed."
        )
    else:
        notes.append(
            f"Branch '{branch}' has no matching OpenSpec change: edits and commits will be "
            "refused until you switch to, or create, the change's branch."
        )
    context = {
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": " ".join([WORKFLOW_SUMMARY, *notes]),
        }
    }
    print(json.dumps(context), file=out)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="guard.py", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="entry", required=True, metavar="ENTRY")
    sub.add_parser("pre-commit", help="git pre-commit hook")
    message = sub.add_parser("commit-msg", help="git commit-msg hook")
    message.add_argument("message_file")
    sub.add_parser("claude-pre-tool-use", help="Claude Code PreToolUse hook (JSON on stdin)")
    sub.add_parser("claude-session-start", help="Claude Code SessionStart hook")
    push = sub.add_parser("pre-push", help="git pre-push hook (refs on stdin)")
    push.add_argument("remote", nargs="?", help="passed by git; not needed")
    push.add_argument("url", nargs="?", help="passed by git; not needed")
    ci = sub.add_parser("ci", help="re-check a push or pull request on GitHub")
    ci.add_argument("--base", help="exclusive start of the range (default: from GitHub)")
    ci.add_argument("--head", help="end of the range (default: from GitHub)")
    ci.add_argument("--branch", help="branch the range belongs to (default: from GitHub)")
    ci.add_argument("--title", help="a pull request's title to check (default: from GitHub)")
    ci.add_argument(
        "--description",
        help="a pull request's description to check for a closing line (default: from GitHub)",
    )
    ci.add_argument(
        "--repository",
        help="owner/name of the repository the branch lives in (default: from GitHub)",
    )
    scope = sub.add_parser(
        "check-scope", help="what changed paths (stdin) need from scripts/check.py, for CI"
    )
    scope.add_argument("--base", help="judge comment-only .py files against its merge base")
    grant = sub.add_parser("override", help="grant one override (a person, in a terminal)")
    grant.add_argument("rule", choices=OVERRIDABLE_RULES)
    grant.add_argument("--reason", required=True)
    args = parser.parse_args(argv)

    if args.entry == "claude-pre-tool-use":
        return run_claude_pre_tool_use(json.loads(sys.stdin.read() or "{}"))
    # git runs its hooks at the top of the worktree being committed or pushed, so they judge that
    # one, and a grant is for the worktree the person is in, whatever CLAUDE_PROJECT_DIR names
    # (override-worktree-check-limit-535 design D9).
    here = args.entry in ("pre-commit", "commit-msg", "pre-push", "override")
    start = Path(os.getcwd() if here else os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    root = repo_root(start)
    if root is None:
        print("guard: not inside a git repository.", file=sys.stderr)
        return 1
    if args.entry == "pre-commit":
        return run_pre_commit(root)
    if args.entry == "commit-msg":
        return run_commit_msg(root, Path(args.message_file))
    if args.entry == "claude-session-start":
        sys.stdin.read()
        return run_claude_session_start(root)
    if args.entry == "pre-push":
        return run_pre_push(root, sys.stdin.read().splitlines())
    if args.entry == "ci":
        return run_ci_entry(
            root,
            args.base,
            args.head,
            args.branch,
            args.title,
            args.repository,
            description=args.description,
        )
    if args.entry == "check-scope":
        return run_check_scope(root, sys.stdin.read().splitlines(), base=args.base)
    path = grant_override(root, args.rule, args.reason)
    record = json.loads(path.read_text(encoding="utf-8"))
    print(
        f"guard: override granted for '{args.rule}' (one action) on branch '{record['branch']}' "
        f"in {record['worktree']}. Recorded in {path.parent}."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
