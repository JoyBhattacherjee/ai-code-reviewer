from app.services.diff_parser import parse_unified_diff, render_diff_for_prompt, visible_new_lines
from tests.conftest import SAMPLE_DIFF


def test_parses_files_hunks_and_line_numbers():
    files = parse_unified_diff(SAMPLE_DIFF)
    assert [f.path for f in files] == ["app/auth.py", "README.md"]
    auth, readme = files
    assert (auth.status, auth.additions, auth.deletions) == ("modified", 2, 0)
    added = [ln for ln in auth.hunks[0].lines if ln.type == "add"]
    assert [ln.new_no for ln in added] == [11, 12]
    assert readme.status == "added" and readme.additions == 2
    assert visible_new_lines(auth) == set(range(10, 17))


def test_rename_and_delete_and_dash_content():
    diff = "\n".join(
        [
            "diff --git a/old.py b/new.py", "similarity index 90%", "rename from old.py", "rename to new.py",
            "--- a/old.py", "+++ b/new.py", "@@ -1,2 +1,2 @@", "-x = 1", "+x = 2", " y = 3",
            "diff --git a/q.sql b/q.sql", "--- a/q.sql", "+++ b/q.sql", "@@ -1,2 +1,1 @@",
            "--- old comment", " SELECT 1;",
            "diff --git a/gone.txt b/gone.txt", "deleted file mode 100644", "--- a/gone.txt", "+++ /dev/null",
            "@@ -1 +0,0 @@", "-bye",
        ]
    )
    renamed, sql, gone = parse_unified_diff(diff)
    assert (renamed.status, renamed.old_path, renamed.path) == ("renamed", "old.py", "new.py")
    # a removed line whose content starts with "-- " must not be mistaken for a file header
    assert (sql.path, sql.deletions, sql.hunks[0].lines[0].content) == ("q.sql", 1, "-- old comment")
    assert (gone.status, gone.path, gone.deletions) == ("deleted", "gone.txt", 1)


def test_plain_unified_diff_without_git_header():
    diff = "--- a/f.py\n+++ b/f.py\n@@ -1 +1 @@\n-a\n+b\n--- a/g.py\n+++ b/g.py\n@@ -1 +1,2 @@\n x\n+y\n"
    assert [(f.path, f.additions, f.deletions) for f in parse_unified_diff(diff)] == [("f.py", 1, 1), ("g.py", 1, 0)]


def test_render_has_new_line_numbers_and_truncates():
    files = parse_unified_diff(SAMPLE_DIFF)
    text, truncated = render_diff_for_prompt(files, 10_000)
    assert not truncated
    assert "   11 |+    if user.password == password:" in text
    assert "=== FILE: README.md (added, +2 -0) ===" in text
    small, truncated = render_diff_for_prompt(files, 100)
    assert truncated and "omitted" in small
