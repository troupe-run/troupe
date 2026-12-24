# Source: troupe-run/infrastructure. Change it there; copies in other repositories are delivered.
"""Reading a gh command: the repository it names or runs in, its flags, gh pr create's
target, gh api's method, endpoint and fields, its GraphQL queries and mutations, and the throwaway
repositories (spec: development-workflow; the words before a subcommand, spec: guard-commands).

Part of the guard, split from scripts/guard.py to keep each file short enough to review in one read
(#350; split-guard-modules design D1). scripts/guard.py is the entry point the hooks and workflows
run; it imports this module and re-exports what other scripts read. Standard library only, like the
rest of the guard."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from guard_facts import Decision, git

REPO_PART = re.compile(r"[\w.-]+")
REPO_URL = re.compile(r"(?:https|ssh)://(?:[^@/]+@)?([^@/:]+)(?::\d+)?/(.+)")
REPO_SCP = re.compile(r"[^@/:]+@([^@/:]+):(.+)")
GH_PR_CREATE_VALUE_FLAGS = frozenset(
    {
        "-a", "--assignee", "--attach", "-B", "--base", "-b", "--body", "-F", "--body-file", "-H",
        "--head", "-l", "--label", "-m", "--milestone", "-p", "--project", "-R", "--repo",
        "--recover", "-r", "--reviewer", "-T", "--template", "-t", "--title",
    }
)  # fmt: skip
"""gh pr create's flags that take the next word as their value, so it isn't read as a flag.
From gh 2.102.0's pkg/cmd/pr/create/create.go, and -R/--repo from pkg/cmdutil/repo_override.go."""
GH_PR_CREATE_BOOLEAN_SHORT_FLAGS = frozenset({"-d", "-e", "-f", "-w"})
"""gh pr create's short flags that take no value: --draft, --editor, --fill and --web."""


def normalise_repository(name: str) -> tuple[str, str, str] | None:
    """A repository name or remote URL as (host, owner, name), lower-cased; None if unrecognised.

    Accepts what gh accepts for --repo (OWNER/REPO, HOST/OWNER/REPO, an https:// URL) and the
    SSH forms a remote may use (git@HOST:OWNER/REPO, ssh://git@HOST/OWNER/REPO). A trailing
    .git and / are dropped, and a name without a host means github.com (design decision 3).
    """
    text = name.strip().lower().rstrip("/").removesuffix(".git")
    host: str | None = None
    if match := REPO_URL.fullmatch(text) or REPO_SCP.fullmatch(text):
        host, text = match.group(1), match.group(2)
    parts = text.split("/")
    if host is None and len(parts) == 3:
        host, parts = parts[0], parts[1:]
    if len(parts) != 2 or not all(
        REPO_PART.fullmatch(part) and part not in (".", "..")
        for part in (*parts, *([] if host is None else [host]))
    ):
        return None
    return (host or "github.com", parts[0], parts[1])


def remote_urls(cwd: Path) -> list[str]:
    """The fetch and push URLs of every remote of the repository at cwd; empty if there's none."""
    try:
        listing = git(cwd, "remote", "-v", check=False)
    except OSError:
        return []
    return [fields[1] for line in listing.splitlines() if len(fields := line.split()) >= 2]


def pr_create_flags(args: Sequence[str]) -> list[tuple[str, str | None]]:
    """gh pr create's flags as gh (pflag) reads them, in order, as (flag, value): a long flag by
    its long name, a short one as -x, and None for a flag given no value. Positional words are left
    out, and -- ends the flags (refuse-substituted-pr-body design D3).

    A long flag's value follows = or, for a flag that takes one, is the next word whatever it looks
    like. A word starting with one - is short flags, read letter by letter: a boolean letter is
    taken and the next one read; a letter that takes a value takes the rest of the word (dropping
    one = when more follows) or, when nothing follows, the next word. An unknown letter ends the
    word: gh refuses the command, so it creates nothing."""
    flags: list[tuple[str, str | None]] = []
    index = 0
    while index < len(args):
        word = args[index]
        index += 1
        if word == "--":
            break
        if word.startswith("--"):
            name, equals, inline = word.partition("=")
            if equals:
                flags.append((name, inline))
            elif name in GH_PR_CREATE_VALUE_FLAGS:
                flags.append((name, args[index] if index < len(args) else None))
                index += 1
            else:
                flags.append((name, None))
            continue
        letters = word[1:] if word.startswith("-") else ""
        while letters:
            flag, letters = f"-{letters[0]}", letters[1:]
            after_equals = letters[1:] if letters[:1] == "=" and letters[1:] else None
            if flag in GH_PR_CREATE_VALUE_FLAGS:
                if letters:
                    flags.append((flag, letters if after_equals is None else after_equals))
                else:
                    flags.append((flag, args[index] if index < len(args) else None))
                    index += 1
                break
            if flag not in GH_PR_CREATE_BOOLEAN_SHORT_FLAGS:
                break
            if after_equals is not None:
                flags.append((flag, after_equals))
                break
            flags.append((flag, None))
    return flags


def pr_target(words: Sequence[str], args: Sequence[str]) -> str | None:
    """The repository a gh pr create names, in gh's order: -R/--repo, then GH_REPO set for the
    command, then GH_REPO in the environment. None when it names none (design decision 1)."""
    target: str | None = None
    for flag, value in pr_create_flags(args):
        if flag in ("-R", "--repo"):
            target = value or ""
    if target is not None:
        return target
    for word in words:
        variable, equals, value = word.partition("=")
        if not equals or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", variable):
            break
        if variable == "GH_REPO":
            target = value
    return target if target is not None else os.environ.get("GH_REPO")


def targets_this_repository(target: str | None, remotes: Iterable[str]) -> bool:
    """Whether a PR's target is this repository. A target that isn't named or can't be read, or
    a clone with no readable remote, counts as this repository (design decisions 2 and 4)."""
    if target is None:
        return True
    named = normalise_repository(target)
    ours = {repository for url in remotes if (repository := normalise_repository(url))}
    return named is None or not ours or named in ours


_SEG = r"[^/]+"


# Throwaway repositories (design D2): any write by an agent, but only infra-probe-* may be deleted,
# and archiving, unarchiving or deleting the others' records is the owner's.
THROWAWAY_OWNER = "troupe-run"
THROWAWAY_DELETABLE = ("infra-probe-",)
THROWAWAY_KEPT = ("spike-", "bakeoff-")
# gh's own command groups that act on one repository, so a throwaway target can exempt them.
# Anything else (an extension, an alias) is never exempt: what it does can't be known here.
GH_REPO_GROUPS = frozenset(
    {"api", "pr", "issue", "release", "repo", "run", "workflow", "secret", "variable", "label",
     "ruleset", "cache"}
)  # fmt: skip

# Where gh finds a command's group and subcommand (read-command-flag-values design D1, D2; #601).
# From gh 2.108.0, built on cobra 1.10.2: cobra's Find steps over a flag word at each level, takes
# the next word as its value when the word is `--name` or `-x` without `=` and that level doesn't
# know it as on/off, and hands every other word, in order, to the subcommand it finds. When gh is
# updated, look for new PersistentFlags() on the root or a group (pkg/cmd/root/root.go,
# pkg/cmdutil/repo_override.go, pkg/cmd/codespace/codespace_selector.go).
GH_CODESPACE_VALUE_FLAGS = frozenset({"-c", "--codespace", "--repo-owner"})
"""codespace's own group flags (pkg/cmd/codespace/codespace_selector.go). Before any other group
they're refused: gh hands them to the subcommand, where -c may be on/off (`pr view -c` is
--comments), so their value would become the subcommand's argument."""
GH_GROUP_VALUE_FLAGS = frozenset({"-R", "--repo"}) | GH_CODESPACE_VALUE_FLAGS
"""The flags gh's groups define, each taking the next word as its value: -R/--repo
(cmdutil.EnableRepoOverride) and codespace's."""
GH_ROOT_ON_OFF_FLAGS = frozenset({"--help", "--version"})
"""The root's on/off flags: --help (persistent, with no -h shorthand) and --version (local)."""
GH_GROUP_ON_OFF_FLAGS = frozenset({"--help"})
"""The on/off flags between a group and its subcommand: --help only. No group defines one."""
GH_LEAF_COMMANDS = frozenset(
    {"api", "browse", "status", "completion", "copilot", "credits", "licenses", "send-telemetry",
     "version", "actions", "accessibility", "help", "mintty", "environment", "telemetry",
     "reference", "formatting", "exit-codes"}
)  # fmt: skip
"""gh's top-level commands with no subcommands (pkg/cmd/root/root.go and help_topic.go): every
word after one is its own argument, so no subcommand is looked for. A leaf missing here only
makes its flags refused, never another command allowed."""

GH_API_VALUE_FLAGS = frozenset(
    {"-X", "--method", "-f", "--raw-field", "-F", "--field", "-H", "--header", "--input", "-q",
     "--jq", "-t", "--template", "--hostname", "--cache", "-p", "--preview"}
) | {"-R", "--repo"}  # fmt: skip
"""gh api's flags that take a value, and -R/--repo, which may be written before `api`: gh refuses
it there, but the guard mustn't read its value as the endpoint (design D3). codespace's flags
never reach here: before any group but codespace they're refused."""
GH_REPO_VALUE_FLAGS = GH_PR_CREATE_VALUE_FLAGS | GH_API_VALUE_FLAGS


@dataclass(frozen=True)
class GhWords:
    """A gh command as gh reads it: its group and subcommand, if any, and `rest`, every other
    word in order, which is what gh hands the subcommand. `help` is --help before the group, and
    `unread` the first flag before the subcommand that the guard can't step over."""

    group: str | None
    sub: str | None
    rest: tuple[str, ...]
    help: bool = False
    unread: str | None = None


def _carries_its_value(word: str) -> bool:
    """A flag word cobra never takes the next word for: `--name=value`, or a short flag longer
    than two characters (`-Rvalue`, `-abc`)."""
    if word.startswith("--"):
        return "=" in word
    return len(word) > 2


def read_gh(args: Sequence[str]) -> GhWords:
    """gh's arguments read as gh finds its command (design D1, D2). An unlisted flag that is the
    last word has no next word to take, so it's kept in `rest` like any other."""
    found: list[str] = []
    rest: list[str] = []
    asks_help = False
    index = 0
    while index < len(args) and len(found) < _words_named(found):
        word = args[index]
        index += 1
        if not word.startswith("-"):
            found.append(word)
            continue
        rest.append(word)
        if word in GH_GROUP_VALUE_FLAGS:
            rest.extend(args[index : index + 1])
            index += 1
        elif word in (GH_GROUP_ON_OFF_FLAGS if found else GH_ROOT_ON_OFF_FLAGS):
            asks_help = asks_help or (word == "--help" and not found)
        elif not _carries_its_value(word) and index < len(args):
            return GhWords(*_padded(found), tuple(rest), asks_help, word)
    if found[:1] != ["codespace"]:
        unread = next((word for word in rest if word in GH_CODESPACE_VALUE_FLAGS), None)
        if unread is not None:
            return GhWords(*_padded(found), tuple(rest), asks_help, unread)
    rest.extend(args[index:])
    return GhWords(*_padded(found), tuple(rest), asks_help)


def _words_named(found: Sequence[str]) -> int:
    """How many words name the command: a group and its subcommand, or a leaf alone."""
    return 1 if found and found[0] in GH_LEAF_COMMANDS else 2


def _padded(found: Sequence[str]) -> tuple[str | None, str | None]:
    group = found[0] if found else None
    return group, (found[1] if len(found) > 1 else None)


def _flag_value(rest: Sequence[str], index: int, word: str) -> tuple[str, bool]:
    """The value of the flag at rest[index], and whether it used the next word."""
    _, equals, inline = word.partition("=")
    if equals:
        return inline, False
    return (rest[index + 1] if index + 1 < len(rest) else ""), True


def _gh_repository(words: Sequence[str], call_args: Sequence[str]) -> str | None:
    """The repository a gh command names: -R/--repo, else GH_REPO set for the command (D2)."""
    index = 0
    while index < len(call_args):
        word = call_args[index]
        name = word.partition("=")[0]
        if name in ("-R", "--repo"):
            return _flag_value(call_args, index, word)[0]
        if word.startswith("-R") and len(word) > 2 and "=" not in word:
            return word[2:]
        if word in GH_REPO_VALUE_FLAGS:
            index += 1
        index += 1
    for word in words:
        variable, equals, value = word.partition("=")
        if not equals or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", variable):
            break
        if variable == "GH_REPO":
            return value
    return None


def _positionals(rest: Sequence[str], value_flags: frozenset[str]) -> list[str]:
    out: list[str] = []
    index = 0
    while index < len(rest):
        word = rest[index]
        if word.startswith("-"):
            if "=" not in word and word in value_flags:
                index += 1
        else:
            out.append(word)
        index += 1
    return out


def _named_by_shell(repository: str | None) -> bool:
    """True when a repository's name holds `$` or a backtick and could still be a throwaway one.
    GitHub allows neither in a name, so the shell builds it, and the guard can't tell what it names
    (probe-repositories design D1). An owner written out that isn't troupe-run never could be."""
    if repository is None or not any(char in repository for char in "$`"):
        return False
    parts = repository.strip("/").split("/")
    owner = parts[-2] if len(parts) >= 2 else "$"
    return owner.lower() == THROWAWAY_OWNER or any(char in owner for char in "$`")


def _judged_live(decision: Decision, repository: str | None) -> Decision:
    """A refusal of a command whose repository is named by the shell, saying why the throwaway
    exemption didn't apply. The rule and its own fix stay, since it may be a live repository."""
    if not decision.refused or not _named_by_shell(repository):
        return decision
    return Decision(
        decision.rule,
        f"{decision.problem} The repository is named by the shell ({repository}), so the guard "
        "can't tell whether it's a throwaway repository and judges it as a live one.",
        f"{decision.fix} For a throwaway repository (troupe-run/infra-probe-*, spike-*, "
        "bakeoff-*), write its name out.",
    )


def _api_repository_as_written(rest: Sequence[str]) -> str | None:
    """The owner/name of a gh api endpoint as the command writes it, case kept, for a message."""
    positionals = _positionals(rest, GH_API_VALUE_FLAGS)
    written = positionals[0] if positionals else ""
    endpoint = re.sub(r"^https?://api\.github\.com/", "", written, flags=re.IGNORECASE)
    found = re.match(rf"/?repos/({_SEG}/{_SEG})", endpoint, flags=re.IGNORECASE)
    return found.group(1).split("?", 1)[0] if found else None


def throwaway_kind(repository: str | None) -> str | None:
    """'deletable' for troupe-run/infra-probe-*, 'kept' for troupe-run/spike-* and bakeoff-*."""
    named = normalise_repository(repository) if repository else None
    if named is None or named[0] != "github.com" or named[1] != THROWAWAY_OWNER:
        return None
    if named[2].startswith(THROWAWAY_DELETABLE):
        return "deletable"
    if named[2].startswith(THROWAWAY_KEPT):
        return "kept"
    return None


def _api_fields(rest: Sequence[str]) -> list[tuple[str, bool]]:
    """Each -f/-F/--raw-field/--field value as (key=value, typed): -F and --field read @files."""
    fields: list[tuple[str, bool]] = []
    for index, word in enumerate(rest):
        if word in ("-f", "-F", "--raw-field", "--field"):
            value = rest[index + 1] if index + 1 < len(rest) else ""
            fields.append((value, word in ("-F", "--field")))
        elif word.startswith(("--raw-field=", "--field=")):
            fields.append((word.partition("=")[2], word.startswith("--field=")))
        elif re.fullmatch(r"-[fF].+", word):
            fields.append((word[2:], word[1] == "F"))
    return fields


def _api_method(rest: Sequence[str]) -> str:
    """gh's rule: -X/--method if given, else POST when it sends fields or --input, else GET."""
    for index, word in enumerate(rest):
        name = word.partition("=")[0]
        if name in ("-X", "--method"):
            return _flag_value(rest, index, word)[0].upper()
        if word.startswith("-X") and len(word) > 2:
            return word[2:].upper()
    sends_input = any(word.partition("=")[0] == "--input" for word in rest)
    return "POST" if _api_fields(rest) or sends_input else "GET"


def _api_endpoint(rest: Sequence[str]) -> str:
    positionals = _positionals(rest, GH_API_VALUE_FLAGS)
    endpoint = positionals[0] if positionals else ""
    endpoint = re.sub(r"^https?://api\.github\.com/", "", endpoint, flags=re.IGNORECASE)
    return endpoint.lstrip("/").split("?", 1)[0].rstrip("/").lower()


def _graphql_queries(rest: Sequence[str], cwd: Path) -> list[str] | None:
    """Every GraphQL query a gh api graphql command sends; None if one can't be read first."""
    queries: list[str] = []
    for value, typed in _api_fields(rest):
        key, _, content = value.partition("=")
        if key != "query":
            continue
        if typed and content.startswith("@"):
            text = _read_named(content[1:], cwd)
            if text is None:
                return None
            queries.append(text)
        else:
            queries.append(content)
    for index, word in enumerate(rest):
        if word.partition("=")[0] != "--input":
            continue
        text = _read_named(_flag_value(rest, index, word)[0], cwd)
        if text is None:
            return None
        try:
            body = json.loads(text)
        except ValueError:
            return None
        query = body.get("query") if isinstance(body, dict) else None
        if not isinstance(query, str):
            return None
        queries.append(query)
    return queries or None


def _read_named(path: str, cwd: Path) -> str | None:
    if path in ("", "-"):
        return None
    file = Path(path) if Path(path).is_absolute() else cwd / path
    try:
        return file.read_text(encoding="utf-8")
    except OSError:
        return None


def graphql_mutations(query: str) -> list[str] | None:
    """The top-level fields of every mutation in a GraphQL document; [] when it has none.

    A small scanner, not a parser: strings and comments are skipped, and a field at depth one of a
    `mutation` operation is a mutation. Returns None if the braces don't balance.
    """
    pieces = re.findall(r'"""(?:.|\n)*?"""|"(?:\\.|[^"\\])*"|#[^\n]*|[A-Za-z_]\w*|[{}()]|:', query)
    mutations: list[str] = []
    depth = 0
    parens = 0
    in_mutation = False
    pending: str | None = None
    for piece in pieces:
        if piece.startswith(('"', "#")):
            continue
        if piece == "(":
            parens += 1
        elif piece == ")":
            parens -= 1
        elif parens:
            continue
        elif piece == "{":
            if depth == 0 and pending is not None:
                in_mutation = pending == "mutation"
            elif depth == 0:
                in_mutation = False
            depth += 1
            pending = None
        elif piece == "}":
            depth -= 1
            if depth < 0:
                return None
        elif depth == 0 and piece in ("query", "mutation", "subscription", "fragment"):
            pending = piece
        elif depth == 1 and in_mutation and piece != ":":
            mutations.append(piece)
    if depth != 0 or parens != 0:
        return None
    # An alias (`alias: field`) names two pieces; the field is the second, so keep both: an alias
    # that matches a listed name can't hide an unlisted field after it.
    return mutations
