"""gate_round.py end to end on synthetic files: the three steps, every refusal exits 2 (G6)."""

from __future__ import annotations

import csv
import json

import pytest

from gold_gate_testkit import (
    QUEUE_HEADER,
    REGISTRY_PATH,
    REVIEW_SNAPSHOT_ID,
    ROUND,
    SELECT_HEADER,
    gate_round_script,
    make_cell,
    queue_row,
    write_csv,
    write_profile,
    write_review_snapshot,
    write_split_dir,
)
from mailroom_dojo.gold_gate import read_cells, write_cells


def _inputs(tmp_path):
    """Synthetic queue, selection, split folder, pinned review snapshot and profile."""
    rows, assignments = [], {}
    for index in range(80):
        document_id = f"DOC-{index:03d}"
        assignments[document_id] = "dev"
        for field in ("f_a", "f_b"):
            rows.append(queue_row(document_id, field, subclass=f"sub_{index % 4}"))
    rows.append(queue_row("DOC-090", "f_a", selection_status="placeholder"))
    rows.append(queue_row("DOC-091", "f_a", schema_role="not_in_schema"))
    assignments.update({"DOC-090": "dev", "DOC-091": "dev", "DOC-ret": "dev"})
    for index in range(5):
        assignments[f"DOC-cal-{index}"] = "calibration"
        rows.append(queue_row(f"DOC-cal-{index}", "f_a", set_name="calibration"))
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
    pin = write_review_snapshot(labels, [("DOC-000", "f_a"), ("DOC-cal-0", "f_a")], [("DOC-001", "f_a")])
    profile = write_profile(tmp_path / "profile.yaml", {REVIEW_SNAPSHOT_ID: pin})
    return queue, select, splits, labels, profile


def _cells_args(queue, splits, labels, profile, out, *extra):
    return [
        *(
            "cells",
            "--queue",
            str(queue),
            "--split",
            "dev",
            "--round-id",
            ROUND,
            "--assignments-dir",
            str(splits),
        ),
        *("--labels-dir", str(labels), "--profile", str(profile), "--out", str(out), *extra),
    ]


def _sample_args(cells, splits, out, seed="7"):
    return [
        *("sample", "--cells", str(cells), "--seed", seed, "--registry", str(REGISTRY_PATH)),
        *("--assignments-dir", str(splits), "--out", str(out)),
    ]


def _packet_args(cells, queue, splits, out):
    return [
        *("packet", "--cells", str(cells), "--queue", str(queue), "--seed", "7", "--round-id", ROUND),
        *("--assignments-dir", str(splits), "--out", str(out)),
    ]


def test_the_command_line_runs_cells_sample_and_packet_end_to_end(tmp_path, capsys):
    """cells -> sample -> packet: dev only, gold left out and counted, audit drawn, packet written."""
    script = gate_round_script()
    queue, select, splits, labels, profile = _inputs(tmp_path)
    assert (
        script.main(
            _cells_args(queue, splits, labels, profile, tmp_path / "cells.jsonl", "--select", str(select))
        )
        == 0
    )
    cells = read_cells(tmp_path / "cells.jsonl")
    assert len(cells) == 149 and ("DOC-000", "f_a") not in {c.key for c in cells}
    assert script.main(_sample_args(tmp_path / "cells.jsonl", splits, tmp_path / "audit.jsonl")) == 0
    assert len(read_cells(tmp_path / "audit.jsonl")) == 59
    assert script.main(_packet_args(tmp_path / "audit.jsonl", queue, splits, tmp_path / "packet")) == 0
    with open(tmp_path / "packet" / "packet.csv", encoding="utf-8", newline="") as handle:
        assert len(list(csv.DictReader(handle))) == 59
    digest = capsys.readouterr().out
    assert "already gold, left out: 1" in digest and "cells written: 149" in digest
    assert "class cls_a: cells 149 target 59 drawn 59" in digest


def test_without_select_only_selected_core_and_family_add_rows_become_cells(tmp_path, capsys):
    """Without --select, the placeholder and not_in_schema rows are left out of the cells."""
    script = gate_round_script()
    queue, _, splits, labels, profile = _inputs(tmp_path)
    assert script.main(_cells_args(queue, splits, labels, profile, tmp_path / "cells.jsonl")) == 0
    keys = {cell.key for cell in read_cells(tmp_path / "cells.jsonl")}
    assert len(keys) == 159 and not keys & {("DOC-090", "f_a"), ("DOC-091", "f_a")}
    assert "not selected core or family_add, left out: 2" in capsys.readouterr().out


def test_the_sample_manifest_is_written_and_deterministic(tmp_path):
    """sample writes <stem>.manifest.json (seed, policy, hashes, allocation); same inputs, same bytes."""
    script = gate_round_script()
    queue, select, splits, labels, profile = _inputs(tmp_path)
    script.main(
        _cells_args(queue, splits, labels, profile, tmp_path / "cells.jsonl", "--select", str(select))
    )
    for name in ("a", "b"):
        (tmp_path / name).mkdir()
        assert (
            script.main(_sample_args(tmp_path / "cells.jsonl", splits, tmp_path / name / "audit.jsonl")) == 0
        )
    first = (tmp_path / "a" / "audit.manifest.json").read_bytes()
    assert first == (tmp_path / "b" / "audit.manifest.json").read_bytes()
    manifest = json.loads(first)
    assert manifest["seed"] == 7
    assert manifest["policy"]["policy.gold_gate.audit_min_per_class"] == 59
    assert len(manifest["registry_sha256"]) == len(manifest["input_cells_sha256"]) == 64
    assert manifest["classes"] == [{"doc_class": "cls_a", "cells": 149, "target": 59, "drawn": 59}]
    assert sum(stratum["drawn"] for stratum in manifest["strata"]) == 59


def test_cells_refuses_a_held_out_document(tmp_path, capsys):
    """A queue row on a retired (held-out) document stops cells with exit 2 and writes nothing."""
    script = gate_round_script()
    queue, _, splits, labels, profile = _inputs(tmp_path)
    with open(queue, encoding="utf-8", newline="") as handle:
        rows = [*csv.DictReader(handle), queue_row("DOC-ret", "f_a")]
    write_csv(queue, QUEUE_HEADER, rows)
    assert script.main(_cells_args(queue, splits, labels, profile, tmp_path / "cells.jsonl")) == 2
    assert "held-out" in capsys.readouterr().err
    assert not (tmp_path / "cells.jsonl").exists()


@pytest.mark.parametrize("command", ["sample", "packet"])
def test_sample_and_packet_refuse_a_cell_file_with_a_held_out_document(tmp_path, capsys, command):
    """A hand-made cell file carrying a retired document is refused by sample and by packet (exit 2)."""
    script = gate_round_script()
    queue, _, splits, _, _ = _inputs(tmp_path)
    write_cells(tmp_path / "cells.jsonl", [make_cell("DOC-000"), make_cell("DOC-ret")])
    if command == "sample":
        args = _sample_args(tmp_path / "cells.jsonl", splits, tmp_path / "audit.jsonl")
    else:
        args = _packet_args(tmp_path / "cells.jsonl", queue, splits, tmp_path / "packet")
    assert script.main(args) == 2
    assert "held-out" in capsys.readouterr().err
    assert not (tmp_path / "audit.jsonl").exists() and not (tmp_path / "packet").exists()


@pytest.mark.parametrize("pin", ["other hash", "other snapshot"])
def test_cells_refuses_a_labels_snapshot_the_profile_does_not_pin(tmp_path, capsys, pin):
    """Existing gold comes only from the review snapshot the client profile pins (id and hash)."""
    script = gate_round_script()
    queue, _, splits, labels, _ = _inputs(tmp_path)
    pins = {REVIEW_SNAPSHOT_ID: "ab" * 32} if pin == "other hash" else {"other-review-r1": "ab" * 32}
    profile = write_profile(tmp_path / "other.yaml", pins)
    assert script.main(_cells_args(queue, splits, labels, profile, tmp_path / "cells.jsonl")) == 2
    assert "not pinned under legacy_gold_reviews" in capsys.readouterr().err


@pytest.mark.parametrize("fault", ["missing file", "not UTF-8"])
def test_an_unreadable_input_is_refused_without_a_traceback_or_a_local_path(tmp_path, capsys, fault):
    """A missing or non-UTF-8 queue exits 2 with a one-line refusal that names no absolute path."""
    script = gate_round_script()
    queue, _, splits, labels, profile = _inputs(tmp_path)
    if fault == "missing file":
        queue = tmp_path / "absent.csv"
    else:
        queue.write_bytes(b"doc_id,value\n\xff\xfe\n")
    assert script.main(_cells_args(queue, splits, labels, profile, tmp_path / "cells.jsonl")) == 2
    err = capsys.readouterr().err
    assert err.startswith("refused: ") and str(tmp_path) not in err


@pytest.mark.parametrize("where", ["git working tree", "repository root"])
def test_packet_refuses_an_output_inside_a_working_tree(tmp_path, monkeypatch, capsys, where):
    """gate_round.py packet will not write values inside a git working tree or this repository."""
    script = gate_round_script()
    if where == "git working tree":
        (tmp_path / "clone" / ".git").mkdir(parents=True)
        out = tmp_path / "clone" / "packets"
    else:
        monkeypatch.setattr(script, "repository_root", lambda: tmp_path / "root")
        out = tmp_path / "root" / "docs" / "packets"
    assert script.main(_packet_args("x", "x", "x", out)) == 2
    assert "project's shared files" in capsys.readouterr().err
    assert not out.exists()


def test_a_round_id_that_is_not_a_token_is_refused_by_the_command_line(tmp_path, capsys):
    """cells refuses a round id that could climb out of its folder."""
    script = gate_round_script()
    queue, _, splits, labels, profile = _inputs(tmp_path)
    args = _cells_args(queue, splits, labels, profile, tmp_path / "cells.jsonl")
    args[args.index(ROUND)] = "../escape"
    assert script.main(args) == 2
    assert "round id" in capsys.readouterr().err
