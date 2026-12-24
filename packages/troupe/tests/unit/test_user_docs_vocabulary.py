"""The user docs use troupe's vocabulary, with the glossary as its single source (spec: user-docs;
user-docs design D5).

Ported from the website's tests/unit/vocabulary.test.ts, which held these rules while the docs lived
there. The checks of the brand guide's §6 against the glossary stay with the website.
"""

import re
from dataclasses import dataclass
from pathlib import Path

import pytest

from userdocs import DOCS, pages

pytestmark = pytest.mark.docs  # reads docs/ (scripts/check-paths.toml)

GLOSSARY = "prompt-book/glossary.md"
HOUSE_PAGE = "the-company/the-house.md"
WHO_SEES_EMAILS = (
    "who can read the git repository the theatre is committed in, "
    "which decides who sees a person's emails"
)
REQUIRED_TERMS = (
    "stage",
    "rehearsal",
    "audition",
    "system",
    "cue",
    "approver",
    "tool",
    "waiting",
    "question",
    "escalation",
)

WORDS = re.compile(r"\b(projects?|repos?|repository|repositories)\b", re.IGNORECASE)
UNCONFIRMED = re.compile(r"\bTBC\b|isn['\u2019]t final", re.IGNORECASE)
NOT_BUILT = re.compile(r"\bnot (?:yet )?built\b|isn['\u2019]t (?:yet )?built", re.IGNORECASE)
# What troupe ruled out (#126 Q6): it defines no research steps, and runs none before an agent asks.
# Saying it defines none ("troupe defines no research steps") matches none of these.
RESEARCH_PROMISES = (
    re.compile(r"research steps (?:your|the|a|each) theatre defines", re.IGNORECASE),
    re.compile(r"\bruns (?:the |its |your )?research steps\b", re.IGNORECASE),
    re.compile(r"(?:troupe|theatre)['\u2019]s research steps", re.IGNORECASE),
    re.compile(r"\bdefines? (?:the |its |your )?research steps\b", re.IGNORECASE),
)
NEGATED = re.compile(r"(?:n['\u2019]t|\bnot|\bnever|\bno longer)\s+(?:\w+\s+)?$", re.IGNORECASE)
"""A negation just before a promise's match, as in "troupe doesn't define research steps" or
"never runs research steps": saying troupe defines or runs none, which the spec allows."""


def promises_research(text: str) -> bool:
    """Whether ``text`` promises research steps, rather than saying troupe defines or runs none."""
    return any(
        not NEGATED.search(text[: match.start()])
        for promise in RESEARCH_PROMISES
        for match in promise.finditer(text)
    )


@dataclass(frozen=True)
class Use:
    page: str  # its path under docs/
    text: str  # a fragment of the line, so an edit elsewhere in the page doesn't break the match
    reason: str  # why it isn't a theatre


# Every line in docs/ that says "project", "repo" or "repository", with why it isn't a theatre.
# Where it means a theatre, say "theatre" instead (brand guide §7).
USES = (
    Use(
        "stagecraft/build-a-flow.md",
        "| `repo` | text | No | The repository, as owner/name. Without it,",
        "the tools region, generated from wait-for's declaration: a repository on GitHub",
    ),
    Use(
        "stagecraft/build-a-flow.md",
        "| `repo` | text | Yes | The repository, as the source named it",
        "the tools region, generated from wait-for's declaration: a repository on GitHub",
    ),
    Use(
        "stagecraft/build-a-flow.md",
        "| `repo` | text | No | The repository, as owner/name. Leave it out",
        "the tools region, generated from wait-for's declaration: a repository on GitHub",
    ),
    Use(GLOSSARY, "A project directory with troupe config", "explains what a theatre is"),
    Use(
        "prompt-book/cli.md",
        "a wait-for's time limit, source, repository and credential",
        "a rehearsed wait-for's repository: a repository on GitHub, which a pull request is in",
    ),
    Use(
        "stagecraft/build-a-flow.md",
        "the endpoint troupe would ask, the repository (the step's `repo`, or",
        "a rehearsed wait-for's repository: a repository on GitHub, which a pull request is in",
    ),
    Use(
        "stagecraft/build-a-flow.md",
        "When the repository can't be named, or a source setting",
        "a rehearsed wait-for's repository: a repository on GitHub, which a pull request is in",
    ),
    Use(
        "stagecraft/build-a-flow.md",
        "repository: git@github.com:acme/app.git (origin remote)",
        "a rehearsal's line for a wait-for's repository on GitHub, which a pull request is in",
    ),
    Use(
        "stagecraft/sources.md",
        "and its repository as `owner/name`",
        "a repository on GitHub, which a pull request is in",
    ),
    Use(
        "stagecraft/build-a-flow.md",
        "and takes `repo` |",
        "wait-for's repo input: a repository on GitHub, which a pull request is in",
    ),
    Use(
        "stagecraft/build-a-flow.md",
        "| `repo` | No | The repository, as `owner/name`.",
        "wait-for's repo input: a repository on GitHub, which a pull request is in",
    ),
    Use(
        "stagecraft/build-a-flow.md",
        "its outputs: `pr`, `repo`, `transition`",
        "wait-for's repo output: a repository on GitHub, which a pull request is in",
    ),
    Use(
        "stagecraft/sources.md",
        "even for a public repository",
        "a repository on GitHub, which GitHub's API needs a token to read",
    ),
    Use(
        "programme/what-is-troupe.md",
        "the project directory troupe works in",
        "explains what a theatre is",
    ),
    Use(
        "programme/principles.md",
        "A theatre is your project directory.",
        "explains what a theatre is",
    ),
    Use(
        "opening-night/first-theatre.md",
        "Setting up troupe in a project directory.",
        "a theatre is made from a project directory",
    ),
    Use(
        "opening-night/first-theatre.md",
        "in an existing project directory, step by step",
        "a theatre is made from a project directory",
    ),
    Use(
        "opening-night/first-theatre.md",
        "A theatre is a project directory with troupe config",
        "explains what a theatre is",
    ),
    Use(
        "opening-night/first-theatre.md",
        "A fresh git repository",
        "a git repository, as git means it",
    ),
    Use(
        "opening-night/first-theatre.md",
        "it refuses outside a git repository",
        "a git repository, as git means it: where troupe init may make a theatre",
    ),
    Use(
        "opening-night/first-performance.md",
        "in a git repository you already have",
        "a git repository, as git means it: where troupe init may make a theatre",
    ),
    Use(
        "opening-night/first-performance.md",
        "Try it in a new git repository",
        "a git repository, as git means it: where troupe init may make a theatre",
    ),
    Use(
        "prompt-book/cli.md",
        "must be in a git repository",
        "a git repository, as git means it: where troupe init may make a theatre",
    ),
    Use(
        "stagecraft/walk-through-every-cue.md",
        "Start in a new git repository",
        "a git repository, as git means it: where troupe init may make a theatre",
    ),
    Use(
        "stagecraft/do-a-step-yourself.md",
        "Start in a new git repository",
        "a git repository, as git means it: where troupe init may make a theatre",
    ),
    Use(
        "stagecraft/loop-until-approved.md",
        "Start in a new git repository",
        "a git repository, as git means it: where troupe init may make a theatre",
    ),
    Use(
        "stagecraft/walk-through-every-cue.md",
        "repo: octo-org/my-app",
        "wait-for's repo input: a repository on GitHub, which a pull request is in",
    ),
    Use(
        "stagecraft/walk-through-every-cue.md",
        "**Name your repository** in the step's `repo`",
        "a repository on GitHub, which a pull request is in",
    ),
    Use("opening-night/install.md", "a clone of its repository", "troupe's own git repository"),
    Use(
        "prompt-book/events.md",
        "relative to the repository's top level",
        "a git repository's top level, which a theatre in a subdirectory isn't",
    ),
    Use(
        "prompt-book/events.md",
        "in the repository's shared state",
        "the refs, config and hooks a git repository's worktrees share",
    ),
    Use(
        "the-company/lineage.md",
        "with a repository's own setting",
        "a git repository's config, as git means it",
    ),
    Use(
        "the-company/theatres.md",
        "A theatre is a project directory with troupe config",
        "explains what a theatre is",
    ),
    Use(
        "prompt-book/error-codes.md",
        "| `performance.still-waiting` |",
        "a wait-for's repository on GitHub, which its pull request is in",
    ),
    Use(
        "prompt-book/error-codes.md",
        "| `source.no-remote` |",
        "the theatre's git repository and the GitHub repository a check names",
    ),
    Use(
        "prompt-book/error-codes.md",
        "| `vcs.not-a-repository` |",
        "a version control repository, which a theatre is made in",
    ),
    Use(
        "prompt-book/error-codes.md",
        "| `workspace.no-head` |",
        "the git repository that holds the theatre, which has no commit yet",
    ),
    Use(
        "prompt-book/notice-codes.md",
        "| `wait-for.no-such-pr` |",
        "a wait-for's repository on GitHub, which its pull request is in",
    ),
    Use(
        "prompt-book/notice-codes.md",
        "| `wait-for.not-checked` |",
        "a wait-for's repository on GitHub, which its pull request is in",
    ),
    Use(
        "prompt-book/config-schema.md",
        "Every email listed is visible to anyone who can read the repository.",
        WHO_SEES_EMAILS,
    ),
    Use(
        "stagecraft/configure-roles.md",
        "### Every email you list is visible to anyone who can read the repository",
        WHO_SEES_EMAILS,
    ),
    Use(
        "stagecraft/configure-roles.md",
        "is in your repository's files and history",
        WHO_SEES_EMAILS,
    ),
    Use(
        "stagecraft/configure-roles.md",
        "For a public repository, list a no-reply address",
        "a public git repository on a host, whose no-reply addresses keep an email private",
    ),
    Use(
        "stagecraft/configure-roles.md",
        "can edit the repository can edit `.troupe/people/`",
        "who can push to the git repository, which is why roles are claims, not access control",
    ),
    Use(
        "the-company/roles-and-actors.md",
        "edit the repository can edit the people list",
        "who can push to the git repository, which is why roles are claims, not access control",
    ),
    Use(
        "the-company/roles-and-actors.md",
        "every email listed is visible to anyone who can read the repository",
        WHO_SEES_EMAILS,
    ),
)


@dataclass(frozen=True)
class Found:
    page: str
    line: int
    text: str

    def __str__(self) -> str:
        return f"{self.page}:{self.line}: {self.text.strip()}"


def found(root: Path) -> list[Found]:
    """Every line in the pages under ``root`` that says one of the recorded words."""
    return [line for line in _lines(root) if WORDS.search(line.text)]


def unrecorded(root: Path, uses: tuple[Use, ...]) -> list[str]:
    return [
        str(line)
        for line in found(root)
        if not any(use.page == line.page and use.text in line.text for use in uses)
    ]


def stale(root: Path, uses: tuple[Use, ...]) -> list[str]:
    lines = found(root)
    return [
        f'{use.page}: "{use.text}"'
        for use in uses
        if not any(use.page == line.page and use.text in line.text for line in lines)
    ]


def glossary_rows(text: str) -> list[tuple[str, str]]:
    """The glossary table's rows, as they're written: the term cell and the meaning cell."""
    rows = [line for line in text.splitlines() if line.startswith("|")]
    cells = [[cell.strip() for cell in row.strip("|").split("|")] for row in rows[2:]]
    return [(term, meaning) for term, meaning in cells]


def glossary_problems(text: str) -> list[str]:
    rows = glossary_rows(text)
    terms = [term for term, _ in rows]
    problems = [
        f"the term {term!r} is in code font: write it plainly, and name any literal value in its "
        "meaning"
        for term in terms
        if "`" in term
    ]
    # One row per term, compared as a reader sees it: case and extra spaces don't make a new term.
    rows_of: dict[str, list[str]] = {}
    for term in terms:
        rows_of.setdefault(" ".join(term.split()).casefold(), []).append(term)
    problems += [
        f"the glossary has {len(written)} rows for {written[0]}: keep one"
        for written in rows_of.values()
        if len(written) > 1
    ]
    problems += [
        f"the glossary has no row for {term}" for term in REQUIRED_TERMS if term not in terms
    ]
    meanings = dict(rows)
    meaning = meanings.get("cue", "")
    if "cue" in terms and not re.search("provisional", meaning, re.IGNORECASE):
        problems.append("the glossary's cue row doesn't say the name is provisional")
    if "cue" in terms and "carry on" not in meaning:
        problems.append("the glossary's cue row doesn't say it lets a waiting performance carry on")
    question = meanings.get("question", "")
    if "question" in terms and not all(word in question for word in ("cue", "role", "brief")):
        problems.append(
            "the glossary's question row doesn't say it's a cue addressed to a role, carrying a "
            "brief"
        )
    escalation = meanings.get("escalation", "")
    if "escalation" in terms and "mid-step" not in escalation:
        problems.append("the glossary's escalation row doesn't say it's an agent asking mid-step")
    if promises_research(escalation):
        problems.append(
            "the glossary's escalation row says troupe defines research steps: it doesn't"
        )
    if NOT_BUILT.search(escalation):
        problems.append(
            "the glossary's escalation row says escalation isn't built: an agent asks mid-step "
            "with ask"
        )
    return problems


def research_promises(root: Path) -> list[str]:
    """Every line in the pages under ``root`` that promises research steps troupe or a theatre
    defines (spec: user-docs, "No page promises research steps troupe doesn't define")."""

    lines = _lines(root)
    found = []
    for index, line in enumerate(lines):
        after = lines[index + 1] if index + 1 < len(lines) else None
        # The pages wrap, so a promise can start on this line and end on the next: named here.
        spans = (
            after is not None
            and after.page == line.page
            and not promises_research(after.text)
            and promises_research(f"{line.text} {after.text.strip()}")
        )
        if promises_research(line.text) or spans:
            found.append(line)
    return [str(line) for line in found]


def _lines(root: Path) -> list[Found]:
    """Every line of every page under ``root``, numbered from 1."""
    lines = []
    for path in pages(root):
        page = path.relative_to(root).as_posix()
        for number, text in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            lines.append(Found(page, number, text))
    return lines


def write(root: Path, page: str, text: str) -> None:
    path = root / page
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


GLOSSARY_TABLE = """\
| Term | Meaning |
|---|---|
| theatre | A project directory with troupe config |
| system | troupe acting by itself, recorded as an actor of kind `system` |
| stage | Where an actor runs |
| rehearsal | A dry run of a performance |
| audition | What troupe init --audition writes: a working example actor |
| cue | What lets a waiting performance carry on. The name is provisional |
| approver | Whoever chooses an approval step's exit |
| tool | Something a flow's step runs instead of an actor, such as wait |
| waiting | A performance stopped until its question is answered, or its paused step resumed |
| question | A cue addressed to a role, carrying a brief |
| escalation | An agent asking a question mid-step |
"""


# The docs as they are.


def test_the_scan_reads_every_page_including_the_glossary() -> None:
    scanned = [path.relative_to(DOCS).as_posix() for path in pages()]
    assert GLOSSARY in scanned
    assert HOUSE_PAGE in scanned


def test_every_project_or_repo_in_the_docs_is_recorded_with_a_reason() -> None:
    assert unrecorded(DOCS, USES) == [], (
        'Where "project" or "repo" means a theatre, say "theatre", or "project directory" when '
        "explaining one (brand guide §7). Otherwise add the line to USES in "
        "packages/troupe/tests/unit/test_user_docs_vocabulary.py, with why it isn't a theatre."
    )


def test_every_recorded_use_is_still_in_the_docs() -> None:
    assert stale(DOCS, USES) == [], "Remove the stale entries from USES."


def test_the_glossary_has_plain_terms_and_the_terms_it_must() -> None:
    assert glossary_problems((DOCS / GLOSSARY).read_text(encoding="utf-8")) == []


EVERY_CUE_LINK = "(../stagecraft/walk-through-every-cue.md)"


def unlinked_to_every_cue(text: str) -> list[str]:
    """The terms among cue, question and waiting whose meaning doesn't link to the page that walks
    one flow through every cue (spec: user-docs, "The glossary links the every-cue page")."""
    meanings = dict(glossary_rows(text))
    return [
        term
        for term in ("cue", "question", "waiting")
        if EVERY_CUE_LINK not in meanings.get(term, "")
    ]


def test_the_glossarys_cue_question_and_waiting_link_to_the_every_cue_page() -> None:
    assert unlinked_to_every_cue((DOCS / GLOSSARY).read_text(encoding="utf-8")) == []


def test_a_glossary_meaning_without_the_every_cue_link_is_named() -> None:
    text = (DOCS / GLOSSARY).read_text(encoding="utf-8")
    (row,) = [line for line in text.splitlines() if line.startswith("| waiting |")]
    unlinked = row.replace(f"[Walk a flow through every cue]{EVERY_CUE_LINK}", "the every-cue page")
    assert unlinked_to_every_cue(text.replace(row, unlinked)) == ["waiting"]


def test_neither_the_glossary_nor_the_house_page_calls_the_house_unconfirmed() -> None:
    lines = [
        f"{page}:{number}: {text.strip()}"
        for page in (GLOSSARY, HOUSE_PAGE)
        for number, text in enumerate((DOCS / page).read_text(encoding="utf-8").splitlines(), 1)
        if UNCONFIRMED.search(text)
    ]
    assert lines == []


def test_no_page_promises_research_steps_troupe_doesnt_define() -> None:
    assert research_promises(DOCS) == [], (
        "troupe defines no research steps (#126 Q6): say an agent's instructions can tell it to "
        "research before it asks, as the escalation page does."
    )


# Each rule fails when it should.


@pytest.mark.parametrize(
    "line",
    [
        "Before an agent asks anyone, it runs the research steps your theatre defines.",
        "The agent runs research steps first.",
        "It follows the theatre's research steps.",
        "Your theatre defines research steps for each role.",
    ],
)
def test_a_line_promising_research_steps_is_named(tmp_path: Path, line: str) -> None:
    write(tmp_path, "programme/principles.md", f"Intro.\n{line}\n")
    assert research_promises(tmp_path) == [f"programme/principles.md:2: {line}"]


@pytest.mark.parametrize(
    "line",
    [
        "troupe defines no research steps. An agent's instructions can tell it to research.",
        "The agent does the research first, then brings a brief.",
        "troupe doesn't define research steps.",
        "troupe never runs research steps before an agent asks.",
        "A theatre does not define research steps.",
    ],
)
def test_a_line_saying_troupe_defines_none_passes(tmp_path: Path, line: str) -> None:
    write(tmp_path, "the-company/escalation.md", f"{line}\n")
    assert research_promises(tmp_path) == []


def test_a_promise_wrapped_across_two_lines_is_named_at_its_first(tmp_path: Path) -> None:
    write(
        tmp_path, "programme/principles.md", "Before asking, it runs the research\nsteps first.\n"
    )
    assert research_promises(tmp_path) == [
        "programme/principles.md:1: Before asking, it runs the research"
    ]


def test_an_escalation_called_not_yet_built_is_named() -> None:
    table = GLOSSARY_TABLE.replace(
        "An agent asking a question mid-step", "An agent asking a question mid-step. Not yet built"
    )
    assert glossary_problems(table) == [
        "the glossary's escalation row says escalation isn't built: an agent asks mid-step with ask"
    ]


def test_an_escalation_called_unbuilt_is_named() -> None:
    table = GLOSSARY_TABLE.replace(
        "An agent asking a question mid-step", "An agent asking a question mid-step. Not built yet"
    )
    assert glossary_problems(table) == [
        "the glossary's escalation row says escalation isn't built: an agent asks mid-step with ask"
    ]


def test_a_new_project_is_named_with_its_page_and_line(tmp_path: Path) -> None:
    write(
        tmp_path, "the-company/theatres.md", "---\ntitle: T\n---\n\nRun troupe in your project.\n"
    )
    assert unrecorded(tmp_path, ()) == ["the-company/theatres.md:5: Run troupe in your project."]


def test_repo_for_a_theatre_is_named_with_its_page_and_line(tmp_path: Path) -> None:
    write(tmp_path, "opening-night/first-theatre.md", "Set up troupe in an existing repo.\n")
    assert unrecorded(tmp_path, ()) == [
        "opening-night/first-theatre.md:1: Set up troupe in an existing repo."
    ]


def test_a_recorded_use_that_was_edited_away_is_stale(tmp_path: Path) -> None:
    write(tmp_path, "the-company/theatres.md", "A theatre is where troupe works.\n")
    use = Use("the-company/theatres.md", "A theatre is your project directory", "explains it")
    assert stale(tmp_path, (use,)) == [
        'the-company/theatres.md: "A theatre is your project directory"'
    ]


def test_a_recorded_use_on_another_page_doesnt_cover_this_one(tmp_path: Path) -> None:
    write(tmp_path, "a.md", "your project directory\n")
    use = Use("b.md", "your project directory", "explains it")
    assert unrecorded(tmp_path, (use,)) == ["a.md:1: your project directory"]


def test_a_term_in_code_font_is_named(tmp_path: Path) -> None:
    # The website's system row before the owner's fix (#123, 2026-10-19).
    table = GLOSSARY_TABLE.replace(
        "| system | troupe acting by itself, recorded as an actor of kind `system` |",
        "| `system` | troupe acting by itself, recorded as an actor |",
    )
    assert glossary_problems(table) == [
        "the term '`system`' is in code font: write it plainly, and name any literal value in its "
        "meaning",
        "the glossary has no row for system",
    ]


def test_a_missing_term_is_named() -> None:
    table = GLOSSARY_TABLE.replace("| rehearsal | A dry run of a performance |\n", "")
    assert glossary_problems(table) == ["the glossary has no row for rehearsal"]


def test_a_glossary_with_no_approver_row_is_named() -> None:
    table = GLOSSARY_TABLE.replace("| approver | Whoever chooses an approval step's exit |\n", "")
    assert glossary_problems(table) == ["the glossary has no row for approver"]


def test_a_glossary_with_no_waiting_row_is_named() -> None:
    table = GLOSSARY_TABLE.replace(
        "| waiting | A performance stopped until its question is answered, or its paused step "
        "resumed |\n",
        "",
    )
    assert glossary_problems(table) == ["the glossary has no row for waiting"]


def test_a_glossary_with_no_audition_row_is_named() -> None:
    table = GLOSSARY_TABLE.replace(
        "| audition | What troupe init --audition writes: a working example actor |\n", ""
    )
    assert glossary_problems(table) == ["the glossary has no row for audition"]


AUDITION_AGAIN = "| audition | A working example actor that troupe init --audition defines |\n"


def test_a_term_with_two_rows_is_named_once_with_its_count() -> None:
    # #264: two pull requests each added an audition row, at different places in the table.
    assert glossary_problems(GLOSSARY_TABLE + AUDITION_AGAIN) == [
        "the glossary has 2 rows for audition: keep one"
    ]


def test_a_term_with_three_rows_is_named_once_with_its_count() -> None:
    assert glossary_problems(GLOSSARY_TABLE + AUDITION_AGAIN + AUDITION_AGAIN) == [
        "the glossary has 3 rows for audition: keep one"
    ]


def test_terms_that_differ_only_in_case_or_spacing_are_duplicates() -> None:
    table = (
        GLOSSARY_TABLE
        + "| the house | The long-lived local process |\n"
        + "| The  House | The process that runs troupe |\n"
    )
    assert glossary_problems(table) == ["the glossary has 2 rows for the house: keep one"]


def test_a_cue_that_isnt_marked_provisional_is_named() -> None:
    table = GLOSSARY_TABLE.replace(". The name is provisional", "")
    assert glossary_problems(table) == [
        "the glossary's cue row doesn't say the name is provisional"
    ]


def test_a_glossary_with_no_question_row_is_named() -> None:
    table = GLOSSARY_TABLE.replace(
        "| question | A cue addressed to a role, carrying a brief |\n", ""
    )
    assert glossary_problems(table) == ["the glossary has no row for question"]


def test_a_question_that_isnt_a_cue_to_a_role_with_a_brief_is_named() -> None:
    table = GLOSSARY_TABLE.replace(
        "A cue addressed to a role, carrying a brief", "Something a person is asked"
    )
    assert glossary_problems(table) == [
        "the glossary's question row doesn't say it's a cue addressed to a role, carrying a brief"
    ]


def test_a_cue_that_doesnt_let_a_performance_carry_on_is_named() -> None:
    table = GLOSSARY_TABLE.replace("What lets a waiting performance carry on", "An open request")
    assert glossary_problems(table) == [
        "the glossary's cue row doesn't say it lets a waiting performance carry on"
    ]


def test_an_escalation_with_research_steps_is_named() -> None:
    table = GLOSSARY_TABLE.replace(
        "An agent asking a question mid-step",
        "An agent asking a question mid-step, after the research steps your theatre defines",
    )
    assert glossary_problems(table) == [
        "the glossary's escalation row says troupe defines research steps: it doesn't"
    ]


def test_an_escalation_saying_troupe_defines_no_research_steps_passes() -> None:
    table = GLOSSARY_TABLE.replace(
        "An agent asking a question mid-step",
        "An agent asking a question mid-step. troupe defines no research steps",
    )
    assert glossary_problems(table) == []


def test_the_sample_glossary_passes() -> None:
    assert glossary_problems(GLOSSARY_TABLE) == []
