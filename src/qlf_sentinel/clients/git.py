"""The only place Sentinel runs git, and the only module allowed to use ``subprocess``.

Hermetic by construction: argv list (no shell), a minimal environment that ignores system and global
git configuration and never prompts, ``LC_ALL=C``, ``core.fsmonitor`` disabled, a 30 s timeout, and
an allowlist of read-only subcommands. Read-only commands run no hooks.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

ALLOWED_SUBCOMMANDS = frozenset({"rev-parse", "for-each-ref", "log", "show", "cat-file", "ls-tree"})
# Options that would make an allowed subcommand write files or run programs.
_FORBIDDEN_OPTION_PREFIXES = ("--output", "--exec", "--upload-pack", "--receive-pack", "--ext-diff", "--textconv")
TIMEOUT_S = 30


class GitError(RuntimeError):
    """git refused, failed or timed out."""


def _env() -> dict[str, str]:
    return {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_TERMINAL_PROMPT": "0",
        "LC_ALL": "C",
    }


def git(repo: Path, *args: str) -> str:
    """Run one allowlisted read-only git subcommand in ``repo`` and return stdout.

    Output is decoded as UTF-8 with ``surrogateescape``, so :func:`as_bytes` recovers the exact bytes
    (needed for blob digests).
    """
    if not args or args[0] not in ALLOWED_SUBCOMMANDS:
        raise GitError(f"git subcommand not allowed: {args[0] if args else '<none>'}")
    for a in args[1:]:
        if not isinstance(a, str):
            raise GitError("git arguments must be strings")
        if a.startswith(_FORBIDDEN_OPTION_PREFIXES):
            raise GitError(f"git option not allowed: {a}")
    argv = ["git", "-c", "core.fsmonitor=false", *args]
    try:
        proc = subprocess.run(
            argv, cwd=Path(repo), env=_env(), stdin=subprocess.DEVNULL,
            capture_output=True, timeout=TIMEOUT_S, shell=False, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise GitError(f"git {args[0]} timed out after {TIMEOUT_S}s") from exc
    except OSError as exc:
        raise GitError(f"cannot run git in {repo}: {exc}") from exc
    if proc.returncode != 0:
        msg = proc.stderr.decode("utf-8", "replace").strip()
        raise GitError(f"git {args[0]} failed ({proc.returncode}): {msg}")
    return proc.stdout.decode("utf-8", "surrogateescape")


def as_bytes(text: str) -> bytes:
    """Exact bytes of a :func:`git` result."""
    return text.encode("utf-8", "surrogateescape")
