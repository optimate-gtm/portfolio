"""Sanitize check: the matched value must never appear in output, only counts and file:line."""
import shutil
import subprocess
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import sanitize_check as sc

SECRET = "zq-secret-client-9137"


def repo(tmp_path, files):
    for name, text in files.items():
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return tmp_path


def test_reports_file_and_line_never_the_value(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("SANITIZE_BLOCKLIST", f"{SECRET},other-name")
    repo(tmp_path, {"docs/a.md": f"line one\nmentions {SECRET.upper()} here\n"})
    rc = sc.main(["--root", str(tmp_path)])
    out = capsys.readouterr()
    assert rc == 1
    assert "docs/a.md:2: blocklist" in out.out
    assert SECRET not in (out.out + out.err).lower()
    assert "blocklist entries loaded: 2" in out.out


def test_case_insensitive_and_file_name_match(tmp_path, monkeypatch):
    repo(tmp_path, {f"{SECRET}-notes.md": "clean text"})
    f = sc.scan(tmp_path, [SECRET])
    assert f == [f"{SECRET}-notes.md:0: blocklist (in file name)"]


def test_reads_blocklist_from_dotenv_with_quotes_and_export(tmp_path, monkeypatch):
    monkeypatch.delenv("SANITIZE_BLOCKLIST", raising=False)
    (tmp_path / ".env").write_text(f'HUBSPOT_TOKEN=x\nexport SANITIZE_BLOCKLIST="{SECRET}, another-one"\n')
    assert sc.load_blocklist(tmp_path) == [SECRET, "another-one"]


def test_dotenv_file_itself_is_never_scanned(tmp_path, monkeypatch):
    monkeypatch.delenv("SANITIZE_BLOCKLIST", raising=False)
    (tmp_path / ".env").write_text(f"SANITIZE_BLOCKLIST={SECRET}\n")
    assert sc.scan(tmp_path) == []


def test_require_blocklist_refuses_empty(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("SANITIZE_BLOCKLIST", raising=False)
    repo(tmp_path, {"a.md": "ok"})
    assert sc.main(["--root", str(tmp_path), "--require-blocklist"]) == 2
    assert sc.main(["--root", str(tmp_path)]) == 0           # without the flag: passes, but warns
    assert "NOT checked" in capsys.readouterr().err


def test_short_entries_are_ignored_and_counted(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SANITIZE_BLOCKLIST", "ab,real-entry-xyz")
    repo(tmp_path, {"a.md": "ab ab ab"})
    assert sc.main(["--root", str(tmp_path)]) == 0
    assert "1 ignored" in capsys.readouterr().out


def test_other_checks_report_line_numbers(tmp_path):
    repo(tmp_path, {"a.md": "ok\ncontact someone@" + "gmail.com\n"})
    assert sc.scan(tmp_path, []) == ["a.md:2: email address outside .example / .example.com"]


def test_skipped_dirs_not_scanned(tmp_path):
    repo(tmp_path, {"out/x.md": SECRET, "_to_delete/y.md": SECRET, "backups/z.md": SECRET})
    assert sc.scan(tmp_path, [SECRET]) == []


# --- file list comes from git (tracked + untracked-not-ignored); gitignored files are not scanned ---
import pytest

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")


def git_repo(tmp_path, tracked, untracked=None, ignore=""):
    """Make a repo: `tracked` files are committed, `untracked` are left unadded, `ignore` is the .gitignore text."""
    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), *a], check=True, capture_output=True)
    git("init", "-q")
    repo(tmp_path, {".gitignore": ignore, **tracked})
    git("add", "-A")
    git("-c", "user.name=t", "-c", "user.email=t@t.example.com", "commit", "-q", "-m", "x")
    repo(tmp_path, untracked or {})
    return tmp_path


@needs_git
def test_tracked_file_with_blocklist_term_is_flagged(tmp_path):
    git_repo(tmp_path, {"docs/a.md": f"one\n{SECRET}\n"})
    assert sc.scan(tmp_path, [SECRET]) == ["docs/a.md:2: blocklist"]


@needs_git
def test_untracked_file_that_is_not_ignored_is_flagged(tmp_path):
    git_repo(tmp_path, {"ok.md": "clean"}, untracked={"new/b.md": f"{SECRET}\n"})
    assert sc.scan(tmp_path, [SECRET]) == ["new/b.md:1: blocklist"]


@needs_git
def test_gitignored_file_is_not_flagged(tmp_path):
    git_repo(tmp_path, {"ok.md": "clean"}, untracked={"CLAUDE.md": f"{SECRET}\n", "x/CLAUDE.md": SECRET},
             ignore="CLAUDE.md\n")
    stats = {}
    assert sc.scan(tmp_path, [SECRET], stats) == []
    assert stats["source"] == "git"


def test_falls_back_to_folder_walk_when_not_a_repo(tmp_path):
    repo(tmp_path, {"a.md": f"{SECRET}\n"})
    stats = {}
    assert sc.scan(tmp_path, [SECRET], stats) == ["a.md:1: blocklist"]
    assert stats["source"] == "folder walk"


@needs_git
def test_root_nested_inside_another_repo_falls_back_to_folder_walk(tmp_path):
    git_repo(tmp_path, {"ok.md": "clean"}, ignore="inner/\n")
    inner = tmp_path / "inner"
    repo(inner, {"a.md": f"{SECRET}\n"})          # ignored by the outer repo: git would list nothing and pass
    stats = {}
    assert sc.scan(inner, [SECRET], stats) == ["a.md:1: blocklist"]
    assert stats["source"] == "folder walk"


# --- SANITIZE_PATTERNS: regexes for ID classes a substring cannot express; reported as counts and file:line only ---
import re as _re


@pytest.fixture(autouse=True)
def _no_ambient_patterns(monkeypatch, tmp_path_factory):
    monkeypatch.delenv("SANITIZE_PATTERNS", raising=False)
    monkeypatch.setenv("OPTIMATE_SECRETS_FILE", str(tmp_path_factory.getbasetemp() / "no-master-secrets.env"))


def test_pattern_flags_line_never_prints_the_match(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("SANITIZE_PATTERNS", r"\bZQ-\d{4}\b")
    monkeypatch.delenv("SANITIZE_BLOCKLIST", raising=False)
    repo(tmp_path, {"a.md": "fine\nsee ZQ-1234 here\n"})
    assert sc.main(["--root", str(tmp_path)]) == 1
    out = capsys.readouterr()
    assert "a.md:2: pattern" in out.out
    assert "zq-1234" not in (out.out + out.err).lower()
    assert "pattern entries loaded: 1" in out.out


def test_word_boundary_pattern_avoids_substring_false_hits(tmp_path):
    repo(tmp_path, {"a.md": "PAT-0123 and CAT-0456 and T-0\nreal: T-" + "0042\n"})
    rx = [_re.compile(r"\bT-0\d{3}\b")]
    assert sc.scan(tmp_path, [], patterns=rx) == ["a.md:2: pattern"]


def test_pattern_applies_to_file_and_folder_names(tmp_path):
    repo(tmp_path, {"cases/x/99_" + "archive/old.md": "clean", "cases/x/keep.md": "clean"})
    rx = [_re.compile(r"(^|/)99_archive(/|$)")]
    assert sc.scan(tmp_path, [], patterns=rx) == ["cases/x/99_" + "archive/old.md:0: pattern (in file name)"]


def test_patterns_split_on_double_semicolon_and_support_inline_flags(tmp_path, monkeypatch):
    monkeypatch.setenv("SANITIZE_PATTERNS", r"\bAA-\d{2,3}\b;;(?i)secret\s+word")
    rx = sc.load_patterns(tmp_path)
    assert len(rx) == 2
    repo(tmp_path, {"a.md": "AA-12\nSECRET   Word\nAA-1\n"})
    assert sc.scan(tmp_path, [], patterns=rx) == ["a.md:1: pattern", "a.md:2: pattern"]


def test_patterns_read_from_dotenv_too(tmp_path):
    (tmp_path / ".env").write_text("SANITIZE_PATTERNS='\\bZQ-\\d{4}\\b'\n")
    assert len(sc.load_patterns(tmp_path)) == 1


def test_invalid_pattern_stops_with_exit_2_and_names_only_the_position(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SANITIZE_PATTERNS", "good-one;;bad(" + SECRET)
    repo(tmp_path, {"a.md": "ok"})
    assert sc.main(["--root", str(tmp_path)]) == 2
    err = capsys.readouterr().err
    assert "entry 2 is not a valid regex" in err and SECRET not in err.lower()


def test_pattern_that_matches_empty_text_is_refused(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SANITIZE_PATTERNS", "x*")
    repo(tmp_path, {"a.md": "ok"})
    assert sc.main(["--root", str(tmp_path)]) == 2
    assert "entry 1 matches empty text" in capsys.readouterr().err


def test_require_patterns_refuses_empty_but_default_run_does_not(tmp_path, monkeypatch):
    monkeypatch.delenv("SANITIZE_BLOCKLIST", raising=False)
    repo(tmp_path, {"a.md": "ok"})
    assert sc.main(["--root", str(tmp_path), "--require-patterns"]) == 2
    assert sc.main(["--root", str(tmp_path)]) == 0
