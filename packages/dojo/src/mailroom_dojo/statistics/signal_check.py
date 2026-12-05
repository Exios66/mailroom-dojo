"""Does a score rank its documents at all? The check before any cutoff is fitted on it.

A cost-minimising cutoff can be fitted on any score, including one with no ranking power,
and then it is noise (predecessor lessons design, L3: the old sorter was wrong at confidence
0.95 or above in 122 of 127 errors, and an extraction gate's AUROC was 0.41). So the fit first
measures the score's AUROC for "safe to archive" and its one-sided lower bound, and fits a
cutoff only when that bound is above a registered minimum.

- :func:`rank_auroc` is the Mann-Whitney statistic: the share of (positive, negative) pairs
  the score orders correctly, ties counting half, computed exactly from counts in one sorted
  pass over the scores as given (integers are compared exactly, never through a float).
- :func:`signal_check` adds the one-sided lower bound at ``confidence``, which must be in
  ``[0.5, 1)``: below 0.5 the bound would sit above the AUROC. Its standard error is
  the larger of the Hanley and McNeil (1982) error at the observed AUROC and the error under no
  signal (an AUROC of 0.5, the Mann-Whitney null), and the bound is clipped to ``[0, 1]``.
- :func:`has_signal` says whether that bound is strictly above ``min_auroc_lower``; an
  undefined AUROC (no positives or no negatives) never has signal.

The Hanley-McNeil error alone is zero at an AUROC of exactly 0 or 1, so two positives above two
negatives would pass; the floor at the null error keeps a sample too small to rule out chance
from being vouched for. The fit also pools a class below ``min_documents`` before this check.

Pure and deterministic: no global state, clock or randomness.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from scipy.special import ndtri

from ._checks import validate_confidence

__all__ = ["SignalCheck", "has_signal", "hanley_mcneil_se", "rank_auroc", "signal_check"]


@dataclass(frozen=True)
class SignalCheck:
    """A score's AUROC for a binary outcome, its one-sided lower bound and the class counts."""

    auroc: float | None
    auroc_lower: float | None
    positives: int
    negatives: int


def _finite(score: float) -> float:
    """The score unchanged: an integer stays an integer, so two that one float would hold (past
    2**53) still rank apart, and one past the float range is still ranked."""
    if isinstance(score, bool) or not isinstance(score, (int, float)):
        raise ValueError(f"a score must be a finite number; got {score!r}")
    if isinstance(score, float) and not math.isfinite(score):
        raise ValueError(f"a score must be a finite number; got {score!r}")
    return score


def rank_auroc(scores: Sequence[float], positive: Sequence[bool]) -> float | None:
    """The probability that a positive outscores a negative, ties counting half.

    ``None`` when there is no positive or no negative. Every score must be finite.
    """
    if len(scores) != len(positive):
        raise ValueError("scores and labels must have the same length")
    pairs = sorted((_finite(score), bool(label)) for score, label in zip(scores, positive, strict=True))
    positives = sum(1 for _, label in pairs if label)
    negatives = len(pairs) - positives
    if not positives or not negatives:
        return None
    # Twice the Mann-Whitney U, so every term is an integer: each positive scores 2 per
    # negative below it and 1 per negative tied with it.
    twice_u = 0
    negatives_below = 0
    index = 0
    while index < len(pairs):
        end = index
        while end < len(pairs) and pairs[end][0] == pairs[index][0]:
            end += 1
        group_positives = sum(1 for _, label in pairs[index:end] if label)
        group_negatives = (end - index) - group_positives
        twice_u += group_positives * (2 * negatives_below + group_negatives)
        negatives_below += group_negatives
        index = end
    return twice_u / (2 * positives * negatives)


def hanley_mcneil_se(auroc: float, positives: int, negatives: int) -> float:
    """The Hanley and McNeil (1982) standard error of an AUROC from ``positives`` and ``negatives``."""
    if positives < 1 or negatives < 1:
        raise ValueError("the standard error needs at least one positive and one negative")
    q1 = auroc / (2.0 - auroc)
    q2 = 2.0 * auroc * auroc / (1.0 + auroc)
    variance = (
        auroc * (1.0 - auroc)
        + (positives - 1) * (q1 - auroc * auroc)
        + (negatives - 1) * (q2 - auroc * auroc)
    ) / (positives * negatives)
    return math.sqrt(max(variance, 0.0))


def signal_check(scores: Sequence[float], positive: Sequence[bool], *, confidence: float) -> SignalCheck:
    """The AUROC of ``scores`` for ``positive`` and its one-sided lower bound at ``confidence``.

    ``confidence`` must be in ``[0.5, 1)``: below 0.5 the one-sided z is negative and the "lower"
    bound would sit above the AUROC, so a flat score could pass :func:`has_signal`."""
    level = validate_confidence(confidence)
    if level < 0.5:
        raise ValueError(f"confidence must be at least 0.5 for a lower bound; got {confidence!r}")
    auroc = rank_auroc(scores, positive)
    positives = sum(1 for label in positive if label)
    negatives = len(positive) - positives
    if auroc is None:
        return SignalCheck(None, None, positives, negatives)
    z = float(ndtri(level))
    null_se = math.sqrt((positives + negatives + 1) / (12.0 * positives * negatives))
    lower = auroc - z * max(hanley_mcneil_se(auroc, positives, negatives), null_se)
    return SignalCheck(auroc, min(1.0, max(0.0, lower)), positives, negatives)


def has_signal(check: SignalCheck, min_auroc_lower: float) -> bool:
    """True when the AUROC's lower bound is strictly above ``min_auroc_lower``."""
    return check.auroc_lower is not None and check.auroc_lower > min_auroc_lower
