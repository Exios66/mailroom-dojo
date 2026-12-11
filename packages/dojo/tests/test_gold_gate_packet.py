"""The blind review packet: blind, never prefilled, tied to its cells by hash, written safely (G6)."""

from __future__ import annotations

import csv
import io
import json
import os
import random
from fractions import Fraction

import pytest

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
    AuditPolicy,
    GateInputError,
    audit_manifest,
    build_packet,
    candidate_hash,
    cells_sha256,
    draw_audit,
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
    packet = build_packet(cells, values, round_id=ROUND, seed=11, split="dev")
    text = packet.csv_text() + json.dumps(packet.manifest)
    assert all(tuple(row) == PACKET_COLUMNS for row in packet.rows)
    assert next(csv.reader(io.StringIO(packet.csv_text()))) == list(PACKET_COLUMNS)
    found = [word for word in FORBIDDEN if word in text]
    assert found == []


def test_the_person_columns_are_never_prefilled():
    """decision, corrected_value, note and reviewer_initials are empty in every row."""
    cells, values = cells_and_values()
    packet = build_packet(cells, values, round_id=ROUND, seed=11, split="dev")
    assert {row[column] for row in packet.rows for column in PERSON_COLUMNS} == {""}


def test_each_value_matches_its_cell_hash_and_a_changed_value_is_refused():
    """The packet's value hashes to the cell's candidate_hash; a value changed since the cells is refused."""
    cells, values = cells_and_values()
    packet = build_packet(cells, values, round_id=ROUND, seed=11, split="dev")
    by_key = {cell.key: cell for cell in cells}
    for row in packet.rows:
        cell = by_key[(row["document_id"], row["field"])]
        assert candidate_hash(row["candidate_value"]) == cell.candidate_hash
        assert packet.manifest["item_cells"][row["item_id"]]["candidate_hash"] == cell.candidate_hash
    values[cells[0].key] = "a different value"
    with pytest.raises(GateInputError, match="no longer matches"):
        build_packet(cells, values, round_id=ROUND, seed=11, split="dev")


@pytest.mark.parametrize("fault", ["missing value", "other round"])
def test_a_cell_without_its_value_or_from_another_round_is_refused(fault):
    """Every cell needs its value, and belongs to the packet's round."""
    cells, values = cells_and_values()
    if fault == "missing value":
        del values[cells[0].key]
    with pytest.raises(GateInputError):
        build_packet(
            cells, values, round_id=ROUND if fault == "missing value" else "round-other", seed=11, split="dev"
        )


def test_the_order_is_seeded_and_ignores_the_input_order():
    """Rows sort by a seeded item id: input order (audit or disagreement first) changes nothing, the
    seed changes the order, and an item id is stable."""
    cells, values = cells_and_values(30)
    shuffled = cells[:]
    random.Random(3).shuffle(shuffled)
    first = build_packet(cells, values, round_id=ROUND, seed=11, split="dev")
    assert first.rows == build_packet(shuffled, values, round_id=ROUND, seed=11, split="dev").rows
    other = build_packet(cells, values, round_id=ROUND, seed=12, split="dev")
    assert [r["document_id"] for r in first.rows] != [r["document_id"] for r in other.rows]
    assert [r["document_id"] for r in first.rows] != sorted(r["document_id"] for r in first.rows)
    assert item_id(ROUND, 11, "DOC-001", "f_1") == item_id(ROUND, 11, "DOC-001", "f_1")


def test_the_manifest_holds_ids_and_hashes_only(tmp_path):
    """The manifest names round, seed, count, decisions, the cell-list hash and the hash of the CSV
    bytes written, and carries no value; a second write into the same folder is refused."""
    cells, values = cells_and_values()
    packet = build_packet(cells, values, round_id=ROUND, seed=11, split="dev")
    csv_path, manifest_path, returned = write_packet(packet, tmp_path / "out")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest == returned
    assert (manifest["round_id"], manifest["seed"], manifest["items"]) == (ROUND, 11, len(cells))
    assert manifest["split"] == "dev"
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
    packet = build_packet(cells, values, round_id=ROUND, seed=11, split="dev")
    real_replace = os.replace
    calls = []

    def failing_replace(source, target):
        calls.append(target)
        if len(calls) == 2:
            raise OSError(28, "No space left on device")
        real_replace(source, target)

    monkeypatch.setattr(os, "replace", failing_replace)
    with pytest.raises(OSError):
        write_packet(packet, tmp_path / "out")
    assert sorted(path.name for path in (tmp_path / "out").iterdir()) == ["packet.csv"]


def test_a_second_writer_into_the_same_directory_is_refused_while_the_first_writes(tmp_path, monkeypatch):
    """Regression (#101, CodeAnt): two runs could both pass the "already written" check, then replace
    each other's files, leaving a manifest that hashes another CSV. The directory is claimed first,
    so a writer that starts mid-write is refused and the packet on disk matches its manifest."""
    cells, values = cells_and_values()
    first = build_packet(cells, values, round_id=ROUND, seed=11, split="dev")
    second = build_packet(cells, values, round_id=ROUND, seed=12, split="dev")
    out = tmp_path / "out"
    real_replace = os.replace
    refusals = []

    def replace_with_a_rival(source, target):
        if not refusals:
            refusals.append("started")
            try:
                write_packet(second, out)
            except GateInputError as error:
                refusals[0] = str(error)
            else:
                refusals[0] = "not refused"
        real_replace(source, target)

    monkeypatch.setattr(os, "replace", replace_with_a_rival)
    _, _, manifest = write_packet(first, out)
    assert "already" in refusals[0] or "in progress" in refusals[0], refusals
    assert sha256_hex((out / "packet.csv").read_bytes()) == manifest["packet_csv_sha256"]
    assert json.loads((out / "manifest.json").read_text(encoding="utf-8")) == manifest
    assert sorted(path.name for path in out.iterdir()) == ["manifest.json", "packet.csv"]


@pytest.mark.parametrize("split", ["heldout", "heldout-retired", "calibration"])
def test_a_manifest_for_a_split_other_than_dev_is_refused(split):
    """Regression (#101, CodeAnt): the split a round drew from is recorded in the sample and packet
    manifests, and neither builder records one the stage does not allow (held-out above all)."""
    cells, values = cells_and_values()
    with pytest.raises(GateInputError, match="dev only"):
        build_packet(cells, values, round_id=ROUND, seed=11, split=split)
    policy = AuditPolicy(rate=Fraction(1, 10), min_per_class=1, stratum_min_cells=5)
    with pytest.raises(GateInputError, match="dev only"):
        audit_manifest(
            draw_audit(cells, policy, seed=11), policy, cells, registry_sha256="0" * 64, split=split
        )
