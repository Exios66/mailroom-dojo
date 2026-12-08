"""The toggle registry, ``config/policies/toggles.yaml`` (guardrails G5 to G7, ADR-0014).

Every policy key that switches a behaviour on or off is declared here, with an owner, a test
and an expiry, so a switch can never outlive its experiment the way the old stack's hotfix
switches did::

    schema: mailroom.policy-toggles/v1
    max_experimental: 6          # G7: live experimental toggles at most (open question 8)
    max_per_node: 3              # G7: live experimental toggles touching one node at most
    caps_adr: null               # the ADR that raised either cap above the plan's start
    toggles:
      - id: head_tail_reads      # the key a policy sets under `toggles:`
        owner: ABC               # a person's initials
        introduced: 2026-12-08
        expires: 2027-01-08      # an experimental toggle past this date fails the build
        state: experimental      # experimental | promoted
        nodes: [classify]        # the policy nodes whose routes may read it (node names, or
                                 # START for the entry route)
        test: packages/engine/tests/test_x.py::test_both_states   # runs both states
        description: one line

The rules (:func:`check_registry`):

- **G5.** An ``experimental`` toggle whose ``expires`` is before today fails: promote it or
  remove it. Today comes from an injected :class:`~mailroom_common.clock.Clock` (tests pass a
  ``ManualClock``; the build passes the system clock).
- **G6.** A ``promoted`` entry stays as history, but no policy may still set or read it: the
  compiler refuses it (``promoted_toggle``), so promotion deletes the key from every policy.
- **G7.** At most ``max_experimental`` experimental toggles, and at most ``max_per_node``
  touching any one node. A cap above the plan's starting point (6 and 3, engine plan open
  question 8, pending the owner) needs ``caps_adr`` naming an ADR; the engine's own test
  (``packages/engine/tests/test_toggle_registry.py``) checks that the ADR file exists and
  states the new caps.

Which test ids exist is checked by the engine's tests (the file exists and defines the test
function), not here: this module reads no source tree.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from types import MappingProxyType
from typing import Literal

from pydantic import Field, field_validator, model_validator

from mailroom_common.clock import Clock
from mailroom_common.config import ConfigModel, load_config
from mailroom_engine.policy.schema import NODE_NAME, START

__all__ = [
    "RATCHET_START",
    "Toggle",
    "ToggleRegistry",
    "check_registry",
    "load_toggles",
]

#: The plan's starting caps (engine plan, guardrail G7 and open question 8): raising either
#: needs an owner-approved ADR named in the file. A guard, not tuning: the tuned caps are the
#: file's own ``max_experimental`` and ``max_per_node``.
RATCHET_START: Mapping[str, int] = MappingProxyType({"max_experimental": 6, "max_per_node": 3})

_TOKEN = re.compile(r"[a-z0-9_]+")
_INITIALS = re.compile(r"[A-Z]{2,4}")
_TEST_ID = re.compile(r"[A-Za-z0-9_./-]+\.py::test_[A-Za-z0-9_]+")
_ADR_ID = re.compile(r"ADR-[0-9]{4}")


class Toggle(ConfigModel):
    """One declared toggle."""

    id: str
    owner: str
    introduced: date
    expires: date
    state: Literal["experimental", "promoted"]
    nodes: tuple[str, ...] = Field(min_length=1)
    test: str
    description: str = Field(min_length=1)

    @field_validator("id")
    @classmethod
    def _id(cls, value: str) -> str:
        if not _TOKEN.fullmatch(value):
            raise ValueError("a toggle id is a snake_case token")
        return value

    @field_validator("nodes")
    @classmethod
    def _nodes(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        for node in value:  # START names the entry route, whose source it is (compiler)
            if node != START and not NODE_NAME.fullmatch(node):
                raise ValueError(f"{node[:40]!r} is not a node name (a snake_case token) or START")
        return value

    @field_validator("owner")
    @classmethod
    def _owner(cls, value: str) -> str:
        if not _INITIALS.fullmatch(value):
            raise ValueError("the owner is a person's initials (2 to 4 capital letters)")
        return value

    @field_validator("test")
    @classmethod
    def _test(cls, value: str) -> str:
        if not _TEST_ID.fullmatch(value):
            raise ValueError("the test is a pytest id: <path>.py::test_<name>")
        return value

    @model_validator(mode="after")
    def _dates(self) -> Toggle:
        if self.expires <= self.introduced:
            raise ValueError("a toggle expires after it is introduced")
        if len(set(self.nodes)) != len(self.nodes):
            raise ValueError("a toggle names each node once")
        return self


class ToggleRegistry(ConfigModel):
    """``config/policies/toggles.yaml``, validated (see the module docstring)."""

    schema_: Literal["mailroom.policy-toggles/v1"] = Field(alias="schema")
    max_experimental: int = Field(ge=0)
    max_per_node: int = Field(ge=0)
    caps_adr: str | None = None
    toggles: tuple[Toggle, ...] = ()

    @field_validator("caps_adr")
    @classmethod
    def _adr(cls, value: str | None) -> str | None:
        if value is not None and not _ADR_ID.fullmatch(value):
            raise ValueError("caps_adr names an ADR as ADR-NNNN")
        return value

    @model_validator(mode="after")
    def _unique(self) -> ToggleRegistry:
        ids = [toggle.id for toggle in self.toggles]
        duplicates = sorted({toggle_id for toggle_id in ids if ids.count(toggle_id) > 1})
        if duplicates:
            raise ValueError(f"toggle ids are unique; repeated: {duplicates}")
        return self

    def by_id(self) -> dict[str, Toggle]:
        return {toggle.id: toggle for toggle in self.toggles}


def load_toggles(path: str | Path) -> ToggleRegistry:
    """Load and validate a toggle registry file (strict YAML or JSON)."""
    return load_config(path, ToggleRegistry)


def check_registry(registry: ToggleRegistry, clock: Clock) -> list[str]:
    """Every G5 and G7 problem of ``registry`` on the clock's date, one line each, sorted.

    An empty list means the registry holds. The ADR named by ``caps_adr`` is checked by the
    engine's own test (``test_toggle_registry.py``), which can read ``docs/adr/``.
    """
    today = clock.now().date()
    problems: list[str] = []
    live = [toggle for toggle in registry.toggles if toggle.state == "experimental"]
    for toggle in live:
        if toggle.expires < today:
            problems.append(
                f"G5: toggle {toggle.id} expired on {toggle.expires.isoformat()}: promote it or remove it"
            )
    if len(live) > registry.max_experimental:
        problems.append(
            f"G7: {len(live)} experimental toggles, above max_experimental {registry.max_experimental}"
        )
    per_node: dict[str, list[str]] = {}
    for toggle in live:
        for node in toggle.nodes:
            per_node.setdefault(node, []).append(toggle.id)
    for node, ids in sorted(per_node.items()):
        if len(ids) > registry.max_per_node:
            problems.append(
                f"G7: node {node} is touched by {len(ids)} experimental toggles ({', '.join(sorted(ids))}), "
                f"above max_per_node {registry.max_per_node}"
            )
    raised = [key for key, start in RATCHET_START.items() if getattr(registry, key) > start]
    if raised and registry.caps_adr is None:
        problems.append(
            f"G7: {', '.join(raised)} above the plan's start {dict(RATCHET_START)} needs caps_adr naming an "
            "owner-approved ADR"
        )
    return sorted(problems)
