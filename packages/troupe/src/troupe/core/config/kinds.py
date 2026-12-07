"""The kinds of config, and what each must hold (spec: config; config-model design D6, D7;
runtimes design D1, D4).

The kinds are the actor, the runtime, the flow and the source. An actor is ``actors.<name>``,
written to ``actors/<name>.yaml`` and, for its character, ``actors/<name>.md``. A runtime is
``runtimes.<name>``, written to ``runtimes/<name>.yaml``: a service a runner talks to, which an
actor names (spec: runtimes). A flow is ``flows.<name>``, written to ``flows/<name>.yaml``: actors
in order, performed one after another (spec: flows). A source is ``sources.<name>``, written to
``sources/<name>.yaml``: overrides of a signal source troupe knows (spec: sources). Rules that span
the kinds, such as an actor naming a runtime that exists, or a flow's step naming an actor, are
checked with the rest, so unsetting a runtime an actor uses is refused, and a merge that does it is
a conflict. Its fields, other than the character, are what the actor file's schema
(``protocol/schemas/config/actor.schema.json``) describes, and its options are what its runner's
published options schema describes. Config is checked whole, before a change is recorded and when
branches' changes are merged, so a change that would make config invalid is refused, naming the path
and the rule, and records nothing.
"""

import json
import re
import shlex
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from troupe.core import defaults, interim, runtimes, schemas
from troupe.core.config_paths import shown
from troupe.core.errors import TroupeError
from troupe_plugin_sdk import outputs as declared_outputs
from troupe_plugin_sdk import values
from troupe_plugin_sdk.effects import Effects, PatternError, pattern_regex

if TYPE_CHECKING:  # loaded where a schema is checked: it's slow to load (cli-starts-fast)
    import jsonschema

ACTORS = "actors"
RUNTIMES = "runtimes"
FLOWS = "flows"
SOURCES = "sources"
KINDS = (ACTORS, RUNTIMES, FLOWS, SOURCES)
"""Every kind of config that's a map of named entities, by its key at the top of config: what
renames, entity keys and per-entity files apply to."""
THEATRE = "theatre"
"""The theatre's settings: one group, not a map of entities (questions design D8)."""
TOPS = (*KINDS, THEATRE)
"""Every key config may have at its top level."""

ACTOR_SCHEMA = "https://troupe.run/protocol/config/actor.schema.json"
"""The actor schema's ``$id``: how troupe finds it among the schemas it carries."""
RUNTIME_SCHEMA = "https://troupe.run/protocol/config/runtime.schema.json"
"""The runtime schema's ``$id``."""
FLOW_SCHEMA = "https://troupe.run/protocol/config/flow.schema.json"
"""The flow schema's ``$id`` (spec: flows)."""
SOURCE_SCHEMA = "https://troupe.run/protocol/config/source.schema.json"
"""The source schema's ``$id`` (spec: sources)."""
THEATRE_SCHEMA = "https://troupe.run/protocol/config/theatre.schema.json"
"""The theatre schema's ``$id`` (questions design D8)."""


def schema_url(kind: str) -> str:
    """Where config files of ``kind`` (``actor`` or ``runtime``) name their schema: troupe.run, by
    the major version of the protocol troupe carries (website#30; protocol-own-release design
    D7)."""
    return f"https://troupe.run/protocol/{schemas.protocol_major()}/config/{kind}.schema.json"


def actor_schema_url() -> str:
    """Where config files name the actor schema."""
    return schema_url("actor")


def flow_schema_url() -> str:
    """Where config files name the flow schema."""
    return schema_url("flow")


def runtime_schema_url() -> str:
    """Where config files name the runtime schema."""
    return schema_url("runtime")


def source_schema_url() -> str:
    """Where config files name the source schema."""
    return schema_url("source")


def theatre_schema_url() -> str:
    """Where the theatre's file names its schema."""
    return schema_url("theatre")


ACTOR_NAME = re.compile(r"\A[a-z][a-z0-9-]{0,63}\Z")
CHARACTER = "character"
WRITTEN_BY_TROUPE = ("$schema",)


@dataclass(frozen=True)
class Problem:
    """Why config isn't valid: the path, and the rule it breaks."""

    path: tuple[str, ...]
    rule: str
    fix: str
    related: tuple[tuple[str, ...], ...] = ()
    """Other paths the rule spans, such as the runtime an actor names: a merge's changes to them
    count as changes to what broke it."""


Typed = Collection[tuple[str, ...]] | None
"""The paths a person typed in the change being checked, or None when nothing was typed (a merge, a
perform). A key under one of them that isn't on any of them came from inside a value: it's part of
the value, so a rule that refuses it never repeats it (spec: config-commands, "A refused config
value is repeated nowhere"; config-set-json-redacts design D7)."""


def _in_value(path: tuple[str, ...], typed: Typed) -> bool:
    """Whether the last key of ``path`` came from inside a value rather than a typed path."""
    if typed is None:
        return False
    return not any(tuple(each[: len(path)]) == path for each in typed)


def problems(
    config: Mapping[str, Any],
    touched: Collection[str] = (),
    typed: Typed = None,
    installed: Collection[str] | None = None,
) -> list[Problem]:
    """Every way ``config`` breaks a rule, in path order. ``touched`` names the actors the change
    being checked sets or unsets anything under: one of them on a runner that isn't installed is
    refused with runner.not-installed, and any other has its options left unchecked (spec: actors;
    runner-extras design D7). ``typed`` are the paths the change's person typed (see ``Typed``).
    ``installed``: the runners installed here, as the caller read them (config-decider design D6);
    None asks ``interim``."""
    found: list[Problem] = []
    for key, node in sorted(config.items()):
        if key not in TOPS:
            found.append(
                Problem(
                    (key,),
                    f"config has no kind named {key!r} (the kinds are: {', '.join(TOPS)})",
                    "Unset it.",
                )
            )
        elif not isinstance(node, Mapping):
            what = "the theatre's settings" if key == THEATRE else key
            found.append(Problem((key,), f"it must be a group of {what}, not a value", "Unset it."))
        elif key == THEATRE:
            from troupe.core.config.kind_checks import theatre_problems

            found += theatre_problems(node, typed)
        elif key == RUNTIMES:
            for name, runtime in sorted(node.items()):
                found += runtime_problems(name, runtime, typed)
        elif key == SOURCES:
            for name, source in sorted(node.items()):
                found += source_problems(name, source, typed)
    actors = config.get(ACTORS)
    if isinstance(actors, Mapping):
        known = runtime_shapes(config)
        for name, actor in sorted(actors.items()):
            found += actor_problems(
                name, actor, known, touched=name in touched, typed=typed, installed=installed
            )
    flows = config.get(FLOWS)
    if isinstance(flows, Mapping):
        from troupe.core.config.kind_checks import flow_problems

        named = actors if isinstance(actors, Mapping) else {}
        for name, flow in sorted(flows.items()):
            found += flow_problems(name, flow, named, typed, _theatre_of(config))
    return sorted(found, key=lambda problem: problem.path)


def _theatre_of(config: Mapping[str, Any]) -> Mapping[str, Any]:
    """The theatre's settings in ``config``, or none: a flow's checks read its question defaults
    (question-timeouts design D3)."""
    theatre = config.get(THEATRE)
    return theatre if isinstance(theatre, Mapping) else {}


Shapes = Mapping[str, "runtimes.Resolved | None"]
"""Every runtime an actor can name, each as config makes it, or None when it has problems of its
own and so isn't judged for fit (runtime-checks design D3)."""


def runtime_shapes(config: Mapping[str, Any]) -> dict[str, runtimes.Resolved | None]:
    """Every runtime an actor can name, built-in or in config, each from its built-in and theatre
    values with no environment, or None when it breaks a rule of its own (runtime-checks design
    D3)."""
    node = config.get(RUNTIMES)
    given = node if isinstance(node, Mapping) else {}
    # Only a runtime with no problems of its own is resolved: resolving assumes the shapes the
    # runtime schema allows, and this is the check that finds the others.
    broken = {name for name, runtime in given.items() if runtime_problems(name, runtime)}
    clean = {name: runtime for name, runtime in given.items() if name not in broken}
    shapes = runtimes.as_configured({RUNTIMES: clean})
    for name in broken:
        shapes[name] = None
    return shapes


def _bad_name(kind: str, base: tuple[str, ...]) -> Problem:
    """A name from inside a value that isn't one: named by the group it's in, never itself."""
    return Problem(
        base[:1],
        f"it holds {_article_for(kind)} {kind} whose name isn't one: lowercase letters, digits and "
        "-, starting with a letter, at most 64",
        f"Set {shown(base[:1])} with names that fit; troupe config get {shown(base[:1])} shows "
        "what it holds.",
    )


def _article_for(word: str) -> str:
    return "an" if word[:1] in "aeiou" else "a"


def runtime_problems(name: str, runtime: object, typed: Typed = None) -> list[Problem]:
    """Every way the runtime ``name`` breaks a rule (spec: runtimes)."""
    base = (RUNTIMES, name)
    if not ACTOR_NAME.match(name) and _in_value(base, typed):
        return [_bad_name("runtime", base)]
    if not ACTOR_NAME.match(name):
        return [
            Problem(
                base,
                f"{name!r} isn't a runtime name: lowercase letters, digits and -, starting "
                "with a letter, at most 64",
                f"Unset {shown(base)}, and use a name that fits.",
            )
        ]
    if not isinstance(runtime, Mapping):
        return [Problem(base, "a runtime is a group of values, not a value", "Unset it.")]
    found: list[Problem] = []
    for key in WRITTEN_BY_TROUPE:
        if key in runtime:
            found.append(
                Problem((*base, key), f"{key} is written by troupe, never set", "Unset it.")
            )
    fields = {k: v for k, v in runtime.items() if k not in WRITTEN_BY_TROUPE}
    found += _schema_problems(
        base, fields, schemas.validator(RUNTIME_SCHEMA), against="runtime", typed=typed
    )
    if name in defaults.IN_PROCESS_RUNTIMES and "endpoint" in runtime:
        found.append(
            Problem(
                (*base, "endpoint"),
                f"the runtime {name!r} runs its model in the runner's own process, so it takes no "
                "endpoint",
                f"Unset {shown((*base, 'endpoint'))}.",
            )
        )
    if name not in defaults.RUNTIMES and "endpoint" not in runtime:
        found.append(
            Problem(
                (*base, "endpoint"),
                "it's required for a runtime that isn't one of troupe's built-in ones "
                f"({', '.join(sorted(defaults.RUNTIMES))})",
                f"Set {shown((*base, 'endpoint'))}=<url>.",
            )
        )
    return sorted(found, key=lambda problem: problem.path)


def actor_problems(
    name: str,
    actor: object,
    shapes: Shapes | None = None,
    *,
    touched: bool = True,
    typed: Typed = None,
    installed: Collection[str] | None = None,
) -> list[Problem]:
    """Every way the actor ``name`` breaks a rule. ``shapes`` are the runtimes it can name, as
    ``runtime_shapes`` gives them: troupe's built-in ones when it's None. On a runner troupe knows
    but isn't installed, its options can't be checked: when ``touched`` (the change sets or unsets
    something under it, or it's about to be performed) that's refused with runner.not-installed;
    otherwise they're left for when it's next changed or performed where its runner is installed
    (runner-extras D7). Its runtime's fit is checked either way: it needs only the runner table.
    ``installed``: the runners installed here, as the caller read them; None asks ``interim``."""
    base = (ACTORS, name)
    if not ACTOR_NAME.match(name) and _in_value(base, typed):
        return [_bad_name("actor", base)]
    if not ACTOR_NAME.match(name):
        return [
            Problem(
                base,
                f"{name!r} isn't an actor name: lowercase letters, digits and -, starting "
                "with a letter, at most 64",
                f"Unset {shown(base)}, and use a name that fits.",
            )
        ]
    if not isinstance(actor, Mapping):
        return [Problem(base, "an actor is a group of values, not a value", "Unset it.")]
    known = shapes if shapes is not None else runtime_shapes({})
    found: list[Problem] = []
    for key in WRITTEN_BY_TROUPE:
        if key in actor:
            found.append(
                Problem((*base, key), f"{key} is written by troupe, never set", "Unset it.")
            )
    character = actor.get(CHARACTER)
    if character is not None and not isinstance(character, str):
        found.append(Problem((*base, CHARACTER), "the character is text", "Set it to text."))
    # A group of outputs is checked by the SDK's reader, in its words (agent-step-tools design D1);
    # anything else under outputs is left to the schema, which refuses it.
    outputs = actor.get(OUTPUTS)
    own = (
        CHARACTER,
        "options",
        *WRITTEN_BY_TROUPE,
        *((OUTPUTS,) if isinstance(outputs, Mapping) else ()),
    )
    fields = {k: v for k, v in actor.items() if k not in own}
    schema_problems = _schema_problems(base, fields, schemas.validator(ACTOR_SCHEMA), typed=typed)
    if isinstance(outputs, Mapping):
        schema_problems += _output_problems(base, outputs)
    found += schema_problems
    if not schema_problems:
        found += _expect_problems(base, actor)
        found += _approvers_problems(base, actor)
    here = interim.installed if installed is None else installed.__contains__
    moved, runner_found = _runner_problems(
        base, actor, sorted(known), touched=touched, typed=typed, here=here
    )
    found += runner_found
    if not schema_problems and not moved:
        # A moved option's fix names the runtime too, so the actor gets one rule with one fix.
        found += _runtime_problems(base, actor, known)
    return sorted(found, key=lambda problem: problem.path)


OUTPUTS = "outputs"


def _output_problems(base: tuple[str, ...], outputs: Mapping[object, object]) -> list[Problem]:
    """The actor's declared outputs, each read with the SDK's ``read_output``: its name, then its
    declaration, refused in the SDK's words, naming the output and the field, never a value (spec:
    step-tools, "An actor may declare outputs")."""
    at = (*base, OUTPUTS)
    if not outputs:
        return [
            Problem(at, "it declares no outputs", f"Unset {shown(at)}, or declare one under it.")
        ]
    found: list[Problem] = []
    for name in sorted(outputs, key=str):
        if not isinstance(name, str) or not declared_outputs.NAME.match(name):
            found.append(
                Problem(
                    at,
                    f"an output's name isn't a name: {declared_outputs.NAME_RULE}",
                    "Unset it, and use a name that fits.",
                )
            )
            continue
        try:
            declared_outputs.read_output(outputs[name], field=name)
        except values.Refused as refusal:
            found.append(
                Problem(
                    (*at, name),
                    f"the output {name}'s {refusal.field} {refusal.problem}: it takes "
                    f"{refusal.valid}",
                    f"Set {shown((*at, *refusal.field.split('.')))} to {refusal.valid}.",
                )
            )
    return found


def _runner_problems(
    base: tuple[str, ...],
    actor: Mapping[str, Any],
    known: Sequence[str],
    *,
    touched: bool,
    typed: Typed,
    here: Callable[[str], bool],
) -> tuple[list[Problem], list[Problem]]:
    """The actor's runner's problems, as ``actor_problems`` describes them: the moved options, and
    every problem found (the moved ones included). Refuses runner.not-installed for a ``touched``
    actor whose known runner isn't installed (``here``)."""
    runner = actor.get("runner")
    moved: list[Problem] = []
    found: list[Problem] = []
    if isinstance(runner, str) and runner in interim.RUNNERS and not here(runner):
        if touched:
            error = interim.not_installed(runner)
            at = (*base, "runner")
            raise TroupeError(
                error.code,
                problem=f"{shown(at)}: {error.problem}",
                fix=error.fix,
                details={**error.details, "path": list(at)},
            )
    elif isinstance(runner, str) and runner in interim.RUNNERS:
        options = actor.get("options", {})
        moved = _moved_problems(base, actor, runner, known)
        moved_paths = {problem.path for problem in moved}
        found += moved
        found += [
            problem
            for problem in _schema_problems(
                (*base, "options"),
                options,
                interim.options_validator(runner),
                runner=runner,
                typed=typed,
                known=interim.MOVED_OPTIONS,
            )
            if problem.path not in moved_paths
        ]
    elif isinstance(runner, str) and ACTOR_NAME.match(runner):
        runners = ", ".join(sorted(interim.RUNNERS))
        found.append(
            Problem(
                (*base, "runner"),
                f"troupe doesn't know a runner named {runner!r} (it knows: {runners})",
                f"Set it to one of: {runners}.",
            )
        )
    return moved, found


def _moved_problems(
    base: tuple[str, ...], actor: Mapping[str, Any], runner: str, known: Sequence[str]
) -> list[Problem]:
    """A problem for each option the actor's runner moved to its runtime, whose fix is one config
    set built from the actor's own values (spec: runtimes, "Options a runner moved to its runtime
    are refused with the move"; ollama-uses-runtime design D5)."""
    built_in = interim.MOVED_TO_RUNTIME.get(runner)
    options = actor.get("options")
    if built_in is None or not isinstance(options, Mapping):
        return []
    held = [key for key in interim.MOVED_OPTIONS if key in options]
    if not held:
        return []
    fix = _move_fix(base, actor, options, built_in, known)
    return [
        Problem(
            (*base, "options", key),
            f"{key} moved to the actor's runtime: the {runner} runner takes its endpoint and "
            "model from a runtime now, not from its options",
            fix,
        )
        for key in held
    ]


def _move_fix(
    base: tuple[str, ...],
    actor: Mapping[str, Any],
    options: Mapping[str, Any],
    built_in: str,
    known: Sequence[str],
) -> str:
    """The config set that moves the actor's endpoint and model to a runtime, changing no runtime
    that exists. An endpoint that isn't the built-in runtime's needs a runtime of its own, whose
    name the person chooses, whatever runtime the actor already names, so the endpoint is never
    lost. Otherwise the actor keeps a runtime it names that exists, else gets the built-in one."""
    assignments: list[str] = []
    note = ""
    endpoint = options.get("endpoint")
    default = str(defaults.RUNTIMES[built_in]["endpoint"])
    named = actor.get("runtime")
    if endpoint is None or (
        isinstance(endpoint, str) and endpoint.rstrip("/") == default.rstrip("/")
    ):
        runtime = named if isinstance(named, str) and named in known else built_in
    else:
        runtime = "<name>"
        # Never repeat an endpoint with user info (it may hold a password) or one that isn't
        # plain text: the person gives the URL again.
        url = (
            endpoint
            if isinstance(endpoint, str) and "@" not in endpoint and endpoint.isprintable()
            else "<url>"
        )
        assignments.append(f"{shown((RUNTIMES, '<name>', 'endpoint'))}={url}")
        note = ", choosing a <name> for that Ollama, such as gpu-box"
    assignments.append(f"{shown((*base, 'runtime'))}={runtime}")
    # The actor's own model wins at run time; a model that isn't text is left for the person.
    model = actor.get("model") if isinstance(actor.get("model"), str) else options.get("model")
    if isinstance(model, str) and model and model.isprintable():
        assignments.append(f"{shown((*base, 'model'))}={model}")
    rest = {k: v for k, v in options.items() if k not in interim.MOVED_OPTIONS}
    assignments.append(
        f"{shown((*base, 'options'))}={json.dumps(rest, separators=(',', ':'), sort_keys=True)}"
    )
    command = " ".join(["troupe", "config", "set", *(shlex.quote(a) for a in assignments)])
    return f"Move it in one change{note}: {command}"


def _runtime_problems(
    base: tuple[str, ...], actor: Mapping[str, Any], known: Shapes
) -> list[Problem]:
    """Whether the actor's runtime exists and fits its runner, and its model has a runtime (spec:
    runtimes, "An actor names its runtime and may set its model", "An actor's runtime fits its
    runner"). A runtime it could name is listed only when it fits its runner."""
    at = (*base, "runtime")
    runtime = actor.get("runtime")
    runner = actor.get("runner")
    entry = interim.RUNNERS.get(runner) if isinstance(runner, str) else None
    takes = entry.runtime if entry is not None else None
    fit = entry.fit if entry is not None else interim.RuntimeFit()
    # A runtime with problems of its own (no shape) is never offered: config would refuse it.
    fits = [
        name
        for name, shape in sorted(known.items())
        if shape is not None
        and not runtimes.unfit(fit, shape.endpoint_value, shape.credential is not None, name)
    ]
    define = (
        f"troupe config set {shown((RUNTIMES, '<name>', 'endpoint'))}=<url>, with "
        f"{runtimes.fitting(fit)}"
    )
    # A runner that loads its model in process fits only its in-process built-in, which config
    # can't define again: the fix is the built-in itself (in-process-runner design D5).
    in_process = fit.endpoint == "none" and fit.built_in is not None
    none_fit = (
        f"Only troupe's built-in {fit.built_in!r} can fit the {runner} runner, which runs its "
        f"model in its own process: unset what config sets under "
        f"{shown((RUNTIMES, str(fit.built_in)))} "
        f"that makes it unfit, then set {shown(at)} to {fit.built_in}."
        if in_process
        else f"Define one that fits with {define}, then set {shown(at)} to it."
    )
    if runtime is None:
        if takes == "required":
            if not fits:
                return [
                    Problem(
                        at,
                        f"the {runner} runner needs a runtime, and no runtime there is fits the "
                        f"{runner} runner",
                        none_fit,
                    )
                ]
            return [
                Problem(
                    at,
                    f"the {runner} runner needs a runtime (these fit it: {', '.join(fits)})",
                    f"Set {shown(at)} to one of: {', '.join(fits)}.",
                )
            ]
        if "model" in actor:
            return [
                Problem(
                    at,
                    "a model is a runtime's, and this actor names no runtime",
                    f"Set {shown(at)}, or unset {shown((*base, 'model'))}.",
                )
            ]
        return []
    if takes == "none":
        return [Problem(at, f"the {runner} runner takes no runtime", f"Unset {shown(at)}.")]
    if runtime not in known:
        there_are = (
            "there are"
            if fit == interim.RuntimeFit()
            else f"there are, that fit the {runner} runner"
        )
        listed = ", ".join(fits) or "none"
        return [
            Problem(
                at,
                f"there's no runtime named {runtime!r} ({there_are}: {listed})",
                (
                    (f"Set it to one of: {', '.join(fits)}." if fits else none_fit)
                    if in_process
                    else (
                        f"Set it to one of: {', '.join(fits)}, or define it with "
                        if fits
                        else "Define it with "
                    )
                    + f"troupe config set {shown((RUNTIMES, str(runtime), 'endpoint'))}=<url>."
                ),
                related=((RUNTIMES, str(runtime)),),
            )
        ]
    shape = known[runtime]
    if shape is None:
        return []  # the runtime's own problems are reported
    reasons = runtimes.unfit(fit, shape.endpoint_value, shape.credential is not None, runtime)
    if not reasons:
        return []
    why = "; and ".join(
        runtimes.unfit_words(str(runner), runtime, reason, shape.endpoint_value)
        for reason in reasons
    )
    if not fits:
        fix = none_fit
    elif in_process:
        fix = f"Set {shown(at)} to one that fits: {', '.join(fits)}."
    else:
        fix = f"Set {shown(at)} to one that fits: {', '.join(fits)}, or define one with {define}."
    return [Problem(at, why, fix, related=((RUNTIMES, runtime),))]


def _schema_problems(
    base: tuple[str, ...],
    value: object,
    validator: jsonschema.Draft202012Validator,
    *,
    runner: str | None = None,
    against: str = "actor",
    typed: Typed = None,
    known: Collection[str] = (),
) -> list[Problem]:
    against = f"the {runner} runner's options schema" if runner else f"the {against} schema"
    found: list[Problem] = []
    errors = [each for error in validator.iter_errors(value) for each in _closest(error)]
    for error in sorted(errors, key=lambda e: list(e.absolute_path)):
        path = (*base, *(str(part) for part in error.absolute_path))
        inside = _in_a_map(base, error, typed)
        if inside is not None:
            found.append(_in_entry(inside, error, against))
            continue
        if (
            error.validator == "additionalProperties"
            and isinstance(error.instance, Mapping)
            and isinstance(error.schema, Mapping)
        ):
            allowed = set(error.schema.get("properties", {}))
            extras = sorted(set(error.instance) - allowed)
            # A key troupe itself names (an option a runner moved) is its words, not the person's.
            hidden = [
                extra for extra in extras if extra not in known and _in_value((*path, extra), typed)
            ]
            if hidden:
                # Keys from inside the value: named by where the value was set, never themselves.
                fields = ", ".join(sorted(allowed)) or "none"
                found.append(
                    Problem(
                        path,
                        f"it holds {len(hidden)} field{'' if len(hidden) == 1 else 's'} {against} "
                        f"doesn't define (it defines: {fields})",
                        f"Set {shown(path)} with only the fields {against} defines.",
                    )
                )
            for extra in (extra for extra in extras if extra not in hidden):
                found.append(
                    Problem(
                        (*path, extra),
                        f"there's no such field: {against} doesn't define it",
                        f"Unset {shown((*path, extra))}.",
                    )
                )
            continue
        if (
            error.validator == "required"
            and isinstance(error.instance, Mapping)
            and isinstance(error.validator_value, list)
        ):
            for missing in sorted(set(error.validator_value) - set(error.instance)):
                hint = " ([] means no file has to change)" if missing == "expect" else ""
                found.append(
                    Problem(
                        (*path, missing),
                        f"it's required{hint}",
                        f"Set {shown((*path, missing))}{hint}.",
                    )
                )
            continue
        pattern = _effect_pattern_problem(path, error)
        if pattern is not None:
            found.append(pattern)
            continue
        found.append(
            Problem(path, _rule(error, against), f"Set {shown(path)} to a value {against} allows.")
        )
    return found


ALTERNATIVES = ("oneOf", "anyOf")


def _closest(error: jsonschema.ValidationError) -> list[jsonschema.ValidationError]:
    """``error`` as the failures of the one alternative an object came closest to, when it fits
    none of a ``oneOf``'s or ``anyOf``'s alternatives; otherwise ``error`` itself, worded by its
    description (config-oneof-message design D1, D2). An alternative is set aside when the object
    plainly isn't it: it doesn't define a key the object holds, takes another type, or has a
    ``const`` field (a kind, such as an event's ``type``) the object's differs from. A scalar, or an
    object with no closest alternative or several, keeps the description, which names them all."""
    if error.validator not in ALTERNATIVES or not isinstance(error.instance, Mapping):
        return [error]
    depth = len(error.absolute_path)
    branches: dict[object, list[jsonschema.ValidationError]] = {}
    for failure in error.context or ():
        branches.setdefault(failure.relative_schema_path[0], []).append(failure)

    def set_aside(failures: list[jsonschema.ValidationError]) -> bool:
        return any(
            (
                failure.validator in ("additionalProperties", "type")
                and len(failure.absolute_path) == depth
            )
            or (failure.validator == "const" and len(failure.absolute_path) == depth + 1)
            for failure in failures
        )

    left = [failures for failures in branches.values() if not set_aside(failures)]
    if len(left) != 1:
        return [error]
    return [each for failure in left[0] for each in _closest(failure)]


MAP_KEY = "<key>"
"""How a key the person chose inside a value is shown: never itself."""


def _free_keys(error: jsonschema.ValidationError) -> set[int]:
    """The positions in ``error``'s instance path that are keys of a map (``additionalProperties``
    or ``patternProperties``) rather than fields a schema names: keys the person chose."""
    free: set[int] = set()
    keywords = list(error.absolute_schema_path)
    at, depth = 0, len(error.absolute_path)
    while at < len(keywords) and depth > 0:
        keyword = keywords[at]
        if keyword == "properties" or keyword == "prefixItems":
            at += 2
        elif keyword == "patternProperties":
            free.add(len(error.absolute_path) - depth)
            at += 2
        elif keyword == "additionalProperties":
            free.add(len(error.absolute_path) - depth)
            at += 1
        elif keyword in ("items", "contains"):
            at += 1
        elif keyword in ("allOf", "oneOf", "anyOf"):
            at += 2
            continue
        else:  # $ref, if, then, else, not and the like stay at the same instance
            at += 1
            continue
        depth -= 1
    return free


Inside = tuple[tuple[str, ...], tuple[str, ...]]
"""Where a rule broke inside a map key taken from a value: the map's path, and the rest of the
path from that key on, each such key shown as ``MAP_KEY``."""


def _in_a_map(
    base: tuple[str, ...], error: jsonschema.ValidationError, typed: Typed
) -> Inside | None:
    """Where ``error`` broke, when its path passes a map key from inside a value the person set:
    such a key may be anything a map's key check lets through, a URL with a password included, so
    it's never shown (spec: config-commands, "A refused config value is repeated nowhere";
    config-set-json-redacts design D7, review of #384). None when no such key is on the path."""
    parts = [str(part) for part in error.absolute_path]
    free = _free_keys(error)
    hidden = next(
        (index for index in sorted(free) if _in_value((*base, *parts[: index + 1]), typed)), None
    )
    if hidden is None:
        return None
    rest = tuple(MAP_KEY if index in free else part for index, part in enumerate(parts))
    return (*base, *parts[:hidden]), rest[hidden:]


def _in_entry(inside: Inside, error: jsonschema.ValidationError, against: str) -> Problem:
    """The problem for a rule broken inside a map entry whose key isn't shown."""
    at, rest = inside
    if error.validator == "additionalProperties":
        rule = f"it holds a field {against} doesn't define"
    elif error.validator == "required" and isinstance(error.validator_value, list):
        rule = f"it needs {', '.join(str(field) for field in error.validator_value)}"
    else:
        rule = _rule(error, against)
    # rest[0] is the hidden key itself; a deeper one is shown as MAP_KEY.
    where = "one of its entries" if len(rest) == 1 else f"{shown(rest[1:])} in one of its entries"
    return Problem(at, f"{where}: {rule}", f"Set {shown(at)} to a value {against} allows.")


EFFECTS = "effects"


def _effect_pattern_problem(
    path: tuple[str, ...], error: jsonschema.ValidationError
) -> Problem | None:
    """A malformed effect pattern, in the SDK's own words (spec: effects, "A pattern that can't
    be meant is refused"): the list it's in, its position and the rule, never the pattern, which is
    refused for its shape and may hold a password (config-set-json-redacts design D5)."""
    if error.validator not in ("pattern", "minLength") or not isinstance(error.instance, str):
        return None
    if len(path) < 5 or path[2] != EFFECTS:
        return None
    where = shown(path[:4])
    item = f"item {int(path[4]) + 1}" if path[4].isdigit() else "a pattern"
    try:
        pattern_regex(error.instance, where)
    except PatternError as refused:
        rule = f"{item} {refused.rule}"
    else:  # the schema refused what the SDK accepts: a bug, but say what's known
        rule = f"{item} isn't a pattern the actor schema accepts"
    if error.instance.startswith("/"):
        rule += ". Runs get a scratch directory for temporary files without declaring it"
    return Problem(path[:4], rule, f"Change or remove {item} of {where}.")


def _approvers_problems(base: tuple[str, ...], actor: Mapping[str, Any]) -> list[Problem]:
    """The rules for an actor's approvers (spec: actors, "An approvers list always ends with a
    person", "An actor that works in place has no approvers"; manual-gates design D5)."""
    approvers = actor.get("approvers")
    if approvers is None:
        return []
    from troupe.core import gates

    at = (*base, "approvers")
    workspace = actor.get("workspace")
    related = ((*base, "workspace"),) if workspace == "theatre" else ()
    return [
        Problem(
            at,
            rule.rule if not related else f"{rule.rule} ({shown(related[0])} is theatre)",
            rule.fix,
            related,
        )
        for rule in gates.approvers_problems(approvers, workspace=workspace)
    ]


def _expect_problems(base: tuple[str, ...], actor: Mapping[str, Any]) -> list[Problem]:
    """Each ``expect`` path no ``write`` or ``move`` pattern covers (spec: effects, "Every
    expected file is covered by the declaration"; declared-effects design D2), named by its
    position: its shape check (a theatre path) lets a URL with a password through, so it's never
    repeated. The fix is the config set that declares it, with the write patterns the actor holds
    and a placeholder for the one that covers it (config-set-json-redacts design D3, review of
    #384)."""
    expect = actor.get("expect")
    if not isinstance(expect, list) or not expect:
        return []
    declared = actor.get(EFFECTS) or {}
    write = list(declared.get("write") or [])
    move = list(declared.get("move") or [])
    effects = Effects(write=tuple(write), move=tuple(move))
    at = (*base, "expect")
    target = shown((*base, EFFECTS, "write"))
    found: list[Problem] = []
    for index, path in enumerate(expect):
        if effects.allows("write", path) or effects.allows("move", path):
            continue
        item = f"item {index + 1}"
        fix = json.dumps([*write, f"<a pattern covering {item} of {shown(at)}>"])
        found.append(
            Problem(
                at,
                # A merge conflict shows the rule under the actor, so it says which list.
                f"expect's {item} isn't covered by a write or move effect, so the run couldn't "
                "make it",
                f"Declare a pattern that covers it, in place of the placeholder: troupe config set "
                f"{target}='{fix}'",
            )
        )
    return found


JSON_TYPES = {
    dict: "a group",
    list: "a list",
    str: "a string",
    bool: "a boolean",
    int: "a number",
    float: "a number",
}


def _rule(error: jsonschema.ValidationError, against: str) -> str:
    """What ``error`` says, in words: the schema's own description where it has one. Never the
    value refused: jsonschema's own messages start with it, and it may hold a password (spec:
    config-commands, "A refused config value is repeated nowhere"; config-set-json-redacts design
    D4)."""
    if error.validator == "type":
        wanted: object = error.validator_value
        if isinstance(wanted, str):
            names = [wanted]
        else:
            names = [str(n) for n in wanted] if isinstance(wanted, list) else []
        actual = JSON_TYPES.get(type(error.instance), "a value")
        return f"it must be {' or '.join(_article(n) for n in names)}, not {actual} ({against})"
    description = error.schema.get("description") if isinstance(error.schema, Mapping) else None
    if error.validator in ("pattern", "oneOf", "anyOf", "const", "not") and description:
        # The refusal ends the rule with its own full stop (config-oneof-message design D4).
        return f"it doesn't fit {against}: {str(description).removesuffix('.')}"
    return f"{_words(str(error.validator), error.validator_value)} ({against})"


WORDED = frozenset(
    {
        "type",
        "enum",
        "const",
        "minLength",
        "maxLength",
        "minimum",
        "exclusiveMinimum",
        "maximum",
        "exclusiveMaximum",
        "minItems",
        "maxItems",
        "minProperties",
        "maxProperties",
        "uniqueItems",
        "pattern",
        "not",
        "oneOf",
        "anyOf",
        "dependentRequired",
        "unevaluatedProperties",
    }
)
"""The validators ``_rule`` has words of its own for. Any other gives "it breaks the schema's
<validator> rule", which says less; a test fails when a config or options schema uses one that
isn't here, or isn't handled before ``_rule`` (additionalProperties, required)."""


_FIXED_WORDS = {
    "uniqueItems": "its items must all differ",
    "unevaluatedProperties": "it holds a field the schema doesn't define",
}
"""The rules whose words don't depend on the schema's value for them."""


def _words(validator: str, value: object) -> str:
    """``validator``'s rule, from the schema's value for it: never the instance."""
    if validator in _FIXED_WORDS:
        return _FIXED_WORDS[validator]
    number = value if isinstance(value, int | float) and not isinstance(value, bool) else None
    match validator:
        case "enum" if isinstance(value, list):
            return f"it must be one of {', '.join(repr(v) for v in value)}"
        case "const":
            return f"it must be {value!r}"
        case "minLength" if number == 1:
            return "it can't be empty"
        case "minLength" if number is not None:
            return f"it must be at least {number} characters"
        case "maxLength" if number is not None:
            return f"it must be at most {number} characters"
        case "minimum" if number is not None:
            return f"it must be at least {number}"
        case "exclusiveMinimum" if number is not None:
            return f"it must be more than {number}"
        case "maximum" if number is not None:
            return f"it must be at most {number}"
        case "exclusiveMaximum" if number is not None:
            return f"it must be less than {number}"
        case "minItems" if number is not None:
            return f"it must hold at least {number} item{'' if number == 1 else 's'}"
        case "maxItems" if number is not None:
            return f"it must hold at most {number} item{'' if number == 1 else 's'}"
        case "minProperties" if number is not None:
            return f"it must hold at least {number} field{'' if number == 1 else 's'}"
        case "maxProperties" if number is not None:
            return f"it must hold at most {number} field{'' if number == 1 else 's'}"
        case "pattern":
            return f"it must match the pattern {value}"
        case "not" if isinstance(value, Mapping) and isinstance(value.get("required"), list):
            return f"it can't have {' and '.join(str(k) for k in value['required'])} together"
        case "dependentRequired" if isinstance(value, Mapping):
            needs = "; ".join(
                f"{key} needs {', '.join(str(n) for n in needed)}"
                for key, needed in value.items()
                if isinstance(needed, list)
            )
            return f"some fields need others with them: {needs}"
        case "not" | "oneOf" | "anyOf":
            return "it doesn't fit any shape the schema allows"
    return f"it breaks the schema's {validator} rule"


def _article(json_type: str) -> str:
    return {"object": "a group", "array": "a list", "integer": "a whole number"}.get(
        json_type, f"a {json_type}"
    )


def check(
    config: Mapping[str, Any],
    touched: Collection[str] = (),
    typed: Typed = None,
    installed: Collection[str] | None = None,
) -> None:
    """Refuse ``config`` with ``config.invalid`` when it breaks any rule, naming the first, and with
    runner.not-installed when a ``touched`` actor's runner isn't installed (see ``problems``).
    ``typed`` are the paths the change's person typed: a key from inside a value isn't repeated.
    ``installed``: the runners installed here, as the caller read them; None asks ``interim``."""
    _refuse(problems(config, touched, typed, installed))


def check_actor(name: str, config: Mapping[str, Any]) -> None:
    """Refuse the actor ``name`` in ``config`` with ``config.invalid`` when it breaks any rule,
    naming the first: what perform checks, so an actor recorded before a rule was tightened can't
    run (spec: effects, "Every expected file is covered by the declaration")."""
    _refuse(actor_problems(name, config[ACTORS][name], runtime_shapes(config)))


def _refuse(found: list[Problem]) -> None:
    if found:
        first = found[0]
        more = f" ({len(found) - 1} more)" if len(found) > 1 else ""
        raise TroupeError(
            "config.invalid",
            problem=f"{shown(first.path)}: {first.rule}{more}.",
            fix=first.fix,
            details={"path": list(first.path), "rule": first.rule},
        )


def source_problems(name: str, source: object, typed: Typed = None) -> list[Problem]:
    """Every way the source ``name`` breaks a rule (spec: sources). A source is a plugin, so its
    name must be one troupe knows; its values are only references, checked by the schema."""
    base = (SOURCES, name)
    if name not in interim.SOURCES:
        known = ", ".join(sorted(interim.SOURCES))
        if _in_value(base, typed):
            return [
                Problem(
                    base[:1],
                    f"it holds a source troupe doesn't know (the sources are: {known})",
                    f"Set {shown(base[:1])} with only these sources.",
                )
            ]
        return [
            Problem(
                base,
                f"there's no source named {name!r} (the sources are: {known})",
                f"Unset {shown(base)}. Until plugins are named in config (#38), troupe's own "
                "sources are the only ones.",
            )
        ]
    if not isinstance(source, Mapping):
        return [Problem(base, "a source is a group of values, not a value", "Unset it.")]
    found: list[Problem] = []
    for key in WRITTEN_BY_TROUPE:
        if key in source:
            found.append(
                Problem((*base, key), f"{key} is written by troupe, never set", "Unset it.")
            )
    fields = {k: v for k, v in source.items() if k not in WRITTEN_BY_TROUPE}
    found += _schema_problems(
        base, fields, schemas.validator(SOURCE_SCHEMA), against="source", typed=typed
    )
    return sorted(found, key=lambda problem: problem.path)


# The registry of file kinds (config-model design D7): which files under .troupe/ are config, and
# which aren't. Paths are relative to .troupe/, with / separators.

RESERVED = ("events", "local", ".gitignore", ".gitattributes", "troupe.yaml")
"""Never config: the event store's, troupe's own git files, and troupe.yaml, held for #6's root
file."""

CONFIG_DIRECTORIES = ("actors", "runtimes", "flows", "sources")
"""The directories that hold config files, one per kind of entity."""

THEATRE_FILE = "theatre.yaml"
"""The theatre's settings file, at the top of .troupe/ (questions design D8)."""

OPERATING_SYSTEM_FILES = (".DS_Store", "Thumbs.db", "desktop.ini")
"""Files an operating system leaves in any directory, ignored wherever they are."""

STAGED_SUFFIX = ".troupe~"
"""A file troupe is part-way through writing is staged beside its target as ``.<name>.troupe~``
(design D9)."""


@dataclass(frozen=True)
class FileKind:
    """A kind of config file: where it is, and what of an actor it holds."""

    pattern: re.Pattern[str]
    kind: str
    holds: str
    """``fields`` (the YAML file: everything but the character), or ``character`` (the text)."""
    schema: str | None


FILE_KINDS = (
    FileKind(re.compile(r"\Aactors/(?P<name>[^/]+)\.yaml\Z"), ACTORS, "fields", ACTOR_SCHEMA),
    FileKind(re.compile(r"\Aactors/(?P<name>[^/]+)\.md\Z"), ACTORS, "character", None),
    FileKind(re.compile(r"\Aruntimes/(?P<name>[^/]+)\.yaml\Z"), RUNTIMES, "fields", RUNTIME_SCHEMA),
    FileKind(re.compile(r"\Aflows/(?P<name>[^/]+)\.yaml\Z"), FLOWS, "fields", FLOW_SCHEMA),
    FileKind(re.compile(r"\Asources/(?P<name>[^/]+)\.yaml\Z"), SOURCES, "fields", SOURCE_SCHEMA),
    FileKind(re.compile(r"\A(?P<name>theatre)\.yaml\Z"), THEATRE, "fields", THEATRE_SCHEMA),
)
"""Each kind of config file, matched by path. Shaped as a guest's registration will need (a
pattern, a kind and a schema), though guests can't add to it yet."""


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


def group_of(kind: str, name: str) -> tuple[str, ...]:
    """The config path of the group a file of ``kind`` named ``name`` holds: ``(kind, name)`` for
    an entity, ``(theatre,)`` for the theatre's settings, which name no entity."""
    return (THEATRE,) if kind == THEATRE else (kind, name)


def node_of(config: Mapping[str, Any], group: tuple[str, ...]) -> object:
    """What ``config`` holds at ``group``, a file's group, or None."""
    node: object = config
    for part in group:
        if not isinstance(node, Mapping):
            return None
        node = node.get(part)
    return node


def staged_name(path: str) -> str:
    """Where ``path`` (relative to .troupe/) is staged while troupe writes it."""
    directory, _, name = path.rpartition("/")
    return f"{directory}/.{name}{STAGED_SUFFIX}" if directory else f".{name}{STAGED_SUFFIX}"


def staged_target(path: str) -> str | None:
    """The file a staged ``path`` is for, or None when ``path`` isn't a staged file."""
    directory, _, name = path.rpartition("/")
    if not (name.startswith(".") and name.endswith(STAGED_SUFFIX)):
        return None
    target = name[1 : -len(STAGED_SUFFIX)]
    return f"{directory}/{target}" if directory else target


def file_kind(path: str) -> FileKind | None:
    """The kind of config file at ``path``, or None when it's no kind of config file."""
    for kind in FILE_KINDS:
        match = kind.pattern.match(path)
        if match and ACTOR_NAME.match(match["name"]):
            return kind
    return None
