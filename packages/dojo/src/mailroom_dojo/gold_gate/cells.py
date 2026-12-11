"""Gate cells: the list of (document, field) candidates a gold gate round reviews (gold gate plan, G6).

A cell is ``{round_id, document_id, doc_class, subclass, field, schema_id, candidate_hash,
source_tier, source_rank}``. It names a candidate value by its hash only, never by the value, so
the cell list can be committed and handed to the sandbox (S5) as the round's contract.

- ``candidate_hash`` is the lowercase hex sha256 of the candidate value's text, UTF-8 encoded,
  exactly as the promotion queue's ``value`` cell holds it (no trimming, no JSON re-encoding).
  A list or number value is hashed as the JSON text the queue wrote. The hash is for integrity
  (the packet's value must be the cell's value), not for secrecy: a short value can be guessed
  by hashing candidates.
- ``source_tier`` is ``silver`` for every rc.19 candidate (ADR-0011: nothing outside a signed
  round is gold).
- ``source_rank`` orders where the candidate came from, lower first, from the queue's ``reason``:
  ``near_gold_reviewed`` 1, ``near_gold_two_pass`` 2, ``multi_source_unanimous`` 3, anything else 9
  (the plan puts the near-gold value first where one exists).
- Every id is a token: ``round_id`` matches ``[A-Za-z0-9_.-]+`` without ``..``; document ids,
  classes, subclasses, fields and schema ids match ``[A-Za-z0-9][A-Za-z0-9_.@/:-]*``. An empty or
  other id is refused when the cell is built, never later.

**Where the candidates come from, and what that leaves out.** The input is the rc.19 promotion
queue (the format of ``docs/label-roadmap/2026-12-04/silver_promotion_queue_without_heldout.csv``,
on ``main`` since #95). That queue applies the
promotion-candidate rule that is still a pending owner ruling on tracker #25 (ruling 1), so the
round's population is a guess until that ruling and G4 (the staged rc.19 snapshot) land: Hub
cells and rc.19 values the queue did not promote are not in it. Without a selection file, only
rows with ``selection_status == selected`` and ``schema_role`` ``core`` or ``family_add`` are
kept (placeholder selections and ``not_in_schema`` or ``candidate`` rows are left out); with one
(the core-field review queue, PR #98), its ``round_eligible == yes`` rows decide.

:func:`build_cells` refuses any split but ``dev`` (the first rounds cover ``dev`` only,
``.claude/rules/label-work.md``), refuses a candidate on a ``heldout`` or ``heldout-retired``
document (the split list is read only to refuse them), refuses a candidate whose row names another
set than the committed assignment, and leaves out candidates on other splits and cells that are
already gold. Cells serialise as canonical JSON (sorted keys), one per line, in a stable order.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from types import MappingProxyType
from typing import Any

from mailroom_common.errors import IntegrityError, MailroomError
from mailroom_common.hashing import hash_obj, sha256_hex
from mailroom_common.jsonl import iter_jsonl, write_jsonl_atomic
from mailroom_dojo.fit import read_splits

__all__ = [
    "ALLOWED_SPLITS",
    "HELD_OUT_SETS",
    "QUEUE_COLUMNS",
    "ROUND_SCHEMA_ROLES",
    "SOURCE_RANKS",
    "Candidate",
    "Cell",
    "CellBuild",
    "GateInputError",
    "build_cell_list",
    "build_cells",
    "candidate_hash",
    "cells_sha256",
    "check_round_id",
    "check_split",
    "check_token",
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
#: Without a selection file, the queue rows a round keeps: selected, and in the schema.
ROUND_SELECTION_STATUS = "selected"
ROUND_SCHEMA_ROLES = frozenset({"core", "family_add"})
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
    "schema_role",
    "selection_status",
)
SELECT_COLUMNS = ("review_order", "round_eligible", "doc_id", "field")
ROUND_ID = re.compile(r"[A-Za-z0-9_.-]+")
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.@/:-]*")
SHA256_HEX = re.compile(r"[0-9a-f]{64}")
TOKEN_KEYS = ("document_id", "doc_class", "subclass", "field", "schema_id", "source_tier")


class GateInputError(MailroomError):
    """A gate round input is refused: a held-out document, a split the round may not draw from,
    a duplicate cell, an id that is not a token, or a malformed file."""

    code = "gate_input_error"


def check_round_id(round_id: object) -> str:
    """A round id is ``[A-Za-z0-9_.-]+`` without ``..`` (it names a folder later)."""
    if not isinstance(round_id, str) or not ROUND_ID.fullmatch(round_id) or ".." in round_id:
        length = len(round_id) if isinstance(round_id, str) else None
        raise GateInputError("a round id must match [A-Za-z0-9_.-]+ without '..'", length=length)
    return round_id


def check_token(value: object, key: str, **where: Any) -> str:
    """``value`` if it is a token (``[A-Za-z0-9][A-Za-z0-9_.@/:-]*``); otherwise a refusal that
    names the key, its length and ``where`` (a line or row number), never the value."""
    if not isinstance(value, str) or not TOKEN.fullmatch(value):
        length = len(value) if isinstance(value, str) else None
        raise GateInputError("an id must be a token", key=key, length=length, **where)
    return value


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
    schema_role: str = "core"
    selection_status: str = "selected"
    line: int = 0

    @property
    def key(self) -> tuple[str, str]:
        return (self.document_id, self.field)


@dataclass(frozen=True)
class Cell:
    """One gate cell: a candidate named by its hash, with where it came from. Every id is checked
    when the cell is made (the module docstring's token rules)."""

    round_id: str
    document_id: str
    doc_class: str
    subclass: str
    field: str
    schema_id: str
    candidate_hash: str
    source_tier: str
    source_rank: int

    def __post_init__(self) -> None:
        check_round_id(self.round_id)
        for name in TOKEN_KEYS:
            value = getattr(self, name)
            if not isinstance(value, str) or not TOKEN.fullmatch(value):
                length = len(value) if isinstance(value, str) else None
                raise GateInputError("a cell id must be a token", key=name, length=length)
        if not isinstance(self.candidate_hash, str) or not SHA256_HEX.fullmatch(self.candidate_hash):
            raise GateInputError(
                "a cell's candidate_hash must be 64 lowercase hex", document_id=self.document_id
            )
        if not isinstance(self.source_rank, int) or isinstance(self.source_rank, bool):
            raise GateInputError("a cell's source_rank must be a whole number", document_id=self.document_id)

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
        try:
            return cls(**data)
        except GateInputError as error:
            raise GateInputError(error.message, **{**error.context, **context}) from None


@dataclass(frozen=True)
class CellBuild:
    """The cells of a round and what :func:`build_cell_list` counted on the way."""

    cells: list[Cell]
    candidates: int
    on_split: int
    not_in_round: int
    gold_left_out: int
    selected_off_split: int = 0


def candidate_hash(value: str) -> str:
    """The sha256 of a candidate value's queue text, UTF-8 encoded (the module docstring's form)."""
    return sha256_hex(value.encode("utf-8"))


def _source_rank(reason: str) -> int:
    return SOURCE_RANKS.get(reason, OTHER_SOURCE_RANK)


def check_split(split: str) -> None:
    """Refuse a split this stage does not allow a round to draw from (only ``ALLOWED_SPLITS``)."""
    if split not in ALLOWED_SPLITS:
        raise GateInputError(
            "a gate round draws from dev only in this stage; the owner opens any other split",
            allowed=list(ALLOWED_SPLITS),
        )


def _in_round_without_selection(candidate: Candidate) -> bool:
    return (
        candidate.selection_status == ROUND_SELECTION_STATUS and candidate.schema_role in ROUND_SCHEMA_ROLES
    )


def build_cell_list(
    candidates: Iterable[Candidate],
    assignments: Mapping[str, str],
    *,
    split: str,
    round_id: str,
    existing_gold: Iterable[tuple[str, str]] = (),
    selection: Sequence[tuple[str, str]] | None = None,
) -> CellBuild:
    """The round's cells from the queue's candidates, with counts of what was left out.

    ``assignments`` maps a document id to its committed set (:func:`load_assignments`).
    Every candidate is checked before any is kept: a held-out or retired document, a document
    with no assignment, a row whose set differs from its assignment and a (document, field) given
    twice are refused. Candidates on another split are left out. With ``selection`` (an ordered
    list of (document, field) keys) only those cells are kept, in that order, and a selected key
    with no candidate is refused; without it only selected rows of a core or family-add field are
    kept, sorted by (document_id, field). Of the cells that would be kept, those in
    ``existing_gold`` are left out and counted.
    """
    check_split(split)
    check_round_id(round_id)
    gold = set(existing_gold)
    seen: set[tuple[str, str]] = set()
    candidate_list = list(candidates)
    on_split: dict[tuple[str, str], Candidate] = {}
    for candidate in candidate_list:
        for key in ("document_id", "doc_class", "subclass", "field", "schema_id", "set_name"):
            check_token(getattr(candidate, key), key, line=candidate.line)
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
                assigned=assigned,
                **where,
            )
        if assigned == split:
            on_split[candidate.key] = candidate
    if selection is None:
        wanted = [key for key in sorted(on_split) if _in_round_without_selection(on_split[key])]
    selected_off_split = 0
    if selection is not None:
        wanted = []
        chosen: set[tuple[str, str]] = set()
        for number, key in enumerate(selection, start=1):
            check_token(key[0], "doc_id", selection_row=number)
            check_token(key[1], "field", selection_row=number)
            if key in chosen:
                raise GateInputError(
                    "a (document, field) is selected twice", document_id=key[0], field=key[1]
                )
            chosen.add(key)
            if key not in seen:
                raise GateInputError(
                    "a selected cell has no candidate in the queue", document_id=key[0], field=key[1]
                )
            if key in on_split:
                wanted.append(key)
            else:
                selected_off_split += 1
    cells = []
    for key in wanted:
        if key in gold:
            continue
        candidate = on_split[key]
        cells.append(
            Cell(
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
        )
    return CellBuild(
        cells=cells,
        candidates=len(candidate_list),
        on_split=len(on_split),
        not_in_round=len(on_split) - len(wanted),
        gold_left_out=len(wanted) - len(cells),
        selected_off_split=selected_off_split,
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
    """The cells of :func:`build_cell_list`, without its counts."""
    return build_cell_list(
        candidates,
        assignments,
        split=split,
        round_id=round_id,
        existing_gold=existing_gold,
        selection=selection,
    ).cells


def refuse_outside_split(cells: Iterable[Cell], assignments: Mapping[str, str], *, split: str) -> None:
    """Refuse a cell list holding a document outside ``split`` (a held-out one above all), so a
    hand-made cell file cannot carry held-out documents into a sample or a packet."""
    check_split(split)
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
    (rows whose ``reviewer.model`` is ``human``: the legacy desk decisions read as gold). The
    caller checks that the snapshot is the one the client profile pins (``gate_round.py`` does)."""
    gold: set[tuple[str, str]] = set()
    for number, row in _jsonl_rows(decisions_path):
        if not isinstance(row, dict):
            raise GateInputError(
                "a decision row must be an object", path=Path(decisions_path).name, row=number
            )
        reviewer = row.get("reviewer")
        if isinstance(reviewer, dict) and reviewer.get("model") == "human":
            if not isinstance(row.get("doc_id"), str) or not isinstance(row.get("field"), str):
                raise GateInputError(
                    "a human decision needs doc_id and field", path=Path(decisions_path).name, row=number
                )
            gold.add((row["doc_id"], row["field"]))
    return gold


_EXTRA = "\x00extra"
ORDER = re.compile(r"[0-9]+")


def _read_csv(path: str | Path, required: Sequence[str]) -> list[tuple[int, dict[str, str]]]:
    """``(line number, row)`` for each row. A missing column, a row with more or fewer cells than
    the header, and a row the csv module cannot read (a field over its size limit, say) are
    refused by line number, never by content."""
    name = Path(path).name
    rows: list[tuple[int, dict[str, str]]] = []
    with open(path, encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle, restkey=_EXTRA)
        try:
            missing = [column for column in required if column not in (reader.fieldnames or [])]
            if missing:
                raise GateInputError("a gate input CSV lacks columns", path=name, missing=missing)
            for row in reader:
                if _EXTRA in row or any(value is None for value in row.values()):
                    raise GateInputError(
                        "a CSV row has more or fewer cells than the header", path=name, line=reader.line_num
                    )
                rows.append((reader.line_num, row))
        except csv.Error:
            raise GateInputError("a CSV row cannot be read", path=name, after_line=reader.line_num) from None
    return rows


def _jsonl_rows(path: str | Path) -> Iterator[tuple[int, Any]]:
    """``(row number, value)`` for each JSON line; a line that does not parse (bad JSON, a
    duplicated key, nested too deeply) is refused by file and line, never quoting its text."""
    rows = iter_jsonl(path)
    number = 0
    while True:
        try:
            row = next(rows)
        except StopIteration:
            return
        except RecursionError:
            raise GateInputError(
                "a JSON line nests too deeply", path=Path(path).name, row=number + 1
            ) from None
        except IntegrityError as error:
            # The parser's reason can quote the line's own text (a duplicated key): name the line only.
            raise GateInputError(
                "a JSON line cannot be read", path=Path(path).name, line=error.context.get("line")
            ) from None
        number += 1
        yield number, row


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
            schema_role=row["schema_role"],
            selection_status=row["selection_status"],
            line=line,
        )
        for line, row in _read_csv(path, QUEUE_COLUMNS)
    ]


def read_selection(path: str | Path) -> list[tuple[str, str]]:
    """The core-field review queue's ``round_eligible == yes`` keys, in ``review_order``."""
    eligible: list[tuple[int, tuple[str, str]]] = []
    for number, row in _read_csv(path, SELECT_COLUMNS):
        if row["round_eligible"] != "yes":
            continue
        if not ORDER.fullmatch(row["review_order"]):
            raise GateInputError("review_order must be ASCII digits", path=Path(path).name, line=number)
        key = (
            check_token(row["doc_id"], "doc_id", path=Path(path).name, line=number),
            check_token(row["field"], "field", path=Path(path).name, line=number),
        )
        eligible.append((int(row["review_order"]), key))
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
    for number, row in _jsonl_rows(path):
        cell = Cell.from_dict(row, where={"path": Path(path).name, "row": number})
        if cell.key in keys:
            raise GateInputError("a cell appears twice", path=Path(path).name, row=number)
        keys.add(cell.key)
        cells.append(cell)
    return cells


def cells_sha256(cells: Iterable[Cell]) -> str:
    """The hash of a cell list, independent of its order (sorted by (document_id, field))."""
    return hash_obj([cell.to_dict() for cell in sorted(cells, key=lambda cell: cell.key)])
