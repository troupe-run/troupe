"""The files a step's brief names, read from its diff's headers, including paths git quotes
(spec: flows, "A step is told the performance's direction, its own, and the step before")."""

from troupe.core.runs.briefs import changed_files, diff_counts


def test_a_plain_path_is_read_as_it_is_even_with_spaces() -> None:
    diff = b"diff --git a/src/a b.txt b/src/a b.txt\nindex 1..2\n"
    assert changed_files(diff) == ("src/a b.txt",)


def test_a_path_git_quotes_is_unquoted_and_decoded() -> None:
    diff = (
        b'diff --git "a/caf\\303\\251.txt" "b/caf\\303\\251.txt"\n'
        b'diff --git a/x "b/tab\\there\\"q\\""\n'
    )
    assert changed_files(diff) == ("café.txt", 'tab\there"q"')


def test_no_diff_changes_nothing() -> None:
    assert changed_files(None) == ()
    assert changed_files(b"") == ()


def test_a_diff_counts_its_added_modified_and_deleted_files() -> None:
    diff = (
        b"diff --git a/new.txt b/new.txt\nnew file mode 100644\nindex 0..1\n"
        b"diff --git a/old.txt b/old.txt\ndeleted file mode 100644\nindex 1..0\n"
        b"diff --git a/kept.txt b/kept.txt\nindex 1..2 100644\n"
        b'diff --git "a/caf\\303\\251.txt" "b/caf\\303\\251.txt"\nindex 1..2 100644\n'
    )
    assert diff_counts(diff) == (1, 2, 1)
    assert diff_counts(b"") == (0, 0, 0)


def test_a_plain_path_holding_space_b_slash_is_read_whole() -> None:
    # GitHub's review of 6d9cef17: git doesn't quote a path for its spaces, and the header
    # repeats it after " b/", so the name is read by length, not at the first " b/".
    diff = b"diff --git a/sub b/x.txt b/sub b/x.txt\nindex 1..2 100644\n"
    assert changed_files(diff) == ("sub b/x.txt",)
    assert diff_counts(diff) == (0, 1, 0)


def test_a_type_change_counts_as_one_modified_file() -> None:
    # #553 deep review pass 8, N8-1: git writes a symlink becoming a file (or the reverse) as two
    # blocks under one header; --name-status calls it T, which troupe counts as modified. A file
    # becoming a directory names two paths, so it stays a deletion and an addition.
    diff = (
        b"diff --git a/w b/w\ndeleted file mode 120000\nindex 1..0\n"
        b"diff --git a/w/a b/w/a\nnew file mode 100644\nindex 0..1\n"
        b"diff --git a/x b/x\ndeleted file mode 120000\nindex 1..0\n"
        b"diff --git a/x b/x\nnew file mode 100644\nindex 0..1\n"
        b"diff --git a/y b/y\nindex 1..2 100644\n"
        b"diff --git a/z b/z\ndeleted file mode 100644\nindex 1..0\n"
        b"diff --git a/z b/z\nnew file mode 120000\nindex 0..1\n"
    )
    assert diff_counts(diff) == (1, 3, 1)
    assert changed_files(diff) == ("w", "w/a", "x", "y", "z")
