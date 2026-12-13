"""The check that what a docs page shows a command printing is what it printed: only ids and clock
times stand for the reader's own (every-cue-page design D4)."""

from user_docs_pages_shared import masked, shown_outputs, unprinted

PERFORMANCE = "3f2a9c1e-5b7d-4e8f-9a0b-1c2d3e4f5a6b"
OTHER = "99163e39-5ed8-4d16-9485-71e04d24f160"


def test_a_line_that_differs_only_in_its_ids_and_times_is_one_that_was_printed() -> None:
    shown = (
        f"performance {PERFORMANCE}: step 2/5 wait: waiting until 10:10; "
        "`troupe resume 3f2a9c1e` carries it on\n"
        "     2 2026-12-14T10:40:00.000Z tool_result: ok\n"
        "  checked 2026-12-13 03:21, then 10:05 UTC\n"
    )
    printed = (
        f"performance {OTHER}: step 2/5 wait: waiting until 2026-12-15 00:05; "
        "`troupe resume 99163e39` carries it on\n"
        "     2 2026-12-15T00:05:00+11:00 tool_result: ok\n"
        "  checked 23:59, then 00:01 UTC\n"
    )
    assert unprinted(shown, printed) == []


def test_a_line_that_differs_in_any_other_word_is_not_one_that_was_printed() -> None:
    printed = f"performance {OTHER}: step 2/5 wait: waiting until 10:10\n"
    for shown in (
        f"performance {PERFORMANCE}: step 3/5 wait: waiting until 10:10",
        f"performance {PERFORMANCE}: step 2/5 ask: waiting until 10:10",
        f"performance {PERFORMANCE}: step 2/5 wait: waiting since 10:10",
        f"performance {PERFORMANCE}: step 2/5 wait: waiting until 10:10 UTC",
        "performance 3f2a9c1e: step 2/5 wait: waiting until 10:10",
    ):
        assert unprinted(shown, printed) == [shown]


def test_masking_leaves_short_numbers_and_hashes_of_other_lengths_alone() -> None:
    line = "index 0000000..0ed437f 100644 PR #12 step 2/5 for 15m"
    assert masked(line) == line


def test_blank_lines_shown_need_no_match() -> None:
    assert unprinted("first\n\nsecond\n", "first\nsecond\n") == []


def test_each_text_block_belongs_to_the_last_command_before_it() -> None:
    page = (
        "```sh\nmkdir a\ncd a\n```\n\n```text\nmade\n```\n\n"
        "```yaml\nkey: value\n```\n\n```sh\ntroupe status\n```\n\nprose\n\n```text\nshown\n```\n"
    )
    assert shown_outputs(page) == [(1, "made\n"), (2, "shown\n")]


def test_shown_lines_out_of_their_printed_order_are_not_what_was_printed() -> None:
    assert unprinted("first\nsecond\n", "first\nbetween\nsecond\n") == []
    assert unprinted("second\nfirst\n", "first\nsecond\n") == ["first"]


def test_a_kept_id_must_be_the_one_printed() -> None:
    printed = f"performance {PERFORMANCE}: run {OTHER} succeeded\n"
    keep = {PERFORMANCE, PERFORMANCE[:8]}
    assert unprinted(printed, printed, keep) == []
    swapped = f"performance {OTHER}: run {PERFORMANCE} succeeded"
    assert unprinted(swapped, printed, keep) == [swapped]
