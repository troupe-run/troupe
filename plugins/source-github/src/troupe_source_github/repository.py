"""Which repository a check is about, and where GitHub's GraphQL API is (design D9, D10).

The subject names the repository as ``owner/name``, or gives the theatre's remote, which only the
source can parse: an HTTPS, ``ssh://`` or ``git@host:`` URL on the endpoint's web host, with or
without ``.git``. Parsing does no I/O.
"""

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from troupe_plugin_sdk import source as s

REPO_PATTERN = re.compile(r"\A([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/([A-Za-z0-9._-]{1,100})\Z")
"""``owner/name`` as GitHub allows them: an owner of letters, digits and ``-``, and a name of
letters, digits, ``.``, ``_`` and ``-``."""

_SCP = re.compile(r"\A(?:[^@/:\s]+@)?([^@/:\s]+):(?!//)(.+)\Z")
"""A scp-like remote, ``git@github.com:owner/name.git``: no scheme, a host, a colon, a path."""

GITHUB_API_HOST = "api.github.com"
GITHUB_WEB_HOST = "github.com"


@dataclass(frozen=True)
class Repository:
    owner: str
    name: str

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.name}"


def web_host(endpoint: str) -> str:
    """The host the endpoint's repositories are browsed and cloned at: the endpoint's own, except
    that GitHub's API host is ``github.com``."""
    host = (urlsplit(endpoint).hostname or "").lower()
    return GITHUB_WEB_HOST if host == GITHUB_API_HOST else host


def graphql_url(endpoint: str) -> str:
    """The endpoint's GraphQL URL: ``/graphql`` added, or for GitHub Enterprise's REST root
    (``/api/v3``), ``/api/graphql`` in its place."""
    base = endpoint.rstrip("/")
    if base.endswith("/api/v3"):
        return base.removesuffix("/api/v3") + "/api/graphql"
    return base + "/graphql"


def repository(subject: s.Subject, endpoint: str) -> Repository:
    """The repository the subject names. A ``repo`` not in ``owner/name`` form is
    source.invalid-params; a remote that isn't one of the endpoint's is source.repo-unknown."""
    if subject.repo is not None:
        found = REPO_PATTERN.match(subject.repo)
        if found is None:
            raise s.SourceError(
                s.INVALID_PARAMS,
                f"The GitHub source names a repository as owner/name, not {subject.repo!r}.",
                "Name the repository as owner/name, such as troupe-run/troupe.",
            )
        return Repository(found[1], found[2])
    remote = subject.remote or ""
    host = web_host(endpoint)
    parsed = _from_remote(remote)
    if parsed is None or parsed[0] != host:
        raise s.SourceError(
            s.REPO_UNKNOWN,
            f"The remote {remote!r} isn't a repository on {host}, which this source's endpoint "
            "serves.",
            "Name the repository (repo: owner/name), or check a theatre whose origin is on "
            f"{host}.",
        )
    return parsed[1]


def _from_remote(remote: str) -> tuple[str, Repository] | None:
    """The web host and repository of a remote URL, or None when it isn't a shape GitHub uses."""
    scp = _SCP.match(remote)
    if scp is not None and "://" not in remote:
        host, path = scp[1], scp[2]
    else:
        parts = urlsplit(remote)
        if parts.scheme.lower() not in ("https", "http", "ssh", "git") or parts.query:
            return None
        if parts.fragment or not parts.hostname:
            return None
        host, path = parts.hostname, parts.path
    path = path.strip("/").removesuffix(".git")
    found = REPO_PATTERN.match(path)
    if found is None:
        return None
    return host.lower(), Repository(found[1], found[2])
