"""The risk-coverage curve and AURC (field risk routing design, stage 1): hand-computed cases,
tied scores, order invariance, the perfect and the worst ranking, and the undefined cases."""

from __future__ import annotations

import math
import random

import pytest
from hypothesis import given
from hypothesis import strategies as st

from mailroom_dojo.statistics.risk_coverage import CoveragePoint, aurc, optimal_aurc, risk_coverage_curve

HAND_SCORES = [0.9, 0.8, 0.7, 0.6]
HAND_CORRECT = [True, True, False, True]

_both_outcomes = st.lists(st.booleans(), min_size=2, max_size=30).filter(
    lambda items: any(items) and not all(items)
)


def test_aurc_hand_case():
    """Guards the definition: the mean risk at each position's cut point, best score first."""
    assert aurc(HAND_SCORES, HAND_CORRECT) == pytest.approx((0 + 0 + 1 / 3 + 1 / 4) / 4, rel=1e-12)


def test_aurc_ties_take_group_end_risk():
    """Guards ties: a tied group enters together, each member takes the group's end risk."""
    assert aurc([0.95, 0.95, 0.95, 0.5], [True, False, True, True]) == pytest.approx(
        (1 / 3 * 3 + 1 / 4) / 4, rel=1e-12
    )


def test_curve_points():
    """Guards the curve: one point per distinct score, coverage and risk at each cut."""
    curve = risk_coverage_curve(HAND_SCORES, HAND_CORRECT)
    assert [point.coverage for point in curve] == [0.25, 0.5, 0.75, 1.0]
    assert [point.risk for point in curve] == pytest.approx([0, 0, 1 / 3, 1 / 4])
    assert [point.automated for point in curve] == [1, 2, 3, 4]
    assert isinstance(curve[0], CoveragePoint)
    tied = risk_coverage_curve([0.9, 0.5, 0.5, 0.1], [True, True, False, False])
    assert [(p.automated, p.risk) for p in tied] == [(1, 0), (3, pytest.approx(1 / 3)), (4, 0.5)]


@given(
    st.lists(st.tuples(st.sampled_from([0.1, 0.5, 0.9, 0.95]), st.booleans()), min_size=0, max_size=25),
    st.randoms(use_true_random=False),
)
def test_aurc_permutation_invariant(pairs, rng):
    """Guards ties: shuffling the paired inputs never changes AURC (heavily tied scores)."""
    shuffled = list(pairs)
    rng.shuffle(shuffled)
    assert aurc([s for s, _ in pairs], [c for _, c in pairs]) == aurc(
        [s for s, _ in shuffled], [c for _, c in shuffled]
    )


@given(_both_outcomes)
def test_perfect_ranking_equals_optimal(correct):
    """Guards the optimum: distinct scores that rank every correct field first reach optimal_aurc."""
    scores = [1000.0 + index if item else float(index) for index, item in enumerate(correct)]
    assert aurc(scores, correct) == pytest.approx(optimal_aurc(correct), rel=1e-12)


@given(_both_outcomes, st.integers(min_value=0, max_value=2**16))
def test_reversed_ranking_is_worst(correct, seed):
    """Guards direction: ranking every error first is at least as bad as any other ordering,
    and no ordering beats the optimum."""
    worst = aurc([float(index) if item else 1000.0 + index for index, item in enumerate(correct)], correct)
    rng = random.Random(seed)
    scores = [rng.random() for _ in correct]
    assert worst is not None
    other = aurc(scores, correct)
    assert other is not None
    assert worst >= other - 1e-12
    assert other >= optimal_aurc(correct) - 1e-12  # type: ignore[operator]


@pytest.mark.parametrize("correct", [[True, True], [False, False], [True]])
def test_one_outcome_gives_none(correct):
    """Guards the undefined case (as auroc): all one outcome has no ranking to measure."""
    scores = [0.5] * len(correct)
    assert aurc(scores, correct) is None
    assert optimal_aurc(correct) is None


def test_empty_gives_none():
    assert aurc([], []) is None
    assert optimal_aurc([]) is None
    assert risk_coverage_curve([], []) == []


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_nan_score_raises(bad):
    """Guards input: a non-finite score is refused, never silently ranked."""
    with pytest.raises(ValueError, match="finite"):
        aurc([0.5, bad], [True, False])
    with pytest.raises(ValueError, match="finite"):
        risk_coverage_curve([0.5, bad], [True, False])


def test_length_mismatch_raises():
    with pytest.raises(ValueError, match="same length"):
        aurc([0.5], [True, False])
