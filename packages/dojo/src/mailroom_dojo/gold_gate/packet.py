"""The blind review packet: what a person fills in for a gate round (gold gate design, section 3).

A person sees the document and the candidate value only. So a packet row carries an opaque
``item_id``, the document id, its class, subclass and field, the candidate value, and four empty
columns for the person: ``decision`` (``keep``, ``correct`` or ``unsure``), ``corrected_value``,
``note`` and ``reviewer_initials``. It never carries the candidate's source, tier or rank, the
queue's reason or agreement, any model verdict, or the queue (audit or disagreement) the cell came
from, and it never fills in a decision or initials.

- ``item_id`` is ``item-`` and the first 16 hex characters of the sha256 of
  ``[round_id, seed, document_id, field]``: stable for a round and seed, and unreadable without them.
- Rows are sorted by ``item_id``, which is a seeded hash, so their order says nothing about the
  queue or source a cell came from.
- The manifest holds the round id, the seed, the item count, the allowed decisions, the sha256 of
  the cell list (:func:`~mailroom_dojo.gold_gate.cells.cells_sha256`), the sha256 of the packet
  CSV bytes as written, a note on opening the CSV, and the ``item_id`` -> cell key map (document
  id, field, candidate hash): ids and hashes only, no value.
- ``candidate_value`` is written exactly as the queue holds it. Open ``packet.csv`` with every
  column as text: a value starting with ``=``, ``+``, ``-`` or ``@`` would otherwise be read by a
  spreadsheet as a formula. Values are never altered to prevent that.
- Both files are written to temporary files first and renamed into place, the manifest last.
  The manifest may be committed; the CSV holds values and stays out of git (the project's shared
  files hold it, ``.claude/rules/label-work.md``).
"""

from __future__ import annotations

import csv
import io
import json
import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mailroom_common.hashing import hash_obj, sha256_hex
from mailroom_dojo.fit import write_text_atomic

from .cells import Cell, GateInputError, candidate_hash, cells_sha256, check_round_id, check_split

__all__ = [
    "DECISIONS",
    "MANIFEST_SCHEMA",
    "PACKET_COLUMNS",
    "PERSON_COLUMNS",
    "Packet",
    "build_packet",
    "item_id",
    "write_packet",
]

MANIFEST_SCHEMA = "mailroom.gate_packet_manifest/v1"
#: The answers a person may give in ``decision``.
DECISIONS = ("keep", "correct", "unsure")
#: The columns a person fills in; always empty in a written packet.
PERSON_COLUMNS = ("decision", "corrected_value", "note", "reviewer_initials")
#: Every packet column, in order. Nothing else is written.
PACKET_COLUMNS = (
    "item_id",
    "document_id",
    "doc_class",
    "subclass",
    "field",
    "candidate_value",
    *PERSON_COLUMNS,
)
#: The manifest's note on opening the CSV (values are never altered).
OPEN_AS_TEXT_NOTE = (
    "open packet.csv with every column as text: a candidate_value starting with = + - or @ "
    "would otherwise be read by a spreadsheet as a formula"
)
PACKET_FILE = "packet.csv"
MANIFEST_FILE = "manifest.json"
#: Created exclusively while a packet is being written, so two writers never share a directory.
LOCK_FILE = ".packet.lock"


def item_id(round_id: str, seed: int, document_id: str, field: str) -> str:
    """The opaque, stable id of one packet item."""
    return "item-" + hash_obj([round_id, str(seed), document_id, field])[:16]


@dataclass(frozen=True)
class Packet:
    """A packet's rows (in written order) and its manifest."""

    rows: tuple[dict[str, str], ...]
    manifest: dict[str, Any]

    def csv_text(self) -> str:
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=PACKET_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(self.rows)
        return buffer.getvalue()


def build_packet(
    cells: Iterable[Cell], values: Mapping[tuple[str, str], str], *, round_id: str, seed: int, split: str
) -> Packet:
    """The blind packet for ``cells``, with each candidate value looked up in ``values``
    (``(document_id, field) -> value text``). A cell of another round, a missing value, a value
    whose hash differs from the cell's ``candidate_hash`` and a duplicate cell are refused. The
    manifest records ``split``, the split the round drew from, refused unless this stage allows it."""
    check_split(split)
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise GateInputError("the packet seed must be a whole number")
    check_round_id(round_id)
    cell_list = list(cells)
    rows: list[dict[str, str]] = []
    items: dict[str, dict[str, str]] = {}
    keys: set[tuple[str, str]] = set()
    for cell in cell_list:
        where = {"document_id": cell.document_id, "field": cell.field}
        if cell.round_id != round_id:
            raise GateInputError("a cell belongs to another round", cell_round=cell.round_id, **where)
        if cell.key in keys:
            raise GateInputError("a cell appears twice", **where)
        keys.add(cell.key)
        value = values.get(cell.key)
        if value is None:
            raise GateInputError("a cell has no candidate value in the queue", **where)
        if candidate_hash(value) != cell.candidate_hash:
            raise GateInputError("a candidate value no longer matches its cell's hash", **where)
        identifier = item_id(round_id, seed, cell.document_id, cell.field)
        if identifier in items:
            raise GateInputError("two cells share an item id", item_id=identifier)
        items[identifier] = {
            "document_id": cell.document_id,
            "field": cell.field,
            "candidate_hash": cell.candidate_hash,
        }
        rows.append(
            {
                "item_id": identifier,
                "document_id": cell.document_id,
                "doc_class": cell.doc_class,
                "subclass": cell.subclass,
                "field": cell.field,
                "candidate_value": value,
                **{column: "" for column in PERSON_COLUMNS},
            }
        )
    rows.sort(key=lambda row: row["item_id"])
    manifest: dict[str, Any] = {
        "schema": MANIFEST_SCHEMA,
        "round_id": round_id,
        "seed": seed,
        "split": split,
        "items": len(rows),
        "decisions": list(DECISIONS),
        "open_as_text": OPEN_AS_TEXT_NOTE,
        "cells_sha256": cells_sha256(cell_list),
        "item_cells": dict(sorted(items.items())),
    }
    return Packet(rows=tuple(rows), manifest=manifest)


def write_packet(packet: Packet, out_dir: str | Path) -> tuple[Path, Path, dict[str, Any]]:
    """Write ``packet.csv`` and ``manifest.json`` into ``out_dir`` (created if needed), each through a
    fsynced temporary file, a rename and a folder fsync (``fit.write_text_atomic``), the manifest
    last. The manifest written gains
    ``packet_csv_sha256``, the hash of the CSV bytes written; it is returned with the two paths.
    An existing packet there is refused, never overwritten. The directory is claimed first by
    creating ``LOCK_FILE`` exclusively, so a second writer that starts mid-write is refused rather
    than racing past the existence check; the lock is removed when the write ends, and one left by
    a crash refuses the directory until a person removes it. Where the directory may be is the
    caller's check."""
    directory = Path(out_dir)
    directory.mkdir(parents=True, exist_ok=True)
    csv_path, manifest_path = directory / PACKET_FILE, directory / MANIFEST_FILE
    lock_path = directory / LOCK_FILE
    try:
        os.close(os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644))
    except FileExistsError:
        raise GateInputError(
            "a packet write is in progress here, or one was interrupted; choose a new directory",
            file=LOCK_FILE,
        ) from None
    try:
        for path in (csv_path, manifest_path):
            if path.exists():
                raise GateInputError(
                    "a packet is already written here; choose a new directory", file=path.name
                )
        csv_text = packet.csv_text()
        manifest = {**packet.manifest, "packet_csv_sha256": sha256_hex(csv_text.encode("utf-8"))}
        write_text_atomic(csv_text, csv_path)
        write_text_atomic(json.dumps(manifest, indent=2, sort_keys=True) + "\n", manifest_path)
    finally:
        lock_path.unlink(missing_ok=True)
    return csv_path, manifest_path, manifest
