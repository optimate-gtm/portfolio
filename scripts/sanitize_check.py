#!/usr/bin/env python3
"""Fail if the repo contains anything that must never be published.

Checks every text file, and every PDF when `pdftotext` is installed, for:
  - any string in SANITIZE_BLOCKLIST (comma-separated; read from the environment, else from a local .env).
    Matching is case-insensitive and also applies to file and folder names.
  - any regular expression in SANITIZE_PATTERNS (separate entries with `;;`; same source rules as the blocklist). Patterns are
    case-sensitive unless they start with (?i). They also apply to file and folder names. Use them for ID classes a plain
    substring cannot express safely, for example a word-bounded ID prefix, or a path part such as (^|/)99_archive(/|$).
    An entry that is not a valid regex, or that matches empty text, stops the run with exit 2 and names only its position.
  - HubSpot private-app tokens (pat-...)
  - bearer/authorization header values
  - email addresses that do not end in .example / .example.com

Which files: the list comes from `git ls-files --cached --others --exclude-standard`, so tracked files and untracked
files that are not gitignored are scanned, and gitignored files are not. Only when git is unavailable or the folder is
not a repo does it fall back to walking the whole folder.

Privacy of the blocklist: output is only counts and `file:line  kind`. A matched value is never printed,
not even in errors, so the report is safe to paste into a chat or a ticket.

Exit code: 0 clean, 1 findings, 2 a required list is empty (--require-blocklist, --require-patterns) or a pattern is invalid.
Run before every push:  python3 scripts/sanitize_check.py --require-blocklist
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", ".pytest_cache", "backups", "out", "_to_delete"}
SKIP_FILES = {".env", "sanitize_check.py", ".DS_Store"}
TOKEN = re.compile(r"pat-[a-z0-9]{2,4}-[0-9a-f]{8}-[0-9a-f-]{20,}", re.I)
AUTH = re.compile(r"authorization\s*[:=]\s*['\"]?bearer\s+[A-Za-z0-9._-]{12,}", re.I)
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
EMAIL_ALLOW = {"noreply@anthropic.com"}
MIN_ENTRY = 3


def _parse_env_value(raw):
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "'\"":
        raw = raw[1:-1]
    return raw


def _load_setting(name, root):
    """Raw value of `name`: the environment, else the master secrets file, else <root>/.env. Empty string when unset."""
    items = os.environ.get(name, "")
    master = Path(os.environ.get("OPTIMATE_SECRETS_FILE") or Path.home() / ".optimate" / "secrets.env")
    for envfile in (master, Path(root) / ".env"):  # master file first, then the project .env
        if items or not envfile.exists():
            continue
        for line in envfile.read_text().splitlines():
            line = line.strip()
            if line.startswith("export "):
                line = line[7:].strip()
            if line.startswith(name + "="):
                items = _parse_env_value(line.split("=", 1)[1])
    return items


def load_blocklist(root=ROOT):
    """Entries from SANITIZE_BLOCKLIST in the environment, else from <root>/.env. Returns a list (may be empty)."""
    return [x.strip() for x in _load_setting("SANITIZE_BLOCKLIST", root).split(",") if x.strip()]


PATTERN_SEP = ";;"


class PatternError(ValueError):
    """A SANITIZE_PATTERNS entry is unusable. The message names the entry's position only, never its text."""


def load_patterns(root=ROOT):
    """Compiled regexes from SANITIZE_PATTERNS (entries separated by ';;'). Returns a list (may be empty)."""
    out = []
    for i, part in enumerate([x.strip() for x in _load_setting("SANITIZE_PATTERNS", root).split(PATTERN_SEP) if x.strip()], 1):
        try:
            rx = re.compile(part)
        except re.error:
            raise PatternError(f"SANITIZE_PATTERNS entry {i} is not a valid regex") from None
        if rx.search(""):
            raise PatternError(f"SANITIZE_PATTERNS entry {i} matches empty text, so it would flag every line")
        out.append(rx)
    return out


def _pdf_text(path):
    exe = shutil.which("pdftotext")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "-layout", str(path), "-"], capture_output=True, timeout=60)
        return out.stdout.decode("utf-8", "replace") if out.returncode == 0 else None
    except Exception:
        return None


def candidate_files(root):
    """(paths, source). Files git would track or add: tracked plus untracked-not-ignored; gitignored files are left out.
    Falls back to walking the whole folder when git is missing, errors, or root is not a repo."""
    root = Path(root)
    try:
        top = subprocess.run(["git", "-C", str(root), "rev-parse", "--show-toplevel"], capture_output=True, timeout=60)
        # Only trust git when root IS the repo's top level; a root nested in some other repo could look empty and pass.
        if top.returncode != 0 or Path(top.stdout.decode().strip()).resolve() != root.resolve():
            return sorted(root.rglob("*")), "folder walk"
        out = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                             capture_output=True, timeout=60)
        if out.returncode == 0:
            names = sorted({n for n in out.stdout.decode("utf-8", "surrogateescape").split("\0") if n})
            return [root / n for n in names], "git"
    except (OSError, subprocess.SubprocessError):
        pass
    return sorted(root.rglob("*")), "folder walk"


def scan(root=ROOT, blocklist=None, stats=None, patterns=None):
    """Return a list of 'relative/path:line: kind' strings. Never includes a matched value."""
    blocklist = load_blocklist(root) if blocklist is None else blocklist
    entries = [b.lower() for b in blocklist if len(b) >= MIN_ENTRY]
    patterns = load_patterns(root) if patterns is None else patterns
    stats = stats if stats is not None else {}
    stats.update(files=0, pdfs=0, pdfs_skipped=0, entries=len(entries), short_entries=len(blocklist) - len(entries),
                 patterns=len(patterns))
    findings = []
    paths, stats["source"] = candidate_files(root)
    for path in paths:
        if path.is_dir() or path.name in SKIP_FILES:
            continue
        rel = path.relative_to(root)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        low_name = str(rel).lower()
        if any(item in low_name for item in entries):
            findings.append(f"{rel}:0: blocklist (in file name)")
        if any(rx.search(str(rel)) for rx in patterns):
            findings.append(f"{rel}:0: pattern (in file name)")
        if path.suffix.lower() == ".pdf":
            text = _pdf_text(path)
            if text is None:
                stats["pdfs_skipped"] += 1
                continue
            stats["pdfs"] += 1
        else:
            try:
                text = path.read_text()
            except (UnicodeDecodeError, OSError):
                continue
        stats["files"] += 1
        for n, line in enumerate(text.splitlines(), 1):
            low = line.lower()
            if any(item in low for item in entries):
                findings.append(f"{rel}:{n}: blocklist")
            if any(rx.search(line) for rx in patterns):
                findings.append(f"{rel}:{n}: pattern")
            if TOKEN.search(line):
                findings.append(f"{rel}:{n}: private-app token pattern")
            if AUTH.search(line):
                findings.append(f"{rel}:{n}: authorization header value")
            for m in EMAIL.findall(line):
                if not m.lower().endswith((".example", ".example.com")) and m.lower() not in EMAIL_ALLOW:
                    findings.append(f"{rel}:{n}: email address outside .example / .example.com")
                    break
    return findings


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--require-blocklist", action="store_true",
                    help="exit 2 if SANITIZE_BLOCKLIST is empty (use before any push)")
    ap.add_argument("--require-patterns", action="store_true",
                    help="exit 2 if SANITIZE_PATTERNS is empty (use for the public repo)")
    ap.add_argument("--root", default=str(ROOT))
    a = ap.parse_args(argv)
    stats = {}
    blocklist = load_blocklist(a.root)
    if a.require_blocklist and not blocklist:
        print("sanitize-check: SANITIZE_BLOCKLIST is empty; refusing to call the repo clean. Fill it in .env.", file=sys.stderr)
        return 2
    try:
        patterns = load_patterns(a.root)
    except PatternError as e:
        print(f"sanitize-check: {e}", file=sys.stderr)
        return 2
    if a.require_patterns and not patterns:
        print("sanitize-check: SANITIZE_PATTERNS is empty; refusing to call the repo clean. Fill it in .env.", file=sys.stderr)
        return 2
    findings = scan(a.root, blocklist, stats, patterns)
    print(f"sanitize-check: blocklist entries loaded: {stats['entries']}"
          + (f" ({stats['short_entries']} ignored: shorter than {MIN_ENTRY} characters)" if stats["short_entries"] else ""))
    if stats["patterns"]:
        print(f"sanitize-check: pattern entries loaded: {stats['patterns']}")
    if not blocklist:
        print("note: blocklist is empty, so client names and portal IDs were NOT checked", file=sys.stderr)
    print(f"sanitize-check: scanned {stats['files']} files via {stats['source']}, {stats['pdfs']} PDFs read"
          + (f", {stats['pdfs_skipped']} PDFs SKIPPED (pdftotext missing or failed)" if stats["pdfs_skipped"] else ""))
    kinds = Counter(f.split(": ", 1)[1] for f in findings)
    for f in findings:
        print("FAIL", f)
    if findings:
        print("sanitize-check: FAILED,", len(findings), "findings:", ", ".join(f"{k} x{v}" for k, v in sorted(kinds.items())))
    else:
        print("sanitize-check: clean")
    return 1 if findings or stats["pdfs_skipped"] else 0


if __name__ == "__main__":
    sys.exit(main())
