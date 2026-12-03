"""Import the sandbox's reviewed subclass corrections
(``data/labels/review/subclass_corrections.jsonl``) as a ``subclass_correction`` snapshot.

Each source row is one review of a document's Hub subclass::

    {"doc_id", "doc_class", "hub_subclass", "subclass", "verdict", "evidence"?,
     "review": {"reviewer", "reviewed_at"?, "note"?, "source"?}}

The snapshot keeps the decision only: document, class, the Hub subclass it was written
against, the reviewed subclass, the verdict (``correct`` or ``rejected``), the review date and
the reviewer. The evidence quotes (document text), the review note and the review's source
run (free text) are never copied; the manifest lists them as ``dropped_keys`` and records the
source file's path and sha256, so the full rows stay one lookup away in the source repository.
A row that does not have this shape, or a document reviewed twice, refuses the whole import.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from mailroom_labels.importers.common import ImportRefused, builder_name, loads_source, read_source
from mailroom_labels.layers import CURRENT_LAYER_SCHEMA
from mailroom_labels.models import SnapshotManifest
from mailroom_labels.snapshot import write_snapshot

__all__ = ["CORRECTIONS_FILE", "DROPPED_KEYS", "build_subclass_corrections"]

KIND = "subclass_correction"
CORRECTIONS_FILE = "subclass_corrections.jsonl"
#: Source keys never copied: document text and free text.
DROPPED_KEYS = ("evidence", "review.note", "review.source")
_REQUIRED = {"doc_id", "doc_class", "hub_subclass", "subclass", "verdict", "review"}
_OPTIONAL = {"evidence"}
_REVIEW_REQUIRED = {"reviewer"}
_REVIEW_OPTIONAL = {"reviewed_at", "note", "source"}


def _name(value: Any) -> bool:
    return isinstance(value, str) and value != "" and value.strip() == value


def _row(raw: Any, line: int) -> dict[str, Any]:
    """The snapshot row of one source row; raises ``ImportRefused`` naming the line."""
    where = f"line {line}"
    if not isinstance(raw, dict):
        raise ImportRefused(f"{where}: not a JSON object")
    doc = raw.get("doc_id")
    where = f"line {line} ({doc})" if isinstance(doc, str) else where
    unknown = sorted(set(raw) - _REQUIRED - _OPTIONAL)
    missing = sorted(_REQUIRED - set(raw))
    if unknown or missing:
        raise ImportRefused(f"{where}: unknown key(s) {unknown}, missing key(s) {missing}")
    review = raw["review"]
    if not isinstance(review, dict):
        raise ImportRefused(f"{where}: review must be an object")
    r_unknown = sorted(set(review) - _REVIEW_REQUIRED - _REVIEW_OPTIONAL)
    r_missing = sorted(_REVIEW_REQUIRED - set(review))
    if r_unknown or r_missing:
        raise ImportRefused(f"{where}: review has unknown key(s) {r_unknown}, missing {r_missing}")
    problems = [k for k in ("doc_id", "doc_class", "subclass") if not _name(raw[k])]
    if not (raw["hub_subclass"] is None or _name(raw["hub_subclass"])):
        problems.append("hub_subclass")
    if raw["verdict"] not in ("correct", "rejected"):
        problems.append("verdict (correct or rejected)")
    if not _name(review["reviewer"]):
        problems.append("review.reviewer")
    reviewed_at = review.get("reviewed_at")
    if not (reviewed_at is None or isinstance(reviewed_at, str)):
        problems.append("review.reviewed_at")
    if problems:
        raise ImportRefused(f"{where}: not readable: {', '.join(problems)}")
    return {
        "document_id": raw["doc_id"],
        "doc_class": raw["doc_class"],
        "hub_subclass": raw["hub_subclass"],
        "subclass": raw["subclass"],
        "verdict": raw["verdict"],
        "reviewed_at": reviewed_at,
        "reviewer": review["reviewer"],
    }


def build_subclass_corrections(
    out_dir: Path | str,
    *,
    source_file: Path | str,
    source_path: str,
    repository: str,
    commit: str,
    snapshot_id: str | None = None,
    known_warnings: Sequence[Mapping[str, str | None]] = (),
) -> SnapshotManifest:
    """Write the snapshot (see the module docstring); ``source_path`` is the file's path inside
    ``repository`` at ``commit``, never a local path. Returns the manifest written."""
    out_dir = Path(out_dir)
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("commit must be the full 40-hex commit")
    data, digest = read_source(source_file)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ImportRefused(f"{CORRECTIONS_FILE}: not UTF-8") from exc
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            raw = loads_source(line)
        except (ValueError, RecursionError) as exc:
            raise ImportRefused(f"line {number}: not JSON ({exc.__class__.__name__})") from exc
        row = _row(raw, number)
        if row["document_id"] in seen:
            raise ImportRefused(f"{row['document_id']}: corrected twice (line {number})")
        seen.add(row["document_id"])
        rows.append(row)
    if not rows:
        raise ImportRefused(f"{CORRECTIONS_FILE}: no corrections")
    source = {
        "repository": repository,
        "commit": commit,
        "file": {"path": source_path, "sha256": digest, "rows": len(rows)},
        "dropped_keys": list(DROPPED_KEYS),
    }
    return write_snapshot(
        out_dir,
        {CORRECTIONS_FILE: rows},
        sort_key=lambda r: r["document_id"],
        snapshot_id=snapshot_id or out_dir.name,
        kind=KIND,
        layer_schema=CURRENT_LAYER_SCHEMA[KIND],
        source=source,
        builder=builder_name("import-subclass-corrections"),
        known_warnings=known_warnings,
    )
