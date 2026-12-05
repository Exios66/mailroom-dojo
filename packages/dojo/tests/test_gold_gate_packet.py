"""The blind review packet and the gate_round.py command line, end to end on synthetic files (G6)."""

from __future__ import annotations

import csv
import io
import json
import random

import pytest

from gold_gate_testkit import (
    QUEUE_HEADER,
    REGISTRY_PATH,
    ROUND,
    SELECT_HEADER,
    gate_round_script,
    make_cell,
    queue_row,
    value_for,
    write_csv,
    write_decisions,
    write_split_dir,
)
from mailroom_common.hashing import sha256_hex
from mailroom_dojo.gold_gate import (
    PACKET_COLUMNS,
    PERSON_COLUMNS,
    GateInputError,
    build_packet,
    candidate_hash,
    cells_sha256,
    item_id,
    read_cells,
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
    seed changes the order, and an item id is stable and does not show the document id."""
    cells, values = cells_and_values(30)
    shuffled = cells[:]
    random.Random(3).shuffle(shuffled)
    first = build_packet(cells, values, round_id=ROUND, seed=11)
    assert first.rows == build_packet(shuffled, values, round_id=ROUND, seed=11).rows
    other = build_packet(cells, values, round_id=ROUND, seed=12)
    assert [r["document_id"] for r in first.rows] != [r["document_id"] for r in other.rows]
    assert [r["document_id"] for r in first.rows] != sorted(r["document_id"] for r in first.rows)
    assert item_id(ROUND, 11, "DOC-001", "f_1") == item_id(ROUND, 11, "DOC-001", "f_1")
    assert all("DOC" not in row["item_id"] for row in first.rows)


def test_the_manifest_holds_ids_and_hashes_only(tmp_path):
    """The manifest names round, seed, count, the cell-list hash and the CSV's hash, and no value."""
    cells, values = cells_and_values()
    packet = build_packet(cells, values, round_id=ROUND, seed=11)
    csv_path, manifest_path = write_packet(packet, tmp_path / "out")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert (manifest["round_id"], manifest["seed"], manifest["items"]) == (ROUND, 11, len(cells))
    assert manifest["cells_sha256"] == cells_sha256(reversed(cells))
    assert manifest["packet_csv_sha256"] == sha256_hex(csv_path.read_bytes())
    assert "synthetic value" not in manifest_path.read_text(encoding="utf-8")
    with pytest.raises(GateInputError, match="already written"):
        write_packet(packet, tmp_path / "out")


@pytest.mark.parametrize("where", ["git working tree", "repository root"])
def test_the_script_refuses_a_packet_inside_a_working_tree(tmp_path, monkeypatch, capsys, where):
    """gate_round.py packet will not write values inside a git working tree or this repository."""
    script = gate_round_script()
    if where == "git working tree":
        (tmp_path / "clone" / ".git").mkdir(parents=True)
        out = tmp_path / "clone" / "packets"
    else:
        monkeypatch.setattr(script, "repository_root", lambda: tmp_path / "root")
        out = tmp_path / "root" / "docs" / "packets"
    code = script.main(
        ["packet", "--cells", "x", "--queue", "x", "--seed", "1", "--round-id", ROUND]
        + ["--assignments-dir", "x", "--out", str(out)]
    )
    assert code == 2
    assert "project's shared files" in capsys.readouterr().err
    assert not out.exists()


def _inputs(tmp_path):
    """Synthetic queue, selection, split folder and review snapshot for the CLI."""
    rows, assignments = [], {}
    for index in range(80):
        document_id = f"DOC-{index:03d}"
        assignments[document_id] = "dev"
        for field in ("f_a", "f_b"):
            rows.append(queue_row(document_id, field, subclass=f"sub_{index % 4}"))
    for index in range(5):
        assignments[f"DOC-cal-{index}"] = "calibration"
        rows.append(queue_row(f"DOC-cal-{index}", "f_a", set_name="calibration"))
    assignments["DOC-ret"] = "dev"
    queue = write_csv(tmp_path / "queue.csv", QUEUE_HEADER, rows)
    select_rows = [
        {
            "review_order": str(n),
            "review_batch": "1",
            "round_eligible": "yes",
            "doc_id": r["doc_id"],
            "field": r["field"],
        }
        for n, r in enumerate(rows[:150], start=1)
    ]
    select = write_csv(tmp_path / "select.csv", SELECT_HEADER, select_rows)
    splits = write_split_dir(tmp_path / "splits", assignments, retired=["DOC-ret"])
    labels = tmp_path / "labels"
    write_decisions(labels / "decisions.jsonl", [("DOC-000", "f_a")], [("DOC-001", "f_a")])
    return queue, select, splits, labels


def test_the_command_line_runs_cells_sample_and_packet_end_to_end(tmp_path, capsys):
    """cells -> sample -> packet on synthetic files: dev only, gold left out, audit drawn, packet written."""
    script = gate_round_script()
    queue, select, splits, labels = _inputs(tmp_path)
    common = ["--assignments-dir", str(splits)]
    assert (
        script.main(
            ["cells", "--queue", str(queue), "--select", str(select), "--split", "dev", "--round-id", ROUND]
            + common
            + ["--labels-dir", str(labels), "--out", str(tmp_path / "cells.jsonl")]
        )
        == 0
    )
    cells = read_cells(tmp_path / "cells.jsonl")
    assert len(cells) == 149 and ("DOC-000", "f_a") not in {c.key for c in cells}
    assert (
        script.main(
            [
                "sample",
                "--cells",
                str(tmp_path / "cells.jsonl"),
                "--seed",
                "7",
                "--registry",
                str(REGISTRY_PATH),
            ]
            + common
            + ["--out", str(tmp_path / "audit.jsonl")]
        )
        == 0
    )
    audit = read_cells(tmp_path / "audit.jsonl")
    assert len(audit) == 59
    out = tmp_path / "packet"
    assert (
        script.main(
            ["packet", "--cells", str(tmp_path / "audit.jsonl"), "--queue", str(queue), "--seed", "7"]
            + ["--round-id", ROUND]
            + common
            + ["--out", str(out)]
        )
        == 0
    )
    with open(out / "packet.csv", encoding="utf-8", newline="") as handle:
        assert len(list(csv.DictReader(handle))) == 59
    digest = capsys.readouterr().out
    assert "cells written: 149" in digest and "class cls_a: cells 149 target 59 drawn 59" in digest


def test_the_command_line_refuses_a_held_out_document(tmp_path, capsys):
    """A queue row on a held-out document stops the cells step with exit 2 and writes nothing."""
    script = gate_round_script()
    queue, _, splits, labels = _inputs(tmp_path)
    with open(queue, encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    rows.append(queue_row("DOC-ret", "f_a"))
    write_csv(queue, QUEUE_HEADER, rows)
    code = script.main(
        [
            "cells",
            "--queue",
            str(queue),
            "--split",
            "dev",
            "--round-id",
            ROUND,
            "--assignments-dir",
            str(splits),
        ]
        + ["--labels-dir", str(labels), "--out", str(tmp_path / "cells.jsonl")]
    )
    assert code == 2
    assert "held-out" in capsys.readouterr().err
    assert not (tmp_path / "cells.jsonl").exists()
