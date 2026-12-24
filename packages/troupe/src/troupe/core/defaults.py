"""Default values for troupe's limits, in one named place (design D6).

Every timeout, size or other limit troupe uses has its default here. Callers can override each one;
the ``settings`` capability will later let configuration override them too, bounded by policy.
"""

from pathlib import Path
from typing import Literal

from troupe.platform.files import temporary_directory
from troupe.platform.processes import EnvironmentPolicy

LOCK_TIMEOUT_SECONDS = 30.0
"""How long to wait for another process's lock before giving up."""

LOCK_ANNOUNCE_AFTER_SECONDS = 1.0
"""How long a lock wait lasts before troupe says what it is waiting for."""

REPLACE_TIMEOUT_SECONDS = 10.0
"""How long to keep retrying a file replacement that another program is blocking (Windows)."""

REPLACE_ANNOUNCE_AFTER_SECONDS = 1.0
"""How long a blocked replacement lasts before troupe says which file it is waiting for."""

# Actor runners (spec: actor-runners; runner-contract design D8). contributing/runners.md lists
# them.

RUNNER_START_TIMEOUT_SECONDS = 30.0
"""How long a runner has to start and answer the handshake."""

RUN_TIMEOUT_SECONDS = 3600.0
"""How long a run may go on before it is cancelled as timed out."""

RUNNER_CANCEL_GRACE_SECONDS = 10.0
"""How long a runner has to exit after run/cancel or shutdown before its process tree is killed."""

RUNNER_CANCEL_GRACE_FLOOR_SECONDS = 10.0
"""The shortest cancel grace a person may set (run-limits design D6): each runner sizes its own stop
of its engine to finish inside the default grace, so a shorter one could kill a runner mid-stop.
Only a longer grace is offered."""

RUN_SILENCE_ANNOUNCE_SECONDS = 30.0
"""How long a run may go without an event before troupe says it has been silent."""

RUNNER_MAX_MESSAGE_BYTES = 64 * 1024 * 1024
"""The longest single protocol message (one line) troupe accepts from a runner."""

RUN_EVENT_MAX_BYTES = 64 * 1024
"""The largest run event kept inline; a larger one is stored as an artifact and referenced."""

RUN_SCRATCH_ROOT: str | None = None
"""Where each run's scratch directory is made (spec: effects, "Every run gets scratch space outside
its declaration"; declared-effects design D6). None: the platform's temporary directory. It must
be outside the theatre."""

RUN_SCRATCH_PREFIX = "troupe-scratch-"
"""How a run's scratch directory's name starts, so a person can tell what made it."""
RUN_STATE_PREFIX = "troupe-state-"
"""How a run's state directory's name starts: where a runner offered pausing tools writes its
conversation (runner-resume design D7)."""


def run_scratch_root() -> Path:
    """The directory scratch directories are made in: RUN_SCRATCH_ROOT, or the platform's
    temporary directory."""
    return Path(RUN_SCRATCH_ROOT) if RUN_SCRATCH_ROOT is not None else temporary_directory()


RUN_TRANSCRIPT_MAX_BYTES = 1024 * 1024 * 1024
"""The largest transcript a run may produce before it is cancelled."""

RUNNER_STDERR_MAX_BYTES = 1024 * 1024
"""How much of a runner's standard error is kept: the first and last halves of this, at most."""

RUNNER_FAIL_FAST_ON_AUTH_RETRY = True
"""Whether a retry because authentication failed cancels the run at once."""

RUNNER_WARM_UP_TIMEOUT_SECONDS = 120.0
"""How long warming a runner's engine outside any run may take before it's stopped
(troupe.core.runners.warm_up). The mistralrs runner's takes 15-20 s the first time on a Mac, and a
warm-up cut off keeps what it did, so a run picks up where it stopped."""

RUNNER_WARM_UP_OUTPUT_MAX_BYTES = 1024 * 1024
"""The most a runner's warm-up may write to its standard output and error together."""

RUNNER_ENVIRONMENT = EnvironmentPolicy(names=frozenset({"COVERAGE_PROCESS_CONFIG"}))
"""What a runner receives from troupe's environment: only coverage.py's subprocess setting,
COVERAGE_PROCESS_CONFIG, so a test run under coverage measures runner code. It holds coverage
settings, never a secret, and is set only under coverage (owner, 2026-11-18; quality-gates design
D1). Beyond it, a runner gets only the variables its caller names, plus the platform minimum
(design D6)."""

# Identity (spec: identity; event-store design D9). contributing/event-store.md lists it.

IDENTITY_CHAIN: tuple[str, ...] = ("env", "vcs", "os-login")
"""The identity sources asked, in order, for who is acting (#9, agreed 2026-10-12): the TROUPE_ACTOR
override, then the identity the VCS is configured with (git's user.email), then the OS login."""

# The event store (spec: event-store; event-store design D10; watch-event-segments design D5).
# contributing/event-store.md lists them.

SUBSCRIBE_POLL_SECONDS = 1.0
"""How often a subscription looks for events another process recorded, when the store can't be
told of them as they're recorded (it then says so with events.subscription-polling)."""

SUBSCRIBE_CHECK_SECONDS = 30.0
"""How often a store with subscribers looks for other processes' events itself, to catch a file
system that accepts watches but doesn't deliver them (watch-event-segments design D5)."""

ORDER_ID_RESERVE = 1024
"""How far ahead of the order a text store raises its record of the highest notification id
issued on a branch: one write per this many ids, rather than one per batch. A rebuilt order starts
after the record, so a rebuild can leave a gap of up to this many ids (follower-position-epoch
design D3)."""

SUBSCRIBE_STOP_TIMEOUT_SECONDS = 5.0
"""How long stopping a subscription waits for its thread to end before failing with
events.subscription-not-stopped (stopped-event-store design D3). The thread needs milliseconds."""

# Policy (spec: policy; perform-status-logs design D6). contributing/runs.md lists it.

ALLOW_UNENFORCED_LOCAL_STAGE = False
"""Whether a stage that can't enforce an actor's declared effects may run it anyway (decision #3,
option C). Off by default: the local stage then refuses every actor."""

COMPACTION: Literal["actors", "all", "none"] = "actors"
"""Which actors' runs may compact when their engine's context fills (compaction-opt-in design D2):
actors, each actor's onContextFull deciding, with fail when it's absent. all turns it on for every
actor that doesn't say fail, and none refuses an actor that asks for it."""

ALLOW_MARK_MERGES_RESOLVED = True
"""Whether troupe may mark a config file it rewrote from a conflicted merge resolved in git's index,
when the setting mark_merges_resolved asks it to (mark-config-resolved design D2). On by default:
policy can only forbid it."""

# Settings (spec: settings; mark-config-resolved design D1). contributing/config.md lists them.

MARK_MERGES_RESOLVED = False
"""Whether a config file troupe rewrites from a conflicted merge of its own versions is also marked
resolved in git's index, as git add would, so the person only commits the merge (#156)."""

# Stages (spec: stages; perform-status-logs design D5). Interim: config chooses an actor's stage.

STAGE = "local"
"""The stage an actor runs on until config says otherwise."""

# Run workspaces (spec: run-workspaces; worktree-stage design D9). contributing/runs.md lists them.

WORKSPACE = "worktree"
"""Where a run works when its actor's config doesn't say: its own git worktree at HEAD (owner,
2026-10-23). An actor sets workspace: theatre to run in place."""

WORKTREES_DIR = "worktrees"
"""The directory, under the theatre's .troupe/local/, that holds each run's worktree by run id."""

WORKSPACE_ANNOUNCE_AFTER_SECONDS = 2.0
"""How long making, filling, capturing or removing a run's worktree runs before troupe says it is
still at it (workspace.waiting)."""

UNCOMMITTED_NOTICE_PATHS = 20
"""How many of the paths that differ from HEAD workspace.uncommitted-unseen names."""

# Where a theatre's runs are kept (perform-status-logs design D4). Interim: config names them.

VCS = "git"
"""The version-control adapter a theatre is read and recorded with."""

EVENT_STORE = "text"
"""The event store a theatre's events are kept in."""

ARTIFACT_STORE = "local"
"""The artifact store a theatre's transcripts and large payloads are kept in."""

# Reading runs back (spec: runs; perform-status-logs design D13; watch-event-segments design D6).
# contributing/runs.md lists them.

STATUS_RUNS_LIMIT = 20
"""How many performances status lists, newest first, every run of each, when the request doesn't
say."""

LOGS_LEASE_CHECK_SECONDS = 1.0
"""How often logs --follow checks that the run it follows is still running, so a perform that dies
without recording an end is noticed though it wrote nothing. One check is one try of a lock. New
events wake following through the store's subscription, never a timer (watch-event-segments D6)."""

# Runtimes (spec: runtimes; runtimes design D2, D6). contributing/config.md lists them.

RUNTIMES: dict[str, dict[str, object]] = {
    "openai": {
        "endpoint": "https://api.openai.com/v1",
        "credential": {"env": "OPENAI_API_KEY"},
    },
    # Claude's own Messages API: the anthropic runner adds /v1/messages to it (anthropic-runner
    # design D3). A local engine serving the same API is a runtime the person defines.
    "anthropic": {
        "endpoint": "https://api.anthropic.com",
        "credential": {"env": "ANTHROPIC_API_KEY"},
        "engine": "claude",
    },
    # The engine names what serves the endpoint (local-engine-context design D1): the built-in
    # anthropic runtime is Claude's API, and the built-in ollama runtime is Ollama.
    "ollama": {"endpoint": "http://127.0.0.1:11434", "engine": "ollama"},
    # In-process: the mistralrs runner loads its model, a GGUF file, in its own process, so the
    # runtime has no endpoint (in-process-runner design D5).
    "mistralrs": {},
}
"""troupe's built-in runtimes, each as a runtime file would hold it. None names a model, since a
built-in model would go stale. The theatre's config overrides them field by field, and the
person's environment overrides both."""

IN_PROCESS_RUNTIMES: frozenset[str] = frozenset({"mistralrs"})
"""The built-in runtimes whose runner loads the model in its own process: they have no endpoint,
and config and the environment can't give them one (spec: runtimes, "An in-process runtime takes
no endpoint"; in-process-runner design D5). Only a built-in can be in-process."""

CREDENTIAL_MIN_BYTES = 8
"""The shortest credential a run may send. troupe masks the value in everything it keeps from a
run, and a shorter one would match ordinary text."""

RUNNER_ENV_MIN_BYTES = 8
"""The shortest value a variable an actor passes through may have (env-passthrough design D6, D8).
troupe masks each passed value in everything it keeps from a run, as it masks the credential, and
a shorter one would match ordinary text. The same floor as CREDENTIAL_MIN_BYTES, for the same
reason."""

ALLOW_UNMASKED_RUNNER_ENV = True
"""Whether an actor's or the theatre's pass-through list may name a variable with ``mask: false``,
passing its value unmasked (owner decision on #754, env-passthrough design D7, D8). On by default:
policy can only forbid it."""

STEP_VISITS = 10
"""How many times each step of a flow may run in one performance, its visit limit, when
TROUPE_SETTING_STEP_VISITS doesn't say; a step's ``visits`` may only lower it (spec: step-visits,
"Every step has a visit limit"; step-loops design D1)."""

RUNNER_ENV_MAX_NAMES = 64
"""The most variables one pass-through list may name: the actor and theatre schemas' ``env``
maxItems (a test checks they agree)."""

# Signal sources (spec: sources, source-protocol; signal-sources design D7, D8).
# contributing/config.md lists them.

SOURCES: dict[str, dict[str, object]] = {
    "github": {
        "endpoint": "https://api.github.com",
        "credential": {"env": "GITHUB_TOKEN", "login": "gh"},
    },
}
"""troupe's built-in signal sources, each as a source file would hold it. The theatre's config
overrides them field by field, and the person's environment overrides both
(TROUPE_SOURCE_<NAME>_...)."""

SOURCE_START_TIMEOUT_SECONDS = 30.0
"""How long a source has to answer initialize once it's started."""

SOURCE_CHECK_TIMEOUT_SECONDS = 60.0
"""How long a source has to answer one source/check, which may make several requests to its
host."""

SOURCE_SHUTDOWN_TIMEOUT_SECONDS = 10.0
"""How long a source has to answer shutdown and exit before troupe stops it."""

SOURCE_MAX_MESSAGE_BYTES = 1024 * 1024
"""The longest line troupe reads from a source. A check's answer is a few hundred bytes."""

SOURCE_GH_TIMEOUT_SECONDS = 10.0
"""How long gh auth token has to print a source's credential."""

# Reading hand edits back (spec: config-hand-edits; hand-edit-sweep design D4).
# contributing/config.md lists them.

CONFIG_READ_ATTEMPTS = 3
"""How many times the sweep reads a config file that changes while it's read, before refusing it
with config.file-changing."""

CONFIG_READ_RETRY_SECONDS = 0.05
"""How long the sweep waits before reading a changing config file again."""
