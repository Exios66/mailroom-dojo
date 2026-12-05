"""Gate cells: the list of (document, field) candidates a gold gate round reviews (gold gate plan, G6).

A cell is ``{round_id, document_id, doc_class, subclass, field, schema_id, candidate_hash,
source_tier, source_rank}``. It names a candidate value by its hash only, never by the value, so
the cell list can be committed and handed to the sandbox (S5) as the round's contract.

- ``candidate_hash`` is the lowercase hex sha256 of the candidate value's text, UTF-8 encoded,
  exactly as the promotion queue's ``value`` cell holds it (no trimming, no JSON re-encoding).
  A list or number value is hashed as the JSON text the queue wrote.
- ``source_tier`` is ``silver`` for every rc.19 candidate (ADR-0011: nothing outside a signed
  round is gold).
- ``source_rank`` orders where the candidate came from, lower first, from the queue's ``reason``:
  ``near_gold_reviewed`` 1, ``near_gold_two_pass`` 2, ``multi_source_unanimous`` 3, anything else 9
  (the plan puts the near-gold value first where one exists).

:func:`build_cells` refuses any split but ``dev`` (the first rounds cover ``dev`` only,
``.claude/rules/label-work.md``), refuses a candidate on a ``heldout`` or ``heldout-retired``
document (the split list is read only to refuse them), refuses a candidate whose row names another
set than the committed assignment, and leaves out candidates on other splits and cells that are
already gold. Cells serialise as canonical JSON (sorted keys), one per line, in a stable order.
"""

from __future__ import annotations

import csv
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from types import MappingProxyType
from typing import Any

from mailroom_common.errors import MailroomError
from mailroom_common.hashing import hash_obj, sha256_hex
from mailroom_common.jsonl import iter_jsonl, write_jsonl_atomic
from mailroom_dojo.fit import read_splits

__all__ = [
    "ALLOWED_SPLITS",
    "HELD_OUT_SETS",
    "QUEUE_COLUMNS",
    "SOURCE_RANKS",
    "Candidate",
    "Cell",
    "GateInputError",
    "build_cells",
    "candidate_hash",
    "cells_sha256",
    "load_assignments",
    "load_existing_gold",
    "read_cells",
    "read_queue",
    "read_selection",
    "refuse_outside_split",
    "write_cells",
]

#: The splits a round may draw from in this stage (the owner opens any other).
ALLOWED_SPLITS = ("dev",)
#: Sets whose documents are never put in a cell, sampled or packed.
HELD_OUT_SETS = frozenset({"heldout", "heldout-retired"})
#: The rank of a candidate's source, from the queue's ``reason`` (lower is preferred).
SOURCE_RANKS: Mapping[str, int] = MappingProxyType(
    {
        "near_gold_reviewed": 1,
        "near_gold_two_pass": 2,
        "multi_source_unanimous": 3,
    }
)
OTHER_SOURCE_RANK = 9
SOURCE_TIER = "silver"
#: The columns the rc.19 promotion queue must carry (more are allowed and ignored).
QUEUE_COLUMNS = (
    "doc_id",
    "doc_class",
    "subclass",
    "field",
    "runbook_v2_set",
    "value",
    "reason",
    "schema_lineage",
)
SELECT_COLUMNS = ("review_order", "round_eligible", "doc_id", "field")


class GateInputError(MailroomError):
    """A gate round input is refused: a held-out document, a split the round may not draw from,
    a duplicate cell, or a malformed file."""

    code = "gate_input_error"


@dataclass(frozen=True)
class Candidate:
    """One candidate value from the promotion queue (the value stays out of every cell)."""

    document_id: str
    doc_class: str
    subclass: str
    field: str
    set_name: str
    value: str
    reason: str
    schema_id: str

    @property
    def key(self) -> tuple[str, str]:
        return (self.document_id, self.field)


@dataclass(frozen=True)
class Cell:
    """One gate cell: a candidate named by its hash, with where it came from."""

    round_id: str
    document_id: str
    doc_class: str
    subclass: str
    field: str
    schema_id: str
    candidate_hash: str
    source_tier: str
    source_rank: int

    @property
    def key(self) -> tuple[str, str]:
        return (self.document_id, self.field)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Any, *, where: Mapping[str, Any] | None = None) -> Cell:
        """A cell from its dictionary; a missing, extra or mistyped key is refused."""
        context = dict(where or {})
        names = {item.name for item in fields(cls)}
        if not isinstance(data, dict) or set(data) != names:
            raise GateInputError("a cell needs exactly the cell keys", expected=sorted(names), **context)
        for name in names - {"source_rank"}:
            if not isinstance(data[name], str) or not data[name]:
                raise GateInputError("a cell key must be a non-empty string", key=name, **context)
        if not isinstance(data["source_rank"], int) or isinstance(data["source_rank"], bool):
            raise GateInputError("a cell's source_rank must be a whole number", **context)
        return cls(**data)


def candidate_hash(value: str) -> str:
    """The sha256 of a candidate value's queue text, UTF-8 encoded (the module docstring's form)."""
    return sha256_hex(value.encode("utf-8"))


def _source_rank(reason: str) -> int:
    return SOURCE_RANKS.get(reason, OTHER_SOURCE_RANK)


def _check_split(split: str) -> None:
    if split not in ALLOWED_SPLITS:
        raise GateInputError(
            "a gate round draws from dev only in this stage; the owner opens any other split",
            split=split,
            allowed=list(ALLOWED_SPLITS),
        )


def build_cells(
    candidates: Iterable[Candidate],
    assignments: Mapping[str, str],
    *,
    split: str,
    round_id: str,
    existing_gold: Iterable[tuple[str, str]] = (),
    selection: Sequence[tuple[str, str]] | None = None,
) -> list[Cell]:
    """The round's cells from the queue's candidates.

    ``assignments`` maps a document id to its committed set (:func:`load_assignments`).
    Every candidate is checked before any is kept: a held-out or retired document, a document
    with no assignment, a row whose set differs from its assignment and a (document, field) given
    twice are refused. Candidates on another split and cells in ``existing_gold`` are left out.
    With ``selection`` (an ordered list of (document, field) keys) only those cells are kept, in
    that order; a selected key with no candidate is refused. Without it cells are sorted by
    (document_id, field).
    """
    _check_split(split)
    if not round_id:
        raise GateInputError("a gate round needs a round id")
    gold = set(existing_gold)
    seen: set[tuple[str, str]] = set()
    kept: dict[tuple[str, str], Cell] = {}
    for candidate in candidates:
        where = {"document_id": candidate.document_id, "field": candidate.field}
        if candidate.key in seen:
            raise GateInputError("a (document, field) appears twice among the candidates", **where)
        seen.add(candidate.key)
        assigned = assignments.get(candidate.document_id)
        if assigned is None:
            raise GateInputError("a candidate's document has no split assignment", **where)
        if assigned in HELD_OUT_SETS or candidate.set_name in HELD_OUT_SETS:
            raise GateInputError("a candidate on a held-out document is refused", assigned=assigned, **where)
        if candidate.set_name != assigned:
            raise GateInputError(
                "a candidate's set differs from its committed assignment",
                row_set=candidate.set_name,
                assigned=assigned,
                **where,
            )
        if assigned != split or candidate.key in gold:
            continue
        if not candidate.schema_id:
            raise GateInputError("a candidate needs a schema id (schema_lineage)", **where)
        kept[candidate.key] = Cell(
            round_id=round_id,
            document_id=candidate.document_id,
            doc_class=candidate.doc_class,
            subclass=candidate.subclass,
            field=candidate.field,
            schema_id=candidate.schema_id,
            candidate_hash=candidate_hash(candidate.value),
            source_tier=SOURCE_TIER,
            source_rank=_source_rank(candidate.reason),
        )
    if selection is None:
        return [kept[key] for key in sorted(kept)]
    order: list[Cell] = []
    chosen: set[tuple[str, str]] = set()
    for key in selection:
        if key in chosen:
            raise GateInputError("a (document, field) is selected twice", document_id=key[0], field=key[1])
        chosen.add(key)
        if key in kept:
            order.append(kept[key])
        elif key not in seen:
            raise GateInputError(
                "a selected cell has no candidate in the queue", document_id=key[0], field=key[1]
            )
    return order


def refuse_outside_split(cells: Iterable[Cell], assignments: Mapping[str, str], *, split: str) -> None:
    """Refuse a cell list holding a document outside ``split`` (a held-out one above all), so a
    hand-made cell file cannot carry held-out documents into a sample or a packet."""
    _check_split(split)
    for cell in cells:
        assigned = assignments.get(cell.document_id)
        if assigned in HELD_OUT_SETS:
            raise GateInputError("a cell on a held-out document is refused", document_id=cell.document_id)
        if assigned != split:
            raise GateInputError(
                "a cell's document is not on the round's split",
                document_id=cell.document_id,
                assigned=assigned,
            )


def load_assignments(splits_dir: str | Path) -> dict[str, str]:
    """``{document id: set}`` from ``assignments.jsonl`` in ``splits_dir``, with every id in a
    ``*-retired.ids`` list beside it set to ``heldout-retired`` (the retired list overrides)."""
    assignments, retired = read_splits(Path(splits_dir) / "assignments.jsonl")
    for document_id in retired:
        assignments[document_id] = "heldout-retired"
    return assignments


def load_existing_gold(decisions_path: str | Path) -> set[tuple[str, str]]:
    """The (document, field) pairs a person decided in a review snapshot's ``decisions.jsonl``
    (rows whose ``reviewer.model`` is ``human``: the legacy desk decisions read as gold)."""
    gold: set[tuple[str, str]] = set()
    for number, row in enumerate(iter_jsonl(decisions_path), start=1):
        if not isinstance(row, dict):
            raise GateInputError("a decision row must be an object", path=str(decisions_path), row=number)
        reviewer = row.get("reviewer")
        if isinstance(reviewer, dict) and reviewer.get("model") == "human":
            if not isinstance(row.get("doc_id"), str) or not isinstance(row.get("field"), str):
                raise GateInputError(
                    "a human decision needs doc_id and field", path=str(decisions_path), row=number
                )
            gold.add((row["doc_id"], row["field"]))
    return gold


def _read_csv(path: str | Path, required: Sequence[str]) -> list[dict[str, str]]:
    with open(path, encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = [name for name in required if name not in (reader.fieldnames or [])]
        if missing:
            raise GateInputError("a gate input CSV lacks columns", path=Path(path).name, missing=missing)
        return list(reader)


def read_queue(path: str | Path) -> list[Candidate]:
    """The promotion queue's rows as candidates (``schema_lineage`` becomes the schema id)."""
    return [
        Candidate(
            document_id=row["doc_id"],
            doc_class=row["doc_class"],
            subclass=row["subclass"],
            field=row["field"],
            set_name=row["runbook_v2_set"],
            value=row["value"],
            reason=row["reason"],
            schema_id=row["schema_lineage"],
        )
        for row in _read_csv(path, QUEUE_COLUMNS)
    ]


def read_selection(path: str | Path) -> list[tuple[str, str]]:
    """The core-field review queue's ``round_eligible == yes`` keys, in ``review_order``."""
    rows = _read_csv(path, SELECT_COLUMNS)
    eligible: list[tuple[int, tuple[str, str]]] = []
    for number, row in enumerate(rows, start=2):
        if row["round_eligible"] != "yes":
            continue
        try:
            order = int(row["review_order"])
        except ValueError:
            raise GateInputError(
                "review_order must be a whole number", path=Path(path).name, line=number
            ) from None
        eligible.append((order, (row["doc_id"], row["field"])))
    orders = [order for order, _ in eligible]
    if len(set(orders)) != len(orders):
        raise GateInputError("review_order repeats among the eligible rows", path=Path(path).name)
    return [key for _, key in sorted(eligible)]


def write_cells(path: str | Path, cells: Iterable[Cell]) -> int:
    """Write cells as canonical JSON Lines (sorted keys), in the given order; return the count."""
    return write_jsonl_atomic(path, (cell.to_dict() for cell in cells))


def read_cells(path: str | Path) -> list[Cell]:
    """Read a cell file written by :func:`write_cells`; a malformed or duplicate cell is refused."""
    cells: list[Cell] = []
    keys: set[tuple[str, str]] = set()
    for number, row in enumerate(iter_jsonl(path), start=1):
        cell = Cell.from_dict(row, where={"path": Path(path).name, "row": number})
        if cell.key in keys:
            raise GateInputError("a cell appears twice", path=Path(path).name, row=number)
        keys.add(cell.key)
        cells.append(cell)
    return cells


def cells_sha256(cells: Iterable[Cell]) -> str:
    """The hash of a cell list, independent of its order (sorted by (document_id, field))."""
    return hash_obj([cell.to_dict() for cell in sorted(cells, key=lambda cell: cell.key)])
