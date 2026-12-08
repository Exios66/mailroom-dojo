"""Scalar scorers for ordered label scales, and the ``matching_right_period_ordinal`` type.

MAUD and CUAD design section 5a: a matching-right period is one of four ordered business-day
buckets, or ``continuous`` or ``no_matching_right``, which sit outside the scale. A near miss on the scale
earns credit by step distance (1 - d/3, rounded to three places as urgency's contract credits
are, owner answer 7 of 2026-12-04); a term outside the scale scores exactly.

The scale is a constant here because the Dojo does not import the dictionaries package; the
``matching_right_period`` vocabulary (build plan Task 3) is to be pinned to it by test. The
credits are registered in ``config/thresholds.yaml``
(``measures.contracts.merger_agreement.matching_right_period.credit_by_steps``), and a test
holds the two equal. Values reach the scorer already folded onto the field's
vocabulary (``score_extraction`` folds every closed-type field).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from ..similarity_backend import EmbeddingRescue

if TYPE_CHECKING:
    from ..scorer_registry import ScalarScorer

__all__ = [
    "MATCHING_RIGHT_PERIOD_CREDITS",
    "MATCHING_RIGHT_PERIOD_EXACT_TERMS",
    "MATCHING_RIGHT_PERIOD_SCALE",
    "MATCHING_RIGHT_PERIOD_TYPE",
    "make_ordinal_scorer",
]

#: The field type name the matching-right scorer registers.
MATCHING_RIGHT_PERIOD_TYPE = "matching_right_period_ordinal"

#: The ordered scale, shortest period first.
MATCHING_RIGHT_PERIOD_SCALE: tuple[str, ...] = (
    "le_2_business_days",
    "3_business_days",
    "4_business_days",
    "5_business_days",
)

#: Terms outside the scale: each matches only itself. The design named the second ``none``; it was
#: renamed (owner ruling 2026-12-08) because ``none`` is a null word, so its label was skipped as empty.
MATCHING_RIGHT_PERIOD_EXACT_TERMS: tuple[str, ...] = ("continuous", "no_matching_right")

#: Credit by step distance on the scale: ``credits[d]`` for two terms ``d`` steps apart.
MATCHING_RIGHT_PERIOD_CREDITS: tuple[float, ...] = (1.0, 0.667, 0.333, 0.0)


def make_ordinal_scorer(
    scale: Sequence[str], exact_terms: Sequence[str], credits: Sequence[float]
) -> ScalarScorer:
    """Return a scorer over an ordered ``scale`` with ``credits[distance]`` for two scale terms.

    An exact term scores 1.0 against itself and 0.0 against anything else; any other term
    (not a string, not on the scale, not an exact term) scores 0.0, even against itself.
    Raises ``ValueError`` unless there is one credit per step distance (``len(scale)``).
    """
    if len(credits) != len(scale):
        raise ValueError(
            f"an ordinal scorer needs one credit per step distance: {len(scale)} for a scale of "
            f"{len(scale)} terms, got {len(credits)}"
        )
    position = {term: index for index, term in enumerate(scale)}
    exact = frozenset(exact_terms)
    credit_by_distance = tuple(float(credit) for credit in credits)

    def score_ordinal(predicted: object, expected: object, rescue: EmbeddingRescue | None = None) -> float:
        """Credit by step distance on the scale, exact for the exact terms, 0.0 otherwise."""
        if not isinstance(predicted, str) or not isinstance(expected, str):
            return 0.0
        if predicted in position and expected in position:
            return credit_by_distance[abs(position[predicted] - position[expected])]
        if expected in exact and predicted == expected:
            return 1.0
        return 0.0

    return score_ordinal
