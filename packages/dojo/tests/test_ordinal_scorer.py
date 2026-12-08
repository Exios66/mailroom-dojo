"""The ``matching_right_period_ordinal`` scorer plug-in: credit by step distance on an ordered scale.

MAUD and CUAD build plan, Task 2; design section 5a. Scale terms earn ``credits[distance]``; the
terms outside the scale (``continuous``, ``none``) score exactly; any other term scores 0.
"""

from __future__ import annotations

import itertools
from pathlib import Path

import pytest

from mailroom_common.thresholds import load_registry
from mailroom_dojo.field_scoring.plugins import BUNDLED_PLUGINS
from mailroom_dojo.field_scoring.plugins.ordinal import (
    MATCHING_RIGHT_PERIOD_CREDITS,
    MATCHING_RIGHT_PERIOD_EXACT_TERMS,
    MATCHING_RIGHT_PERIOD_SCALE,
    MATCHING_RIGHT_PERIOD_TYPE,
    make_ordinal_scorer,
)

REGISTRY = Path(__file__).resolve().parents[3] / "config" / "thresholds.yaml"
CREDITS_ENTRY = "measures.contracts.merger_agreement.matching_right_period.credit_by_steps"

score = BUNDLED_PLUGINS[MATCHING_RIGHT_PERIOD_TYPE]


def test_the_scale_and_credits_are_the_designs():
    """Four ordered business-day keys, two exact terms, credit 1 - d/3 rounded to three places."""
    assert MATCHING_RIGHT_PERIOD_SCALE == (
        "le_2_business_days",
        "3_business_days",
        "4_business_days",
        "5_business_days",
    )
    assert MATCHING_RIGHT_PERIOD_EXACT_TERMS == ("continuous", "none")
    assert MATCHING_RIGHT_PERIOD_CREDITS == (1.0, 0.667, 0.333, 0.0)


def test_the_credits_are_the_registered_ones():
    """The credit list is a registered scoring number (config/thresholds.yaml), equal to the code's."""
    assert tuple(load_registry(REGISTRY).value(CREDITS_ENTRY)) == MATCHING_RIGHT_PERIOD_CREDITS  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("predicted", "expected", "credit"),
    [
        ("4_business_days", "4_business_days", 1.0),
        ("4_business_days", "5_business_days", 0.667),
        ("5_business_days", "3_business_days", 0.333),
        ("le_2_business_days", "5_business_days", 0.0),
        ("5_business_days", "le_2_business_days", 0.0),
    ],
)
def test_scale_terms_earn_credit_by_step_distance(predicted, expected, credit):
    """A near miss on the scale earns partial credit; the distance is symmetric."""
    assert score(predicted, expected) == credit


@pytest.mark.parametrize("term", MATCHING_RIGHT_PERIOD_EXACT_TERMS)
def test_an_exact_term_scores_one_against_itself_and_zero_against_anything_else(term):
    """``continuous`` and ``none`` sit outside the scale: no partial credit either way."""
    assert score(term, term) == 1.0
    others = [*MATCHING_RIGHT_PERIOD_SCALE, *(t for t in MATCHING_RIGHT_PERIOD_EXACT_TERMS if t != term)]
    for other in others:
        assert score(term, other) == 0.0
        assert score(other, term) == 0.0


@pytest.mark.parametrize("unknown", ["6_business_days", "4 business days", "", None, 4])
def test_an_unknown_term_scores_zero_even_against_itself(unknown):
    """A term outside the scale and the exact terms never matches, so an unfolded value earns nothing."""
    assert score(unknown, unknown) == 0.0
    assert score(unknown, "4_business_days") == 0.0
    assert score("4_business_days", unknown) == 0.0


def test_every_pair_of_scale_terms_scores_its_distance_credit():
    """The whole scale table: credits[|i - j|] for every ordered pair."""
    for (i, left), (j, right) in itertools.product(enumerate(MATCHING_RIGHT_PERIOD_SCALE), repeat=2):
        assert score(left, right) == MATCHING_RIGHT_PERIOD_CREDITS[abs(i - j)]


def test_a_scorer_whose_credits_do_not_fit_its_scale_is_refused():
    """One credit per possible distance: a scale of four needs exactly four credits."""
    with pytest.raises(ValueError, match="one credit per step distance"):
        make_ordinal_scorer(MATCHING_RIGHT_PERIOD_SCALE, (), (1.0, 0.5, 0.0))
