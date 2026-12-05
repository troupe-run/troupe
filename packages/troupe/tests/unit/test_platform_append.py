"""Durable appends (platform/files.py append_bytes; event-store design D4)."""

import errno
import sys
import tempfile
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from append_faults import fail_appends
from troupe.platform.files import append_bytes, cut_torn_line


def test_appending_creates_the_file_and_returns_its_size_before(tmp_path: Path) -> None:
    target = tmp_path / "segment.jsonl"
    assert append_bytes(target, b"one\n") == 0
    assert append_bytes(target, b"two\n") == 4
    assert target.read_bytes() == b"one\ntwo\n"


@given(st.lists(st.binary(max_size=200), max_size=10))
def test_appends_are_kept_byte_for_byte_with_line_feeds_untranslated(chunks: list[bytes]) -> None:
    with tempfile.TemporaryDirectory() as directory:
        target = Path(directory) / "segment.jsonl"
        for chunk in [b"a\nb\r\nc\n", *chunks]:
            append_bytes(target, chunk)
        assert target.read_bytes() == b"a\nb\r\nc\n" + b"".join(chunks)


# Requirement: A failed append leaves the file as it was (troupe-run/troupe#588)


def test_an_append_that_fails_part_way_leaves_the_file_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "segment.jsonl"
    append_bytes(target, b"one\n")
    failing = fail_appends(monkeypatch, keep=3)
    with pytest.raises(OSError, match="space") as caught:
        append_bytes(target, b"two\nthree\n")
    assert failing.fired
    assert caught.value.errno == errno.ENOSPC
    assert target.read_bytes() == b"one\n"
    append_bytes(target, b"two\n")
    assert target.read_bytes() == b"one\ntwo\n"


@pytest.mark.parametrize("keep", [0, 2])
def test_a_failed_first_append_leaves_no_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, keep: int
) -> None:
    target = tmp_path / "segment.jsonl"
    failing = fail_appends(monkeypatch, keep=keep)
    with pytest.raises(OSError, match="space"):
        append_bytes(target, b"one\n")
    assert failing.fired
    assert not target.exists()


def test_an_append_whose_sync_fails_leaves_the_file_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "segment.jsonl"
    append_bytes(target, b"one\n")
    failing = fail_appends(monkeypatch, fail_fsync=True, only=target)
    with pytest.raises(OSError, match="space"):
        append_bytes(target, b"two\n")
    assert failing.fired
    assert target.read_bytes() == b"one\n"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no directory fsync")
def test_a_failed_first_append_whose_directory_sync_fails_leaves_no_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "segment.jsonl"
    failing = fail_appends(monkeypatch, fail_fsync=True, only=tmp_path)
    with pytest.raises(OSError, match="space"):
        append_bytes(target, b"one\n")
    assert failing.fired
    assert not target.exists()


def test_an_append_interrupted_before_it_reads_the_size_leaves_the_file_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "segment.jsonl"
    append_bytes(target, b"one\n")
    failing = fail_appends(monkeypatch, interrupt_fstat=True, only=target)
    with pytest.raises(KeyboardInterrupt):
        append_bytes(target, b"two\n")
    assert failing.fired
    assert target.read_bytes() == b"one\n"


def test_a_rollback_that_fails_raises_the_original_failure_with_a_note_naming_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "segment.jsonl"
    append_bytes(target, b"one\n")
    fail_appends(monkeypatch, keep=3, fail_rollback=True)
    with pytest.raises(OSError, match="space") as caught:
        append_bytes(target, b"two\n")
    assert caught.value.errno == errno.ENOSPC
    [note] = caught.value.__notes__
    assert str(target) in note
    assert "truncating refused by the test" in note
    assert target.read_bytes() == b"one\ntwo"  # left as the failure left it


def test_a_failed_first_append_whose_file_cant_be_removed_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "segment.jsonl"
    fail_appends(monkeypatch, keep=2, fail_rollback=True)
    with pytest.raises(OSError, match="space") as caught:
        append_bytes(target, b"one\n")
    [note] = caught.value.__notes__
    assert "removing refused by the test" in note
    assert target.read_bytes() == b"on"


@given(
    st.lists(st.binary(max_size=60).map(lambda b: b.replace(b"\n", b"") + b"\n"), max_size=5),
    st.binary(max_size=9000).map(lambda b: b.replace(b"\n", b"")),
)
def test_cutting_a_torn_line_keeps_every_whole_line_and_nothing_after(
    whole: list[bytes], torn: bytes
) -> None:
    with tempfile.TemporaryDirectory() as directory:
        target = Path(directory) / "record.jsonl"
        target.write_bytes(b"".join(whole) + torn)
        cut_torn_line(target)
        assert target.read_bytes() == b"".join(whole)


def test_cutting_a_torn_line_of_a_missing_file_creates_nothing(tmp_path: Path) -> None:
    cut_torn_line(tmp_path / "record.jsonl")
    assert not (tmp_path / "record.jsonl").exists()
