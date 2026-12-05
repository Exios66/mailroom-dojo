"""The signal check: a score's AUROC for "safe to archive" and its lower bound (predecessor
lessons design, L3). Known answers, the existing rank-based AUROC as an oracle, and the
bound's direction."""

from __future__ import annotations

import math
import types

import pytest
from hypothesis import given
from hypothesis import strategies as st

from mailroom_dojo.statistics.calibration import auroc as calibration_auroc
from mailroom_dojo.statistics.signal_check import (
    SignalCheck,
    hanley_mcneil_se,
    has_signal,
    rank_auroc,
    signal_check,
)


@pytest.mark.parametrize(
    ("scores", "labels", "expected"),
    [
        ([0.1, 0.2, 0.8, 0.9], [False, False, True, True], 1.0),
        ([0.1, 0.2, 0.8, 0.9], [True, True, False, False], 0.0),
        ([0.5, 0.5, 0.5, 0.5], [True, False, True, False], 0.5),
        ([0.1, 0.4, 0.35, 0.8], [False, False, True, True], 0.75),
        ([0.3, 0.3, 0.9], [False, True, True], 0.75),
        ([2**53, 2**53 + 1], [False, True], 1.0),
        ([10**400, 10**400 + 1], [False, True], 1.0),
    ],
    ids=["perfect", "reversed", "all-ties", "one-swap", "one-tie", "past-2-53", "past-float-range"],
)
def test_rank_auroc_known_answers(scores, labels, expected):
    """Perfect separation is 1, a reversed score 0, all ties 0.5; a swap and a tie count as they must.
    Regression (PR #67 bot review): integers a float cannot tell apart are still ranked exactly."""
    assert rank_auroc(scores, labels) == expected


def test_auroc_is_undefined_without_both_outcomes():
    """No negatives (or no positives): no ranking to measure, and never a signal."""
    check = signal_check([0.2, 0.9], [True, True], confidence=0.95)
    assert check == SignalCheck(None, None, 2, 0)
    assert not has_signal(check, 0.5)


@given(st.lists(st.tuples(st.integers(0, 6), st.booleans()), min_size=2, max_size=50))
def test_rank_auroc_agrees_with_the_calibration_auroc(pairs):
    """The exact count agrees with the ported rank-sum AUROC (which rounds to six places)."""
    scores = [score / 6 for score, _ in pairs]
    labels = [label for _, label in pairs]
    ours, theirs = rank_auroc(scores, labels), calibration_auroc(scores, labels)
    assert (ours is None) == (theirs is None)
    if ours is not None:
        assert round(ours, 6) == theirs


def test_hanley_mcneil_known_answer():
    """At AUROC 0.5 the variance is (0.25 + (P + N - 2) / 12) / (P N): 10 and 10 give sqrt(0.0175)."""
    assert hanley_mcneil_se(0.5, 10, 10) == pytest.approx(math.sqrt(0.0175))
    assert hanley_mcneil_se(1.0, 10, 10) == 0.0


def test_lower_bound_sits_below_the_auroc_and_rises_with_more_documents():
    """The bound is one-sided below the point estimate, and narrows as the sample grows."""
    small = signal_check(
        [0.1, 0.2, 0.3, 0.6, 0.7, 0.8], [False, True, False, True, False, True], confidence=0.95
    )
    large_scores = [0.1, 0.2, 0.3, 0.6, 0.7, 0.8] * 20
    large = signal_check(large_scores, [False, True, False, True, False, True] * 20, confidence=0.95)
    assert small.auroc == large.auroc
    assert small.auroc_lower is not None and large.auroc_lower is not None
    assert small.auroc_lower < large.auroc_lower < large.auroc


def test_reversed_and_flat_scores_have_no_signal():
    """A score that ranks backwards, or not at all, never passes; a strong one does."""
    labels = [False] * 30 + [True] * 30
    rising = [index / 60 for index in range(60)]
    assert has_signal(signal_check(rising, labels, confidence=0.95), 0.5)
    assert not has_signal(signal_check(rising[::-1], labels, confidence=0.95), 0.5)
    assert not has_signal(signal_check([0.5] * 60, labels, confidence=0.95), 0.5)


@pytest.mark.parametrize("confidence", [0.49, 0.01])
def test_a_confidence_below_one_half_is_refused(confidence):
    """Regression (PR #67 bot review): below 0.5 the one-sided z is negative, so the "lower" bound
    sat above the AUROC and a flat score (AUROC exactly 0.5) passed the check."""
    scores, labels = [0.7] * 100, [True] * 98 + [False] * 2
    with pytest.raises(ValueError, match="confidence"):
        signal_check(scores, labels, confidence=confidence)


def test_bound_must_be_strictly_above_the_minimum():
    """A lower bound equal to the minimum is not above it."""
    check = SignalCheck(auroc=0.7, auroc_lower=0.5, positives=30, negatives=30)
    assert not has_signal(check, 0.5)
    assert has_signal(check, 0.4999)


def test_non_finite_score_is_refused():
    """A NaN score has no rank."""
    with pytest.raises(ValueError, match="finite"):
        rank_auroc([0.1, float("nan")], [True, False])


@pytest.mark.parametrize(("per_side", "passes"), [(2, False), (12, True)])
def test_tiny_perfectly_separated_sample_is_not_vouched_for(per_side, passes):
    """Regression: Hanley-McNeil's error is 0 at an AUROC of 1, so two positives above two
    negatives passed the check. The bound uses at least the error under no signal (AUROC 0.5),
    so a sample too small to rule out chance stays ``no_signal``."""
    scores = [0.1 * i for i in range(2 * per_side)]
    labels = [False] * per_side + [True] * per_side
    check = signal_check(scores, labels, confidence=0.95)
    assert check.auroc == 1.0
    assert has_signal(check, 0.5) is passes


def test_the_statistics_package_keeps_signal_check_bound_to_its_module():
    """Regression (PR #67 bot review): the package re-exported the ``signal_check`` function under
    its module's name, so ``mailroom_dojo.statistics.signal_check.rank_auroc`` raised
    AttributeError. The attribute stays the submodule."""
    import mailroom_dojo.statistics

    module = mailroom_dojo.statistics.signal_check
    assert isinstance(module, types.ModuleType)
    assert module.rank_auroc is rank_auroc and module.signal_check is signal_check
