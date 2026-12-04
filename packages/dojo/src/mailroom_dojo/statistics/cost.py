"""The cost-minimising cutoff (threshold method design, section 3).

A decision point archives a document when its score is at or above a cutoff and sends it to
review otherwise. Each document's cost is counted in review units: a review costs 1, an
archive costs ``wrong_archive`` when it archived a wrong document plus ``missed_key_field``
per key field it missed, and the model spend is added either way at ``spend_usd /
dollars_per_review``. :func:`cutoff_at_min_cost` picks the cutoff with the lowest mean cost
among the distinct scores and "above every score" (``None``: review all). Ties go to the
higher cutoff, the side with more review. The search compares exact fractions, so a tie is a
tie and never a rounding accident.

:func:`cross_fit_by_class` fits a cutoff per class and reports its rates out of fold: the
scorable rows are sorted by document id, shuffled with ``random.Random(seed)`` and dealt into
``folds`` folds; each fold is decided by the cutoff fitted on the other folds, and every count,
rate and cost comes only from those held-out decisions, with exact (Clopper-Pearson) upper
bounds at ``confidence``. The cutoff a class finally gets is fitted once on all its rows. A
class with fewer than ``min_documents`` scorable rows takes the cutoff fitted on every class's
rows (``pooled``); a class whose cutoff archives none of its correct documents, or that has
no scorable document, reviews everything (``review_all``).

Pure and deterministic: no global state or clock, and the only randomness is the seeded
shuffle.
"""

from __future__ import annotations

import math
import numbers
import random
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import Any, Literal

from ._checks import validate_confidence, validate_count
from .calibration import clopper_pearson_upper

__all__ = [
    "ClassFit",
    "Costs",
    "FitRow",
    "cross_fit_by_class",
    "cutoff_at_min_cost",
    "doc_cost",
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
    _finite_real(row.score, f"score of {row.doc_id}")
    if _finite_real(row.spend_usd, f"spend_usd of {row.doc_id}") < 0:
        raise ValueError(f"spend_usd of {row.doc_id} must not be negative")
    missed = row.missed_key_fields
    if isinstance(missed, bool) or not isinstance(missed, numbers.Integral) or missed < 0:
        raise ValueError(f"missed_key_fields of {row.doc_id} must be a non-negative integer")


def _archive_cost(row: FitRow, costs: Costs) -> float:
    return costs.wrong_archive * row.archive_wrong + costs.missed_key_field * row.missed_key_fields


def doc_cost(row: FitRow, archived: bool, costs: Costs) -> float:
    """One document's cost in review units: its archive or review cost, plus its spend."""
    decision = _archive_cost(row, costs) if archived else 1.0
    return decision + row.spend_usd / costs.dollars_per_review


@dataclass(frozen=True)
class _Candidate:
    """A cutoff (``None``: review all), its exact cost relative to reviewing all, and how many
    documents it archives."""

    cutoff: float | None
    delta: Fraction
    archived: int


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
    out = [_Candidate(None, Fraction(0), 0)]
    delta = Fraction(0)
    index = 0
    while index < len(ordered):
        score = ordered[index].score
        while index < len(ordered) and ordered[index].score == score:
            delta += Fraction(_archive_cost(ordered[index], costs)) - 1
            index += 1
        out.append(_Candidate(float(score), delta, index))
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


Basis = Literal["fitted", "pooled", "review_all"]


@dataclass(frozen=True)
class ClassFit:
    """One class's cutoff and its out-of-fold outcome.

    ``cutoff`` is fitted on all the rows its ``basis`` names (``None``: review all). Every
    count, rate and cost is out of fold: ``n`` scorable documents (``unscorable`` ones are only
    counted), ``archived`` of them, ``wrong`` of those archives, ``reviewed`` and the
    ``missed_key_fields`` the archives missed. ``wrong_rate`` is per archive, ``review_rate``
    per document, each with its one-sided upper bound; ``mean_cost`` is in review units per
    document, spend included, and ``mean_spend_usd`` the mean model spend. A rate with no
    denominator is ``None``.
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
    mean_cost: float | None
    mean_spend_usd: float | None
    wrong_rate: float | None
    wrong_rate_upper: float | None
    review_rate: float | None
    review_rate_upper: float | None


def _archives_a_correct_row(rows: Sequence[FitRow], cutoff: float | None) -> bool:
    return cutoff is not None and any(not row.archive_wrong and row.score >= cutoff for row in rows)


def _class_fit(
    doc_class: str,
    rows: Sequence[FitRow],
    unscorable: int,
    decide: Sequence[float | None] | None,
    fold_of: dict[str, int],
    cutoff: float | None,
    basis: Basis,
    costs: Costs,
    confidence: float,
) -> ClassFit:
    """Count one class's out-of-fold decisions. ``decide`` holds each fold's cutoff, or is
    ``None`` when every row is reviewed."""
    archived = wrong = missed = 0
    cost_terms: list[float] = []
    for row in rows:
        fold_cutoff = None if decide is None else decide[fold_of[row.doc_id]]
        is_archived = fold_cutoff is not None and row.score >= fold_cutoff
        if is_archived:
            archived += 1
            wrong += row.archive_wrong
            missed += row.missed_key_fields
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
        mean_cost=math.fsum(cost_terms) / n if n else None,
        mean_spend_usd=math.fsum(row.spend_usd for row in rows) / n if n else None,
        wrong_rate=wrong / archived if archived else None,
        wrong_rate_upper=clopper_pearson_upper(wrong, archived, confidence=confidence),
        review_rate=reviewed / n if n else None,
        review_rate_upper=clopper_pearson_upper(reviewed, n, confidence=confidence),
    )


def _fold_cutoffs(
    rows: Sequence[FitRow], fold_of: dict[str, int], folds: int, costs: Costs
) -> list[float | None]:
    """Each fold's cutoff, fitted on the rows of every other fold."""
    return [
        cutoff_at_min_cost([row for row in rows if fold_of[row.doc_id] != fold], costs)
        for fold in range(folds)
    ]


def cross_fit_by_class(
    rows: Sequence[FitRow],
    costs: Costs,
    *,
    folds: int,
    seed: int,
    confidence: float,
    min_documents: int,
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
    pooled_cutoff = cutoff_at_min_cost(scorable, costs)
    pooled_folds = _fold_cutoffs(scorable, fold_of, folds, costs)
    out: list[ClassFit] = []
    for doc_class in classes:
        own = [row for row in scorable if row.doc_class == doc_class]
        unscorable = sum(1 for row in rows if row.doc_class == doc_class and not row.scorable)
        basis: Basis
        if len(own) >= min_documents:
            basis, cutoff, decide = (
                "fitted",
                cutoff_at_min_cost(own, costs),
                _fold_cutoffs(own, fold_of, folds, costs),
            )
        else:
            basis, cutoff, decide = "pooled", pooled_cutoff, pooled_folds
        if not _archives_a_correct_row(own, cutoff):
            basis, cutoff, decide = "review_all", None, None
        out.append(_class_fit(doc_class, own, unscorable, decide, fold_of, cutoff, basis, costs, confidence))
    return out
