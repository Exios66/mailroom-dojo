"""The audit sampler: a seeded, stratified draw of a gate round's cells for blind person review.

Gold gate design, section 3 ("Person review, blind", the audit queue); plan step G6. The policy
numbers come from the threshold registry (``policy.gold_gate.audit_rate``,
``policy.gold_gate.audit_min_per_class``, ``policy.gold_gate.audit_stratum_min_cells``), never
from code.

**Which cells to pass.** The design draws the audit from the cells the model review *accepted*
(``draw_audit(accepted, ...)`` in the plan): once the round's model review has run, pass only the
accepted subset. Drawing from the whole cell list before any model review is a direct person audit
of the silver candidates, which departs from the design; the owner decides whether a round does
that. The sampler does not read verdicts and cannot tell the two apart.

Per class, over its ``N`` cells:

- **Target.** ``max(ceil(rate x N), min_per_class)``, capped at ``N`` (all cells when fewer). The
  rate is read as the decimal it is written as (``0.10`` is exactly one tenth), so float error
  never adds a cell. If more strata are owed one cell than that target holds, the target rises to
  the number of owed strata (still at most ``N``) so the one-per-stratum rule always holds.
- **Strata.** A (subclass, field) pair with at least ``audit_stratum_min_cells`` cells is its own
  stratum; smaller ones are pooled into one stratum per field (labelled ``*/<field>``). Every
  stratum with at least ``audit_stratum_min_cells`` cells (own or pooled) is owed one cell.
- **Allocation.** Each owed stratum first gets one cell. The rest of the target is handed out one
  cell at a time to the stratum furthest below its proportional quota ``target x size / N``
  (exact fractions). When the owed cells fit inside the quotas this is the largest-remainder rule
  (every stratum reaches the floor of its quota, then the largest remainders get one more). When
  owed cells exceed some strata's quotas, those extra cells come out of what is left, so another
  stratum can end below the floor of its quota (strata of 4, 4 and 22 cells with a target of 3
  draw 1, 1 and 1). Ties go to the larger stratum, then to the stratum label in sorted order. A
  stratum never gets more cells than it has (it is taken whole). A pooled stratum smaller than
  ``audit_stratum_min_cells`` is owed nothing and can draw 0.
- **Draw.** Within a stratum, cells are ranked by the lowercase hex sha256 of the canonical JSON
  (sorted keys, no spaces, UTF-8) of ``{"document_id": <document id>, "field": <field>,
  "seed": "<seed as decimal text>"}``, ascending, ties by (document_id, field), and the first ones
  taken. This is the design's ``{doc_id, field, round_seed}`` with the workspace's names:
  ``document_id`` is the design's ``doc_id`` and ``seed`` (the round's ``--seed``, as a string)
  its ``round_seed``. So the draw depends on the seed and never on the input order, and the same
  seed gives the same draw.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from types import MappingProxyType

from mailroom_common.hashing import hash_obj
from mailroom_common.thresholds import Registry, load_registry

from .cells import Cell, GateInputError, cells_sha256, check_split

__all__ = [
    "POLICY_IDS",
    "AuditDraw",
    "AuditPolicy",
    "ClassAllocation",
    "StratumAllocation",
    "audit_manifest",
    "class_target",
    "draw_audit",
    "load_audit_policy",
]

#: The registry entries the sampler reads.
POLICY_IDS = MappingProxyType(
    {
        "rate": "policy.gold_gate.audit_rate",
        "min_per_class": "policy.gold_gate.audit_min_per_class",
        "stratum_min_cells": "policy.gold_gate.audit_stratum_min_cells",
    }
)
POOLED = "*"


@dataclass(frozen=True)
class AuditPolicy:
    """The audit numbers of one round, as read from the threshold registry."""

    rate: Fraction
    min_per_class: int
    stratum_min_cells: int

    def __post_init__(self) -> None:
        if not 0 < self.rate <= 1:
            raise GateInputError("the audit rate must lie in (0, 1]", rate=str(self.rate))
        if self.min_per_class < 1 or self.stratum_min_cells < 1:
            raise GateInputError("the audit minimums must be at least 1")

    @classmethod
    def from_registry(cls, registry: Registry) -> AuditPolicy:
        values = {name: registry.value(entry_id) for name, entry_id in POLICY_IDS.items()}
        for name, value in values.items():
            if isinstance(value, list):
                raise GateInputError("an audit policy entry must be one number", entry=POLICY_IDS[name])
        for name in ("min_per_class", "stratum_min_cells"):
            if not isinstance(values[name], int):
                raise GateInputError("an audit minimum must be a whole number", entry=POLICY_IDS[name])
        return cls(
            rate=Fraction(str(values["rate"])),
            min_per_class=int(values["min_per_class"]),  # type: ignore[arg-type]
            stratum_min_cells=int(values["stratum_min_cells"]),  # type: ignore[arg-type]
        )


def load_audit_policy(registry_path: str | Path) -> AuditPolicy:
    """The audit policy from a threshold registry file (``config/thresholds.yaml``)."""
    return AuditPolicy.from_registry(load_registry(registry_path))


@dataclass(frozen=True)
class StratumAllocation:
    """One stratum's share of its class's audit. ``stratum`` is a display label (``subclass/field``,
    or ``*/field`` when pooled); ids may hold ``/``, so ``subclass`` and ``field`` are the key."""

    doc_class: str
    stratum: str
    subclass: str
    field: str
    pooled: bool
    cells: int
    drawn: int


@dataclass(frozen=True)
class ClassAllocation:
    """One class's audit: its cells, the target and what was drawn."""

    doc_class: str
    cells: int
    target: int
    drawn: int


@dataclass(frozen=True)
class AuditDraw:
    """The drawn cells (by class, stratum, then rank) and the allocation behind them."""

    seed: int
    cells: tuple[Cell, ...]
    classes: tuple[ClassAllocation, ...]
    strata: tuple[StratumAllocation, ...]


def class_target(n_cells: int, policy: AuditPolicy) -> int:
    """``max(ceil(rate x N), min_per_class)``, capped at ``N``."""
    return min(n_cells, max(math.ceil(policy.rate * n_cells), policy.min_per_class))


def _strata(cells: Sequence[Cell], policy: AuditPolicy) -> dict[tuple[str, str], list[Cell]]:
    """Cells by stratum label ``(subclass or '*', field)``: small (subclass, field) pairs pool per field."""
    by_pair: dict[tuple[str, str], list[Cell]] = defaultdict(list)
    for cell in cells:
        by_pair[(cell.subclass, cell.field)].append(cell)
    strata: dict[tuple[str, str], list[Cell]] = defaultdict(list)
    for (subclass, field), members in by_pair.items():
        label = (subclass, field) if len(members) >= policy.stratum_min_cells else (POOLED, field)
        strata[label].extend(members)
    return dict(strata)


def _allocate(
    sizes: dict[tuple[str, str], int], target: int, owed: set[tuple[str, str]]
) -> dict[tuple[str, str], int]:
    """Largest-remainder allocation of ``target`` over ``sizes``, each owed stratum given one first."""
    total = sum(sizes.values())
    quota = {label: Fraction(target * size, total) for label, size in sizes.items()}
    given = {label: (1 if label in owed else 0) for label in sizes}
    for _ in range(target - sum(given.values())):
        open_strata = [label for label in sizes if given[label] < sizes[label]]
        best = min(open_strata, key=lambda label: (-(quota[label] - given[label]), -sizes[label], label))
        given[best] += 1
    return given


def _rank(cell: Cell, seed: int) -> tuple[str, str, str]:
    return (hash_obj({"document_id": cell.document_id, "field": cell.field, "seed": str(seed)}), *cell.key)


def draw_audit(cells: Iterable[Cell], policy: AuditPolicy, seed: int) -> AuditDraw:
    """Draw each class's audit sample (the module docstring's rules). A (document, field) given
    twice is refused."""
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise GateInputError("the audit seed must be a whole number")
    by_class: dict[str, list[Cell]] = defaultdict(list)
    keys: set[tuple[str, str]] = set()
    for cell in cells:
        if cell.key in keys:
            raise GateInputError("a cell appears twice", document_id=cell.document_id, field=cell.field)
        keys.add(cell.key)
        by_class[cell.doc_class].append(cell)
    drawn: list[Cell] = []
    classes: list[ClassAllocation] = []
    strata_out: list[StratumAllocation] = []
    for doc_class in sorted(by_class):
        members = by_class[doc_class]
        strata = _strata(members, policy)
        sizes = {label: len(group) for label, group in strata.items()}
        owed = {label for label, size in sizes.items() if size >= policy.stratum_min_cells}
        target = min(len(members), max(class_target(len(members), policy), len(owed)))
        given = _allocate(sizes, target, owed)
        class_drawn = 0
        for label in sorted(strata):
            ranked = sorted(strata[label], key=lambda cell: _rank(cell, seed))
            take = ranked[: given[label]]
            drawn.extend(take)
            class_drawn += len(take)
            strata_out.append(
                StratumAllocation(
                    doc_class=doc_class,
                    stratum=f"{label[0]}/{label[1]}",
                    subclass=label[0],
                    field=label[1],
                    pooled=label[0] == POOLED,
                    cells=sizes[label],
                    drawn=len(take),
                )
            )
        classes.append(
            ClassAllocation(doc_class=doc_class, cells=len(members), target=target, drawn=class_drawn)
        )
    return AuditDraw(seed=seed, cells=tuple(drawn), classes=tuple(classes), strata=tuple(strata_out))


AUDIT_MANIFEST_SCHEMA = "mailroom.gate_audit_manifest/v1"


def audit_manifest(
    draw: AuditDraw, policy: AuditPolicy, input_cells: Iterable[Cell], *, registry_sha256: str, split: str
) -> dict[str, object]:
    """The record of one draw: seed, the split the round drew from (refused unless allowed),
    policy (entry ids and values, and the registry file's hash),
    the hashes of the input and drawn cell lists, and the allocation per class and stratum. Ids,
    counts and hashes only; the same inputs give the same manifest."""
    check_split(split)
    return {
        "schema": AUDIT_MANIFEST_SCHEMA,
        "seed": draw.seed,
        "split": split,
        "policy": {
            POLICY_IDS["rate"]: str(policy.rate),
            POLICY_IDS["min_per_class"]: policy.min_per_class,
            POLICY_IDS["stratum_min_cells"]: policy.stratum_min_cells,
        },
        "registry_sha256": registry_sha256,
        "input_cells_sha256": cells_sha256(input_cells),
        "audit_cells_sha256": cells_sha256(draw.cells),
        "classes": [
            {"doc_class": c.doc_class, "cells": c.cells, "target": c.target, "drawn": c.drawn}
            for c in draw.classes
        ],
        "strata": [
            {
                "doc_class": s.doc_class,
                "stratum": s.stratum,
                "subclass": s.subclass,
                "field": s.field,
                "pooled": s.pooled,
                "cells": s.cells,
                "drawn": s.drawn,
            }
            for s in draw.strata
        ],
    }
