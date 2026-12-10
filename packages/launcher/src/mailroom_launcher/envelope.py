"""The one machine interface for agents: the ``mailroom.cli/v1`` envelope and the exit codes.

ADR-0025, decision 4. Every launcher command given ``--json`` prints exactly one envelope on
stdout. The exit codes extend the packages' table without changing it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Literal

__all__ = [
    "ENVELOPE_SCHEMA",
    "EXIT_FAILED",
    "EXIT_GATE",
    "EXIT_OK",
    "EXIT_PIPE",
    "EXIT_USAGE",
    "Envelope",
    "ErrorRow",
]

ENVELOPE_SCHEMA = "mailroom.cli/v1"
EXIT_OK = 0  # done
EXIT_FAILED = 1  # a check failed or an operation failed
EXIT_USAGE = 2  # a usage error
EXIT_GATE = 3  # refused by a gate: a person has to act (sign, confirm or approve)
EXIT_PIPE = 141  # the reader went away

ErrorKind = Literal["contract", "gate", "backend", "usage", "internal"]


@dataclass(frozen=True)
class ErrorRow:
    """One row of the envelope's ``errors`` list; ``reason`` is our own token, never free text."""

    kind: ErrorKind
    reason: str
    message: str
    gate: str | None = None
    action: str | None = None

    def as_dict(self) -> dict[str, Any]:
        row: dict[str, Any] = {"kind": self.kind, "reason": self.reason, "message": self.message}
        if self.gate is not None:
            row["gate"] = self.gate
        if self.action is not None:
            row["action"] = self.action
        return row


@dataclass(frozen=True)
class Envelope:
    """The result of one command, as agents read it."""

    command: str
    effect: str
    ok: bool
    data: Any = None
    errors: tuple[ErrorRow, ...] = ()
    read: dict[str, str] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema": ENVELOPE_SCHEMA,
            "command": self.command,
            "ok": self.ok,
            "effect": self.effect,
            "data": self.data,
            "errors": [row.as_dict() for row in self.errors],
            "read": dict(sorted(self.read.items())),
        }

    def to_json(self) -> str:
        return json.dumps(self.as_dict(), sort_keys=True, ensure_ascii=False)
