"""``score_run_layer``: completion, tokens, latency and cost with its basis for one sealed run.

Issue #49 (D5), first chunk. It sits beside ``score_run`` and reads the same sealed run
(``open_sealed_run``), needing no labels: the calls come from :func:`~.calls.read_calls`, the
documents' final outcomes from ``read_outcome`` and the prices from a :class:`~.prices.PriceSheet`.
Every launch path (a hosted API, a Modal or vLLM job, a Compose run, a local server) goes
through this one code path; the run header's ``backend`` label is a column of each row.

**Rows** (:class:`RunLayerRow`), each a ``Measure`` checked by ``MetricTable.check``, in three
scopes:

- ``run``: the per-call metrics below over every call of the run, plus ``success_rate`` and
  ``cost_per_document`` (both run-only);
- ``agent_model``: the per-call metrics over the calls of one (agent, model) pair; a blank agent
  or model is read as none named (:func:`~.calls.read_calls`);
- ``class``: ``cost_per_document`` only, over the documents of one class and their calls
  (run-level calls, on ``run_doc_ids``, belong to no class), when the caller passes
  ``doc_classes`` (a doc id to class map, for example a scorecard's labelled classes; the run
  layer reads no labels itself). Every class in the map must be a non-blank string, and every
  doc id and class must encode as UTF-8 (a lone surrogate could not be hashed into the card):
  ``ValueError`` naming ``doc_classes`` and the document otherwise.

Per-call metrics: ``llm_call_count``; ``prompt_tokens``, ``completion_tokens`` and
``total_tokens`` (sums); ``e2e_latency_seconds`` (mean), ``e2e_p50`` and ``e2e_p95`` (linear
interpolation between order statistics); ``tokens_per_second`` (the mean over calls of
``tokens_out`` over latency); ``error_rate`` (the share of calls not ``completed``); and
``estimated_cost_usd`` (the sum of each call's price, cost basis ``token_price_estimate``).
``success_rate`` is the share of the run's documents whose final event is not an error (an
``ok``, ``no_extraction`` or ``unreadable`` outcome: the run finished them). ``cost_per_document``
is every call's price (run-level calls included) over the run's documents.

**Intervals.** The two proportions, ``success_rate`` (k finished documents of n) and every
``error_rate`` row (k calls not completed of n, in each scope), carry a two-sided 95% exact
Clopper-Pearson interval (:func:`~mailroom_dojo.statistics.clopper_pearson_interval`, method
``clopper_pearson_exact``), its bounds rounded outward to 4 decimals (low down, high up), so the
reported interval contains the exact one and the value. No other run-layer figure has one; a
missing rate has none.

**Missing, never zero.** A figure needs its input on every call it covers: when a backend did
not report a field on any one call, the figure is ``Measure.missing`` with the reason
``not_reported_by_backend`` (or the price sheet's reason: ``no_price_for_model``,
``cached_above_input``, ``price_out_of_range``), never a partial sum or a zero. A latency of 0
(or one so small its seconds round to 0) gives no tokens per second (``zero_latency``). A value
too large for a float (a sum or mean over the calls, a call's rate among them) is missing too,
never inf: ``price_out_of_range`` for a cost figure, ``value_out_of_range`` for any other.
Counts (calls and tokens) are summed as exact integers and turned into a float once. When the
calls miss values for different reasons, the figure names one, by the fixed order of
:data:`MISSING_REASON_PRIORITY`. A run with no
model call (an imported sandbox run records none) has every call figure missing with
``no_model_call_recorded``; a scope with no document has ``success_rate`` and
``cost_per_document`` missing with ``no_document``.

**Completion** (:class:`CompletionRow`): for the run and for each (agent, model) pair (no class
rows), how many calls fell in each completion class (``completed``, ``length_finish``,
``context_overflow``, ``other_error``).

A serving row of the metric table targets the ``SERVING`` family (the old ``local_vs_api``
suite), so a serving measure names an agent in its subject only when its row targets that
agent; the row's ``agent`` and ``model`` columns always carry the group. The card holds no
document text, no extracted value and no decision text. :attr:`RunLayerCard.card_hash` is the
hash of its canonical JSON body (no timestamp, no path; rows and groups sorted with None
before every string, so the hash never follows set order or the hash seed).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

from mailroom_common.hashing import canonical_json, hash_obj

from ..measures import ConfidenceInterval, Measure, MetricTable, Subject
from ..runs.outcomes import LEGACY_SELECTORS, OutcomeSelectors, read_outcome
from ..runs.record_reader import Event, SealedRun
from ..statistics import clopper_pearson_interval, round_down, round_up
from ..values.summation import compensated_sum
from .calls import (
    COMPLETION_CLASSES,
    DEFAULT_CALL_SELECTORS,
    CallSelectors,
    ModelCall,
    encodes_as_utf8,
    read_calls,
)
from .prices import PriceSheet

__all__ = [
    "MISSING_REASON_PRIORITY",
    "RUN_LAYER_FORMAT",
    "SCOPES",
    "CompletionRow",
    "RunLayerCard",
    "RunLayerProvenance",
    "RunLayerRow",
    "score_run_layer",
]

#: The card body's format; bumped when its keys change meaning.
RUN_LAYER_FORMAT = 1
#: The row scopes, in report order.
SCOPES: tuple[str, ...] = ("run", "agent_model", "class")
_NOT_REPORTED = "not_reported_by_backend"
_NO_CALL = "no_model_call_recorded"
_PRICED = "token_price_estimate"
_NO_DOCUMENT = "no_document"
_FINISHED = frozenset({"ok", "no_extraction", "unreadable"})

#: When the calls a figure covers miss their values for different reasons, the figure names one:
#: the first of these present (a field the backend did not report, before a model the sheet does
#: not price, before a broken cached count, before a price too large for a float, before a zero
#: latency). A reason not listed here comes after them, in sorted order. ``value_out_of_range``
#: is not a call's reason: a figure whose aggregate is not finite names it alone (:func:`_figure`).
MISSING_REASON_PRIORITY: tuple[str, ...] = (
    _NOT_REPORTED,
    "no_price_for_model",
    "cached_above_input",
    "price_out_of_range",
    "zero_latency",
)
_OUT_OF_RANGE = "value_out_of_range"
#: The proportions (a mean of 0 or 1 per item) that carry an exact interval, its level, method
#: and the decimals its bounds are rounded outward to.
_PROPORTIONS = frozenset({"error_rate", "success_rate"})
_CI_LEVEL = 0.95
_CI_METHOD = "clopper_pearson_exact"
_CI_PLACES = 4

#: One value per call (an exact int for a count), or None with the reason it has none.
_Item = tuple[float | int | None, str | None]


def _order(value: str | None) -> tuple[int, str]:
    """A sort key that puts None before every string, "" included, so no two groups tie."""
    return (0, "") if value is None else (1, value)


def _first_reason(reasons: set[str]) -> str:
    """The one reason a figure names (see :data:`MISSING_REASON_PRIORITY`)."""
    rank = {reason: index for index, reason in enumerate(MISSING_REASON_PRIORITY)}
    return min(reasons, key=lambda reason: (rank.get(reason, len(rank)), reason))


@dataclass(frozen=True)
class RunLayerRow:
    """One run-layer figure: a metric's ``Measure`` for one scope and group, with the backend."""

    metric: str
    scope: str
    backend: str
    agent: str | None
    model: str | None
    measure: Measure

    @property
    def sort_key(self) -> tuple[str, int, tuple[int, str], tuple[int, str], tuple[int, str]]:
        """Metric, scope, agent, model, class; None sorts before every string, "" included."""
        doc_class = self.measure.subject.doc_class
        return (
            self.metric,
            SCOPES.index(self.scope),
            _order(self.agent),
            _order(self.model),
            _order(doc_class),
        )

    def to_dict(self) -> dict[str, Any]:
        """A plain dict for JSON output."""
        head = {"metric": self.metric, "scope": self.scope, "backend": self.backend}
        return {**head, "agent": self.agent, "model": self.model, **self.measure.to_dict()}


@dataclass(frozen=True)
class CompletionRow:
    """How many calls of one scope and group fell in each completion class, in class order."""

    scope: str
    agent: str | None
    model: str | None
    counts: tuple[tuple[str, int], ...]

    def to_dict(self) -> dict[str, Any]:
        """A plain dict for JSON output."""
        return {"scope": self.scope, "agent": self.agent, "model": self.model, **dict(self.counts)}


@dataclass(frozen=True)
class RunLayerProvenance:
    """What a run-layer card rests on: the run, the seal, the tables and selectors it read."""

    run_id: str
    run_hash: str
    seal_n: int
    seal_hash: str
    backend: str
    metric_table_hash: str
    price_sheet: tuple[tuple[str, Any], ...]
    call_selectors: CallSelectors
    outcome_selectors: OutcomeSelectors
    doc_classes_hash: str | None

    def to_dict(self) -> dict[str, Any]:
        """A plain dict for JSON output."""
        return {
            "run_id": self.run_id,
            "run_hash": self.run_hash,
            "seal": {"n": self.seal_n, "hash": self.seal_hash},
            "backend": self.backend,
            "metric_table_hash": self.metric_table_hash,
            "price_sheet": dict(self.price_sheet),
            "call_selectors": self.call_selectors.to_dict(),
            "outcome_selectors": self.outcome_selectors.to_dict(),
            "doc_classes_hash": self.doc_classes_hash,
        }


@dataclass(frozen=True)
class RunLayerCard:
    """The run layer of one sealed run (see the module doc). Immutable."""

    provenance: RunLayerProvenance
    documents: int
    rows: tuple[RunLayerRow, ...]
    completion: tuple[CompletionRow, ...]
    card_hash: str = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "rows", tuple(sorted(self.rows, key=lambda row: row.sort_key)))
        object.__setattr__(self, "card_hash", hash_obj(self._body()))

    def _body(self) -> dict[str, Any]:
        return {
            "format": RUN_LAYER_FORMAT,
            "provenance": self.provenance.to_dict(),
            "documents": self.documents,
            "rows": [row.to_dict() for row in self.rows],
            "completion": [row.to_dict() for row in self.completion],
        }

    def to_dict(self) -> dict[str, Any]:
        """The body plus ``card_hash``."""
        return {**self._body(), "card_hash": self.card_hash}

    def to_json(self) -> bytes:
        """The canonical JSON bytes of :meth:`to_dict`."""
        return canonical_json(self.to_dict())

    def row(
        self,
        metric: str,
        scope: str = "run",
        *,
        agent: str | None = None,
        model: str | None = None,
        doc_class: str | None = None,
    ) -> RunLayerRow:
        """The one row of ``metric`` in this scope and group."""
        found = [
            row
            for row in self.rows
            if (row.metric, row.scope, row.agent, row.model, row.measure.subject.doc_class)
            == (metric, scope, agent, model, doc_class)
        ]
        if len(found) != 1:
            raise KeyError(
                f"{len(found)} rows for {metric!r} in scope {scope!r} ({agent!r}, {model!r}, {doc_class!r})"
            )
        return found[0]


def _quantile(values: list[float], q: float) -> float:
    """Linear interpolation between the order statistics (the common percentile definition)."""
    ordered = sorted(values)
    position = (len(ordered) - 1) * q
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


_AGGREGATES: Mapping[str, Callable[[list[Any]], float]] = MappingProxyType(
    {
        "sum": lambda values: compensated_sum(float(value) for value in values),
        # Counts are ints: summed exactly, then turned into a float once.
        "count": lambda values: float(sum(values)),
        "mean": lambda values: compensated_sum(float(value) for value in values) / len(values),
        "p50": lambda values: _quantile([float(value) for value in values], 0.50),
        "p95": lambda values: _quantile([float(value) for value in values], 0.95),
    }
)


def _figure(metric: str, items: list[_Item], how: str, subject: Subject, cost_basis: str) -> Measure:
    """One figure over ``items``: missing when there are none or any item has no value."""
    if not items:
        return Measure.missing(
            method=metric, reason=_NO_CALL, label_status="none", cost_basis=cost_basis, subject=subject
        )
    reasons = {reason for value, reason in items if value is None and reason is not None}
    if reasons:
        return Measure.missing(
            method=metric,
            reason=_first_reason(reasons),
            n=len(items),
            label_status="none",
            cost_basis=cost_basis,
            subject=subject,
        )
    values = [value for value, _ in items if value is not None]
    total = _AGGREGATES[how](values)
    if not math.isfinite(total):  # finite parts whose sum (or mean) is too large for a float
        return Measure.missing(
            method=metric,
            reason="price_out_of_range" if cost_basis == _PRICED else _OUT_OF_RANGE,
            n=len(items),
            label_status="none",
            cost_basis=cost_basis,
            subject=subject,
        )
    return Measure(
        value=total,
        n=len(values),
        cost_basis=cost_basis,
        label_status="none",
        method=metric,
        subject=subject,
        ci=_interval(values) if metric in _PROPORTIONS else None,
    )


def _interval(values: list[float | int]) -> ConfidenceInterval:
    """The exact two-sided interval of a proportion whose items are each 0 or 1, rounded outward."""
    bounds = clopper_pearson_interval(round(sum(values)), len(values), confidence=_CI_LEVEL)
    assert bounds is not None  # _figure builds a value only over at least one item
    low, high = bounds
    return ConfidenceInterval(
        low=round_down(low, _CI_PLACES), high=round_up(high, _CI_PLACES), level=_CI_LEVEL, method=_CI_METHOD
    )


def _reported(value: float | None) -> _Item:
    return (value, None) if value is not None else (None, _NOT_REPORTED)


def _total_tokens(call: ModelCall) -> _Item:
    if call.tokens_in is None or call.tokens_out is None:
        return None, _NOT_REPORTED
    return call.tokens_in + call.tokens_out, None


def _tokens_per_second(call: ModelCall) -> _Item:
    """``tokens_out`` over the latency in seconds; a latency whose seconds round to 0 has no rate
    (the record accepts any finite latency >= 0). A rate too large for a float is inf here, and
    the mean over the calls then is not finite, so :func:`_figure` reports it out of range."""
    if call.tokens_out is None or call.latency_ms is None:
        return None, _NOT_REPORTED
    seconds = call.latency_ms / 1000.0
    if seconds == 0:
        return None, "zero_latency"
    return call.tokens_out / seconds, None


def _seconds(call: ModelCall) -> _Item:
    return _reported(None if call.latency_ms is None else call.latency_ms / 1000.0)


#: Each per-call metric: how one call gives its item, and how the items aggregate.
_PER_CALL: tuple[tuple[str, Callable[[ModelCall], _Item], str], ...] = (
    ("llm_call_count", lambda call: (1, None), "count"),
    ("prompt_tokens", lambda call: _reported(call.tokens_in), "count"),
    ("completion_tokens", lambda call: _reported(call.tokens_out), "count"),
    ("total_tokens", _total_tokens, "count"),
    ("e2e_latency_seconds", _seconds, "mean"),
    ("e2e_p50", _seconds, "p50"),
    ("e2e_p95", _seconds, "p95"),
    ("tokens_per_second", _tokens_per_second, "mean"),
    ("error_rate", lambda call: (float(call.completion != "completed"), None), "mean"),
)


def _subject(table: MetricTable, metric: str, agent: str | None, doc_class: str | None = None) -> Subject:
    named = agent if agent is not None and table.get(metric).applies_to(agent) else None
    return Subject(agent=named, doc_class=doc_class)


def _call_rows(
    calls: list[ModelCall],
    scope: str,
    agent: str | None,
    model: str | None,
    backend: str,
    table: MetricTable,
    priced: Mapping[tuple[str, int], _Item],
) -> list[RunLayerRow]:
    rows = []
    for metric, item, how in _PER_CALL:
        measure = _figure(metric, [item(call) for call in calls], how, _subject(table, metric, agent), "none")
        rows.append(RunLayerRow(metric, scope, backend, agent, model, measure))
    cost = [priced[(call.doc_id, call.seq)] for call in calls]
    measure = _figure(
        "estimated_cost_usd", cost, "sum", _subject(table, "estimated_cost_usd", agent), _PRICED
    )
    rows.append(RunLayerRow("estimated_cost_usd", scope, backend, agent, model, measure))
    return rows


def _per_document(
    calls: list[ModelCall], documents: int, priced: Mapping[tuple[str, int], _Item], subject: Subject
) -> Measure:
    """Every call's price over ``documents``; missing with no document, no call or an unpriced call."""
    if documents == 0:
        return Measure.missing(
            method="cost_per_document",
            reason=_NO_DOCUMENT,
            label_status="none",
            cost_basis=_PRICED,
            subject=subject,
        )
    total = _figure(
        "cost_per_document", [priced[(call.doc_id, call.seq)] for call in calls], "sum", subject, _PRICED
    )
    if total.value is None:
        reason = total.reason or _NO_CALL
        return Measure.missing(
            method="cost_per_document",
            reason=reason,
            n=documents,
            label_status="none",
            cost_basis=_PRICED,
            subject=subject,
        )
    return Measure(
        value=total.value / documents,
        n=documents,
        cost_basis=_PRICED,
        label_status="none",
        method="cost_per_document",
        subject=subject,
    )


def _completion(
    scope: str, agent: str | None, model: str | None, calls: Iterable[ModelCall]
) -> CompletionRow:
    classes = [call.completion for call in calls]
    return CompletionRow(
        scope, agent, model, tuple((name, classes.count(name)) for name in COMPLETION_CLASSES)
    )


def score_run_layer(
    run: SealedRun,
    table: MetricTable,
    prices: PriceSheet,
    *,
    doc_classes: Mapping[str, str] | None = None,
    call_selectors: CallSelectors = DEFAULT_CALL_SELECTORS,
    outcome_selectors: OutcomeSelectors = LEGACY_SELECTORS,
) -> RunLayerCard:
    """The run layer of one sealed run (see the module doc for the rows and the missing rule)."""
    for doc, doc_class in (doc_classes or {}).items():
        if not isinstance(doc, str) or not encodes_as_utf8(doc):
            raise ValueError(f"doc_classes: a doc id must be a string that encodes as UTF-8, got {doc!r}")
        if not isinstance(doc_class, str) or not doc_class.strip():
            raise ValueError(f"doc_classes[{doc!r}]: a class must be a non-blank string, got {doc_class!r}")
        if not encodes_as_utf8(doc_class):
            raise ValueError(f"doc_classes[{doc!r}]: the class {doc_class!r} does not encode as UTF-8")
    header = run.header
    backend = header.backend
    calls = list(read_calls(run, call_selectors))
    priced: dict[tuple[str, int], _Item] = {
        (call.doc_id, call.seq): prices.price(call.model, call.tokens_in, call.tokens_out, call.tokens_cached)
        for call in calls
    }
    run_docs = set(outcome_selectors.run_doc_ids)
    by_doc: dict[str, list[Event]] = {}
    for event in run.events():
        if event.doc_id not in run_docs:
            by_doc.setdefault(event.doc_id, []).append(event)
    doc_ids = sorted((set(header.document_ids) - run_docs) | set(by_doc))

    rows = _call_rows(calls, "run", None, None, backend, table, priced)
    states = [
        read_outcome(by_doc.get(doc, ()), outcome_selectors, run.read_blob, lambda _: None).state
        for doc in doc_ids
    ]
    if doc_ids:
        success: list[_Item] = [(float(state in _FINISHED), None) for state in states]
        measure = _figure("success_rate", success, "mean", Subject(), "none")
    else:
        measure = Measure.missing(method="success_rate", reason=_NO_DOCUMENT, label_status="none")
    rows.append(RunLayerRow("success_rate", "run", backend, None, None, measure))
    rows.append(
        RunLayerRow(
            "cost_per_document",
            "run",
            backend,
            None,
            None,
            _per_document(calls, len(doc_ids), priced, Subject()),
        )
    )
    completion = [_completion("run", None, None, calls)]

    groups = sorted(
        {(call.agent, call.model) for call in calls}, key=lambda pair: (_order(pair[0]), _order(pair[1]))
    )
    for agent, model in groups:
        members = [call for call in calls if (call.agent, call.model) == (agent, model)]
        rows += _call_rows(members, "agent_model", agent, model, backend, table, priced)
        completion.append(_completion("agent_model", agent, model, members))

    if doc_classes is not None:
        for doc_class in sorted({doc_classes[doc] for doc in doc_ids if doc in doc_classes}):
            docs = {doc for doc in doc_ids if doc_classes.get(doc) == doc_class}
            members = [call for call in calls if call.doc_id in docs]
            subject = Subject(doc_class=doc_class)
            rows.append(
                RunLayerRow(
                    "cost_per_document",
                    "class",
                    backend,
                    None,
                    None,
                    _per_document(members, len(docs), priced, subject),
                )
            )

    for row in rows:
        table.check(row.measure)
    provenance = RunLayerProvenance(
        run_id=header.run_id,
        run_hash=run.run_hash,
        seal_n=run.seal_n,
        seal_hash=run.seal_hash,
        backend=backend,
        metric_table_hash=table.content_hash,
        price_sheet=tuple(sorted(prices.provenance().items())),
        call_selectors=call_selectors,
        outcome_selectors=outcome_selectors,
        doc_classes_hash=None if doc_classes is None else hash_obj(dict(sorted(doc_classes.items()))),
    )
    return RunLayerCard(
        provenance=provenance, documents=len(doc_ids), rows=tuple(rows), completion=tuple(completion)
    )
