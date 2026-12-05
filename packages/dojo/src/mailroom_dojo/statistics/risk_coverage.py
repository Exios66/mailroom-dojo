"""How well does a score route? The risk-coverage curve and the area under it (AURC).

AUROC says whether a score ranks right fields above wrong ones; it does not say what that is
worth when the score routes work. Automating the fields with the best scores, and sending the
rest to a person, gives a curve: at each share of fields automated (coverage), the share of
those automated fields that are wrong (risk). A score that routes well keeps the risk low
until coverage is high. AURC is the mean risk over the curve, lower is better, and
:func:`optimal_aurc` is the same quantity for a perfect ranking, so the two together show how
much of the gap is left (field risk routing design, stage 1; paper section 4.3).

- :func:`risk_coverage_curve` sorts by score, best first. Cut points lie only between distinct
  scores, so a tied group (self-reported confidence has many 0.95s) enters together and the curve
  has one point per distinct score.
- :func:`aurc` is the mean, over positions ``k = 1..n``, of the risk at the cut point that
  includes position ``k``: each member of a tied group takes the group's end risk. It does not
  depend on the order the inputs come in. ``None`` for empty input or one outcome only, as
  :func:`~.calibration.auroc` does.
- :func:`optimal_aurc` is the AURC when every correct item is ranked before every error.

Scores are Python ints or floats, as :mod:`.signal_check` takes; a NaN, infinite, bool or
NumPy scalar score raises ``ValueError``, so a caller with arrays converts them first. Pure
and deterministic: correctly rounded sums (``math.fsum``, linear time), no global state,
clock or randomness.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from .signal_check import _finite

__all__ = ["CoveragePoint", "aurc", "optimal_aurc", "risk_coverage_curve"]


@dataclass(frozen=True)
class CoveragePoint:
    """One cut of the curve: ``automated`` items (the best-scored, ties together), their share
    of all items (``coverage``) and the share of them that are wrong (``risk``)."""

    coverage: float
    risk: float
    automated: int


def _groups(scores: Sequence[float], correct: Sequence[bool]) -> list[tuple[int, int, int]]:
    """``(group size, end position, errors up to and including the group)`` per distinct score,
    best score first."""
    if len(scores) != len(correct):
        raise ValueError("scores and outcomes must have the same length")
    pairs = sorted(
        ((_finite(score), bool(item)) for score, item in zip(scores, correct, strict=True)), reverse=True
    )
    out: list[tuple[int, int, int]] = []
    errors = 0
    index = 0
    while index < len(pairs):
        end = index
        while end < len(pairs) and pairs[end][0] == pairs[index][0]:
            errors += not pairs[end][1]
            end += 1
        out.append((end - index, end, errors))
        index = end
    return out


def risk_coverage_curve(scores: Sequence[float], correct: Sequence[bool]) -> list[CoveragePoint]:
    """The curve of ``scores`` against ``correct``: one point per distinct score, best first."""
    groups = _groups(scores, correct)
    total = len(scores)
    return [CoveragePoint(end / total, errors / end, end) for _, end, errors in groups]


def aurc(scores: Sequence[float], correct: Sequence[bool]) -> float | None:
    """The mean risk over the curve (lower is better); ``None`` for no items or one outcome."""
    groups = _groups(scores, correct)
    if not groups or all(correct) or not any(correct):
        return None
    total = len(scores)
    return math.fsum(size * errors / end for size, end, errors in groups) / total


def optimal_aurc(correct: Sequence[bool]) -> float | None:
    """The AURC of a perfect ranking (every correct item first); ``None`` for no items or one
    outcome."""
    total = len(correct)
    right = sum(1 for item in correct if item)
    if not total or right in (0, total):
        return None
    return math.fsum((k - right) / k for k in range(right + 1, total + 1)) / total
