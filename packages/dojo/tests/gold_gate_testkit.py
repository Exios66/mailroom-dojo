"""Synthetic builders for the gold gate tests: cells, queue CSVs and split folders.

Every id and value here is made up (this repository is public); no real document or label.
"""

from __future__ import annotations

import csv
import importlib.util
import json
from collections.abc import Iterable, Mapping
from functools import cache
from pathlib import Path
from types import ModuleType

from dojo_testkit import PACKAGE_ROOT, REPOSITORY_ROOT
from mailroom_dojo.gold_gate import Cell, candidate_hash
from mailroom_labels.layers import REVIEW_V1_SCHEMA
from mailroom_labels.snapshot import write_snapshot

ROUND = "round-test"
SCRIPT_PATH = PACKAGE_ROOT / "scripts" / "gate_round.py"
REGISTRY_PATH = REPOSITORY_ROOT / "config" / "thresholds.yaml"
PROFILE_PATH = REPOSITORY_ROOT / "config" / "clients" / "mailroom-dataset" / "profile.yaml"
REVIEW_SNAPSHOT_ID = "test-review-r1"
QUEUE_HEADER = [
    *("doc_id", "doc_class", "subclass", "field", "runbook_v2_set", "value", "chosen_source"),
    *("agreeing_sources", "agreement", "n_sources", "reason", "core_role_v1", "schema_role"),
    *("schema_status", "schema_lineage", "selection_status"),
]
SELECT_HEADER = ["review_order", "review_batch", "round_eligible", "doc_id", "field"]


@cache
def gate_round_script() -> ModuleType:
    """The gate round script, loaded by path."""
    spec = importlib.util.spec_from_file_location("gate_round", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def value_for(document_id: str, field: str) -> str:
    """A synthetic candidate value, unique per cell."""
    return f"synthetic value {document_id}:{field}"


def make_cell(
    document_id: str, doc_class: str = "cls_a", subclass: str = "sub_a", field: str = "f_a"
) -> Cell:
    return Cell(
        round_id=ROUND,
        document_id=document_id,
        doc_class=doc_class,
        subclass=subclass,
        field=field,
        schema_id=f"{doc_class}/{subclass}@v1",
        candidate_hash=candidate_hash(value_for(document_id, field)),
        source_tier="silver",
        source_rank=1,
    )


def cells_from_counts(counts: Mapping[tuple[str, str, str], int]) -> list[Cell]:
    """``counts[(class, subclass, field)]`` cells each, every one on its own synthetic document."""
    cells = []
    for (doc_class, subclass, field), count in sorted(counts.items()):
        for index in range(count):
            cells.append(
                make_cell(f"DOC-{doc_class}-{subclass}-{field}-{index:04d}", doc_class, subclass, field)
            )
    return cells


def write_split_dir(directory: Path, assignments: Mapping[str, str], retired: Iterable[str] = ()) -> Path:
    """A runbook-v2-shaped split folder: ``assignments.jsonl`` and ``heldout-retired.ids``."""
    directory.mkdir(parents=True, exist_ok=True)
    with open(directory / "assignments.jsonl", "w", encoding="utf-8") as handle:
        for document_id, set_name in sorted(assignments.items()):
            handle.write(json.dumps({"id": document_id, "set": set_name}) + "\n")
    (directory / "heldout-retired.ids").write_text(
        "# synthetic retired list\n" + "".join(f"{document_id}\n" for document_id in retired),
        encoding="utf-8",
    )
    return directory


def queue_row(
    document_id: str,
    field: str,
    *,
    set_name: str = "dev",
    doc_class: str = "cls_a",
    subclass: str = "sub_a",
    reason: str = "near_gold_reviewed",
    schema_role: str = "core",
    selection_status: str = "selected",
) -> dict[str, str]:
    return {
        "doc_id": document_id,
        "doc_class": doc_class,
        "subclass": subclass,
        "field": field,
        "runbook_v2_set": set_name,
        "value": value_for(document_id, field),
        "chosen_source": "source_x",
        "agreeing_sources": "source_x;source_y",
        "agreement": "2/2",
        "n_sources": "2",
        "reason": reason,
        "core_role_v1": "core",
        "schema_role": schema_role,
        "schema_status": "provisional",
        "schema_lineage": f"{doc_class}/{subclass}@v1",
        "selection_status": selection_status,
    }


def write_csv(path: Path, header: list[str], rows: Iterable[Mapping[str, str]]) -> Path:
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=header)
        writer.writeheader()
        writer.writerows(rows)
    return path


def write_decisions(
    path: Path, human: Iterable[tuple[str, str]], model: Iterable[tuple[str, str]] = ()
) -> Path:
    """A review snapshot's ``decisions.jsonl``: human desk rows and model audit rows."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        for (document_id, field), reviewer in [
            *((key, {"model": "human", "role": "review_desk"}) for key in human),
            *((key, {"model": "model_x", "role": "audit"}) for key in model),
        ]:
            handle.write(json.dumps({"doc_id": document_id, "field": field, "reviewer": reviewer}) + "\n")
    return path


def write_review_snapshot(
    directory: Path, human: Iterable[tuple[str, str]], model: Iterable[tuple[str, str]] = ()
) -> str:
    """A synthetic v1 review snapshot (``decisions.jsonl`` and its manifest); returns its manifest hash."""
    rows = [
        *({"doc_id": d, "field": f, "reviewer": {"model": "human", "role": "review_desk"}} for d, f in human),
        *({"doc_id": d, "field": f, "reviewer": {"model": "model_x", "role": "audit"}} for d, f in model),
    ]
    manifest = write_snapshot(
        directory,
        {"decisions.jsonl": rows},
        snapshot_id=REVIEW_SNAPSHOT_ID,
        kind="review",
        layer_schema=REVIEW_V1_SCHEMA,
        source={"note": "synthetic test snapshot"},
        builder="gold_gate_testkit",
    )
    return manifest.manifest_hash


def write_profile(path: Path, pins: Mapping[str, str]) -> Path:
    """The committed client profile with its ``legacy_gold_reviews`` pins replaced by ``pins``."""
    lines = PROFILE_PATH.read_text(encoding="utf-8").splitlines(keepends=True)
    start = lines.index("legacy_gold_reviews:\n")
    end = start + 1
    while lines[end].startswith("  "):
        end += 1
    block = ["legacy_gold_reviews:\n", *(f"  {key}: {value}\n" for key, value in pins.items())]
    path.write_text("".join(lines[:start] + block + lines[end:]), encoding="utf-8")
    return path
