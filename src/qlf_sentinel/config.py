"""Load ``sentinel.toml``: secret guard, schema validation, frozen dataclasses."""

from __future__ import annotations

import json
import re
import tomllib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping

from jsonschema import Draft202012Validator

from .findings.lifecycle import Policy

_SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schema" / "sentinel-config.schema.json"
_SECRET_PATTERNS = (
    ("GitHub token prefix ghp_", re.compile(r"ghp_")),
    ("Slack bot token prefix xoxb-", re.compile(r"xoxb-")),
    ("base64 run of 40+ characters", re.compile(r"[A-Za-z0-9+/]{40,}={0,2}")),
)


DEFAULT_RELEASE_SUBJECT = r"^Release v(\d+\.\d+\.\d+)$"
_VERSION_GROUP = r"(\d+\.\d+\.\d+)"


def release_subject_error(pattern: str) -> str | None:
    """Why ``pattern`` is not a valid release subject regex, or None when it is."""
    try:
        compiled = re.compile(pattern)
    except re.error as exc:
        return f"does not compile ({exc})"
    if not pattern.startswith("^") or not pattern.endswith("$") or pattern.endswith("\\$"):
        return "must be anchored with ^...$"
    if compiled.groups != 1:
        return f"must have exactly one capture group, has {compiled.groups}"
    if pattern.count(_VERSION_GROUP) != 1:
        return f"its capture group must be exactly {_VERSION_GROUP}"
    return None


class ConfigError(ValueError):
    """The configuration file is invalid or looks like it contains a secret."""


@dataclass(frozen=True)
class ClientConfig:
    name: str
    repo: str
    visibility: str
    release_subject: str = DEFAULT_RELEASE_SUBJECT

    def __post_init__(self) -> None:
        error = release_subject_error(self.release_subject)
        if error:
            raise ConfigError(f"client {self.name}: release_subject {error}")


@dataclass(frozen=True)
class Channels:
    github: bool
    telegram: bool
    email: bool


@dataclass(frozen=True)
class Config:
    clients: tuple[ClientConfig, ...]
    channels: Channels
    policy: Policy

    @property
    def visibility_map(self) -> Mapping[str, str]:
        return MappingProxyType({c.name: c.visibility for c in self.clients})


@lru_cache(maxsize=1)
def _validator() -> Draft202012Validator:
    return Draft202012Validator(json.loads(_SCHEMA_PATH.read_text(encoding="utf-8")))


def _secret_guard(node: Any, path: str = "") -> None:
    """Reject any key or string value that looks like a credential. Never echoes the value."""
    if isinstance(node, Mapping):
        for k, v in node.items():
            here = f"{path}.{k}" if path else str(k)
            _secret_guard(str(k), f"{here} (key)")
            _secret_guard(v, here)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _secret_guard(v, f"{path}[{i}]")
    elif isinstance(node, str):
        for label, pattern in _SECRET_PATTERNS:
            if pattern.search(node):
                raise ConfigError(
                    f"possible secret in sentinel.toml at {path!r} ({label}); "
                    "secrets belong in the CI environment, never in the config file"
                )


def parse(data: Mapping[str, Any]) -> Config:
    _secret_guard(data)
    errors = sorted(_validator().iter_errors(data), key=lambda e: list(e.absolute_path))
    if errors:
        e = errors[0]
        where = ".".join(map(str, e.absolute_path)) or "<root>"
        raise ConfigError(f"sentinel.toml invalid at {where}: {e.message}")
    pol = data["policy"]
    return Config(
        clients=tuple(ClientConfig(name, c["repo"], c["visibility"], c.get("release_subject", DEFAULT_RELEASE_SUBJECT))
                      for name, c in sorted(data["clients"].items())),
        channels=Channels(**data["channels"]),
        policy=Policy(
            streak_needed=dict(pol.get("streak_needed", {})),
            streak_needed_default=pol["streak_needed_default"],
            escalate_after=dict(pol["escalate_after"]),
            resolve_after_absent=pol["resolve_after_absent"],
            reopen_window_days=pol["reopen_window_days"],
        ),
    )


def load(path: str | Path) -> Config:
    try:
        with open(path, "rb") as fh:
            data = tomllib.load(fh)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: not valid TOML: {exc}") from exc
    return parse(data)
