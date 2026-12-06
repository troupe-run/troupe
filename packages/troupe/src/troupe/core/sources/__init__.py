"""Signal sources: resolving one from config and the environment, finding its credential from a
reference, and the theatre's default repository (spec: sources; signal-sources design D7 to D9).

A source is a plugin troupe knows by name (troupe.core.interim.SOURCES). Its values come from
troupe's built-in sources (troupe.core.defaults.SOURCES), then the theatre's config, then the
session's environment (``TROUPE_SOURCE_<NAME>_ENDPOINT``, ``_CREDENTIAL_ENV`` and
``_CREDENTIAL_LOGIN``), each field on its own, and each resolved value carries its source, as a
runtime's does (owner, 2026-12-05). A step's own value, above the environment, is wait-for's
(#657).

A credential is only ever a reference: the variable that holds it, then the login of a tool troupe
knows how to ask (``gh``). Its value is read when a source is checked, never written anywhere, and
masked in every error troupe makes while checking. A variable that is set but malformed is an
error, never a fall-through to the next place; one that's unset or empty is absent.

An endpoint from committed config can send the credential to any https host: whoever can commit
the theatre's config can point a source at their own server. #278 accepted that for runtimes, and
the acceptance covers sources too (owner, 2026-12-05); policy (#3) limits both later.
"""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import urlsplit, urlunsplit

from troupe.core import defaults, interim
from troupe.core.errors import TroupeError
from troupe.core.runtimes import VARIABLE_PATTERN, is_loopback, read_variable
from troupe.platform import processes
from troupe.platform.errors import CommandNotFoundError, OutputTooLargeError, ProcessTimeoutError
from troupe.platform.processes import EnvironmentPolicy
from troupe_plugin_sdk.credential import well_formed
from troupe_plugin_sdk.runner import ENDPOINT_PATTERN

SOURCES = "sources"
ENV_PREFIX = "TROUPE_SOURCE_"
FIELDS = ("endpoint", "credential_env", "credential_login")
"""The fields a source has, by the suffix of the variable that sets each, in lower case."""
LOGINS = ("gh",)
"""The tools troupe knows how to ask for a login's token."""

ACCEPTED = {
    "endpoint": "an http or https URL with a host, and no user info, query or fragment",
    "credential_env": "an environment variable's name (letters, digits and _, not starting with a "
    "digit), not one of troupe's own (TROUPE_...)",
    "credential_login": f"one of {', '.join(LOGINS)}",
}
PATTERNS = {
    "endpoint": ENDPOINT_PATTERN,
    "credential_env": VARIABLE_PATTERN,
    "credential_login": re.compile(r"\A(?:" + "|".join(map(re.escape, LOGINS)) + r")\Z"),
}

GH_ENVIRONMENT = EnvironmentPolicy(
    names=frozenset(
        {
            # Where gh keeps its login, and the home it's found under.
            "HOME",
            "USERPROFILE",
            "APPDATA",
            "LOCALAPPDATA",
            "XDG_CONFIG_HOME",
            "GH_CONFIG_DIR",
            # Tokens gh itself prefers to its stored login, so troupe gets what gh would use.
            "GH_TOKEN",
            "GH_ENTERPRISE_TOKEN",
            "GITHUB_ENTERPRISE_TOKEN",
            # Where to find gh.
            "PATH",
        }
    )
)
"""What ``gh auth token`` is given: enough to find the person's login, and nothing else."""

GH_MAX_OUTPUT_BYTES = 64 * 1024
"""The most ``gh auth token`` may print: a token is a few dozen bytes."""

MALFORMED = "\x00"
"""What ``run_gh`` gives for output that can't be a token, so it's refused as malformed."""

Source = Literal["default", "theatre", "env"]


@dataclass(frozen=True)
class Sourced:
    """A resolved value, and where it came from."""

    value: str
    source: Source

    def to_data(self) -> dict[str, str]:
        return {"value": self.value, "source": self.source}


@dataclass(frozen=True)
class Resolved:
    """A source as troupe resolved it: each value with its source. The credential is only ever
    referred to: by its variable's name, and by the tool whose login holds it."""

    name: str
    endpoint: Sourced
    credential_env: Sourced | None
    credential_login: Sourced | None


def env_name(source: str, field: str) -> str:
    """The variable that sets ``field`` of ``source``: ``TROUPE_SOURCE_GITHUB_ENDPOINT``."""
    return f"{ENV_PREFIX}{source.upper().replace('-', '_')}_{field.upper()}"


def configured(config: Mapping[str, Any]) -> Mapping[str, Any]:
    """The sources the theatre's config holds."""
    node = config.get(SOURCES)
    return node if isinstance(node, Mapping) else {}


def _from_env(source: str, field: str, env: Mapping[str, str]) -> str | None:
    variable = env_name(source, field)
    raw = env.get(variable, "")
    if raw == "":
        return None
    if not PATTERNS[field].match(raw):
        # Never the value: a token put here by mistake, or an endpoint's password, would be shown.
        raise TroupeError(
            "source.invalid-value",
            problem=f"The source variable {variable} is set to something that isn't "
            f"{ACCEPTED[field]}.",
            fix=f"Set {variable} to {ACCEPTED[field]}, or unset it to use the source's own.",
            details={"variable": variable, "accepted": [ACCEPTED[field]]},
        )
    return raw


def _field(field: str, built_in: Mapping[str, Any], theatre: Mapping[str, Any]) -> Sourced | None:
    if field == "endpoint":
        theatre_value, built_in_value = theatre.get(field), built_in.get(field)
    else:
        key = field.removeprefix("credential_")
        theatre_value = (theatre.get("credential") or {}).get(key)
        built_in_value = (built_in.get("credential") or {}).get(key)
    if isinstance(theatre_value, str):
        return Sourced(theatre_value, "theatre")
    if isinstance(built_in_value, str):
        return Sourced(built_in_value, "default")
    return None


def resolve(name: str, config: Mapping[str, Any], env: Mapping[str, str]) -> Resolved:
    """The source ``name`` as troupe resolves it now: its built-in values, then the theatre's
    config, then ``env``, field by field. Refused with source.unknown for a source troupe doesn't
    know, and source.invalid-value for a malformed variable. Config has been checked."""
    interim.source(name)  # refuses a name troupe doesn't know, naming those it does
    built_in: Mapping[str, Any] = defaults.SOURCES.get(name, {})
    theatre: Mapping[str, Any] = configured(config).get(name, {})
    resolved: dict[str, Sourced | None] = {}
    for field in FIELDS:
        from_env = _from_env(name, field, env)
        resolved[field] = (
            Sourced(from_env, "env") if from_env is not None else _field(field, built_in, theatre)
        )
    endpoint = resolved["endpoint"]
    if endpoint is None:  # every source troupe knows has a built-in endpoint
        msg = f"the source {name!r} has no endpoint"
        raise RuntimeError(msg)
    return Resolved(
        name=name,
        endpoint=endpoint,
        credential_env=resolved["credential_env"],
        credential_login=resolved["credential_login"],
    )


# The credential (design D8)

GhRunner = Callable[[str, Mapping[str, str]], str | None]
"""Asks ``gh auth token`` for a host's token, given the session's environment: what it printed, or
None when gh isn't installed or has no login for the host. Raises ProcessTimeoutError past its
limit."""


def gh_host(endpoint: str) -> str:
    """The host gh knows the endpoint's login by: the endpoint's, except that GitHub's API host
    ``api.github.com`` is ``github.com``."""
    host = urlsplit(endpoint).hostname or ""
    return "github.com" if host == "api.github.com" else host


def run_gh(host: str, env: Mapping[str, str]) -> str | None:
    """``gh auth token --hostname <host>``, bounded by SOURCE_GH_TIMEOUT_SECONDS. None when gh isn't
    on the path, or exits with an error (it isn't logged in to the host)."""
    environment = processes.build_environment(GH_ENVIRONMENT, source=env)
    try:
        completed = processes.run_to_completion(
            ["gh", "auth", "token", "--hostname", host],
            cwd=".",
            env=environment,
            timeout=defaults.SOURCE_GH_TIMEOUT_SECONDS,
            max_output_bytes=GH_MAX_OUTPUT_BYTES,
            announce_after=defaults.SOURCE_GH_TIMEOUT_SECONDS,
            search_path=env.get("PATH"),
        )
    except CommandNotFoundError:
        return None
    except OutputTooLargeError:
        # Far more than a token: what it printed isn't one, so it's refused as malformed.
        return MALFORMED
    if completed.returncode != 0:
        return None
    return completed.stdout.decode("utf-8", errors="replace")


def credential(resolved: Resolved, env: Mapping[str, str], gh: GhRunner = run_gh) -> str | None:
    """The source's credential: the named variable when it's set and not empty, else the login
    tool's token for the endpoint's host, else None (spec: sources, "A source's credential is read
    from its reference when it's used"). A malformed value, from either place, is
    source.credential-invalid, naming where it came from, never the value: never a fall-through. A
    credential bound for a plain-HTTP endpoint that isn't on this machine is
    source.insecure-endpoint."""
    value: str | None = None
    # Read only once value is set, and each branch that sets value sets origin first.
    origin = ""  # pragma: no mutate
    if resolved.credential_env is not None:
        origin = resolved.credential_env.value
        value = read_variable(env, origin) or None
    if value is None and resolved.credential_login is not None:
        origin = resolved.credential_login.value
        value = _from_gh(resolved, env, gh)
    if value is None:
        return None
    if not well_formed(value) or len(value.encode("utf-8")) < defaults.CREDENTIAL_MIN_BYTES:
        where = f"the gh login for {gh_host(resolved.endpoint.value)}" if origin == "gh" else origin
        raise TroupeError(
            "source.credential-invalid",
            problem=f"The {resolved.name} source's credential from {where} can't be sent: it "
            "must be at least "
            f"{defaults.CREDENTIAL_MIN_BYTES} bytes of visible ASCII, with no space or line end "
            "(its value isn't shown).",
            fix=f"Check the token in {where}, and set it again without spaces or a line ending."
            if origin != "gh"
            else "Run gh auth login again, or set the source's credential variable instead.",
            details={"source": resolved.name, "from": origin},
        )
    endpoint = resolved.endpoint.value
    if urlsplit(endpoint).scheme == "http" and not is_loopback(endpoint):
        raise TroupeError(
            "source.insecure-endpoint",
            problem=f"The {resolved.name} source's endpoint is plain http on another machine, so "
            "its credential would cross the network unencrypted.",
            fix=f"Use an https endpoint for the {resolved.name} source, or a loopback address "
            "(localhost, 127.0.0.1, [::1]).",
            details={"source": resolved.name},
        )
    return value


def _from_gh(resolved: Resolved, env: Mapping[str, str], gh: GhRunner) -> str | None:
    host = gh_host(resolved.endpoint.value)
    try:
        printed = gh(host, env)
    except ProcessTimeoutError as error:
        raise TroupeError(
            "source.timeout",
            problem=f"gh auth token didn't print the {resolved.name} source's credential within "
            f"{defaults.SOURCE_GH_TIMEOUT_SECONDS:g} seconds.",
            fix="Check that gh auth token --hostname " + host + " answers, or set the source's "
            "credential variable instead.",
            details={
                "source": resolved.name,
                "step": "gh",
                "seconds": defaults.SOURCE_GH_TIMEOUT_SECONDS,
            },
        ) from error
    if printed is None:
        return None
    # gh ends its token with one line ending; anything else in it is malformed, never trimmed.
    token = printed.removesuffix("\n").removesuffix("\r")
    return token if token != "" else None


# The default repository (design D9)

ORIGIN = "origin"


def without_user_info(url: str) -> str:
    """``url`` with any user info (a name, a password or a token) removed. A scp-like remote
    (``git@host:owner/name``) names a user, not a secret, and is kept as it is."""
    parts = urlsplit(url)
    if not parts.scheme or "@" not in parts.netloc:
        return url
    host = parts.netloc.rsplit("@", 1)[1]
    return urlunsplit(parts._replace(netloc=host))


def default_remote(remote_url: Callable[[str], str | None]) -> str:
    """The theatre's ``origin`` remote, with any user info removed, for a source to work out the
    repository from. ``remote_url`` is the VCS port's. Refused with source.no-remote when there's
    no ``origin``."""
    url = remote_url(ORIGIN)
    if url is None:
        raise TroupeError(
            "source.no-remote",
            problem="The check names no repository, and this theatre's repository has no origin "
            "remote to take it from.",
            fix="Name the repository (repo: owner/name), or add an origin remote with git remote "
            "add origin <url>.",
            details={"remote": ORIGIN},
        )
    return without_user_info(url)
