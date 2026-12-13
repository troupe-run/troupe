# Design

## Context

See proposal.md, "Why". `scripts/generate_models.py` bundles the six config sources (`SOURCES`: Actor, Runtime, Flow,
Source, Theatre, ConfigChanged) into one schema, runs datamodel-code-generator on it, and formats the one module with
ruff. Each source's own definitions are named with the source's name as a prefix (`ActorRunLimits`), and a reference
to another source's own definition points at the bundle's one copy (#755). Definitions from files that aren't sources
(effects, credentials, prices, a theatre path) are copied in where they're used, and the generator names them
(`ExpectItem`, `Credential`, `Credential1`). Only `packages/troupe/tests/unit/test_config_schemas.py` imports from
`troupe.core.config.models`.

## Goals / Non-Goals

**Goals:** every generated file under the size gate with room to grow; one definition per model; `models.py` keeps
every model it has today; `--check` covers every file.

**Non-Goals:**
- Changing what any model accepts, or its name. The split is placement only: the classes' source text is the
  generator's, unchanged.
- Merging the copies the generator already makes of non-source definitions (`Credential` and `Credential1`,
  `Questions` and `Questions1`). They're separate copies on main too; merging them is a schema-bundling change, not a
  split.
- Re-exporting the names `models.py` happens to import (`Annotated`, `Field`, `StrictModel`): see D5.

## Decisions

### D1. Generate once, then split the module by its syntax tree

The generator runs datamodel-code-generator once, on the same bundle, exactly as now, and splits the one module it
writes. Alternatives:
- datamodel-code-generator's own modular output. It makes modules from dotted class names or from separate input
  files. Dotted names would rename every model; separate inputs would make each source's copy of a shared definition
  again (what #755 removed), and name the copies differently.
- Running the generator once per source. Same problem: shared definitions copied into each.

Splitting keeps each class's text exactly what the generator wrote, so the models are unchanged by construction, and
the existing schema/model agreement tests still prove it.

### D2. Where a model goes

The modules live in a new package, `troupe.core.config.generated`, one per source, named in snake case (`actor`,
`runtime`, `flow`, `source`, `theatre`, `config_changed`), plus `shared`. A package beside `models.py`, not in place of
it: `models` stays a module, so its import path doesn't change.

1. A source's root model, and every definition the bundle names with that source's prefix (the bundle's `$defs` keys
   it made from the source's own `$defs`), go in the source's module. `ActorRunLimits` and the runner-env classes
   (`ActorPassedName`, `ActorPassedVariable`) are Actor's, so they're generated once in `actor`, and `runtime`,
   `theatre` and `flow` import them.
2. Every other model (a copy from a file that isn't a source) goes in the one module whose models use it. When models
   in more than one module use it, it goes in `shared`. "Use" is followed through other such copies, to a fixed point.
   Copies that use each other, directly or through other copies, can't be placed this way, and the generator refuses
   them by name: none do today, and a recursive copy would be a schema change to look at.
3. Each module keeps the generator's order of classes, which already defines a class before a class that uses it, and
   each `X.model_rebuild()` follows its class.
4. A class uses another when it names it in its bases, its fields' types or its values, or names it as a string in
   its bases or its fields' types (a forward reference). A string inside a call, such as `Field(title="Credential")`,
   or a `Literal`'s value isn't a use, and nor is a field's own name: Source's credential field has that title, and
   counting it would put Runtime's `Credential` in `shared`.
5. A module imports what it uses from the module that defines it. If two modules would import each other (a cycle),
   the generator refuses with an error naming the modules: the fix is in the schemas or in the placement rule, and a
   quiet fallback would hide it.

An owned model is found by name: the bundle's `$defs` keys are exactly the names the generator gives the classes it
makes from them. A key with no class of that name (the generator renamed it on a clash, as it made `Credential1`) is
refused by name rather than left to rule 2, which would place the source's own definition elsewhere without a word.
So are a rebuild of no class in the module, and a source whose module name would be `models` or `shared`.

### D3. Each generated file is formatted as itself

Each file's text gets the same header and the same `ruff check --fix` then `ruff format`, read through stdin under
the file's own path, as `models.py` does now. Every module starts with the full set of imports the single module
had, and ruff's fix removes the unused ones, so the generator doesn't work out typing imports itself.

### D4. The drift check covers every file, and files that shouldn't be there

`generate` returns every generated file's text by its path relative to the repository root. `--check` compares each
with what's on disk, and also lists every file in the generated package but Python's `__pycache__` (a stray `.pyi`
would shadow the models for mypy). It fails when any file is stale,
missing, or present without being generated, naming each such file and the command. Writing writes each changed file
and removes the extra ones, so regenerating leaves the package exactly what the schemas generate. `main` takes the
root to write under, so the tests can regenerate into a temporary directory.

### D5. models.py re-exports every model, and a test pins main's

`models.py` becomes the generated header plus one import per module and an `__all__` of every model, in a sorted
order. The test lists the 40 model names `models.py` defines on main (copied from main's module, by
`ast.parse`) and checks each is in `models.__all__` and is the same object as the class in the module that defines
it (`getattr(models, name) is getattr(import_module(cls.__module__), name)`, and that module is in the generated
package). A second check derives the other direction from the code: every model any generated module defines is in
`models.__all__`, so a model added by a schema can't be left out.

The pinned list is the models, not every name `dir(models)` shows on main: on main `models.py` also happens to import
`Annotated`, `Any`, `Literal`, `Union`, `ConfigDict`, `Field`, `RootModel`, `StringConstraints` and `StrictModel`, and
nothing imports them from it. They aren't API, so `models.py` doesn't re-export them (decided through the
coordinator, 2026-12-13, option A: pin the generated model classes only).

### D6. Gates and lint settings

Ruff's per-file ignores for `models.py` (`E501`, `UP007`, `N815`) apply to the package too. The complexity gate's
exclusion for `models.py` extends to the package (the files have no functions, but the generated code isn't reviewed
as code). No size exemption: every generated file is measured.

## Risks / Trade-offs

- [A future schema makes a cross-source reference that creates a module cycle] → the generator refuses with the
  modules named (D2.5), and a test covers the refusal, so it surfaces when the schema changes, not at import time.
- [`shared` grows past the gate] → it holds only copies of non-source definitions used by more than one source; today
  about 3 KB. If it ever nears the gate, the same split applies to it.
- [Pickled or repr'd class paths change (`troupe.core.config.models.Actor` becomes
  `troupe.core.config.generated.actor.Actor`)] → nothing pickles config models or records a class path; the event
  store records JSON.
