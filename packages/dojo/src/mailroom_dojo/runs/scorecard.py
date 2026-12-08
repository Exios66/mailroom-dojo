"""The frozen ``Scorecard`` ``score_run`` returns, and its parts.

A scorecard holds, for one sealed run scored against one label snapshot:

- :class:`ScoreRow` values: one ``Measure`` per metric, subject and **label slice**
  (``trusted``: gold and ground truth; ``silver``), never pooled (ADR-0026);
- :class:`~.contracts_gate.ContractFailureRow` values: one per failed stage-contract rule;
- :class:`DocumentCounts`: every document of the run in exactly one bucket, and the buckets
  sum to the run's documents (checked when built; a mismatch refuses the run);
- :class:`DocumentResult` values: per document its bucket, outcome, failed rule ids, schema,
  classes and per-field score and tier; never a label value, an extracted value or document
  text;
- :class:`ScorecardProvenance`: what the numbers rest on.

:meth:`Scorecard.headline` reads the trusted slice only, through the metric table's
``view_measures``. :attr:`Scorecard.inputs_hash` hashes the provenance alone (the same inputs
give the same hash); :attr:`Scorecard.scorecard_hash` hashes the whole body. Both use the
workspace's canonical JSON (``mailroom_common.hashing``). The body holds no timestamp and no
path; documents are sorted by doc id and rows by metric, slice and subject, so one input gives
one byte string.

Every part is immutable, so the body cannot drift from ``scorecard_hash`` after it is built: the
bucket counts, the contract provenance and the outcome selectors (nested mappings included) are
stored as read-only mappings and lists as tuples (``_freeze``); assigning to one raises
``TypeError``. ``to_dict`` turns them back into plain dicts and lists, so the JSON bytes are the
same.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any

from mailroom_common.hashing import canonical_json, hash_obj

from ..measures import Measure, MetricTable
from .contracts_gate import ContractFailureRow
from .errors import ScoreRunRefused

__all__ = [
    "DOCUMENT_BUCKETS",
    "SCORECARD_FORMAT",
    "ContractFailureRow",
    "DocumentCounts",
    "DocumentResult",
    "FrozenMapping",
    "ScoreRow",
    "Scorecard",
    "ScorecardProvenance",
]

#: The scorecard body's format; bumped when its keys change meaning.
SCORECARD_FORMAT = 1

#: Every document bucket, in report order. The first four are scored (in the score rows); the
#: rest are counted only.
DOCUMENT_BUCKETS: tuple[str, ...] = (
    "scored",
    "scored_zero_output_error",
    "scored_zero_output_missing",
    "scored_zero_by_contract",
    "excluded_by_contract",
    "excluded_output_unreadable",
    "unlabelled",
    "flagged_unverified",
)


class FrozenMapping(Mapping[str, Any]):
    """A read-only mapping: no item assignment or deletion (``TypeError``), and it pickles.

    Public so other Dojo subpackages (``outcome``) reuse it; ``_FrozenMapping`` stays an alias.
    """

    __slots__ = ("_items",)

    def __init__(self, items: Mapping[str, Any]) -> None:
        self._items = dict(items)

    def __getitem__(self, key: str) -> Any:
        return self._items[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self._items!r})"


#: The earlier private name, kept so existing imports and pickles still resolve.
_FrozenMapping = FrozenMapping


def _freeze(value: Any) -> Any:
    """``value`` with every mapping read only and every list a tuple, recursively."""
    if isinstance(value, Mapping):
        return _FrozenMapping({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(item) for item in value)
    return value


def _thaw(value: Any) -> Any:
    """The plain JSON form of a frozen value: dicts and lists again."""
    if isinstance(value, Mapping):
        return {key: _thaw(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_thaw(item) for item in value]
    return value


def _subject_key(measure: Measure) -> tuple[str, str, str]:
    subject = measure.subject
    return (subject.agent or "", subject.doc_class or "", subject.field or "")


@dataclass(frozen=True)
class ScoreRow:
    """One result: a metric's ``Measure`` on one label slice, with the run's backend as a column.

    A valued measure must rest on its slice's tiers (a trusted row on gold or ground truth, a
    silver row on silver); a missing measure says why.
    """

    metric: str
    slice: str
    measure: Measure
    backend: str

    def __post_init__(self) -> None:
        if self.slice not in ("trusted", "silver"):
            raise ValueError(f"slice must be trusted or silver, not {self.slice!r}")
        if self.metric != self.measure.method:
            raise ValueError(f"row {self.metric!r} holds a measure of {self.measure.method!r}")
        if self.measure.value is not None and self.measure.label_slice != self.slice:
            raise ValueError(
                f"{self.metric}: a {self.slice} row holds a measure on the {self.measure.label_slice} slice"
            )

    @property
    def sort_key(self) -> tuple[str, str, tuple[str, str, str]]:
        """Metric, slice, then subject (agent, class, field)."""
        return (self.metric, self.slice, _subject_key(self.measure))

    def to_dict(self) -> dict[str, Any]:
        """A plain dict for JSON output."""
        return {"metric": self.metric, "slice": self.slice, "backend": self.backend, **self.measure.to_dict()}


@dataclass(frozen=True)
class DocumentCounts:
    """How many of the run's documents fell in each bucket (:data:`DOCUMENT_BUCKETS`), read only.

    Built only when every bucket is named, none is negative and they sum to ``documents``;
    otherwise :class:`~.errors.ScoreRunRefused` (code ``document_count_mismatch``): a document
    that went nowhere, or went twice, would make every rate a lie.
    """

    documents: int
    buckets: Mapping[str, int]

    def __post_init__(self) -> None:
        names = tuple(self.buckets)
        if set(names) != set(DOCUMENT_BUCKETS) or any(n < 0 for n in self.buckets.values()):
            raise ScoreRunRefused(
                f"document buckets must be exactly {', '.join(DOCUMENT_BUCKETS)}, each >= 0",
                code="document_count_mismatch",
            )
        total = sum(self.buckets.values())
        if total != self.documents:
            raise ScoreRunRefused(
                f"document buckets sum to {total}, but the run has {self.documents} documents",
                code="document_count_mismatch",
            )
        object.__setattr__(
            self, "buckets", _FrozenMapping({name: self.buckets[name] for name in DOCUMENT_BUCKETS})
        )

    def to_dict(self) -> dict[str, Any]:
        """A plain dict for JSON output."""
        return {"documents": self.documents, **self.buckets}


@dataclass(frozen=True)
class DocumentResult:
    """One document's result: tokens, ids, hashes and numbers only (see the module doc).

    ``fields`` holds ``(field, score, tier)`` for each scored field, sorted by field.
    """

    doc_id: str
    bucket: str
    outcome: str | None
    contract_rules: tuple[str, ...]
    schema_id: str | None
    true_class: str | None
    predicted_class: str | None
    fields: tuple[tuple[str, float, str], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """A plain dict for JSON output."""
        return {
            "doc_id": self.doc_id,
            "bucket": self.bucket,
            "outcome": self.outcome,
            "contract_rules": list(self.contract_rules),
            "schema_id": self.schema_id,
            "true_class": self.true_class,
            "predicted_class": self.predicted_class,
            "fields": [{"field": name, "score": score, "tier": tier} for name, score, tier in self.fields],
        }


@dataclass(frozen=True)
class ScorecardProvenance:
    """What a scorecard's numbers rest on. Hashed alone into :attr:`Scorecard.inputs_hash`."""

    run_id: str
    run_hash: str
    seal_n: int
    seal_hash: str
    backend: str
    snapshot_id: str
    manifest_hash: str
    schemas: tuple[tuple[str, str], ...]
    profile_hash: str
    metric_table_hash: str
    contract: Mapping[str, Any]
    evidence_checked: bool
    unverified_policy: str
    dojo_version: str
    outcome_selectors: Mapping[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "contract", _freeze(self.contract))
        object.__setattr__(self, "outcome_selectors", _freeze(self.outcome_selectors))

    def to_dict(self) -> dict[str, Any]:
        """A plain dict for JSON output."""
        return {
            "run_id": self.run_id,
            "run_hash": self.run_hash,
            "seal": {"n": self.seal_n, "hash": self.seal_hash},
            "backend": self.backend,
            "label_snapshot": {"id": self.snapshot_id, "manifest_hash": self.manifest_hash},
            "schemas": [{"id": schema_id, "hash": schema_hash} for schema_id, schema_hash in self.schemas],
            "profile_hash": self.profile_hash,
            "metric_table_hash": self.metric_table_hash,
            "contract": _thaw(self.contract),
            "evidence_checked": self.evidence_checked,
            "unverified_policy": self.unverified_policy,
            "dojo_version": self.dojo_version,
            "outcome_selectors": _thaw(self.outcome_selectors),
        }


@dataclass(frozen=True)
class Scorecard:
    """The scores of one sealed run (see the module doc). Immutable."""

    provenance: ScorecardProvenance
    counts: DocumentCounts
    rows: tuple[ScoreRow, ...]
    contract_failures: tuple[ContractFailureRow, ...]
    documents: tuple[DocumentResult, ...]
    inputs_hash: str = field(init=False)
    scorecard_hash: str = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "rows", tuple(sorted(self.rows, key=lambda row: row.sort_key)))
        object.__setattr__(
            self, "contract_failures", tuple(sorted(self.contract_failures, key=lambda row: row.rule_id))
        )
        object.__setattr__(self, "documents", tuple(sorted(self.documents, key=lambda doc: doc.doc_id)))
        object.__setattr__(self, "inputs_hash", hash_obj(self.provenance.to_dict()))
        object.__setattr__(self, "scorecard_hash", hash_obj(self._body()))

    def _body(self) -> dict[str, Any]:
        return {
            "format": SCORECARD_FORMAT,
            "provenance": self.provenance.to_dict(),
            "inputs_hash": self.inputs_hash,
            "document_counts": self.counts.to_dict(),
            "rows": [row.to_dict() for row in self.rows],
            "contract_failures": [row.to_dict() for row in self.contract_failures],
            "documents": [doc.to_dict() for doc in self.documents],
        }

    def to_dict(self) -> dict[str, Any]:
        """The body plus ``scorecard_hash`` (the hash of everything else)."""
        return {**self._body(), "scorecard_hash": self.scorecard_hash}

    def to_json(self) -> bytes:
        """The canonical JSON bytes of :meth:`to_dict`."""
        return canonical_json(self.to_dict())

    def headline(self, table: MetricTable) -> tuple[Measure, ...]:
        """The measures a headline may show: the trusted slice only, through ``table.view_measures``."""
        return table.view_measures(row.measure for row in self.rows if row.slice == "trusted")

    def row(
        self, metric: str, slice_: str, *, doc_class: str | None = None, field_: str | None = None
    ) -> ScoreRow:
        """The one row of ``metric`` on ``slice_`` about this class and field (None: the whole run)."""
        found = [
            row
            for row in self.rows
            if row.metric == metric
            and row.slice == slice_
            and row.measure.subject.doc_class == doc_class
            and row.measure.subject.field == field_
        ]
        if len(found) != 1:
            raise KeyError(f"{len(found)} rows for {metric!r} on {slice_!r} ({doc_class!r}, {field_!r})")
        return found[0]
