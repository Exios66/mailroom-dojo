"""Finding kinds and their severities, shared by the layer readers and the quality gate.

An **error** makes ``mailroom-labels verify`` fail: a committed snapshot set must have none.
A **warning** is reported and may be accepted by listing it in a snapshot manifest's
``known_warnings``. Warnings are things the resolver already handles safely by flagging
(a stale content hash makes the document unverified, so it is never scored) or that are
expected in real review data (a decision that adds a label no layer had).
"""

from __future__ import annotations

from mailroom_labels.models import Finding

__all__ = ["SEVERITY", "finding"]

SEVERITY: dict[str, str] = {
    # loading
    "manifest_missing": "error",
    "manifest_mismatch": "error",
    "unknown_schema": "error",
    "duplicate_snapshot": "error",
    "corrupt_line": "error",
    "malformed_record": "error",
    "missing_hub": "error",
    # the importer left source data out (rejected lines, unparseable rows, desk decision
    # words it does not know, unsure marks it cannot order against a decision; see
    # models.DROPPED_SOURCE_KEYS): the snapshot is incomplete, not the whole source
    "dropped_source_data": "error",
    # against the corpus index
    "unknown_document": "error",
    "duplicate_document": "error",
    "class_mismatch": "error",
    # A label whose subclass disagrees with the index is stale: the resolver never uses
    # it and flags the document unverified, exactly as for a stale content hash, unless a
    # reviewed subclass correction that fits the index names the label's subclass.
    "subclass_mismatch": "warning",
    # a reviewed subclass correction that does not fit the index (document not indexed,
    # another class, or written against another Hub subclass): the resolver ignores it
    "subclass_correction_mismatch": "warning",
    "stale_content_hash": "warning",
    "text_unverified": "warning",
    # the Hub import did not run the text check, so no document's text was verified
    "text_unchecked": "warning",
    # within and across layers
    "duplicate_label": "error",
    "status_not_allowed": "error",
    "inconsistent_truth_flag": "error",
    "orphan_decision": "warning",
    "conflicting_decision": "error",
    # a snapshot pinned under the profile's legacy_gold_reviews loaded with another manifest
    # hash or layer schema: its legacy gold decisions would silently read as near_gold
    "legacy_pin_mismatch": "error",
    # two staged snapshots name different subclasses for one document: the resolver trusts
    # neither (the document is unverified), and the reviewed subclass must be settled first
    "staged_subclass_conflict": "error",
    # two reviewed subclass corrections of one document name different subclasses: the
    # resolver applies neither
    "subclass_correction_conflict": "error",
    # against the client profile
    "unknown_class": "error",
    "unknown_subclass": "error",
    "unknown_field": "error",
    "type_mismatch": "error",
    "vocabulary_violation": "error",
    # against the client's document roles (ADR-0027): a group_role token the roles do not list
    # for the document's class (never guessed as claim-level), and a package beside a document
    # of the same matter in one label set (the package repeats it: packages are their own revision)
    "unknown_group_role": "error",
    "package_beside_its_documents": "error",
}


def finding(kind: str, **fields: object) -> Finding:
    """A ``Finding`` of ``kind`` with the severity this table assigns it."""
    return Finding(kind=kind, severity=SEVERITY[kind], **fields)  # type: ignore[arg-type]
