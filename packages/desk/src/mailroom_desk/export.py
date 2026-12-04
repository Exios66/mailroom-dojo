"""Export desk decisions as label candidates: a ``review`` snapshot built by the labels package.

``Desk.export_labels(out_dir, run_ids=None)`` scans the resolution events of each run (every
run under the root when ``run_ids`` is ``None``), reads each correction blob
(``mailroom-desk/correction/v1``), writes one ``decisions.jsonl`` per run in the labels
decision-file shape (``mailroom-labels/review/v1`` rows), and builds a review snapshot (layer
schema ``mailroom-labels/review/v2``, every row ``gate: null``) from those files with
``mailroom_labels.importers.review.build_review``. The labels package's rules then
apply unchanged: a desk decision is a person's review outside a signed gold gate round, so
its row carries a null ``gate`` and reads as silver (``near_gold``, rank ``review:near_gold``;
ADR-0011), and the reviewer is recorded. Only a gate round's import makes gold; the desk
never writes a ``gate`` block.

One row per field verdict of a counted resolution::

    {doc_id, field, verdict: accept|correct, reviewer: {model: "human", role: "desk:<id>"},
     entry: {value, evidence?, absent?}, note?, reviewed_at: <the resolution event's ts>}

``<id>`` is the reviewer id the resolution event recorded (the hash-chained identity, which
must equal the blob's). ``note`` is that field's own note; the case note, the reject reason
and anything else in the blob never reach a row.

What counts
-----------
- Only fields the reviewer listed are candidates: ``approve_as_is`` exports exactly the
  fields it accepted, ``correct`` and ``reclassify`` the fields they accepted or corrected.
  Nothing is confirmed by omission.
- A ``reject`` exports nothing (``reason="reject"``).
- A class decision is not exported (``reason="class_decision"``, with the decision) until
  the labels package has a class layer; the same resolution's field rows still are.
- **The latest resolution of a document in a run counts**, and only it: an earlier one
  (resolved, reopened, resolved again) is ``superseded`` and gives no row, so a field the
  later decision did not list is not a candidate any more. A document that is back in
  review (its head is a ``review`` event: reopened or enqueued again, not yet resolved)
  gives no row either (``back_in_review``) until it is resolved again: its last decision is
  in doubt. It stays in doubt when that new episode (a ``review`` event after the decision:
  an ``enqueue`` or a ``reopen``) is closed by another node's event rather than a desk
  resolution: the decision gives no row (``returned_to_review``).
- A counted resolution whose correction blob is tombstoned or missing is skipped
  (``correction_tombstoned``, ``correction_missing``), never fatal, and an older resolution
  is never used in its place (that would bring back a decision the reviewer replaced). A
  blob or payload the desk cannot read as a desk resolution is ``unreadable``; a field
  value the labels reader would refuse (nested too deeply), or a field of a document whose
  ``doc_id`` it would refuse (surrounding blanks), is ``not_a_label_row``.
- Across runs, each run's counted rows go in; ``build_review`` then keeps the latest
  ``reviewed_at`` per (document, field), its own rule.

Every left-out decision is listed in the result's ``not_exported`` (run, document, ``seq``,
reason, the field or the class decision where there is one, an error type for
``unreadable``) and counted by reason, and the same list is recorded in the snapshot
manifest's ``source.desk_export``; nothing is dropped silently. A pruned run met while
exporting every run is listed under ``archived_runs`` (a named one raises
``RunArchived``).

Derived and repeatable
----------------------
The record is the truth. The export reads no clock and records no path: the source files
are named ``desk/<run_id>/decisions.jsonl``, the snapshot id defaults to the target
directory's name, and rows are sorted, so the same record with the same snapshot id gives
byte-identical files (the id is in the manifest, so another directory name with the default
id gives another manifest).
The target directory must be missing or empty, and not a symlink (``ExportTargetExists`` otherwise, nothing
touched): an existing snapshot is never rebuilt in place, and each round is a new snapshot.
The per-run source files and the snapshot are built in a scratch directory beside the
target (removed afterwards), and the snapshot is moved to the target with one rename, which
refuses a target that is no longer missing or empty: of two overlapping exports to one
directory the later one is ``ExportTargetExists`` and the finished snapshot stays as it is.
"""

from __future__ import annotations

import errno
import json
import os
import re
import shutil
import tempfile
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from mailroom_desk.errors import ExportTargetExists
from mailroom_desk.models import (
    CORRECTION_SCHEMA,
    NODE,
    ClassDecision,
    FieldVerdict,
    ResolutionPayload,
    parse_resolution,
)
from mailroom_labels.importers.review import HUMAN_MODEL, build_review
from mailroom_labels.models import SNAPSHOT_ID_PATTERN
from mailroom_labels.snapshot import json_problem
from mailroom_record.blobs import BlobCorrupt, BlobMissing, BlobStore, BlobTombstoned
from mailroom_record.hashing import canonical_json
from mailroom_record.models import Event

__all__ = [
    "EXPORT_SCHEMA",
    "NOT_EXPORTED_REASONS",
    "LabelExport",
    "NotExported",
    "decision_rows",
    "is_resolution",
    "write_export",
]

#: The schema of the ``source.desk_export`` block of the snapshot manifest.
EXPORT_SCHEMA = "mailroom-desk/label-export/v1"

Reason = Literal[
    "class_decision",
    "reject",
    "superseded",
    "back_in_review",
    "returned_to_review",
    "correction_tombstoned",
    "correction_missing",
    "unreadable",
    "not_a_label_row",
]
NOT_EXPORTED_REASONS: tuple[str, ...] = Reason.__args__  # type: ignore[attr-defined]

_CORRECTION_ROLE = "human_correction"


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class NotExported(_Model):
    """A decision (or part of one) the export left out, and why (see the module doc)."""

    run_id: str
    doc_id: str
    seq: int
    reason: Reason
    field: str | None = None
    doc_class: ClassDecision | None = None
    problem: str | None = None


class LabelExport(_Model):
    """What ``export_labels`` wrote: the snapshot's id and manifest hash, the runs read, how
    many resolutions it read, how many field decisions became label candidates
    (``decisions``, over ``documents`` documents) and how many rows the snapshot holds after
    ``build_review`` merged equal decisions (``snapshot_rows``), and every decision it left
    out, also counted by reason."""

    snapshot_id: str
    manifest_hash: str
    runs: tuple[str, ...]
    archived_runs: tuple[str, ...]
    resolutions: int
    decisions: int
    documents: int
    snapshot_rows: int
    not_exported: tuple[NotExported, ...]
    counts: dict[str, int]


def is_resolution(event: Event) -> bool:
    """True for an event the desk wrote as a resolution (or one that claims to be: its
    payload says ``action: resolve`` on a desk ``output`` or ``decision`` event)."""
    return (
        event.node == NODE
        and event.kind in ("output", "decision")
        and isinstance(event.payload, dict)
        and event.payload.get("action") == "resolve"
    )


class _Unreadable(Exception):
    """The correction blob or the resolution payload is not a desk resolution."""


def _read_correction(
    event: Event, payload: ResolutionPayload, data: bytes
) -> tuple[list[FieldVerdict], ClassDecision | None]:
    try:
        blob = json.loads(data)
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise _Unreadable(type(exc).__name__) from exc
    if not isinstance(blob, dict):
        raise _Unreadable("not a JSON object")
    expected = {
        "schema": CORRECTION_SCHEMA,
        "run_id": event.run_id,
        "doc_id": event.doc_id,
        "resolution": payload.resolution,
        "reviewer": payload.reviewer.model_dump(mode="json"),
    }
    for key, value in expected.items():
        if blob.get(key) != value:
            raise _Unreadable(f"the blob's {key} differs from the event")
    raw_fields = blob.get("fields")
    if not isinstance(raw_fields, list):
        raise _Unreadable("the blob's fields is not a list")
    try:
        fields = [FieldVerdict.model_validate(f, strict=True) for f in raw_fields]
        raw_class = blob.get("doc_class")
        doc_class = None if raw_class is None else ClassDecision.model_validate(raw_class, strict=True)
    except ValidationError as exc:
        raise _Unreadable("a field verdict or the class decision does not validate") from exc
    return fields, doc_class


_DOC_ID_NOT_A_NAME = "doc_id has surrounding blanks: the labels review reader refuses it"


def _is_label_name(value: str) -> bool:
    """The labels review reader's rule for ``doc_id`` and ``field`` (a non-empty string
    without surrounding blanks; ``mailroom_labels`` exposes no public check). The record
    and the desk accept any non-empty ``doc_id``, so a row is checked here: one refused
    row would otherwise make ``build_review`` refuse the whole export."""
    return value != "" and value.strip() == value


def _row(event: Event, reviewer_id: str, verdict: FieldVerdict) -> dict[str, Any]:
    row: dict[str, Any] = {
        "doc_id": event.doc_id,
        "field": verdict.field,
        "verdict": verdict.verdict,
        "reviewer": {"model": HUMAN_MODEL, "role": f"desk:{reviewer_id}"},
        "entry": verdict.entry.as_entry(),
        "reviewed_at": event.ts,
    }
    if verdict.note is not None:
        row["note"] = verdict.note
    return row


class _Skip(Exception):
    """The counted resolution gives no row (``reason``, ``problem``)."""

    def __init__(self, reason: Reason, problem: str | None = None) -> None:
        super().__init__(reason)
        self.reason: Reason = reason
        self.problem = problem


def _counted(
    latest: Event, blobs: BlobStore
) -> tuple[ResolutionPayload, list[FieldVerdict], ClassDecision | None]:
    """The payload, field verdicts and class decision of a counted resolution, or ``_Skip``."""
    try:
        payload = parse_resolution(latest.payload)
    except ValidationError:
        raise _Skip("unreadable", "the resolution payload does not validate") from None
    if payload.resolution == "reject":
        raise _Skip("reject")
    refs = [r for r in latest.outputs if r.role == _CORRECTION_ROLE]
    if len(refs) != 1:
        raise _Skip("unreadable", "the resolution does not have exactly one correction blob")
    try:
        state = blobs.exists(refs[0].sha256)
    except OSError as exc:  # a shard that cannot be read (PermissionError, ...)
        raise _Skip("unreadable", type(exc).__name__) from None
    if state != "present":
        raise _Skip("correction_tombstoned" if state == "tombstoned" else "correction_missing")
    try:
        data = blobs.get(refs[0].sha256)
    except BlobTombstoned:
        raise _Skip("correction_tombstoned") from None
    except BlobMissing:
        raise _Skip("correction_missing") from None
    except (BlobCorrupt, OSError) as exc:
        raise _Skip("unreadable", type(exc).__name__) from None
    try:
        fields, doc_class = _read_correction(latest, payload, data)
    except _Unreadable as exc:
        raise _Skip("unreadable", str(exc)) from None
    return payload, fields, doc_class


def decision_rows(
    run_id: str, documents: Iterable[tuple[str, Sequence[Event]]], blobs: BlobStore
) -> tuple[list[dict[str, Any]], list[NotExported], int]:
    """``(rows, not_exported, resolutions read)`` of one run, from its documents' events
    (each document's chain, ``seq``-ordered). See "What counts" in the module doc."""
    rows: list[dict[str, Any]] = []
    left: list[NotExported] = []
    read = 0
    for doc_id, events in documents:
        resolutions = [e for e in events if is_resolution(e)]
        if not resolutions:
            continue
        read += len(resolutions)
        left.extend(
            NotExported(run_id=run_id, doc_id=doc_id, seq=e.seq, reason="superseded")
            for e in resolutions[:-1]
        )
        latest = resolutions[-1]
        try:
            if events[-1].kind == "review":
                raise _Skip("back_in_review")
            if any(e.kind == "review" for e in events if e.seq > latest.seq):
                raise _Skip("returned_to_review")
            payload, fields, doc_class = _counted(latest, blobs)
        except _Skip as skip:
            left.append(
                NotExported(
                    run_id=run_id, doc_id=doc_id, seq=latest.seq, reason=skip.reason, problem=skip.problem
                )
            )
            continue
        if doc_class is not None:
            left.append(
                NotExported(
                    run_id=run_id, doc_id=doc_id, seq=latest.seq, reason="class_decision", doc_class=doc_class
                )
            )
        doc_problem = None if _is_label_name(doc_id) else _DOC_ID_NOT_A_NAME
        for verdict in fields:
            row = _row(latest, payload.reviewer.id, verdict)
            if doc_problem is not None or json_problem(row) is not None:
                left.append(
                    NotExported(
                        run_id=run_id,
                        doc_id=doc_id,
                        seq=latest.seq,
                        reason="not_a_label_row",
                        field=verdict.field,
                        problem=doc_problem,
                    )
                )
                continue
            rows.append(row)
    return rows, left, read


def _row_order(row: Mapping[str, Any]) -> tuple[str, str]:
    return (row["doc_id"], row["field"])


def _check_target(out_dir: Path, snapshot_id: str) -> None:
    if not re.fullmatch(SNAPSHOT_ID_PATTERN, snapshot_id):
        raise ValueError(f"snapshot id {snapshot_id!r} must match {SNAPSHOT_ID_PATTERN}")
    if out_dir.is_symlink() or (out_dir.exists() and (not out_dir.is_dir() or any(out_dir.iterdir()))):
        raise ExportTargetExists(out_dir)


#: What ``rename`` raises when the target is no longer missing or an empty directory: a
#: non-empty directory (``ENOTEMPTY``, or ``EEXIST`` on some systems), a file or a symlink
#: (``ENOTDIR``).
_TARGET_TAKEN = frozenset({errno.ENOTEMPTY, errno.EEXIST, errno.ENOTDIR})


def _install(built: Path, out_dir: Path) -> None:
    """Move the finished snapshot to ``out_dir`` in one rename (atomic, within one parent);
    a target taken in the meantime is ``ExportTargetExists`` and is left as it is."""
    try:
        os.rename(built, out_dir)
    except OSError as exc:
        if exc.errno in _TARGET_TAKEN:
            raise ExportTargetExists(out_dir) from None
        raise


def write_export(
    out_dir: Path,
    *,
    snapshot_id: str | None,
    per_run: Mapping[str, list[dict[str, Any]]],
    not_exported: Sequence[NotExported],
    archived_runs: Sequence[str],
    resolutions: int,
) -> LabelExport:
    """Write one source file per run and build the review snapshot with ``build_review``,
    both in a scratch directory beside ``out_dir``, then move the snapshot to ``out_dir``
    with one rename. ``out_dir`` must be missing or empty (``ExportTargetExists``): it is
    checked first, and the rename itself refuses a target that is no longer missing or empty
    (or is a file or a symlink), so an export that overlaps another to the same directory is
    refused and never replaces the snapshot the other one finished. Nothing is written at
    ``out_dir`` before the rename, and the scratch directory is always removed."""
    out_dir = Path(out_dir)
    sid = out_dir.name if snapshot_id is None else snapshot_id
    _check_target(out_dir, sid)
    left = sorted(not_exported, key=lambda n: (n.run_id, n.doc_id, n.seq, n.reason, n.field or ""))
    counts: dict[str, int] = dict(sorted(Counter(str(n.reason) for n in left).items()))
    provenance = {
        "desk_export": {
            "schema": EXPORT_SCHEMA,
            "runs": sorted(per_run),
            "archived_runs": sorted(archived_runs),
            "resolutions": resolutions,
            "not_exported": [n.model_dump(mode="json", exclude_none=True) for n in left],
            "not_exported_counts": counts,
        }
    }
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix=f".{out_dir.name}.desk-export-", dir=out_dir.parent))
    try:
        sources: list[tuple[Path, str]] = []
        for run_id in sorted(per_run):
            path = scratch / f"{run_id}.jsonl"
            rows = sorted(per_run[run_id], key=_row_order)
            path.write_bytes(b"".join(canonical_json(r) + b"\n" for r in rows))
            sources.append((path, f"desk/{run_id}/decisions.jsonl"))
        built = scratch / "snapshot"
        manifest = build_review(built, decisions=sources, provenance=provenance, snapshot_id=sid)
        _install(built, out_dir)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    all_rows = [r for rows in per_run.values() for r in rows]
    return LabelExport(
        snapshot_id=sid,
        manifest_hash=manifest.manifest_hash,
        runs=tuple(sorted(per_run)),
        archived_runs=tuple(sorted(archived_runs)),
        resolutions=resolutions,
        decisions=len(all_rows),
        documents=len({r["doc_id"] for r in all_rows}),
        snapshot_rows=sum(f.rows for f in manifest.files),
        not_exported=tuple(left),
        counts=counts,
    )
