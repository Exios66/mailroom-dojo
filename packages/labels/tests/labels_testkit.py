"""Plain helpers shared by the labels tests (fixtures live in conftest.py).

Everything is synthetic: invented document ids, classes and values, no real document text,
no network, no model. Row builders follow the native shapes documented in
``mailroom_labels.layers``.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from mailroom_labels.layers import CURRENT_LAYER_SCHEMA, HUB_V1_SCHEMA, REVIEW_V1_SCHEMA, SNAPSHOT_SCHEMA
from mailroom_labels.profile import ClientProfile, load_profile
from mailroom_labels.snapshot import MANIFEST_NAME, manifest_hash_of, write_snapshot

PROFILE_PATH = Path(__file__).parent / "fixtures" / "synthetic-profile.yaml"

UNSET = object()
OMIT = object()  # review_row_v2(gate=OMIT): the row has no ``gate`` key at all

#: The layer schema ``make_snapshot`` writes by default. Review rows from ``review_row`` have the
#: v1 shape (as the committed review snapshot and ``import-review`` do), so a review snapshot is
#: v1 unless a test asks for v2 (``review_row_v2``) with ``layer_schema=CURRENT_LAYER_SCHEMA[...]``.
#: Hub rows from ``hub_row`` have the v1 shape too (the committed Hub snapshot's, with no routing
#: keys), so a hub snapshot is v1, read through the v1 upgrade, unless a test passes
#: ``layer_schema=CURRENT_LAYER_SCHEMA["hub"]``.
DEFAULT_LAYER_SCHEMA = {**SNAPSHOT_SCHEMA, "review": REVIEW_V1_SCHEMA, "hub": HUB_V1_SCHEMA}


def profile() -> ClientProfile:
    """The synthetic client profile."""
    return load_profile(PROFILE_PATH)


def text_hash(doc: str) -> str:
    """The synthetic content hash of a document id (as if its text were ``text-<doc>``)."""
    return hashlib.sha256(f"text-{doc}".encode()).hexdigest()


def hub_row(
    doc: str,
    doc_class: str = "letter",
    subclass: str | None = "email",
    fields: dict[str, Any] | None = None,
    *,
    sha: Any = UNSET,
) -> dict[str, Any]:
    """A Hub row. ``fields`` maps name -> value (presence populated, or
    schema_documented_absence for None) or name -> (value, presence)."""
    out = {}
    for name, spec in (fields or {}).items():
        if isinstance(spec, tuple):
            out[name] = {"value": spec[0], "presence": spec[1]}
        else:
            out[name] = {
                "value": spec,
                "presence": "populated" if spec is not None else "schema_documented_absence",
            }
    return {
        "document_id": doc,
        "doc_class": doc_class,
        "subclass": subclass,
        "split": "test",
        "content_sha256": text_hash(doc) if sha is UNSET else sha,
        "filename": f"{doc}.txt",
        "fields": out,
    }


def interim_row(
    doc: str,
    labels: dict[str, tuple[str, Any]],
    doc_class: str = "letter",
    subclass: str | None = "email",
    *,
    sha: Any = UNSET,
) -> dict[str, Any]:
    """An interim overlay row; ``labels`` maps field -> (status, value)."""
    truth = ("gap_fill", "derived", "correction")
    return {
        "doc_class": doc_class,
        "doc_id": doc,
        "doc_sha256": text_hash(doc)[:16] if sha is UNSET else sha,
        "doc_subclass": subclass,
        "labels": {
            f: {"basis": "synthetic", "status": st, "use_as_truth": st in truth, "value": v}
            for f, (st, v) in labels.items()
        },
        "source": {"gate_run": "gate-synthetic"},
    }


def near_gold_row(
    doc: str,
    labels: dict[str, Any],
    doc_class: str = "letter",
    subclass: str | None = "email",
    *,
    sha: Any = UNSET,
    basis: str = "near_gold:two_pass_agree",
) -> dict[str, Any]:
    """A near-gold overlay row; ``labels`` maps field -> value."""
    return {
        "doc_class": doc_class,
        "doc_id": doc,
        "doc_sha256": text_hash(doc)[:16] if sha is UNSET else sha,
        "doc_subclass": subclass,
        "labels": {
            f: {
                "basis": basis,
                "label_id": f"{doc}-{f}",
                "labeler": {"batch": "b0", "model": "synthetic-model", "role": "label"},
                "presence": "populated" if v is not None else "schema_documented_absence",
                "status": "gap_fill",
                "use_as_truth": False,
                "value": v,
            }
            for f, v in labels.items()
        },
    }


def review_row(
    doc: str,
    field: str,
    value: Any,
    *,
    human: bool = False,
    verdict: str = "correct",
    absent: str | None = None,
) -> dict[str, Any]:
    """A review decision line."""
    entry: dict[str, Any] = {"value": value}
    if absent is not None:
        entry["absent"] = absent
    else:
        entry["evidence"] = ["synthetic evidence"]
    return {
        "doc_id": doc,
        "field": field,
        "verdict": verdict,
        "reviewer": {"model": "human", "role": "desk"}
        if human
        else {"model": "synthetic-auditor", "role": "audit"},
        "note": "synthetic",
        "entry": entry,
    }


def review_row_v2(
    doc: str,
    field: str,
    value: Any,
    *,
    human: bool = True,
    gate: Any = UNSET,
    verdict: str = "correct",
    absent: str | None = None,
) -> dict[str, Any]:
    """A ``mailroom-labels/review/v2`` decision line: v1 plus the reviewer's id and initials
    and a ``gate`` block (default: a signed round decided by a person). ``gate=None`` writes
    a null gate and ``gate=OMIT`` leaves the key out; both mean no gate."""
    row = review_row(doc, field, value, human=human, verdict=verdict, absent=absent)
    row["reviewer"] = {
        **row["reviewer"],
        "id": "reviewer-01" if human else None,
        "initials": "XY" if human else None,
    }
    if gate is UNSET:
        gate = {"round_id": "round-synthetic-1", "basis": "human_decision", "signed_by": "XY"}
    if gate is not OMIT:
        row["gate"] = gate
    return row


def staged_row(
    doc: str,
    fields: dict[str, Any],
    doc_class: str = "letter",
    subclass: str | None = "email",
    *,
    sha: Any = UNSET,
) -> dict[str, Any]:
    """A ``mailroom-labels/staged/v1`` row; ``fields`` maps name -> value (populated, or
    schema_documented_absence for None) or name -> (value, presence)."""
    out = {}
    for name, spec in fields.items():
        value, presence = (
            spec
            if isinstance(spec, tuple)
            else (spec, "populated" if spec is not None else "schema_documented_absence")
        )
        out[name] = {"value": value, "presence": presence}
    return {
        "document_id": doc,
        "doc_class": doc_class,
        "subclass": subclass,
        "content_sha256": text_hash(doc) if sha is UNSET else sha,
        "fields": out,
    }


def transformed_row(
    doc: str,
    field: str,
    value: Any,
    *,
    status: str = "transformed_exact",
    presence: str | None = None,
    doc_class: str = "letter",
    sha: Any = UNSET,
    grade: str | None = None,
) -> dict[str, Any]:
    """A ``mailroom-labels/transformed/v1`` row: one (document, field) label derived from an
    expert label set, with its trace (hashes and offsets only, never source text). Presence is
    ``populated`` for a value, ``schema_documented_absence`` for None, unless given; the trace's
    ``grade`` follows the status unless given."""
    return {
        "doc_id": doc,
        "doc_class": doc_class,
        "field": field,
        "value": value,
        "presence": presence or ("populated" if value is not None else "schema_documented_absence"),
        "status": status,
        "trace": {
            "hub_snapshot": "hub-test",
            "hub_manifest_hash": "0" * 64,
            "content_sha256": text_hash(doc) if sha is UNSET else sha,
            "source_field": "cuad_clause_labels",
            "source_key": "Synthetic Category",
            "spans": [{"start": 0, "chars": 4, "sha256": "1" * 64}],
            "rule": f"cuad.v1#{field}",
            "grade": grade or status.removeprefix("transformed_"),
            "transform_hash": "2" * 64,
        },
    }


def _with_text_check(kind: str, source: dict[str, Any]) -> dict[str, Any]:
    """A synthetic Hub snapshot says its text check ran, as a real import with
    ``--default-dir`` does, unless the test sets ``text_check`` itself."""
    return {"text_check": {"run": True}, **source} if kind == "hub" else source


def make_snapshot(
    root: Path,
    kind: str,
    rows: list[dict[str, Any]],
    *,
    snapshot_id: str | None = None,
    file: str = "rows.jsonl",
    source: dict[str, Any] | None = None,
    known_warnings: tuple = (),
    layer_schema: str | None = None,
) -> Path:
    """Write a one-file snapshot of ``kind`` under ``root/<snapshot_id>``; return its path."""
    sid = snapshot_id or f"{kind}-test"
    directory = root / sid
    write_snapshot(
        directory,
        {file: rows},
        snapshot_id=sid,
        kind=kind,
        layer_schema=layer_schema or DEFAULT_LAYER_SCHEMA[kind],
        source=_with_text_check(kind, source or {"repository": "synthetic"}),
        builder="labels_testkit",
        known_warnings=known_warnings,
    )
    return directory


def rehash_manifest(directory: Path, edit: Any = None) -> None:
    """Re-hash ``manifest.json`` after a hand edit (the tamperer that also fixes the hash).
    ``edit`` is called with the manifest dict first; file facts are recomputed from disk."""
    path = directory / MANIFEST_NAME
    manifest = json.loads(path.read_text(encoding="utf-8"))
    for entry in manifest["files"]:
        data = (directory / entry["path"]).read_bytes()
        entry["sha256"] = hashlib.sha256(data).hexdigest()
        entry["bytes"] = len(data)
        entry["rows"] = data.count(b"\n") + (0 if data.endswith(b"\n") or not data else 1)
    if edit is not None:
        edit(manifest)
    manifest["manifest_hash"] = manifest_hash_of(manifest)
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")


def standard_set(root: Path) -> list[Path]:
    """A small, clean four-layer set used by many tests (zero quality errors)."""
    hub = make_snapshot(
        root,
        "hub",
        [
            hub_row("D1", fields={"sender": "Ann", "recipient": None, "urgency": "routine"}),
            hub_row("D2", fields={"sender": ("", "unlabeled"), "amount": 12.5}),
            hub_row("D3", "filing", "annual", {"entity": "Acme", "kind": "annual"}),
            hub_row("D4", fields={}),
        ],
    )
    interim = make_snapshot(
        root,
        "interim",
        [
            interim_row("D1", {"sender": ("gap_fill", "Ann B."), "recipient": ("correction", "Bob")}),
            interim_row("D2", {"sender": ("gap_fill", "Cy"), "urgency": ("disputed", "urgent")}),
            interim_row("D3", {"signers": ("gap_fill", ["P. Q."])}, "filing", "annual"),
        ],
    )
    near_gold = make_snapshot(
        root,
        "near_gold",
        [
            near_gold_row("D1", {"sent_on": "2020-01-02", "sender": "Ann C."}),
            near_gold_row("D2", {"action_items": ["call back"], "sender": "Cyrus"}),
            near_gold_row("D4", {"sender": "Dee"}),
        ],
    )
    review = make_snapshot(
        root,
        "review",
        [
            review_row_v2("D1", "sent_on", "2020-01-03"),  # a person's decision in a signed round: gold
            review_row_v2("D2", "action_items", [], human=False, gate=None, absent="nothing asked"),
        ],
        layer_schema=CURRENT_LAYER_SCHEMA["review"],
    )
    return [hub, interim, near_gold, review]


def eda_data(
    docs: list[tuple[str, str, str | None, str, dict[str, Any]]],
    fields: dict[str, dict[str, tuple[str, tuple[str, ...] | None]]],
    *,
    sets: tuple[str, ...] = ("dev",),
) -> Any:
    """A synthetic ``mailroom_labels.eda.data.EdaData``: ``docs`` are ``(id, class, subclass,
    set, {field: value or (presence, value)})`` with every label in the silver tier; a bare
    value is populated, ``None`` is a documented absence. ``fields`` is ``{class: {field:
    (type, offered_by)}}``."""
    from types import MappingProxyType

    from mailroom_labels.eda.data import Cell, EdaData, EdaRow
    from mailroom_labels.evidence import is_empty_value

    rows = []
    for doc_id, cls, sub, set_name, cells in docs:
        built = {}
        for name, spec in cells.items():
            presence, value = (
                spec
                if isinstance(spec, tuple)
                else (
                    "populated" if spec is not None else "schema_documented_absence",
                    spec,
                )
            )
            valued = presence == "populated" and not is_empty_value(value)
            built[name] = Cell(presence=presence, tier="silver", value=value, valued=valued)
        rows.append(EdaRow(doc_id, cls, sub, set_name, MappingProxyType(built)))
    return EdaData(
        rows=tuple(sorted(rows, key=lambda r: r.document_id)),
        sets=sets,
        excluded_sets=("heldout",),
        excluded_documents=0,
        unverified={},
        fields=fields,
    )
