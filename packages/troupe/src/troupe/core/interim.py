"""Interim choices that config replaces (perform-status-logs design D4; config-model design D13).

An actor's config names its runner by name. This table is the only place a runner's name becomes a
command line, so no request or config file can carry a program to run, and it names the package
whose published schemas describe the runner's options, so config can check them without starting
the runner. When plugins are named and pinned in config (#38), this module is deleted.
"""

import importlib.util
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from troupe.core import schemas
from troupe.core.errors import TroupeError
from troupe.core.schemas import INSTALL_PAGE
from troupe.platform.processes import EnvironmentPolicy

if TYPE_CHECKING:  # loaded where a schema is checked: it's slow to load (cli-starts-fast)
    import jsonschema


@dataclass(frozen=True)
class RuntimeFit:
    """What runtime a runner can use, judged from the runtime's fields alone, so config can refuse
    a pair the runner would refuse at run time (spec: runtimes, "An actor's runtime fits its
    runner"; runtime-checks design D1). A test holds each to the runner's own check."""

    credential: bool = True
    """Whether it sends a runtime's credential. One that doesn't can't use a runtime with one."""

    path: Literal["any", "none", "required"] = "any"
    """What the runtime's endpoint's path must be: none (the runner adds its own API's path),
    one (such as /v1, which the runner's requests go below), or either. A lone / is no path."""

    version: bool = False
    """Whether the runner adds its API's version path (/v1) below the endpoint itself, so an
    endpoint whose path already ends in /v1 doesn't fit: requests would go to /v1/v1/...
    (anthropic-runner design D3; owner, 2026-11-14)."""

    endpoint: Literal["any", "required", "none"] = "any"
    """Whether the runtime must have an endpoint: required for a runner that talks to a service,
    none for one that loads its model in its own process, which fits only an in-process runtime
    (in-process-runner design D5), or either."""

    built_in: str | None = None
    """The built-in runtime made for this runner, when there is one. A runner with one fits no
    other runner's built-in, whatever its shape: two built-ins of the same shape would serve
    different engines (lmstudio-runner design D3). None: any built-in fits by its shape."""


@dataclass(frozen=True)
class Runner:
    """A runner troupe knows by name."""

    command: tuple[str, ...]
    """The command line that starts it."""

    package: str
    """The installed package whose ``schemas/`` holds its published schemas (spec: protocol)."""

    environment: tuple[str, ...] = ()
    """The variables perform copies from its own environment into the runner's, each only when
    set there (claude-code-runner design D8). Nothing else reaches the runner."""

    runtime: Literal["required", "optional", "none"] = "none"
    """Whether its actors name a runtime: the service it talks to (spec: runtimes; runtimes design
    D4). Config refuses an actor whose runtime doesn't fit."""

    warm_up: tuple[str, ...] = ()
    """Arguments that, after its command, have it warm its engine outside any run, so its first run
    starts quickly: troupe init --audition runs it once (troupe.core.runners.warm_up; in-process-
    runner design D4). Empty: nothing to warm."""

    in_extra: bool = False
    """Whether it's installed through troupe-run's extra named exactly after it, rather than the
    base install: true for a runner whose plugin depends on more than the plugin SDK (spec: runs,
    installation; runner-extras design D1, D5). scripts/bundle.py checks it against troupe-run's
    pyproject.toml."""

    fit: RuntimeFit = RuntimeFit()
    """What runtime it can use, for a runner that takes one (runtime-checks design D1)."""

    step_tools: bool = False
    """Whether it offers the step tools, Steps and Output: an actor that declares outputs runs
    only on a runner that does, which perform and rehearse check before recording anything
    (agent-step-tools design D9). The handshake decides at run time."""
    resumes: bool = False
    """Whether it accepts the ``resume`` capability: it pauses a run on a pausing tool's call and
    carries it on from its own conversation. ``perform --rehearse`` decides from it, since it
    starts no runner; the run host still checks the handshake (runner-resume design D1)."""


CLAUDE_CODE_ENVIRONMENT: tuple[str, ...] = (
    # Find claude, and run its tools.
    "PATH",
    "PATHEXT",
    "COMSPEC",
    # Find the person's login and Claude Code's config.
    "HOME",
    "USER",
    "LOGNAME",
    "USERPROFILE",
    "HOMEDRIVE",
    "HOMEPATH",
    "USERNAME",
    "APPDATA",
    "LOCALAPPDATA",
    "XDG_CONFIG_HOME",
    "XDG_DATA_HOME",
    "XDG_CACHE_HOME",
    "XDG_RUNTIME_DIR",
    "CLAUDE_CONFIG_DIR",
    # The credentials #55 names.
    "CLAUDE_CODE_OAUTH_TOKEN",
    "ANTHROPIC_API_KEY",
    # Temporary files.
    "TMPDIR",
    "TEMP",
    "TMP",
    # Text and locale.
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
    # Networks behind a proxy.
    "HTTPS_PROXY",
    "HTTP_PROXY",
    "NO_PROXY",
    "https_proxy",
    "http_proxy",
    "no_proxy",
    "NODE_EXTRA_CA_CERTS",
)
"""What Claude Code needs to run and to find the person's login, and nothing more: the host starts a
runner with only what it is given (claude-code-runner design D8)."""


OPENAI_ENVIRONMENT: tuple[str, ...] = (
    # Networks behind a proxy.
    "HTTPS_PROXY",
    "HTTP_PROXY",
    "NO_PROXY",
    "https_proxy",
    "http_proxy",
    "no_proxy",
    # Certificates a service's TLS is signed with, where Python's own store doesn't have them.
    "SSL_CERT_FILE",
    "SSL_CERT_DIR",
)
"""What the OpenAI runner needs to reach a service, and nothing more: no credential, which
reaches it only as TROUPE_RUNTIME_CREDENTIAL, from its runtime (openai-style-runner design D14)."""


RUNNERS: dict[str, Runner] = {
    "anthropic": Runner(
        command=(sys.executable, "-m", "troupe_runner_anthropic"),
        package="troupe_runner_anthropic",
        step_tools=True,
        # The same as the OpenAI runner: the proxy and certificate variables its HTTP client
        # reads, and nothing else, so none of the anthropic package's own ANTHROPIC_* variables
        # reach it. Its endpoint and model are its runtime's, in run/start, and its credential
        # comes only as TROUPE_RUNTIME_CREDENTIAL (anthropic-runner design D3, D4).
        environment=OPENAI_ENVIRONMENT,
        runtime="required",
        # The anthropic package comes with troupe-run[anthropic], not the base install
        # (runner-extras design D1, D5).
        in_extra=True,
        # Any endpoint, since Claude's API and a local engine's server root have no path and a
        # gateway's may, but not one ending in /v1: the library adds /v1/messages itself
        # (anthropic-runner design D3).
        fit=RuntimeFit(version=True, endpoint="required", built_in="anthropic"),
        # It pauses on a pausing tool's call and carries the run on (runner-resume design D6).
        resumes=True,
    ),
    "claude-code": Runner(
        command=(sys.executable, "-m", "troupe_runner_claude_code"),
        package="troupe_runner_claude_code",
        step_tools=True,
        environment=CLAUDE_CODE_ENVIRONMENT,
        # It pauses on a pausing call through its own hook and carries the run on from Claude
        # Code's session, kept in the conversation file (claude-code-resume design D5, D9).
        resumes=True,
    ),
    "mistralrs": Runner(
        command=(sys.executable, "-m", "troupe_runner_mistralrs"),
        package="troupe_runner_mistralrs",
        step_tools=True,
        # No variables: its model is its runtime's, in run/start, and it talks to no service.
        runtime="required",
        # mistral.rs's Python package, mistralrs, comes with troupe-run[mistralrs], not the base
        # install (runner-extras design D1, D5).
        in_extra=True,
        # It loads its model in its own process, so it fits only a runtime with no endpoint, and
        # sends no credential (in-process-runner design D5).
        fit=RuntimeFit(credential=False, endpoint="none", built_in="mistralrs"),
        # On macOS, loading its check model compiles mistral.rs's Metal kernels into macOS's
        # cache, which a first run would otherwise wait for (owner, 2026-11-14; its design D4).
        warm_up=("--warm-up",),
        # It pauses on a pausing tool's call and carries the run on (runner-resume design D6).
        resumes=True,
    ),
    "ollama": Runner(
        command=(sys.executable, "-m", "troupe_runner_ollama"),
        package="troupe_runner_ollama",
        step_tools=True,
        # No variables: the runner reads none, not even OLLAMA_HOST. Its endpoint and model are
        # its runtime's, which reach it in run/start (ollama-uses-runtime design D1).
        runtime="required",
        # httpx2, which it reaches Ollama through, comes with troupe-run[ollama], not the base
        # install (runner-extras design D1, D5; ollama-library design D2).
        in_extra=True,
        # It sends no credential, and adds /api/... to an endpoint at the root (its design D3, D4).
        fit=RuntimeFit(credential=False, path="none", endpoint="required", built_in="ollama"),
        # It pauses on a pausing tool's call and carries the run on (runner-resume design D6).
        resumes=True,
    ),
    "openai": Runner(
        command=(sys.executable, "-m", "troupe_runner_openai"),
        package="troupe_runner_openai",
        step_tools=True,
        environment=OPENAI_ENVIRONMENT,
        runtime="required",
        # The openai package comes with troupe-run[openai], not the base install
        # (runner-extras design D1, D5; openai-library design D10).
        in_extra=True,
        # Its requests go below the endpoint, which an OpenAI-style service serves under a path
        # such as /v1 (runtime-checks design D5).
        fit=RuntimeFit(path="required", endpoint="required", built_in="openai"),
        # It pauses on a pausing tool's call and carries the run on (runner-resume design D6).
        resumes=True,
    ),
    "scripted": Runner(
        command=(sys.executable, "-m", "troupe_runner_scripted"),
        package="troupe_runner_scripted",
        step_tools=True,
        runtime="optional",
        resumes=True,
    ),
}
"""Each runner troupe knows, by name."""


MOVED_TO_RUNTIME: dict[str, str] = {"ollama": "ollama"}
"""Runners whose ``model`` and ``endpoint`` options moved to a runtime, each with the built-in
runtime that replaces them. Config refuses an actor still holding them, with the config set that
moves them (spec: runtimes, "Options a runner moved to its runtime are refused with the move";
ollama-uses-runtime design D5)."""

MOVED_OPTIONS = ("endpoint", "model")
"""The options that moved, in path order."""


def runner(name: str) -> Runner:
    """The runner named ``name``. Refused, naming the runners troupe knows, when there's none."""
    if name not in RUNNERS:
        known = ", ".join(sorted(RUNNERS))
        raise TroupeError(
            "runner.unknown",
            problem=f"troupe doesn't know a runner named {name!r} (it knows: {known}).",
            fix=f"Use one of: {known}. Until plugins are named in config (#38), these are the "
            "only runners troupe can start.",
            details={"runner": name, "known": sorted(RUNNERS)},
        )
    return RUNNERS[name]


def installed(name: str) -> bool:
    """Whether the runner named ``name``, which troupe knows, has its package installed here, found
    without importing it (runner-extras design D6)."""
    return importlib.util.find_spec(runner(name).package) is not None


def installed_runner(name: str) -> Runner:
    """The runner named ``name``, refused with runner.unknown when troupe doesn't know it, and with
    runner.not-installed, naming the extra that installs it, when its package can't be found. Found
    without importing it (runner-extras design D6)."""
    entry = runner(name)
    if not installed(name):
        raise not_installed(name)
    return entry


def installed_here() -> frozenset[str]:
    """The runners troupe knows whose packages are installed here: what a config decision is
    given, so it reads no package metadata itself (config-decider design D6)."""
    return frozenset(name for name in RUNNERS if installed(name))


def not_installed(name: str) -> TroupeError:
    """runner.not-installed for the runner ``name``, which troupe knows, naming the extra that
    installs it."""
    entry = runner(name)
    extra = name if entry.in_extra else None
    if extra is not None:
        fix = (
            f"Install troupe-run[{extra}] with the command at {INSTALL_PAGE}, in place of the "
            "command you installed troupe with. If you run troupe from a checkout of troupe, "
            "run uv sync there instead."
        )
    else:
        fix = (
            f"Reinstall troupe with the install command at {INSTALL_PAGE}. If you run troupe "
            "from a checkout of troupe, run uv sync there instead."
        )
    return TroupeError(
        "runner.not-installed",
        problem=(
            f"The {name!r} runner isn't installed here (its package, {entry.package}, can't be "
            "found)" + (f": it comes with troupe-run[{extra}]." if extra is not None else ".")
        ),
        fix=fix,
        details={"runner": name, "package": entry.package}
        | ({"extra": extra} if extra is not None else {}),
    )


def runner_command(name: str) -> Sequence[str]:
    """The command line that starts the runner named ``name``, refused when it isn't installed."""
    return installed_runner(name).command


def runner_environment(name: str, source: Mapping[str, str]) -> dict[str, str]:
    """The variables of ``source`` (perform's own environment) that the runner named ``name`` is
    given: those its table entry names and ``source`` sets, matched as the platform matches
    names, so case-insensitively on Windows."""
    policy = EnvironmentPolicy(names=frozenset(runner(name).environment))
    return {key: value for key, value in source.items() if policy.selects(key)}


def options_schema(name: str) -> dict[str, Any]:
    """The options schema the runner named ``name`` publishes, read from the installed runner
    without starting it."""
    return schemas.plugin_schema(installed_runner(name).package, "options.schema.json")


def options_validator(name: str) -> jsonschema.Draft202012Validator:
    """A validator for the runner named ``name``'s options, against its published options schema,
    which may refer to the runner contract's schemas by their ``$id``s."""
    runner_ = installed_runner(name)
    uri = schemas.plugin_schema(runner_.package, "options.schema.json")["$id"]
    return schemas.validator(uri, runner_.package)


# Signal sources (spec: sources; signal-sources design D7, D8). Like runners, a source is a plugin
# troupe knows by name, and this table is the only place its name becomes a command line.


@dataclass(frozen=True)
class SourcePlugin:
    """A signal source troupe knows by name."""

    command: tuple[str, ...]
    """The command line that starts it."""

    package: str
    """The installed package that holds it, found without importing it."""

    environment: tuple[str, ...] = ()
    """The variables troupe copies from its own environment into the source's, each only when set
    there. The credential reaches it only as TROUPE_SOURCE_CREDENTIAL."""


SOURCES: dict[str, SourcePlugin] = {
    "github": SourcePlugin(
        command=(sys.executable, "-m", "troupe_source_github"),
        package="troupe_source_github",
        # A network behind a proxy, and certificates Python's own store doesn't have, as the
        # OpenAI runner needs to reach its service.
        environment=OPENAI_ENVIRONMENT,
    ),
}
"""Each signal source troupe knows, by name."""


def source(name: str) -> SourcePlugin:
    """The source named ``name``. Refused with source.unknown, naming the sources troupe knows,
    when there's none (spec: sources, "A source troupe doesn't know is refused")."""
    if name not in SOURCES:
        known = sorted(SOURCES)
        raise TroupeError(
            "source.unknown",
            problem=f"troupe doesn't know a source named {name!r} (it knows: {', '.join(known)}).",
            fix=f"Use one of: {', '.join(known)}. Until plugins are named in config (#38), these "
            "are the only sources troupe can start.",
            details={"source": name, "known": known},
        )
    return SOURCES[name]


def installed_source(name: str) -> SourcePlugin:
    """The source named ``name``, refused with source.unknown when troupe doesn't know it, and with
    source.not-installed when its package can't be found."""
    entry = source(name)
    if importlib.util.find_spec(entry.package) is None:
        raise TroupeError(
            "source.not-installed",
            problem=f"The {name!r} source isn't installed here (its package, {entry.package}, "
            "can't be found).",
            fix=f"Reinstall troupe with the install command at {INSTALL_PAGE}. If you run troupe "
            "from a checkout of troupe, run uv sync there instead.",
            details={"source": name, "package": entry.package},
        )
    return entry


def source_environment(name: str, environ: Mapping[str, str]) -> dict[str, str]:
    """The variables of ``environ`` that the source named ``name`` is given: those its table entry
    names and ``environ`` sets, matched as the platform matches names."""
    policy = EnvironmentPolicy(names=frozenset(source(name).environment))
    return {key: value for key, value in environ.items() if policy.selects(key)}
