"""Where a run's final outcome of each document sits in the record: the outcome selectors.

The record is domain-free (R4): it stores node names, event kinds, decision keys and blob
roles as data. :class:`OutcomeSelectors` names, as data, which of them carry a document's
final extraction and predicted class, so a run written by another lineage (the engine) is a
new selector value, never a branch in code. :data:`LEGACY_SELECTORS` matches what the record
importer writes for a sandbox run (``mailroom_record.importer.sandbox_run``, its module doc):
each ``items.jsonl`` row is one ``node="item"`` event of kind ``output``, or ``error`` when the
item failed; ``decision["doc_type"]`` is the predicted class; the extraction is an
``extraction`` blob in ``outputs``, a JSON object.

:func:`read_outcome` takes a document's sealed events and returns its :class:`Outcome`:

- the final event is the highest-``seq`` event whose node and kind the selectors name;
- ``state`` is ``ok`` (an extraction was read), ``error`` (the final event is an error kind),
  ``no_extraction`` (an output event with no extraction blob), ``no_final_event`` (the
  document never reached one) or ``unreadable`` (the blob is missing, tombstoned, corrupt,
  not JSON or not a JSON object);
- ``predicted`` is the extraction (a dict) only when ``state`` is ``ok``, else None;
- ``predicted_class`` is the decision's class key when it is a string, else None.

It never returns or logs blob text beyond the parsed extraction handed to the scorer.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from .record_reader import BlobRef, BlobUnavailable, Event

__all__ = ["LEGACY_SELECTORS", "OUTCOME_STATES", "Outcome", "OutcomeSelectors", "read_outcome"]

#: Every outcome state, in report order.
OUTCOME_STATES = ("ok", "error", "no_extraction", "no_final_event", "unreadable")


@dataclass(frozen=True)
class OutcomeSelectors:
    """Which events, blob role and decision key hold a document's final outcome (see the module doc).

    ``run_doc_ids`` are the doc ids that carry run-level events, not documents.
    """

    final_nodes: tuple[str, ...]
    final_kinds: tuple[str, ...]
    error_kinds: tuple[str, ...]
    extraction_role: str
    class_key: str
    run_doc_ids: tuple[str, ...]


#: The record importer's shape for a sandbox run (``mailroom_record.importer.sandbox_run``).
LEGACY_SELECTORS = OutcomeSelectors(
    final_nodes=("item",),
    final_kinds=("output", "error"),
    error_kinds=("error",),
    extraction_role="extraction",
    class_key="doc_type",
    run_doc_ids=("_run",),
)


@dataclass(frozen=True)
class Outcome:
    """One document's final outcome as read from its sealed events."""

    state: str
    predicted: dict[str, Any] | None
    predicted_class: str | None


def read_outcome(
    events: Iterable[Event], selectors: OutcomeSelectors, read_blob: Callable[[BlobRef], bytes]
) -> Outcome:
    """The final outcome of one document's events (see the module doc)."""
    finals = [
        event
        for event in events
        if event.node in selectors.final_nodes and event.kind in selectors.final_kinds
    ]
    if not finals:
        return Outcome("no_final_event", None, None)
    final = max(finals, key=lambda event: event.seq)
    decision = final.decision if isinstance(final.decision, dict) else {}
    raw_class = decision.get(selectors.class_key)
    predicted_class = raw_class if isinstance(raw_class, str) and raw_class.strip() else None
    if final.kind in selectors.error_kinds:
        return Outcome("error", None, predicted_class)
    refs = [ref for ref in final.outputs if ref.role == selectors.extraction_role]
    if not refs:
        return Outcome("no_extraction", None, predicted_class)
    try:
        parsed = json.loads(read_blob(refs[0]))
    except (BlobUnavailable, ValueError, RecursionError):
        return Outcome("unreadable", None, predicted_class)
    if not isinstance(parsed, dict):
        return Outcome("unreadable", None, predicted_class)
    return Outcome("ok", parsed, predicted_class)
