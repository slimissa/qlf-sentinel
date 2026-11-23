"""Injected run date.

This module is the only place where dates enter the system. It deliberately
contains no function that reads the system clock: a run date is always parsed
from an explicit ISO string supplied by the caller.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass(frozen=True, order=True)
class RunDate:
    """A run date wrapping a :class:`datetime.date`."""

    value: date

    def __post_init__(self) -> None:
        if type(self.value) is not date:
            raise TypeError("RunDate wraps a datetime.date")

    @classmethod
    def parse(cls, text: str) -> "RunDate":
        if not isinstance(text, str) or not _ISO.match(text):
            raise ValueError(f"run date must be YYYY-MM-DD, got {text!r}")
        return cls(date.fromisoformat(text))

    def isoformat(self) -> str:
        return self.value.isoformat()

    def __str__(self) -> str:
        return self.isoformat()
