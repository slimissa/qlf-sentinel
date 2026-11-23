"""Finding identity: canonical client and subject strings, and the finding key."""

from __future__ import annotations

import hashlib
import re
from urllib.parse import urlsplit

_CLIENT = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_RULE = re.compile(r"^[A-Z][0-9]+$")
SUBJECT_KINDS = frozenset({"snapshot", "tag", "gate", "url", "code", "contract", "pin", "date", "version"})
_DEFAULT_PORTS = {"http": 80, "https": 443}


class IdentityError(ValueError):
    """Raised when an identity component is not canonical."""


def canonical_client(s: str) -> str:
    if not isinstance(s, str):
        raise IdentityError(f"client must be a string, got {type(s).__name__}")
    c = s.strip().lower()
    if not _CLIENT.match(c):
        raise IdentityError(f"invalid client name: {s!r}")
    return c


def canonical_rule(rule: str) -> str:
    if not isinstance(rule, str) or not _RULE.match(rule):
        raise IdentityError(f"invalid rule id: {rule!r}")
    return rule


def _canonical_url(value: str) -> str:
    no_frag = value.split("#", 1)[0]
    parts = urlsplit(no_frag)
    if not parts.scheme or not parts.netloc:
        raise IdentityError(f"url subject needs a scheme and a host: {value!r}")
    prefix_len = len(parts.scheme) + 3 + len(parts.netloc)
    if no_frag[len(parts.scheme) : len(parts.scheme) + 3] != "://":
        raise IdentityError(f"url subject must use scheme://host: {value!r}")
    rest = no_frag[prefix_len:]  # path + "?query", byte for byte as given
    scheme = parts.scheme.lower()
    host = parts.hostname or ""
    if not host:
        raise IdentityError(f"url subject has an empty host: {value!r}")
    if ":" in host:
        host = f"[{host}]"
    try:
        port = parts.port
    except ValueError as exc:
        raise IdentityError(f"url subject has an invalid port: {value!r}") from exc
    netloc = host
    if port is not None and _DEFAULT_PORTS.get(scheme) != port:
        netloc = f"{host}:{port}"
    userinfo = parts.netloc.rpartition("@")[0] if "@" in parts.netloc else ""
    if userinfo:
        netloc = f"{userinfo}@{netloc}"
    return f"{scheme}://{netloc}{rest}"


def canonical_subject(kind: str, value: str) -> str:
    if kind not in SUBJECT_KINDS:
        raise IdentityError(f"invalid subject kind: {kind!r}")
    if not isinstance(value, str) or value == "":
        raise IdentityError("subject value must be a non-empty string")
    if kind == "url":
        value = _canonical_url(value)
    return f"{kind}:{value}"


def _check_subject(subject: str) -> str:
    if not isinstance(subject, str):
        raise IdentityError("subject must be a string")
    kind, sep, value = subject.partition(":")
    if not sep or kind not in SUBJECT_KINDS or value == "":
        raise IdentityError(f"subject is not canonical: {subject!r}")
    if canonical_subject(kind, value) != subject:
        raise IdentityError(f"subject is not canonical: {subject!r}")
    return subject


def finding_key(rule: str, client: str, subject: str) -> str:
    """sha256(f"{rule}|{client}|{subject}") as lowercase hex, over canonical strings."""
    text = f"{canonical_rule(rule)}|{canonical_client(client)}|{_check_subject(subject)}"
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
