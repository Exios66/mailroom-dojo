"""Who may run a command: the person-only effects are refused to callers with no terminal.

ADR-0025, decision 5. ``spend``, ``write-config``, ``hosted-write`` and ``destructive``
commands are for a person. A call whose standard input is not a terminal (an agent, a script,
CI) is refused with exit 3 before the command runs, as is any call with
``MAILROOM_NONINTERACTIVE`` set (an agent working in a pseudo-terminal declares itself so).
A person at a terminal still meets the command's own gate:

- ``destructive``: the person types the target back (the command's first positional argument,
  as its own parser reads it; a command whose target cannot be read is refused);
- ``spend``: the spend gate with initials (step C3 of #75; no spend command is built yet, so
  any spend command is refused for now);
- ``hosted-write``: ``--confirm <service>`` with the owner's go-ahead (no hosted-write command
  is built yet, so it is refused for now);
- ``write-config``: allowed, as any configuration change a person makes.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from dataclasses import dataclass

from .envelope import ErrorRow
from .registry import GATED_EFFECTS

__all__ = ["NONINTERACTIVE_ENV", "Refusal", "check_gate", "is_interactive"]

NONINTERACTIVE_ENV = "MAILROOM_NONINTERACTIVE"


@dataclass(frozen=True)
class Refusal:
    """A gate said no; the error row tells the caller what a person must do."""

    row: ErrorRow


def is_interactive() -> bool:
    """True when a person is at a terminal: stdin is a TTY and the caller did not declare itself an agent."""
    if os.environ.get(NONINTERACTIVE_ENV, "").strip():
        return False
    try:
        return sys.stdin.isatty()
    except (AttributeError, ValueError):
        return False


def check_gate(
    command: str,
    effect: str,
    target: str | None,
    *,
    interactive: bool,
    ask: Callable[[str], str],
) -> Refusal | None:
    """Return a refusal, or ``None`` when the command may run.

    ``target`` is the command's first positional argument as its parser reads it, or ``None``.
    ``ask`` prompts a person and returns their answer (only called when ``interactive``).
    """
    if effect not in GATED_EFFECTS:
        return None
    if not interactive:
        return Refusal(
            ErrorRow(
                kind="gate",
                reason="person_only",
                gate=effect,
                message=f"{command!r} is {effect}: only a person at a terminal may run it",
                action="a person runs this command themselves",
            )
        )
    if effect == "destructive":
        if not target:
            return Refusal(
                ErrorRow(
                    kind="gate",
                    reason="no_target",
                    gate=effect,
                    message=f"{command!r} is destructive and names no target",
                    action="name the target as the command's first argument, after the command's name",
                )
            )
        try:
            answer = ask(f"{command} removes data. Type the target ({target}) to confirm: ")
        except (EOFError, KeyboardInterrupt):
            answer = ""  # end of input or Ctrl-C at the prompt is a refusal, not a traceback
        if answer.strip() != target:
            return Refusal(
                ErrorRow(
                    kind="gate",
                    reason="not_confirmed",
                    gate=effect,
                    message="the typed target did not match; nothing was run",
                    action="type the target exactly",
                )
            )
        return None
    if effect in {"spend", "hosted-write"}:
        return Refusal(
            ErrorRow(
                kind="gate",
                reason="gate_not_built",
                gate=effect,
                message=f"{command!r} is {effect}, and its gate is not built yet (tracker #75)",
                action="wait for the gate's step on #75",
            )
        )
    return None  # write-config: a person may change configuration
