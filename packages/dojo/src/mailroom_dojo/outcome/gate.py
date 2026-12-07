"""The archive gate's numbers for one scored run: outcomes per label slice and their rates.

:func:`grade_run` reads a sealed run and the :class:`~mailroom_dojo.runs.Scorecard`
``score_run`` gave it (the same run and seal, read with the same outcome selectors, else
:class:`~mailroom_dojo.runs.ScoreRunRefused`). Every document in a scored bucket is graded on
both slices (:func:`~.grade.grade_document`); the others are counted under their bucket in
``not_graded``. Rows, each a :class:`~mailroom_dojo.measures.Measure` checked against the metric
table, for the run and per labelled class:

- ``review_rate``: reviews over graded documents, on no labels (slice ``none``): the route is
  the run's, the same on both slices;
- per slice, over that slice's outcomes: ``correct_archive_rate`` (correct over graded
  documents), ``wrong_archive_rate`` (wrong over scorable archives, correct plus wrong),
  ``wrong_archive_upper95`` (its Wilson 95% upper bound, as the sandbox gate names it and the
  metric table defines it) and ``document_utility`` (the mean utility of graded documents).
  Each rests on the tiers of the slice's scorable archives; a slice with no scorable archive has
  these rows missing, with the reason.

Rates carry an exact two-sided 95% Clopper-Pearson interval (from ``clopper_pearson_upper``,
bounds rounded outward to four places); values are rounded to four places once. A headline or
the archive gate reads the trusted slice only (:meth:`OutcomeReport.headline`). The pass rule of
the gate (per-class targets) waits for the owner's targets (threshold registry ``targets``),
so no verdict is given here. The report holds tokens, ids, counts and numbers only.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

from mailroom_common.hashing import hash_obj

from ..measures import ConfidenceInterval, Measure, MetricTable, Subject
from ..runs.errors import ScoreRunRefused
from ..runs.outcomes import LEGACY_SELECTORS, OutcomeSelectors
from ..runs.record_reader import Event, SealedRun
from ..runs.scorecard import Scorecard
from ..statistics import clopper_pearson_upper, round_down, round_up, wilson_bounds
from ..values.summation import compensated_sum
from .bars import OUTCOMES, OutcomeBars
from .grade import GRADED_BUCKETS, SLICE_TIERS, DocumentOutcome, grade_document
from .routes import LEGACY_ROUTES, RouteSelectors, read_route

__all__ = ["OUTCOME_FORMAT", "OutcomeReport", "OutcomeRow", "exact_interval", "grade_run"]

#: The report body's format; bumped when its keys change meaning.
OUTCOME_FORMAT = 1

_LABEL_METRICS = ("correct_archive_rate", "wrong_archive_rate", "wrong_archive_upper95", "document_utility")
_STATUS_OF_TIERS: Mapping[frozenset[str], str] = MappingProxyType(
    {frozenset({"gold"}): "gold", frozenset({"ground_truth"}): "hub"}
)


def exact_interval(hits: int, n: int, level: float = 0.95) -> tuple[float, float]:
    """The exact two-sided Clopper-Pearson interval of ``hits`` in ``n`` (``n >= 1``), unrounded.

    Each side is a one-sided exact bound at ``1 - (1 - level) / 2``; the lower bound is one minus
    the upper bound on the misses.
    """
    side = 1.0 - (1.0 - level) / 2.0
    high = clopper_pearson_upper(hits, n, confidence=side)
    low_complement = clopper_pearson_upper(n - hits, n, confidence=side)
    if high is None or low_complement is None:
        raise ValueError("an interval needs n >= 1")
    return 1.0 - low_complement, high


@dataclass(frozen=True)
class OutcomeRow:
    """One outcome measure on one slice: ``trusted``, ``silver`` or ``none`` (label-free)."""

    metric: str
    slice: str
    measure: Measure

    def __post_init__(self) -> None:
        if self.slice not in ("trusted", "silver", "none"):
            raise ValueError(f"slice must be trusted, silver or none, not {self.slice!r}")
        if self.metric != self.measure.method:
            raise ValueError(f"row {self.metric!r} holds a measure of {self.measure.method!r}")
        if self.measure.value is not None and self.measure.label_slice != self.slice:
            raise ValueError(f"{self.metric}: a {self.slice} row holds a {self.measure.label_slice} measure")

    def to_dict(self) -> dict[str, Any]:
        """A plain dict for JSON output."""
        return {"metric": self.metric, "slice": self.slice, **self.measure.to_dict()}


def _row_key(row: OutcomeRow) -> tuple[str, str, str]:
    return (row.metric, row.slice, row.measure.subject.doc_class or "")


@dataclass(frozen=True)
class OutcomeReport:
    """The outcomes of one scored run (see the module doc). Immutable; ``report_hash`` hashes the body."""

    run_hash: str
    scorecard_hash: str
    bars: OutcomeBars
    routes: RouteSelectors
    documents: tuple[DocumentOutcome, ...]
    not_graded: Mapping[str, int]
    rows: tuple[OutcomeRow, ...]
    report_hash: str = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "documents", tuple(sorted(self.documents, key=lambda d: (d.doc_id, d.slice)))
        )
        object.__setattr__(self, "not_graded", MappingProxyType(dict(sorted(self.not_graded.items()))))
        object.__setattr__(self, "rows", tuple(sorted(self.rows, key=_row_key)))
        object.__setattr__(self, "report_hash", hash_obj(self._body()))

    def counts(self, slice_: str, doc_class: str | None = None) -> dict[str, int]:
        """How many graded documents (of ``doc_class``, or all) had each outcome on ``slice_``."""
        found = Counter(
            doc.outcome
            for doc in self.documents
            if doc.slice == slice_ and (doc_class is None or doc.doc_class == doc_class)
        )
        return {name: found[name] for name in OUTCOMES}

    def causes(self, slice_: str) -> dict[str, int]:
        """How many graded documents had each cause on ``slice_`` (a correct one has none)."""
        found = Counter(doc.cause for doc in self.documents if doc.slice == slice_ and doc.cause is not None)
        return dict(sorted(found.items()))

    def row(self, metric: str, slice_: str, doc_class: str | None = None) -> OutcomeRow:
        """The one row of ``metric`` on ``slice_`` for ``doc_class`` (None: the whole run)."""
        found = [
            row
            for row in self.rows
            if row.metric == metric and row.slice == slice_ and row.measure.subject.doc_class == doc_class
        ]
        if len(found) != 1:
            raise KeyError(f"{len(found)} rows for {metric!r} on {slice_!r} ({doc_class!r})")
        return found[0]

    def headline(self, table: MetricTable) -> tuple[Measure, ...]:
        """What a headline or the archive gate may show: ``table.view_measures`` over every row,
        which keeps the label-free and trusted rows and never the silver slice."""
        return table.view_measures(row.measure for row in self.rows)

    def _body(self) -> dict[str, Any]:
        return {
            "format": OUTCOME_FORMAT,
            "run_hash": self.run_hash,
            "scorecard_hash": self.scorecard_hash,
            "bars": self.bars.to_dict(),
            "routes": self.routes.to_dict(),
            "not_graded": dict(self.not_graded),
            "documents": [doc.to_dict() for doc in self.documents],
            "rows": [row.to_dict() for row in self.rows],
        }

    def to_dict(self) -> dict[str, Any]:
        """The body plus ``report_hash``."""
        return {**self._body(), "report_hash": self.report_hash}


def _thaw(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _thaw(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_thaw(item) for item in value]
    return value


def _check_card(run: SealedRun, card: Scorecard, selectors: OutcomeSelectors) -> None:
    provenance = card.provenance
    if (provenance.run_hash, provenance.seal_hash) != (run.run_hash, run.seal_hash):
        raise ScoreRunRefused(
            "the scorecard was scored on another run or seal", code="scorecard_run_mismatch"
        )
    if _thaw(provenance.outcome_selectors) != selectors.to_dict():
        raise ScoreRunRefused(
            "the scorecard read final outcomes with other selectors", code="scorecard_run_mismatch"
        )


def _rate(metric: str, hits: int, n: int, subject: Subject, tiers: frozenset[str], status: str) -> Measure:
    value = round(hits / n, 4)
    low, high = exact_interval(hits, n)
    ci = ConfidenceInterval(
        low=min(round_down(low, 4), value),
        high=max(round_up(high, 4), value),
        level=0.95,
        method="clopper_pearson",
    )
    return Measure(
        value=value,
        n=n,
        cost_basis="none",
        label_status=status,
        method=metric,
        ci=ci,
        subject=subject,
        label_tiers=tiers,
    )


def _slice_measures(docs: Sequence[DocumentOutcome], slice_: str, subject: Subject) -> list[Measure]:
    scorable = [doc for doc in docs if doc.scorable_archive]
    if not scorable:
        reason = f"no scorable archive on the {slice_} slice"
        # A missing silver row states its tier, so no view can show it as a headline (as score_run).
        stated = ("silver",) if slice_ == "silver" else ()
        return [
            Measure.missing(method=metric, reason=reason, n=0, subject=subject, label_tiers=stated)
            for metric in _LABEL_METRICS
        ]
    tiers = frozenset(tier for doc in scorable for tier in doc.tiers)
    status = _STATUS_OF_TIERS.get(tiers, "mixed")
    wrong = sum(1 for doc in scorable if doc.outcome == "wrong")
    correct = sum(1 for doc in docs if doc.outcome == "correct")
    upper = round_up(wilson_bounds(wrong / len(scorable), len(scorable))[1], 4)
    utility = compensated_sum([doc.utility for doc in docs]) / len(docs)
    return [
        _rate("correct_archive_rate", correct, len(docs), subject, tiers, status),
        _rate("wrong_archive_rate", wrong, len(scorable), subject, tiers, status),
        Measure(
            value=upper,
            n=len(scorable),
            cost_basis="none",
            label_status=status,
            method="wrong_archive_upper95",
            subject=subject,
            label_tiers=tiers,
        ),
        Measure(
            value=round(utility, 4),
            n=len(docs),
            cost_basis="none",
            label_status=status,
            method="document_utility",
            subject=subject,
            label_tiers=tiers,
        ),
    ]


def _rows(graded: Sequence[DocumentOutcome], table: MetricTable) -> list[OutcomeRow]:
    rows: list[OutcomeRow] = []
    subjects: list[tuple[Subject, str | None]] = [(Subject(), None)]
    subjects += [(Subject(doc_class=name), name) for name in sorted({doc.doc_class for doc in graded} - {""})]
    for subject, doc_class in subjects:
        mine = [doc for doc in graded if doc_class is None or doc.doc_class == doc_class]
        trusted = [doc for doc in mine if doc.slice == "trusted"]  # one per graded document
        reviews = sum(1 for doc in trusted if doc.outcome == "review")
        review = (
            _rate("review_rate", reviews, len(trusted), subject, frozenset(), "none")
            if trusted
            else Measure.missing(
                method="review_rate", reason="no graded document", label_status="none", subject=subject
            )
        )
        measures: list[tuple[str, Measure]] = [("none", review)]
        for slice_ in SLICE_TIERS:
            on_slice = [doc for doc in mine if doc.slice == slice_]
            measures += [(slice_, measure) for measure in _slice_measures(on_slice, slice_, subject)]
        for slice_, measure in measures:
            table.check(measure)
            rows.append(OutcomeRow(metric=measure.method, slice=slice_, measure=measure))
    return rows


def grade_run(
    run: SealedRun,
    card: Scorecard,
    bars: OutcomeBars,
    table: MetricTable,
    *,
    selectors: OutcomeSelectors = LEGACY_SELECTORS,
    routes: RouteSelectors = LEGACY_ROUTES,
) -> OutcomeReport:
    """Grade every scored document of ``run`` and build the outcome rows (see the module doc).

    Raises :class:`~mailroom_dojo.runs.ScoreRunRefused` (code ``scorecard_run_mismatch``) when
    ``card`` is not this run's scorecard read with ``selectors``.
    """
    _check_card(run, card, selectors)
    by_doc: dict[str, list[Event]] = {}
    for event in run.events():
        by_doc.setdefault(event.doc_id, []).append(event)
    graded: list[DocumentOutcome] = []
    not_graded: Counter[str] = Counter()
    for result in card.documents:
        if result.bucket not in GRADED_BUCKETS:
            not_graded[result.bucket] += 1
            continue
        route = read_route(by_doc.get(result.doc_id, ()), selectors, routes)
        graded.extend(grade_document(result, route, bars, slice_) for slice_ in SLICE_TIERS)
    return OutcomeReport(
        run_hash=run.run_hash,
        scorecard_hash=card.scorecard_hash,
        bars=bars,
        routes=routes,
        documents=tuple(graded),
        not_graded=dict(not_graded),
        rows=tuple(_rows(graded, table)),
    )
