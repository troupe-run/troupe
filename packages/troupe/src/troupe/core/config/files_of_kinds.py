"""Where each kind's files are, relative to .troupe/: one path helper per kind of entity, moved
out of ``kinds`` unchanged to keep it in a size a review reads in one or two goes (people-config
design D7). ``kinds`` re-exports each, so callers import them from either."""


def actor_files(name: str) -> tuple[str, str]:
    """The paths, relative to .troupe/, of the actor ``name``'s YAML file and character file."""
    return f"actors/{name}.yaml", f"actors/{name}.md"


def flow_file(name: str) -> str:
    """The path, relative to .troupe/, of the flow ``name``'s file."""
    return f"flows/{name}.yaml"


def runtime_file(name: str) -> str:
    """The path, relative to .troupe/, of the runtime ``name``'s file."""
    return f"runtimes/{name}.yaml"


def source_file(name: str) -> str:
    """The path, relative to .troupe/, of the source ``name``'s file."""
    return f"sources/{name}.yaml"


def role_file(name: str) -> str:
    """The path, relative to .troupe/, of the role ``name``'s file."""
    return f"roles/{name}.yaml"


def person_file(handle: str) -> str:
    """The path, relative to .troupe/, of the person ``handle``'s file."""
    return f"people/{handle}.yaml"
