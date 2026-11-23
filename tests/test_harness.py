"""Harness guarantees: no network, no implicit clock, no LLM dependency."""

from __future__ import annotations

import ast
import socket
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
CLOCK = SRC / "qlf_sentinel" / "clock.py"

FORBIDDEN_CALLS = {
    "date.today",
    "datetime.now",
    "datetime.utcnow",
    "datetime.today",
    "time.time",
}
DEPENDENCY_FILES = ["pyproject.toml", "requirements.in", "requirements-dev.in", "constraints.txt"]
FORBIDDEN_DEPS = ("anthropic", "openai", "langchain")


# --- network -----------------------------------------------------------------


def test_tcp_connect_to_localhost_is_blocked() -> None:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(RuntimeError, match="network blocked in tests"):
            s.connect(("127.0.0.1", 9))
        with pytest.raises(RuntimeError, match="network blocked in tests"):
            s.connect_ex(("127.0.0.1", 9))
    finally:
        s.close()


def test_create_connection_is_blocked() -> None:
    with pytest.raises(RuntimeError, match="network blocked in tests"):
        socket.create_connection(("127.0.0.1", 9), timeout=1)


@pytest.mark.skipif(not hasattr(socket, "AF_UNIX"), reason="no AF_UNIX")
def test_unix_sockets_still_allowed() -> None:
    a, b = socket.socketpair(socket.AF_UNIX)
    try:
        a.sendall(b"x")
        assert b.recv(1) == b"x"
    finally:
        a.close()
        b.close()


# --- implicit clock ------------------------------------------------------------


def _dotted(node: ast.AST) -> str | None:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return None


def clock_violations(source: str) -> list[tuple[int, str]]:
    """Return (line, call) for every forbidden clock call in ``source``."""
    tree = ast.parse(source)
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            for a in node.names:
                aliases[a.asname or a.name] = f"{node.module}.{a.name}"
        elif isinstance(node, ast.Import):
            for a in node.names:
                aliases[a.asname or a.name] = a.name
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = _dotted(node.func)
        if name is None:
            continue
        head, _, rest = name.partition(".")
        resolved = aliases.get(head, head) + (f".{rest}" if rest else "")
        for candidate in {name, resolved}:
            if any(candidate == f or candidate.endswith("." + f) for f in FORBIDDEN_CALLS):
                found.append((node.lineno, candidate))
                break
    return found


@pytest.mark.parametrize(
    "snippet",
    [
        "import datetime\ndatetime.date.today()",
        "from datetime import datetime\ndatetime.now()",
        "from datetime import datetime as dt\ndt.utcnow()",
        "import time\ntime.time()",
        "from time import time\ntime()",
        "from time import time as t\nt()",
        "from datetime import date\ndate.today()",
        "import datetime as d\nd.datetime.today()",
    ],
)
def test_scanner_detects_clock_calls(snippet: str) -> None:
    assert clock_violations(snippet), snippet


def test_scanner_ignores_harmless_calls() -> None:
    assert clock_violations("from datetime import date\ndate.fromisoformat('2026-11-23')") == []


def test_no_implicit_clock_outside_clock_module() -> None:
    files = sorted(SRC.rglob("*.py"))
    assert files, "no source files found"
    offenders = []
    for path in files:
        if path.resolve() == CLOCK.resolve():
            continue
        for line, call in clock_violations(path.read_text(encoding="utf-8")):
            offenders.append(f"{path.relative_to(ROOT)}:{line}: {call}()")
    assert offenders == []


# --- no LLM SDK ---------------------------------------------------------------


def test_no_llm_sdk_in_dependency_files() -> None:
    for name in DEPENDENCY_FILES:
        text = (ROOT / name).read_text(encoding="utf-8").lower()
        for dep in FORBIDDEN_DEPS:
            assert dep not in text, f"{name} mentions {dep}"
