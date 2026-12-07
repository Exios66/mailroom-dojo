"""The archive gate's numbers for one scored run: outcomes per label slice and their rates.

:func:`grade_run` reads a sealed run and the :class:`~mailroom_dojo.runs.Scorecard`
``score_run`` gave it (the same run and seal, read with the same outcome selectors, else
:class:`~mailroom_dojo.runs.ScoreRunRefused`). Every document in a scored bucket is graded on
both slices (:func:`~.grade.grade_document`), with the class label tier ``score_run`` reads
(``mailroom_dojo.runs.score.CLASS_LABEL_TIER``, read at call time and recorded in the report);
the others are counted under their bucket in ``not_graded``. Rows, each a
:class:`~mailroom_dojo.measures.Measure` checked against the metric table, for the run and per
labelled class:

- ``review_rate``: documents routed to review over every document of the run (graded or not;
  a document with no final event or an unmapped route counts as not reviewed), on no labels
  (slice ``none``). A per-class row groups documents by their labelled class, so a document
  with no labelled class counts in the run's row only;
- per slice, over that slice's graded documents: ``correct_archive_rate`` (correct over graded
  documents) and ``document_utility`` (the mean utility of graded documents), missing only when
  no graded document has a label on the slice; ``wrong_archive_rate`` (wrong over scorable
  archives, correct plus wrong) and ``wrong_archive_upper95`` (its Wilson 95% upper bound, as
  the sandbox gate names it and the metric table defines it), missing when the slice has no
  scorable archive. Missing rows give the reason; a missing silver row states the silver tier,
  so no view shows it as a headline.

Each label row states the tiers of the documents it rests on and the label status the scorecard
gave their fields (``per_field_scores`` on the slice, combined with
:func:`~mailroom_dojo.measures.combined_label_status`). Rates carry an exact two-sided 95%
Clopper-Pearson interval (from ``clopper_pearson_upper``, bounds rounded outward to four
places); values are rounded to four places once. A headline or the archive gate reads the
trusted slice only (:meth:`OutcomeReport.headline`). While the class label tier is unpublished,
a class mismatch is a wrong archive whose verdict states only its field tiers;
:meth:`OutcomeReport.wrong_class_unpublished_tier` (and the body's
``wrong_class_unpublished_tier``, per slice) counts those verdicts, so a reader sees how much of a
wrong-archive rate rests on a class label of unpublished tier. The pass rule of the gate (per-class
targets) waits for the owner's targets (threshold registry ``targets``), so no verdict is given
here. The report holds tokens, ids, counts and numbers only.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from mailroom_common.hashing import hash_obj

from ..measures import ConfidenceInterval, Measure, MetricTable, Subject, combined_label_status
from ..runs import score as run_score
from ..runs.errors import ScoreRunRefused
from ..runs.outcomes import LEGACY_SELECTORS, OutcomeSelectors
from ..runs.record_reader import Event, SealedRun
from ..runs.scorecard import Scorecard, _FrozenMapping
from ..statistics import clopper_pearson_upper, round_down, round_up, wilson_bounds
from ..values.summation import compensated_sum
from .bars import OUTCOMES, OutcomeBars
from .grade import GRADED_BUCKETS, SLICE_TIERS, DocumentOutcome, grade_document
from .routes import LEGACY_ROUTES, RouteSelectors, read_route

__all__ = ["OUTCOME_FORMAT", "OutcomeReport", "OutcomeRow", "exact_interval", "grade_run"]

#: The report body's format; bumped when its keys change meaning.
OUTCOME_FORMAT = 1

_EVERY_DOCUMENT_METRICS = ("correct_archive_rate", "document_utility")
_ARCHIVE_METRICS = ("wrong_archive_rate", "wrong_archive_upper95")
#: The label status a class label of each tier gives a verdict (as ``score_run`` states it).
_CLASS_STATUS = run_score._CLASS_STATUS

#: (doc_id, slice) -> the label statuses of the labels that document's verdict reads on the slice.
_Statuses = Mapping[tuple[str, str], frozenset[str]]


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
    class_label_tier: str | None
    documents: tuple[DocumentOutcome, ...]
    not_graded: Mapping[str, int]
    rows: tuple[OutcomeRow, ...]
    report_hash: str = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "documents", tuple(sorted(self.documents, key=lambda d: (d.doc_id, d.slice)))
        )
        object.__setattr__(self, "not_graded", _FrozenMapping(dict(sorted(self.not_graded.items()))))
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

    def wrong_class_unpublished_tier(self, slice_: str, doc_class: str | None = None) -> int:
        """How many wrong verdicts on ``slice_`` (of ``doc_class``, or all) rest on a class label
        whose tier is unpublished (``DocumentOutcome.class_tier_unpublished``)."""
        return sum(
            1
            for doc in self.documents
            if doc.slice == slice_
            and doc.class_tier_unpublished
            and (doc_class is None or doc.doc_class == doc_class)
        )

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
            "class_label_tier": self.class_label_tier,
            "not_graded": dict(self.not_graded),
            "wrong_class_unpublished_tier": {
                slice_: self.wrong_class_unpublished_tier(slice_) for slice_ in sorted(SLICE_TIERS)
            },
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


def _missing(metric: str, slice_: str, subject: Subject, reason: str) -> Measure:
    # A missing silver row states its tier, so no view can show it as a headline (as score_run).
    stated = ("silver",) if slice_ == "silver" else ()
    return Measure.missing(method=metric, reason=reason, n=0, subject=subject, label_tiers=stated)


def _basis(docs: Sequence[DocumentOutcome], statuses: _Statuses) -> tuple[frozenset[str], str]:
    """The tiers ``docs`` rest on and the combined label status of those labels."""
    tiers = frozenset(tier for doc in docs for tier in doc.tiers)
    seen = [status for doc in docs for status in statuses.get((doc.doc_id, doc.slice), ())]
    return tiers, combined_label_status(seen) if seen else "mixed"


def _slice_measures(
    docs: Sequence[DocumentOutcome], slice_: str, subject: Subject, statuses: _Statuses
) -> list[Measure]:
    measures: list[Measure] = []
    tiers, status = _basis(docs, statuses)
    if not tiers:
        reason = f"no graded document with a {slice_} label" if docs else "no graded document"
        measures += [_missing(metric, slice_, subject, reason) for metric in _EVERY_DOCUMENT_METRICS]
    else:
        correct = sum(1 for doc in docs if doc.outcome == "correct")
        utility = compensated_sum([doc.utility for doc in docs]) / len(docs)
        measures.append(_rate("correct_archive_rate", correct, len(docs), subject, tiers, status))
        measures.append(
            Measure(
                value=round(utility, 4),
                n=len(docs),
                cost_basis="none",
                label_status=status,
                method="document_utility",
                subject=subject,
                label_tiers=tiers,
            )
        )
    scorable = [doc for doc in docs if doc.scorable_archive]
    if not scorable:
        reason = f"no scorable archive on the {slice_} slice"
        return measures + [_missing(metric, slice_, subject, reason) for metric in _ARCHIVE_METRICS]
    tiers, status = _basis(scorable, statuses)
    wrong = sum(1 for doc in scorable if doc.outcome == "wrong")
    upper = round_up(wilson_bounds(wrong / len(scorable), len(scorable))[1], 4)
    return measures + [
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
    ]


def _rows(
    graded: Sequence[DocumentOutcome],
    routed: Sequence[tuple[str, str]],
    statuses: _Statuses,
    table: MetricTable,
) -> list[OutcomeRow]:
    """The rows for the run and each labelled class. ``routed`` holds ``(labelled class or "",
    route)`` for every document of the run, graded or not."""
    rows: list[OutcomeRow] = []
    classes = {doc_class for doc_class, _ in routed} | {doc.doc_class for doc in graded}
    subjects: list[tuple[Subject, str | None]] = [(Subject(), None)]
    subjects += [(Subject(doc_class=name), name) for name in sorted(classes - {""})]
    for subject, doc_class in subjects:
        mine = [doc for doc in graded if doc_class is None or doc.doc_class == doc_class]
        routes = [route for name, route in routed if doc_class is None or name == doc_class]
        reviews = sum(1 for route in routes if route == "review")
        review = (
            _rate("review_rate", reviews, len(routes), subject, frozenset(), "none")
            if routes
            else Measure.missing(
                method="review_rate", reason="no run document", label_status="none", subject=subject
            )
        )
        measures: list[tuple[str, Measure]] = [("none", review)]
        for slice_ in SLICE_TIERS:
            on_slice = [doc for doc in mine if doc.slice == slice_]
            measures += [
                (slice_, measure) for measure in _slice_measures(on_slice, slice_, subject, statuses)
            ]
        for slice_, measure in measures:
            table.check(measure)
            rows.append(OutcomeRow(metric=measure.method, slice=slice_, measure=measure))
    return rows


def _field_statuses(card: Scorecard) -> dict[tuple[str, str, str], str]:
    """(slice, class, field) -> the label status of the scorecard's ``per_field_scores`` row."""
    found: dict[tuple[str, str, str], str] = {}
    for row in card.rows:
        subject = row.measure.subject
        if row.metric == "per_field_scores" and row.measure.value is not None and subject.field:
            found[(row.slice, subject.doc_class or "", subject.field)] = row.measure.label_status
    return found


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
    class_tier = run_score.CLASS_LABEL_TIER  # read at call time: publishing the tier needs no change here
    by_doc: dict[str, list[Event]] = {}
    for event in run.events():
        by_doc.setdefault(event.doc_id, []).append(event)
    field_status = _field_statuses(card)
    graded: list[DocumentOutcome] = []
    routed: list[tuple[str, str]] = []
    statuses: dict[tuple[str, str], frozenset[str]] = {}
    not_graded: Counter[str] = Counter()
    for result in card.documents:
        route = read_route(by_doc.get(result.doc_id, ()), selectors, routes)
        routed.append((result.true_class or "", route.route))
        if result.bucket not in GRADED_BUCKETS:
            not_graded[result.bucket] += 1
            continue
        for slice_, tiers in SLICE_TIERS.items():
            doc = grade_document(result, route, bars, slice_, class_tier=class_tier)
            graded.append(doc)
            found = {
                field_status.get((slice_, doc.doc_class, name), "mixed")
                for name, _, tier in result.fields
                if tier in tiers
            }
            if doc.cause == "classification:wrong_class" and class_tier is not None:
                found.add(_CLASS_STATUS[class_tier])  # the verdict rests on the class label too
            statuses[(result.doc_id, slice_)] = frozenset(found)
    return OutcomeReport(
        run_hash=run.run_hash,
        scorecard_hash=card.scorecard_hash,
        bars=bars,
        routes=routes,
        class_label_tier=class_tier,
        documents=tuple(graded),
        not_graded=dict(not_graded),
        rows=tuple(_rows(graded, routed, statuses, table)),
    )
