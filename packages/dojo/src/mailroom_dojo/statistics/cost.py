"""The cost-minimising cutoff (threshold method design, section 3).

A decision point archives a document when its score is at or above a cutoff and sends it to
review otherwise. Each document's cost is counted in review units: a review costs 1, an
archive costs ``wrong_archive`` when it archived a wrong document plus ``missed_key_field``
per key field it missed, and the model spend is added either way at ``spend_usd /
dollars_per_review``. :func:`cutoff_at_min_cost` picks the cutoff with the lowest mean cost
among the distinct scores and "above every score" (``None``: review all). Ties go to the
higher cutoff, the side with more review. Costs, spend and counts are read as the exact
decimals they are written as (``0.1`` is 1/10) and the search compares exact fractions, so a
tie is a tie and never a rounding accident.

:func:`cross_fit_by_class` fits a cutoff per class and reports its rates out of fold: the
scorable rows are sorted by document id, shuffled with ``random.Random(seed)`` and dealt into
``folds`` folds; each fold is decided by the cutoff fitted on the other folds, and every count,
rate and cost comes only from those held-out decisions, with exact (Clopper-Pearson) upper
bounds at ``confidence``. The cutoff a class finally gets is fitted once on all its rows. A
class with fewer than ``min_documents`` scorable rows takes the cutoff fitted on every class's
rows (``pooled``); a class with no document safe to archive (or no scorable one), or whose
cutoff archives none of its safe documents, reviews everything (``review_all``). Safe to archive
has one meaning throughout, the signal check's below: not a wrong archive and no missed key
field.

Before a cutoff is fitted, the signal check (predecessor lessons design, L3) asks whether the
score ranks "safe to archive" at all on the rows the cutoff would be fitted on (the class's
own, or every class's when pooled): a scorable row is safe when it is not a wrong archive and
misses no key field. When the AUROC's one-sided lower bound at ``confidence`` is not above
``signal_min_auroc_lower``, or the AUROC is undefined, the class gets no cutoff and reviews
everything (``no_signal``), and its rates are those of reviewing all (a cautious direction, so
those rates are not strictly out of fold). When the check passes, each fold is also gated on its
own training rows: a fold whose training rows fail it gets no cutoff and reviews its held-out
rows, so a held-out row's own label never passes the gate for its fold.

The review ceiling (``review_ceiling_share``, an owner-set policy) limits the share of a
class's fitting rows a cutoff may send to review: the cheapest cutoff within it wins. Some
cutoff always meets it (archiving every row reviews none), so a tight ceiling never fails; it
lowers the cutoff and archives more, possibly wrong documents too. When the cutoff within the
ceiling differs from the unconstrained cost-optimal one, the class is flagged
``ceiling_binds``, with the extra wrong archives and the extra mean cost the ceiling caused on
the class's own rows (a pooled class reports its share of the pooled move, and is flagged only when
the move changed one of its own rows).
``ceiling_breached`` flags only what can really happen: a class whose
out-of-fold review rate is above the ceiling, such as a ``no_signal`` or ``review_all`` class
(the ceiling never gives one a cutoff; it stays review-all).

:func:`sweep` reruns the cross-fit with one cost changed at a time (the others held), so the
owner can see how each provisional cost moves the cutoffs and rates before choosing it.

Pure and deterministic: no global state or clock, and the only randomness is the seeded
shuffle.
"""

from __future__ import annotations

import dataclasses
import math
import numbers
import random
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import Any, Literal

from ._checks import validate_confidence, validate_count
from .calibration import clopper_pearson_upper
from .risk_coverage import aurc, optimal_aurc
from .signal_check import SignalCheck, has_signal, signal_check

__all__ = [
    "ClassFit",
    "Costs",
    "FitRow",
    "RankingSignal",
    "cross_fit_by_class",
    "cutoff_at_min_cost",
    "cutoff_within_ceiling",
    "doc_cost",
    "sweep",
]


@dataclass(frozen=True)
class FitRow:
    """One document's outcome at one decision point, as a fit reads it.

    ``score`` is the decision point's score (for example the specialist's confidence);
    ``archive_wrong`` and ``missed_key_fields`` say what archiving it would have cost;
    ``scorable`` is false when the labels cannot judge the document (it is counted, not
    scored). ``label_tier`` (gold, ground_truth or silver; ADR-0011), ``split`` and
    ``decision_point`` (a fitted id without its ``fitted.`` prefix) let the fit command refuse
    rows it must never read; the statistics here do not look at them.

    A judge band row (:mod:`~mailroom_dojo.statistics.band`) also carries ``doc_subclass`` (the
    subclass schema name), ``judge_pass`` (the judge's verdict: true when it would archive) and
    ``judge_spend_usd``; a cutoff row leaves them ``None`` and the cutoff fit ignores them.
    """

    doc_id: str
    doc_class: str
    score: float
    archive_wrong: bool
    missed_key_fields: int
    spend_usd: float
    scorable: bool
    label_tier: str
    split: str
    decision_point: str
    doc_subclass: str | None = None
    judge_pass: bool | None = None
    judge_spend_usd: float | None = None


@dataclass(frozen=True)
class Costs:
    """Costs in review units (one review is 1) and the dollars one review is worth."""

    wrong_archive: float
    missed_key_field: float
    dollars_per_review: float


def _finite_real(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, numbers.Real) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number; got {value!r}")
    return float(value)


def _check_costs(costs: Costs) -> None:
    for name in ("wrong_archive", "missed_key_field"):
        if _finite_real(getattr(costs, name), name) < 0:
            raise ValueError(f"{name} must not be negative; got {getattr(costs, name)!r}")
    if _finite_real(costs.dollars_per_review, "dollars_per_review") <= 0:
        raise ValueError(f"dollars_per_review must be positive; got {costs.dollars_per_review!r}")


def _check_row(row: FitRow) -> None:
    score = _finite_real(row.score, f"score of {row.doc_id}")
    if score != row.score:  # an integer past 2**53: its cutoff would merge it with a neighbour
        raise ValueError(f"score of {row.doc_id} must be a number a float holds exactly; got {row.score!r}")
    if _finite_real(row.spend_usd, f"spend_usd of {row.doc_id}") < 0:
        raise ValueError(f"spend_usd of {row.doc_id} must not be negative")
    missed = row.missed_key_fields
    if isinstance(missed, bool) or not isinstance(missed, numbers.Integral) or missed < 0:
        raise ValueError(f"missed_key_fields of {row.doc_id} must be a non-negative integer")


def _exact(value: float) -> Fraction:
    """A number as the exact fraction its decimal text names: ``0.1`` is 1/10, not the binary
    float nearest it. Integers and fractions are already exact."""
    if isinstance(value, numbers.Rational):
        return Fraction(value)
    return Fraction(repr(float(value)))


def _archive_cost(row: FitRow, costs: Costs) -> Fraction:
    return _exact(costs.wrong_archive) * row.archive_wrong + _exact(costs.missed_key_field) * int(
        row.missed_key_fields
    )


def doc_cost(row: FitRow, archived: bool, costs: Costs) -> Fraction:
    """One document's cost in review units, exact: its archive or review cost, plus its spend.

    Every cost and the spend count as the decimals they are written as (``0.1`` is 1/10), so
    ``0.1 + 3 x 0.3`` is exactly one review and a tie stays a tie.
    """
    decision = _archive_cost(row, costs) if archived else Fraction(1)
    return decision + _exact(row.spend_usd) / _exact(costs.dollars_per_review)


@dataclass(frozen=True)
class _Candidate:
    """A cutoff (``None``: review all), its exact cost relative to reviewing all, how many
    documents it archives and how many of those archives are wrong."""

    cutoff: float | None
    delta: Fraction
    archived: int
    wrong: int


def _candidates(rows: Sequence[FitRow], costs: Costs) -> list[_Candidate]:
    """Every candidate cutoff, highest first, from one sorted pass.

    Reviewing everything is the baseline (``delta`` 0). Lowering the cutoff to a score
    archives every row at that score, each changing the total by its archive cost minus the
    review it saves. Spend is the same at every cutoff, so it is left out.
    """
    _check_costs(costs)
    scorable = [row for row in rows if row.scorable]
    for row in scorable:
        _check_row(row)
    ordered = sorted(scorable, key=lambda row: row.score, reverse=True)
    out = [_Candidate(None, Fraction(0), 0, 0)]
    delta = Fraction(0)
    index = wrong = 0
    while index < len(ordered):
        score = ordered[index].score
        while index < len(ordered) and ordered[index].score == score:
            delta += _archive_cost(ordered[index], costs) - 1
            wrong += ordered[index].archive_wrong
            index += 1
        out.append(_Candidate(float(score), delta, index, wrong))
    return out


def _cheapest(candidates: Sequence[_Candidate]) -> _Candidate:
    """The lowest-cost candidate; on a tie the first seen, which is the higher cutoff."""
    best = candidates[0]
    for candidate in candidates[1:]:
        if candidate.delta < best.delta:
            best = candidate
    return best


def cutoff_at_min_cost(rows: Sequence[FitRow], costs: Costs) -> float | None:
    """The cutoff with the lowest mean cost over the scorable rows; ``None`` means review all.

    Candidates are the distinct scores and "above every score"; a row is archived when
    ``score >= cutoff``. Ties go to the higher cutoff. No scorable row, or no cutoff cheaper
    than reviewing everything, gives ``None``.
    """
    return _cheapest(_candidates(rows, costs)).cutoff


def _check_ceiling(ceiling: float) -> Fraction:
    value = _finite_real(ceiling, "review_ceiling_share")
    if not 0.0 <= value <= 1.0:
        raise ValueError(f"review_ceiling_share must be in [0, 1]; got {ceiling!r}")
    return _exact(value)


@dataclass(frozen=True)
class _CeilingChoice:
    """The cutoff within the ceiling, and what the ceiling cost against the unconstrained one."""

    cutoff: float | None
    binds: bool
    extra_wrong: int
    extra_mean_cost: float
    free_cutoff: float | None = None


def _within_ceiling(rows: Sequence[FitRow], costs: Costs, ceiling: Fraction) -> _CeilingChoice:
    candidates = _candidates(rows, costs)
    n = candidates[-1].archived
    # The lowest candidate archives every scorable row (review share 0), so ``allowed`` is
    # never empty: any ceiling can be met, at the price of archiving more.
    allowed = [candidate for candidate in candidates if n - candidate.archived <= ceiling * n]
    chosen, free = _cheapest(allowed), _cheapest(candidates)
    if chosen.cutoff == free.cutoff:
        return _CeilingChoice(chosen.cutoff, False, 0, 0.0, free.cutoff)
    return _CeilingChoice(
        chosen.cutoff, True, chosen.wrong - free.wrong, float((chosen.delta - free.delta) / n), free.cutoff
    )


def _share_of(choice: _CeilingChoice, rows: Sequence[FitRow], costs: Costs) -> _CeilingChoice:
    """A pooled ceiling choice's harm on one class's own rows.

    The pooled choice's extra wrong archives and extra cost are totals over every class's
    rows; each pooled class reports only what the move from the free cutoff to the chosen one
    did to its own rows, so the classes' figures add up to the pooled total. A class's share of
    the cost can be below 0 when the move happened to help it. A class none of whose rows the
    move changed is not flagged: the ceiling did not bind for it.
    """

    def archived(row: FitRow, cutoff: float | None) -> bool:
        return cutoff is not None and row.score >= cutoff

    moved = [row for row in rows if archived(row, choice.cutoff) != archived(row, choice.free_cutoff)]
    if not choice.binds or not moved:
        return _CeilingChoice(choice.cutoff, False, 0, 0.0, choice.free_cutoff)
    extra_wrong = sum(int(row.archive_wrong) * (1 if archived(row, choice.cutoff) else -1) for row in moved)
    extra_cost = sum(
        (
            doc_cost(row, archived(row, choice.cutoff), costs)
            - doc_cost(row, archived(row, choice.free_cutoff), costs)
            for row in moved
        ),
        Fraction(0),
    )
    return _CeilingChoice(choice.cutoff, True, extra_wrong, float(extra_cost / len(rows)), choice.free_cutoff)


def cutoff_within_ceiling(rows: Sequence[FitRow], costs: Costs, review_ceiling_share: float) -> float | None:
    """The cheapest cutoff whose review share on the scorable rows is at most the ceiling.

    One always exists: archiving every scorable row reviews none. So a tight ceiling never
    fails; it moves the cutoff down and archives more, possibly wrong documents too, which
    :func:`cross_fit_by_class` reports as a binding ceiling. A ceiling of 1 allows every
    document to be reviewed, so it gives :func:`cutoff_at_min_cost`'s answer.
    """
    return _within_ceiling(rows, costs, _check_ceiling(review_ceiling_share)).cutoff


Basis = Literal["fitted", "pooled", "review_all", "no_signal"]


@dataclass(frozen=True)
class ClassFit:
    """One class's cutoff and its out-of-fold outcome.

    ``cutoff`` is fitted on all the rows its ``basis`` names (``None``: review all). Every
    count, rate and cost is out of fold for a ``fitted`` or ``pooled`` class; a ``no_signal`` or
    ``review_all`` class counts every row as reviewed, the policy it ships, so its rates are
    those of reviewing all, not held-out estimates. The counts: ``n`` scorable documents
    (``unscorable`` ones are only counted), ``archived`` of them, ``wrong`` of those archives,
    ``reviewed``, the ``missed_key_fields`` the archives missed and ``missed_archives``, the
    archives that missed at least one. ``wrong_rate`` and ``missed_rate`` (``missed_archives``
    per archive: a share of documents, so it has an exact bound, where the field count would
    not) are per archive, ``review_rate`` per document, each with its one-sided upper bound;
    ``mean_cost`` is in review units per document, spend included, and ``mean_spend_usd`` the
    mean model spend. A rate with no denominator is ``None``. ``auroc``, ``auroc_lower``,
    ``positives`` and ``negatives`` are the signal check on all the rows the cutoff is fitted
    on; each fold is also gated on its own training rows when that check passes. ``aurc`` and
    ``aurc_optimal`` are the risk-coverage measures of the score on those same rows and that same
    outcome (report only; ``None`` when the check is undefined).

    ``ceiling_binds`` is true when the review ceiling moved the cutoff away from the
    unconstrained cost-optimal one; ``ceiling_extra_wrong`` and ``ceiling_extra_mean_cost``
    (review units per document) are what that move cost on the class's own scorable rows (for a
    ``pooled`` class, its share of the pooled move, so the pooled classes' figures add up to the
    pooled total; a pooled class none of whose rows the move changed is not flagged), and are 0
    when it does not bind. ``ceiling_breached`` is
    true when the out-of-fold review rate is above the ceiling (a ``no_signal`` or
    ``review_all`` class reviews all).
    """

    doc_class: str
    cutoff: float | None
    basis: Basis
    n: int
    unscorable: int
    archived: int
    wrong: int
    reviewed: int
    missed_key_fields: int
    missed_archives: int
    mean_cost: float | None
    mean_spend_usd: float | None
    wrong_rate: float | None
    wrong_rate_upper: float | None
    missed_rate: float | None
    missed_rate_upper: float | None
    review_rate: float | None
    review_rate_upper: float | None
    auroc: float | None
    auroc_lower: float | None
    positives: int
    negatives: int
    ceiling_breached: bool = False
    ceiling_binds: bool = False
    ceiling_extra_wrong: int = 0
    ceiling_extra_mean_cost: float = 0.0
    # Last, so a positional construction written before they existed binds as it did.
    aurc: float | None = None
    aurc_optimal: float | None = None


def _safe_to_archive(row: FitRow) -> bool:
    return not row.archive_wrong and row.missed_key_fields == 0


@dataclass(frozen=True)
class RankingSignal(SignalCheck):
    """The signal check plus how well the same score routes on the same rows: ``aurc`` (the mean
    risk over the risk-coverage curve, lower is better) and ``aurc_optimal`` (a perfect ranking's),
    for the same "safe to archive" outcome. Report only: no cutoff or gate reads them (field risk
    routing design, stage 1)."""

    aurc: float | None = None
    aurc_optimal: float | None = None


def _signal(rows: Sequence[FitRow], confidence: float, *, ranking: bool = True) -> RankingSignal:
    """The signal check on ``rows``; with ``ranking`` (the default) also their AURC. A fold's
    gate reads only the check, so it passes ``ranking=False`` and skips the AURC."""
    scores = [row.score for row in rows]
    safe = [_safe_to_archive(row) for row in rows]
    check = signal_check(scores, safe, confidence=confidence)
    if not ranking:
        return RankingSignal(check.auroc, check.auroc_lower, check.positives, check.negatives)
    return RankingSignal(
        check.auroc,
        check.auroc_lower,
        check.positives,
        check.negatives,
        aurc=aurc(scores, safe),
        aurc_optimal=optimal_aurc(safe),
    )


def _archives_a_safe_row(rows: Sequence[FitRow], cutoff: float | None) -> bool:
    """Whether the cutoff archives a row that is safe to archive (the signal check's definition)."""
    return cutoff is not None and any(_safe_to_archive(row) and row.score >= cutoff for row in rows)


def _class_fit(
    doc_class: str,
    rows: Sequence[FitRow],
    unscorable: int,
    decide: Mapping[int, float | None] | None,
    fold_of: dict[str, int],
    cutoff: float | None,
    basis: Basis,
    signal: RankingSignal,
    costs: Costs,
    confidence: float,
) -> ClassFit:
    """Count one class's out-of-fold decisions. ``decide`` holds the cutoff of each fold that
    holds rows, or is ``None`` when every row is reviewed."""
    archived = wrong = missed = missed_archives = 0
    cost_terms: list[Fraction] = []
    for row in rows:
        fold_cutoff = None if decide is None else decide[fold_of[row.doc_id]]
        is_archived = fold_cutoff is not None and row.score >= fold_cutoff
        if is_archived:
            archived += 1
            wrong += row.archive_wrong
            missed += row.missed_key_fields
            missed_archives += row.missed_key_fields > 0
        cost_terms.append(doc_cost(row, is_archived, costs))
    n = len(rows)
    reviewed = n - archived
    return ClassFit(
        doc_class=doc_class,
        cutoff=cutoff,
        basis=basis,
        n=n,
        unscorable=unscorable,
        archived=archived,
        wrong=wrong,
        reviewed=reviewed,
        missed_key_fields=missed,
        missed_archives=missed_archives,
        mean_cost=float(sum(cost_terms, Fraction(0)) / n) if n else None,
        mean_spend_usd=math.fsum(row.spend_usd for row in rows) / n if n else None,
        wrong_rate=wrong / archived if archived else None,
        wrong_rate_upper=clopper_pearson_upper(wrong, archived, confidence=confidence),
        missed_rate=missed_archives / archived if archived else None,
        missed_rate_upper=clopper_pearson_upper(missed_archives, archived, confidence=confidence),
        review_rate=reviewed / n if n else None,
        review_rate_upper=clopper_pearson_upper(reviewed, n, confidence=confidence),
        auroc=signal.auroc,
        auroc_lower=signal.auroc_lower,
        positives=signal.positives,
        negatives=signal.negatives,
        aurc=signal.aurc,
        aurc_optimal=signal.aurc_optimal,
    )


def _fold_cutoffs(
    rows: Sequence[FitRow],
    fold_of: dict[str, int],
    costs: Costs,
    ceiling: Fraction,
    confidence: float,
    signal_min: float,
) -> dict[int, float | None]:
    """Each fold's cutoff, fitted on the rows of every other fold, keyed by fold. Only the folds
    that hold one of ``rows`` are fitted: a fold with no held-out row decides nothing, so a
    ``folds`` far above the row count costs no extra fits. A fold whose training rows fail the
    signal check gets none (its rows are reviewed), so a held-out row's own label never passes
    the gate for its fold."""
    out: dict[int, float | None] = {}
    for fold in sorted({fold_of[row.doc_id] for row in rows}):
        train = [row for row in rows if fold_of[row.doc_id] != fold]
        gated = has_signal(_signal(train, confidence, ranking=False), signal_min)
        out[fold] = _within_ceiling(train, costs, ceiling).cutoff if gated else None
    return out


def cross_fit_by_class(
    rows: Sequence[FitRow],
    costs: Costs,
    *,
    folds: int,
    seed: int,
    confidence: float,
    min_documents: int,
    signal_min_auroc_lower: float,
    review_ceiling_share: float,
) -> list[ClassFit]:
    """Fit a cutoff per class and report its outcome out of fold, sorted by class.

    Every argument is required: the fit command passes the registry's values, so no decision
    rests on a library default. Two rows with one document id are refused.
    """
    if isinstance(folds, bool) or not isinstance(folds, int) or folds < 2:
        raise ValueError(f"folds must be an integer of at least 2; got {folds!r}")
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError(f"seed must be an integer; got {seed!r}")
    min_documents = validate_count(min_documents, "min_documents")
    confidence = validate_confidence(confidence)
    signal_min = _finite_real(signal_min_auroc_lower, "signal_min_auroc_lower")
    if not 0.0 <= signal_min <= 1.0:
        raise ValueError(f"signal_min_auroc_lower must be in [0, 1]; got {signal_min_auroc_lower!r}")
    ceiling = _check_ceiling(review_ceiling_share)
    _check_costs(costs)
    seen: set[str] = set()
    for row in rows:
        if row.doc_id in seen:
            raise ValueError(f"document {row.doc_id} has more than one row")
        seen.add(row.doc_id)
    scorable = sorted((row for row in rows if row.scorable), key=lambda row: row.doc_id)
    shuffled = list(scorable)
    random.Random(seed).shuffle(shuffled)
    fold_of = {row.doc_id: index % folds for index, row in enumerate(shuffled)}
    classes = sorted({row.doc_class for row in rows})
    own_rows: dict[str, list[FitRow]] = {doc_class: [] for doc_class in classes}
    for row in scorable:
        own_rows[row.doc_class].append(row)
    unscorable_rows = Counter(row.doc_class for row in rows if not row.scorable)
    pooled_signal = _signal(scorable, confidence)
    pooled_signal_ok = has_signal(pooled_signal, signal_min)
    pooled_choice = _within_ceiling(scorable, costs, ceiling)
    pooled_folds = (
        _fold_cutoffs(scorable, fold_of, costs, ceiling, confidence, signal_min) if pooled_signal_ok else None
    )
    out: list[ClassFit] = []
    for doc_class in classes:
        own = own_rows[doc_class]
        unscorable = unscorable_rows[doc_class]
        basis: Basis
        decide: dict[int, float | None] | None
        choice = _CeilingChoice(None, False, 0, 0.0)
        if not any(_safe_to_archive(row) for row in own):
            # Nothing safe to archive at any cutoff (or no scorable row): nothing to rank.
            signal, basis, cutoff, decide = _signal(own, confidence), "review_all", None, None
        elif len(own) >= min_documents:
            signal = _signal(own, confidence)
            if has_signal(signal, signal_min):
                basis = "fitted"
                choice = _within_ceiling(own, costs, ceiling)
                cutoff = choice.cutoff
                decide = _fold_cutoffs(own, fold_of, costs, ceiling, confidence, signal_min)
            else:
                basis, cutoff, decide = "no_signal", None, None
        else:
            signal = pooled_signal
            if pooled_signal_ok:
                basis, cutoff, decide = "pooled", pooled_choice.cutoff, pooled_folds
                choice = _share_of(pooled_choice, own, costs)
            else:
                basis, cutoff, decide = "no_signal", None, None
        if basis in ("fitted", "pooled") and not _archives_a_safe_row(own, cutoff):
            basis, cutoff, decide = "review_all", None, None
            choice = _CeilingChoice(None, False, 0, 0.0)
        fit = _class_fit(
            doc_class, own, unscorable, decide, fold_of, cutoff, basis, signal, costs, confidence
        )
        out.append(
            dataclasses.replace(
                fit,
                ceiling_breached=fit.reviewed > ceiling * fit.n,
                ceiling_binds=choice.binds,
                ceiling_extra_wrong=choice.extra_wrong,
                ceiling_extra_mean_cost=choice.extra_mean_cost,
            )
        )
    return out


COST_NAMES = ("wrong_archive", "missed_key_field", "dollars_per_review")


def sweep(
    rows: Sequence[FitRow],
    costs: Costs,
    sweeps: Mapping[str, Sequence[float]],
    *,
    folds: int,
    seed: int,
    confidence: float,
    min_documents: int,
    signal_min_auroc_lower: float,
    review_ceiling_share: float,
) -> dict[str, list[tuple[float, list[ClassFit]]]]:
    """For each named cost and each of its values, the cross-fit with only that cost changed.

    Keyed by cost name, each value in the order given. A name that is not one of the three
    costs is refused.
    """
    unknown = sorted(set(sweeps) - set(COST_NAMES))
    if unknown:
        raise ValueError(f"unknown cost in a sweep: {', '.join(unknown)}")
    out: dict[str, list[tuple[float, list[ClassFit]]]] = {}
    for name in sorted(sweeps):
        out[name] = [
            (
                value,
                cross_fit_by_class(
                    rows,
                    dataclasses.replace(costs, **{name: value}),
                    folds=folds,
                    seed=seed,
                    confidence=confidence,
                    min_documents=min_documents,
                    signal_min_auroc_lower=signal_min_auroc_lower,
                    review_ceiling_share=review_ceiling_share,
                ),
            )
            for value in sweeps[name]
        ]
    return out
