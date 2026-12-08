"""``score_run``: score one sealed run from the record and a label snapshot into a ``Scorecard``.

Issue #48. The flow, in order:

1. **Arguments and pins, before any read.** ``check_evidence=True`` is refused
   (:class:`~.errors.EvidenceCheckUnavailable`: no evidence-span check exists yet). The label
   snapshot must be the pinned one (id, and manifest hash when pinned), and so must the
   stage contract (lineage and version when pinned); else :class:`~.errors.PinMismatchError`.
2. **The stage-contract gate** on the sealed events (:mod:`.contracts_gate`): integrity
   failures leave every row, output failures score 0, ``refuse`` refuses on any error.
3. **Per document**, in doc-id order. The record's doc id is the document's content sha256;
   it is joined to the label whose ``content_sha256`` equals it (two labels with one content
   hash refuse the run). Each document lands in exactly one bucket
   (:data:`~.scorecard.DOCUMENT_BUCKETS`), checked in this order: excluded by the contract;
   unlabelled (no label, or a label with no class); flagged unverified (only under
   ``unverified="flag"``; under ``refuse`` an unverified document raises
   :class:`~mailroom_dojo.labels_interface.UnverifiedDocumentError`); output unreadable (the
   extraction blob is gone, corrupt or not a JSON object: the record cannot say what the
   model produced, so it is left out and counted, unless the contract zeroed it); then
   scored, with no prediction (every requested field 0) when the contract zeroed it, the
   final event is an error, or there is no final event or no extraction. A scored document is
   scored on the effective schema of its *labelled* class and subclass
   (``schemas.effective_schema``) with each field's tier (``score_extraction(schema=...,
   expected_tiers=...)``); a schema the profile cannot score (a placeholder, another class)
   raises and refuses the run.
4. **Rows, per slice, never pooled** (ADR-0026). A document's value on a slice is the mean of
   its scored fields on that slice (trusted: gold and ground truth; silver: silver); a run or
   class value is the mean of those document values over the documents that have at least
   one field on the slice, and ``n`` counts them. ``per_field_scores`` is, per class and
   field, the mean of that field's score over the documents that scored it on the slice. A
   slice with no document is ``Measure.missing`` with a reason. Every measure goes through
   ``table.check``. Values are rounded to four places, like field scores, once: the document
   means are kept unrounded and only the run or class value is rounded.
5. **Classification.** The owner ruled (2026-12-06, #48) that the classification rows stay
   missing until the labels package publishes a tier for each class label. Until then
   ``accuracy`` and ``f1_macro`` are missing on both slices with the reason "class label tier
   not published"; each scored document still keeps its labelled and predicted class (a
   class key of the profile, or ``unknown_class`` for a decision value that names none:
   ``read_outcome``). Once the labels package publishes it, the tier is read from each label
   through the label source, not set by editing a constant; :data:`CLASS_LABEL_TIER` is only
   the interim switch until then (while it is None it decides nothing, so it is not hashed).
   Once computed, ``accuracy`` carries its 95% Wilson interval, from the unrounded share of
   hits; ``f1_macro`` carries none.
6. **Provenance.** The outcome selectors (``selectors``) are recorded in the scorecard's
   provenance beside the run, seal, snapshot, schemas, profile, metric table and contract, so
   they are part of ``inputs_hash``; their sequences are recorded sorted and without repeats,
   since they are only ever read as sets.

Flagged-unverified documents are counted and never scored, so they reach no row. The
scorecard holds no label value, extracted value or document text.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from importlib import metadata
from types import MappingProxyType
from typing import Any, Literal, Protocol

from mailroom_common.contracts import StageContract

from ..classification.labels import ClassLabelSet
from ..classification.metrics import accuracy, macro_prf
from ..field_scoring import ScoringSchema, score_extraction
from ..labels_interface import ExpectedDocument, LabelSource, expected_values
from ..measures import ConfidenceInterval, Measure, MetricTable, Subject, combined_label_status, label_slice
from ..profile import ScoringProfile
from ..statistics import wilson_ci
from ..values.summation import compensated_sum
from .contracts_gate import ContractPolicy, check_contract_policy, gate_run
from .errors import EvidenceCheckUnavailable, PinMismatchError, ScoreRunRefused
from .outcomes import LEGACY_SELECTORS, Outcome, OutcomeSelectors, read_outcome
from .record_reader import Event, SealedRun
from .scorecard import (
    DOCUMENT_BUCKETS,
    DocumentCounts,
    DocumentResult,
    Scorecard,
    ScorecardProvenance,
    ScoreRow,
)

__all__ = ["CLASS_LABEL_STATUS", "CLASS_LABEL_TIER", "RunPins", "SchemaProvider", "score_run"]

#: Interim switch for the class-label tier, None by the owner's ruling of 2026-12-06 on #48: the
#: classification rows stay missing (on both slices) until the labels package publishes a tier per
#: class label. That tier will then be read from each label through the label source, per
#: document, not set here; until then a value (as a test sets) computes them on that tier's slice.
CLASS_LABEL_TIER: str | None = None

_TRUSTED = frozenset({"gold", "ground_truth"})
_OVERALL = "extraction_overall_score"
_PER_FIELD = "per_field_scores"
_CLASS_METRICS = ("accuracy", "f1_macro")
#: The label status a class measure states for its tier (a silver class label has no one status word).
#: Public: the outcome grading states the same status for a verdict that rests on the class label.
CLASS_LABEL_STATUS: Mapping[str, str] = MappingProxyType(
    {"gold": "gold", "ground_truth": "hub", "silver": "mixed"}
)
#: The earlier private name, kept as an alias.
_CLASS_STATUS = CLASS_LABEL_STATUS
_SCORED_BUCKETS = frozenset(DOCUMENT_BUCKETS[:4])


@dataclass(frozen=True)
class RunPins:
    """What the caller pins: the label snapshot (id, and manifest hash when not None) and the stage
    contract (lineage and version, each when not None)."""

    snapshot_id: str
    manifest_hash: str | None = None
    contract_lineage: str | None = None
    contract_version: int | None = None


class SchemaProvider(Protocol):
    """Anything that gives a document's effective schema (the labels package's ``Lineages`` is one)."""

    def effective_schema(self, doc_class: str, subclass: str | None) -> ScoringSchema:
        """The effective schema of this class and subclass."""


@dataclass(frozen=True)
class _ScoredField:
    doc_id: str
    doc_class: str
    field: str
    score: float
    tier: str
    status: str


def _check_pins(pins: RunPins, labels: LabelSource, contract: StageContract | None) -> None:
    if labels.snapshot_id != pins.snapshot_id:
        raise PinMismatchError(
            f"label snapshot {labels.snapshot_id!r} is not the pinned snapshot {pins.snapshot_id!r}"
        )
    if pins.manifest_hash is not None and labels.manifest_hash != pins.manifest_hash:
        raise PinMismatchError(f"label snapshot {pins.snapshot_id!r} has another manifest hash than pinned")
    if pins.contract_lineage is None and pins.contract_version is None:
        return
    if contract is None:
        raise PinMismatchError("a stage contract is pinned, but none was given")
    if pins.contract_lineage is not None and contract.lineage != pins.contract_lineage:
        raise PinMismatchError(
            f"contract lineage {contract.lineage!r} is not the pinned {pins.contract_lineage!r}"
        )
    if pins.contract_version is not None and contract.version != pins.contract_version:
        raise PinMismatchError(
            f"contract version {contract.version} is not the pinned {pins.contract_version}"
        )


def _labels_by_content(labels: LabelSource) -> dict[str, ExpectedDocument]:
    by_sha: dict[str, ExpectedDocument] = {}
    for document in labels.documents():
        sha = document.content_sha256
        if not sha:
            continue
        if sha in by_sha:
            raise ScoreRunRefused(
                f"label snapshot {labels.snapshot_id!r} has two documents with content hash {sha}",
                code="duplicate_label_content",
            )
        by_sha[sha] = document
    return by_sha


def _mean(values: Iterable[float]) -> float:
    """The unrounded mean (compensated sum); callers round the final value only."""
    items = list(values)
    return compensated_sum(items) / len(items)


def _slice_tiers(slice_: str) -> frozenset[str]:
    return _TRUSTED if slice_ == "trusted" else frozenset({"silver"})


def _missing(metric: str, slice_: str, subject: Subject, reason: str) -> Measure:
    # A missing silver row states its tier, so no view can show it as a headline.
    return Measure.missing(
        method=metric,
        reason=reason,
        subject=subject,
        label_tiers=("silver",) if slice_ == "silver" else (),
    )


def _measure(
    metric: str, slice_: str, subject: Subject, per_doc: Mapping[str, list[_ScoredField]]
) -> Measure:
    """The mean over documents of each document's mean on this slice (see the module doc)."""
    if not per_doc:
        return _missing(metric, slice_, subject, f"no {slice_} labelled field scored")
    fields = [item for items in per_doc.values() for item in items]
    return Measure(
        value=round(_mean(_mean(item.score for item in per_doc[doc]) for doc in sorted(per_doc)), 4),
        n=len(per_doc),
        cost_basis="none",
        label_status=combined_label_status(item.status for item in fields),
        method=metric,
        subject=subject,
        label_tiers=frozenset(item.tier for item in fields),
    )


def _by_doc(items: Iterable[_ScoredField]) -> dict[str, list[_ScoredField]]:
    out: dict[str, list[_ScoredField]] = {}
    for item in items:
        out.setdefault(item.doc_id, []).append(item)
    return out


def _extraction_rows(scored: list[_ScoredField], table: MetricTable, backend: str) -> list[ScoreRow]:
    rows: list[ScoreRow] = []
    classes = sorted({item.doc_class for item in scored})
    for slice_ in ("trusted", "silver"):
        tiers = _slice_tiers(slice_)
        on_slice = [item for item in scored if item.tier in tiers]
        measures = [_measure(_OVERALL, slice_, Subject(), _by_doc(on_slice))]
        for doc_class in classes:
            in_class = [item for item in on_slice if item.doc_class == doc_class]
            measures.append(_measure(_OVERALL, slice_, Subject(doc_class=doc_class), _by_doc(in_class)))
            for name in sorted({item.field for item in scored if item.doc_class == doc_class}):
                subject = Subject(doc_class=doc_class, field=name)
                per_doc = _by_doc(item for item in in_class if item.field == name)
                measures.append(_measure(_PER_FIELD, slice_, subject, per_doc))
        for measure in measures:
            table.check(measure)
            rows.append(ScoreRow(metric=measure.method, slice=slice_, measure=measure, backend=backend))
    return rows


def _classification_rows(
    documents: list[DocumentResult],
    profile: ScoringProfile,
    table: MetricTable,
    backend: str,
    class_tier: str | None,
) -> list[ScoreRow]:
    """``accuracy`` and ``f1_macro`` on both slices: missing while ``class_tier`` is None."""
    rows: list[ScoreRow] = []
    pairs = [
        (doc.true_class or "", doc.predicted_class or "")
        for doc in documents
        if doc.bucket in _SCORED_BUCKETS
    ]
    tier_slice = label_slice([class_tier]) if class_tier is not None else None
    for metric in _CLASS_METRICS:
        for slice_ in ("trusted", "silver"):
            if class_tier is None:
                measure = _missing(metric, slice_, Subject(), "class label tier not published")
            elif slice_ != tier_slice or not pairs:
                measure = _missing(metric, slice_, Subject(), f"no {slice_} class label scored")
            else:
                label_set = ClassLabelSet.from_profile(profile)
                expected = [true for true, _ in pairs]
                predicted = [pred for _, pred in pairs]
                value = (
                    accuracy(expected, predicted, label_set)
                    if metric == "accuracy"
                    else float(macro_prf(expected, predicted, label_set)["f1_macro"])
                )
                measure = Measure(
                    value=value,
                    n=len(pairs),
                    cost_basis="none",
                    label_status=CLASS_LABEL_STATUS[class_tier],
                    method=metric,
                    label_tiers=frozenset({class_tier}),
                    ci=_wilson(expected, predicted, label_set) if metric == "accuracy" else None,
                )
            table.check(measure)
            rows.append(ScoreRow(metric=metric, slice=slice_, measure=measure, backend=backend))
    return rows


def _wilson(expected: list[str], predicted: list[str], label_set: ClassLabelSet) -> ConfidenceInterval | None:
    """The 95% Wilson interval of accuracy over the documents (bounds rounded outward, 4 places).

    Taken from the unrounded share of hits (counted as ``accuracy`` counts them), never from the
    rounded value, so the reported interval always contains the exact one. Accuracy is a rate, so
    it carries one; ``f1_macro`` is not a proportion and carries none.
    """
    if not expected:
        return None
    hits = sum(
        1
        for true, pred in zip(expected, predicted, strict=True)
        if label_set.normalize(pred) == label_set.normalize(true)
    )
    interval = wilson_ci(hits / len(expected), len(expected))
    if interval is None:
        return None
    return ConfidenceInterval(low=interval.lo, high=interval.hi, level=0.95, method="wilson")


def _class_reader(profile: ScoringProfile) -> Callable[[str], str | None]:
    """Read a decision's class value as a class key of ``profile``, or None (see ``read_outcome``).

    An exact class key is kept; any other value goes through the profile's class label rules
    (``ClassLabelSet.normalize``, as classification reads a classifier output) and is kept only
    when that yields a class key.
    """
    keys = frozenset(profile.class_keys)
    label_sets: list[ClassLabelSet] = []

    def read(value: str) -> str | None:
        if value in keys:
            return value
        if not label_sets:
            label_sets.append(ClassLabelSet.from_profile(profile))
        key = label_sets[0].normalize(value)
        return key if key in keys else None

    return read


def _zero_bucket(outcome: Outcome, zeroed: bool) -> tuple[str, dict[str, Any] | None]:
    if zeroed:
        return "scored_zero_by_contract", None
    if outcome.state == "error":
        return "scored_zero_output_error", None
    if outcome.state in ("no_extraction", "no_final_event"):
        return "scored_zero_output_missing", None
    return "scored", outcome.predicted


def _dojo_version() -> str:
    try:
        return metadata.version("mailroom-dojo")
    except metadata.PackageNotFoundError:
        return "unknown"


def score_run(
    run: SealedRun,
    labels: LabelSource,
    profile: ScoringProfile,
    schemas: SchemaProvider,
    table: MetricTable,
    *,
    pins: RunPins,
    contract: StageContract | None = None,
    vocabularies: Mapping[str, Iterable[str]] | None = None,
    contract_policy: ContractPolicy = "exclude",
    unverified: Literal["refuse", "flag"] = "refuse",
    check_evidence: bool = False,
    selectors: OutcomeSelectors = LEGACY_SELECTORS,
) -> Scorecard:
    """Score one sealed run (see the module doc for the flow, the buckets and the aggregation rule).

    ``run`` comes from :func:`~.record_reader.open_sealed_run`, which has already refused an
    unsealed, pruned or damaged run.
    """
    if check_evidence:
        raise EvidenceCheckUnavailable(
            "check_evidence=True: no evidence-span check exists yet, so none can be reported as run"
        )
    if unverified not in ("refuse", "flag"):
        raise ValueError(f"unverified must be 'refuse' or 'flag', not {unverified!r}")
    check_contract_policy(contract_policy)
    _check_pins(pins, labels, contract)

    header = run.header
    events = list(run.events())
    gate = gate_run(contract, header, events, policy=contract_policy, vocabularies=vocabularies)

    run_docs = set(selectors.run_doc_ids)
    by_doc: dict[str, list[Event]] = {}
    for event in events:
        if event.doc_id not in run_docs:
            by_doc.setdefault(event.doc_id, []).append(event)
    doc_ids = sorted((set(header.document_ids) - run_docs) | set(by_doc))
    label_for = _labels_by_content(labels)
    classify = _class_reader(profile)

    results: list[DocumentResult] = []
    scored: list[_ScoredField] = []
    schemas_used: set[tuple[str, str]] = set()
    for doc_id in doc_ids:
        rules = tuple(gate.rules_by_document.get(doc_id, ()))
        if doc_id in gate.excluded:
            results.append(DocumentResult(doc_id, "excluded_by_contract", None, rules, None, None, None))
            continue
        label = label_for.get(doc_id)
        if label is None or not label.doc_class:
            results.append(DocumentResult(doc_id, "unlabelled", None, rules, None, None, None))
            continue
        expected = expected_values(label, profile, unverified=unverified)
        outcome = read_outcome(by_doc.get(doc_id, ()), selectors, run.read_blob, classify)
        if not expected.verified:
            results.append(
                DocumentResult(
                    doc_id,
                    "flagged_unverified",
                    outcome.state,
                    rules,
                    None,
                    expected.class_key,
                    outcome.predicted_class,
                )
            )
            continue
        # A contract-zeroed document scores 0 whatever its output holds, so it never leaves the rows here.
        if outcome.state == "unreadable" and doc_id not in gate.zeroed:
            results.append(
                DocumentResult(
                    doc_id,
                    "excluded_output_unreadable",
                    outcome.state,
                    rules,
                    None,
                    expected.class_key,
                    outcome.predicted_class,
                )
            )
            continue
        bucket, predicted = _zero_bucket(outcome, doc_id in gate.zeroed)
        schema = schemas.effective_schema(expected.class_key, expected.subclass)
        result = score_extraction(
            profile,
            expected.class_key,
            predicted,
            expected.fields,
            schema=schema,
            subclass=expected.subclass,
            expected_tiers=expected.field_tier,
        )
        schemas_used.add((schema.id, schema.hash))
        tiers = result.field_tiers or {}
        doc_fields = tuple(sorted((name, score, tiers[name]) for name, score in result.field_scores.items()))
        # A field with a tier but no status of its own (a marker derived from the subclass) rests on
        # the document's labels, so it takes their combined status; "mixed" only when there is none.
        own = tuple(expected.field_status.values())
        doc_status = combined_label_status(own) if own else "mixed"
        for name, score, tier in doc_fields:
            status = expected.field_status.get(name, doc_status)
            scored.append(_ScoredField(doc_id, expected.class_key, name, score, tier, status))
        results.append(
            DocumentResult(
                doc_id,
                bucket,
                outcome.state,
                rules,
                schema.id,
                expected.class_key,
                outcome.predicted_class,
                doc_fields,
            )
        )

    counts = DocumentCounts(
        documents=len(doc_ids),
        buckets={name: sum(1 for doc in results if doc.bucket == name) for name in DOCUMENT_BUCKETS},
    )
    backend = header.backend
    rows = _extraction_rows(scored, table, backend) + _classification_rows(
        results, profile, table, backend, CLASS_LABEL_TIER
    )
    provenance = ScorecardProvenance(
        run_id=header.run_id,
        run_hash=run.run_hash,
        seal_n=run.seal_n,
        seal_hash=run.seal_hash,
        backend=backend,
        snapshot_id=labels.snapshot_id,
        manifest_hash=labels.manifest_hash,
        schemas=tuple(sorted(schemas_used)),
        profile_hash=profile.content_hash,
        metric_table_hash=table.content_hash,
        contract=gate.provenance,
        evidence_checked=False,
        unverified_policy=unverified,
        dojo_version=_dojo_version(),
        outcome_selectors=selectors.to_dict(),
    )
    return Scorecard(
        provenance=provenance,
        counts=counts,
        rows=tuple(rows),
        contract_failures=gate.failure_rows,
        documents=tuple(results),
    )
