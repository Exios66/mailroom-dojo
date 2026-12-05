"""The blind review packet: blind, never prefilled, tied to its cells by hash, written safely (G6)."""

from __future__ import annotations

import csv
import io
import json
import random

import pytest

import mailroom_dojo.gold_gate.packet as packet_module
from gold_gate_testkit import (
    ROUND,
    make_cell,
    value_for,
)
from mailroom_common.hashing import sha256_hex
from mailroom_dojo.gold_gate import (
    DECISIONS,
    PACKET_COLUMNS,
    PERSON_COLUMNS,
    GateInputError,
    build_packet,
    candidate_hash,
    cells_sha256,
    item_id,
    write_packet,
)

#: Words and keys that would tell a reviewer where a candidate came from, or how a model judged it.
FORBIDDEN = (
    "source_tier",
    "source_rank",
    "silver",
    "chosen_source",
    "agreeing_sources",
    "agreement",
    "reason",
    "near_gold",
    "multi_source",
    "verdict",
    "audit",
    "disagreement",
    "queue",
    "model",
    "source_x",
)


def cells_and_values(count=12):
    cells = [make_cell(f"DOC-{index:03d}", field=f"f_{index % 3}") for index in range(count)]
    return cells, {cell.key: value_for(*cell.key) for cell in cells}


def test_the_packet_is_blind_to_source_tier_rank_verdict_and_queue():
    """A row carries the packet columns only; nothing names a source, tier, rank, verdict or queue."""
    cells, values = cells_and_values()
    packet = build_packet(cells, values, round_id=ROUND, seed=11)
    text = packet.csv_text() + json.dumps(packet.manifest)
    assert all(tuple(row) == PACKET_COLUMNS for row in packet.rows)
    assert next(csv.reader(io.StringIO(packet.csv_text()))) == list(PACKET_COLUMNS)
    found = [word for word in FORBIDDEN if word in text]
    assert found == []


def test_the_person_columns_are_never_prefilled():
    """decision, corrected_value, note and reviewer_initials are empty in every row."""
    cells, values = cells_and_values()
    packet = build_packet(cells, values, round_id=ROUND, seed=11)
    assert {row[column] for row in packet.rows for column in PERSON_COLUMNS} == {""}


def test_each_value_matches_its_cell_hash_and_a_changed_value_is_refused():
    """The packet's value hashes to the cell's candidate_hash; a value changed since the cells is refused."""
    cells, values = cells_and_values()
    packet = build_packet(cells, values, round_id=ROUND, seed=11)
    by_key = {cell.key: cell for cell in cells}
    for row in packet.rows:
        cell = by_key[(row["document_id"], row["field"])]
        assert candidate_hash(row["candidate_value"]) == cell.candidate_hash
        assert packet.manifest["item_cells"][row["item_id"]]["candidate_hash"] == cell.candidate_hash
    values[cells[0].key] = "a different value"
    with pytest.raises(GateInputError, match="no longer matches"):
        build_packet(cells, values, round_id=ROUND, seed=11)


@pytest.mark.parametrize("fault", ["missing value", "other round"])
def test_a_cell_without_its_value_or_from_another_round_is_refused(fault):
    """Every cell needs its value, and belongs to the packet's round."""
    cells, values = cells_and_values()
    if fault == "missing value":
        del values[cells[0].key]
    with pytest.raises(GateInputError):
        build_packet(cells, values, round_id=ROUND if fault == "missing value" else "round-other", seed=11)


def test_the_order_is_seeded_and_ignores_the_input_order():
    """Rows sort by a seeded item id: input order (audit or disagreement first) changes nothing, the
    seed changes the order, and an item id is stable."""
    cells, values = cells_and_values(30)
    shuffled = cells[:]
    random.Random(3).shuffle(shuffled)
    first = build_packet(cells, values, round_id=ROUND, seed=11)
    assert first.rows == build_packet(shuffled, values, round_id=ROUND, seed=11).rows
    other = build_packet(cells, values, round_id=ROUND, seed=12)
    assert [r["document_id"] for r in first.rows] != [r["document_id"] for r in other.rows]
    assert [r["document_id"] for r in first.rows] != sorted(r["document_id"] for r in first.rows)
    assert item_id(ROUND, 11, "DOC-001", "f_1") == item_id(ROUND, 11, "DOC-001", "f_1")


def test_the_manifest_holds_ids_and_hashes_only(tmp_path):
    """The manifest names round, seed, count, decisions, the cell-list hash and the hash of the CSV
    bytes written, and carries no value; a second write into the same folder is refused."""
    cells, values = cells_and_values()
    packet = build_packet(cells, values, round_id=ROUND, seed=11)
    csv_path, manifest_path, returned = write_packet(packet, tmp_path / "out")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest == returned
    assert (manifest["round_id"], manifest["seed"], manifest["items"]) == (ROUND, 11, len(cells))
    assert manifest["decisions"] == list(DECISIONS) == ["keep", "correct", "unsure"]
    assert "as text" in manifest["open_as_text"]
    assert manifest["cells_sha256"] == cells_sha256(reversed(cells))
    assert manifest["packet_csv_sha256"] == sha256_hex(csv_path.read_bytes())
    assert "synthetic value" not in manifest_path.read_text(encoding="utf-8")
    with pytest.raises(GateInputError, match="already written"):
        write_packet(packet, tmp_path / "out")


def test_a_failed_write_leaves_no_manifest_and_no_temporary_file(tmp_path, monkeypatch):
    """The CSV is renamed into place before the manifest: a fault on the second rename leaves no
    manifest (so no manifest ever names a missing or partial CSV) and no temporary file."""
    cells, values = cells_and_values()
    packet = build_packet(cells, values, round_id=ROUND, seed=11)
    real_replace = packet_module.os.replace
    calls = []

    def failing_replace(source, target):
        calls.append(target)
        if len(calls) == 2:
            raise OSError(28, "No space left on device")
        real_replace(source, target)

    monkeypatch.setattr(packet_module.os, "replace", failing_replace)
    with pytest.raises(OSError):
        write_packet(packet, tmp_path / "out")
    assert sorted(path.name for path in (tmp_path / "out").iterdir()) == ["packet.csv"]
