"""The cost-minimising cutoff (threshold method design, section 3).

A decision point archives a document when its score is at or above a cutoff and sends it to
review otherwise. Each document's cost is counted in review units: a review costs 1, an
archive costs ``wrong_archive`` when it archived a wrong document plus ``missed_key_field``
per key field it missed, and the model spend is added either way at ``spend_usd /
dollars_per_review``. :func:`cutoff_at_min_cost` picks the cutoff with the lowest mean cost
among the distinct scores and "above every score" (``None``: review all). Ties go to the
higher cutoff, the side with more review. The search compares exact fractions, so a tie is a
tie and never a rounding accident.

Pure and deterministic: no global state, clock or randomness.
"""

from __future__ import annotations

import math
import numbers
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

__all__ = [
    "Costs",
    "FitRow",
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
