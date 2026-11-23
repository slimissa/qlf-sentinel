#!/usr/bin/env python3
"""Fail if any git-tracked text file contains common mojibake sequences.

Flags: U+00C3 ("A tilde"); U+00E2 U+20AC ("a circumflex, euro"); U+00C2 followed by
any character other than an ASCII space or tab (so U+00C2 U+00A0 is caught); and
U+FFFD (replacement character, also produced here for bytes that are not valid UTF-8).
Files containing a NUL byte are treated as binary and skipped. The patterns are written
as escapes so that this file does not flag itself.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

PATTERNS = (
    ("U+00C3", re.compile("\u00c3")),
    ("U+00E2 U+20AC", re.compile("\u00e2\u20ac")),
    ("U+00C2 + non-space", re.compile("\u00c2[^ \t]")),
    ("U+FFFD", re.compile("\ufffd")),
)


def scan_text(text: str) -> list[tuple[int, str]]:
    hits = []
    for lineno, line in enumerate(text.splitlines(), 1):
        for label, pattern in PATTERNS:
            if pattern.search(line):
                hits.append((lineno, label))
    return hits


def scan_file(path: Path) -> list[tuple[int, str]]:
    data = path.read_bytes()
    if b"\x00" in data:
        return []
    return scan_text(data.decode("utf-8", errors="replace"))


def tracked_files(root: Path) -> list[Path]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=root, check=True, capture_output=True).stdout
    return [root / p for p in out.decode("utf-8").split("\0") if p]


def main(argv: list[str] | None = None) -> int:
    root = Path(argv[0]) if argv else Path.cwd()
    problems = []
    files = [p for p in tracked_files(root) if p.is_file()]
    for path in files:
        for lineno, label in scan_file(path):
            problems.append(f"{path.relative_to(root)}:{lineno}: {label}")
    for p in problems:
        print(p)
    if problems:
        print(f"mojibake check: FAIL ({len(problems)} hit(s))")
        return 1
    print(f"mojibake check: OK ({len(files)} tracked files scanned)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
