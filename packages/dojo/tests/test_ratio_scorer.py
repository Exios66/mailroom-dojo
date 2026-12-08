"""The ``ratio`` scorer plug-in: what parses as a ratio, and equality at the label's precision.

MAUD and CUAD build plan, Task 2; design section 5a. Every non-ratio input parses to None without
an exception and without calling ``Decimal`` (which does not return on ``1e99999999``).
"""

from __future__ import annotations

import time
from fractions import Fraction

import pytest

from mailroom_dojo.field_scoring.plugins.ratio import ParsedRatio, parse_ratio, score_ratio
from mailroom_dojo.field_scoring.scorer_registry import UnscorableExpected

PARSES = [
    ("0.4512", Fraction("0.4512"), 4),
    ("0.45120", Fraction("0.4512"), 5),
    ("0.4512 shares", Fraction("0.4512"), 4),
    ("  1 SHARE ", Fraction(1), 0),
    ("3/4", Fraction(3, 4), None),
    ("1.25x", Fraction("1.25"), 2),
    (0.4512, Fraction("0.4512"), 4),
]

NOT_RATIOS = [
    "between 0.40 and 0.45",
    "0.40 to 0.45",
    "",
    "NaN",
    "sNaN",
    "Infinity",
    "1e999999999",
    "1" * 10_000,
    "-0.5",
    "3/0",
    "0.45 euros",
    "٣/٤",  # Arabic-Indic digits: only ASCII digits are read
    "1" * 31,
    1e-05,  # its repr is an exponent form
    float("nan"),
    True,
    None,
    7,
    [0.5],
]


@pytest.mark.parametrize(("text", "value", "places"), PARSES, ids=[repr(case[0]) for case in PARSES])
def test_a_decimal_a_fraction_or_a_unit_word_parses(text, value, places):
    """Each written form reads as its exact rational and the decimal places it was written with."""
    assert parse_ratio(text) == ParsedRatio(value, places)


@pytest.mark.parametrize("text", NOT_RATIOS, ids=[repr(case)[:30] for case in NOT_RATIOS])
def test_anything_else_is_not_a_ratio_and_never_raises(text):
    """A range, a collar, a special float word, a sign, a zero denominator or a non-text is None."""
    assert parse_ratio(text) is None


def test_the_whole_not_a_ratio_table_parses_in_under_a_second():
    """Regression guard: no input (a 10,000-digit string, an exponent of a billion) makes the parser slow."""
    started = time.perf_counter()
    for text in NOT_RATIOS:
        parse_ratio(text)
    assert time.perf_counter() - started < 1.0


@pytest.mark.parametrize(
    ("predicted", "expected", "score"),
    [
        ("0.45120", "0.4512", 1.0),  # the same value written with a trailing zero
        ("0.45123", "0.4512", 1.0),  # rounded half-even to the label's four places
        ("0.4513", "0.4512", 0.0),  # a different price: no partial credit
        ("0.45", "0.4512", 0.0),
        ("0.75", "3/4", 1.0),  # a fraction label compares as an exact rational
        ("0.3333", "1/3", 0.0),
        ("0.40 to 0.45", "0.40", 0.0),  # an unparsable prediction scores 0
        ("0.45125", "0.4512", 1.0),  # half-even: the tie goes to the even last digit
        ("0.45115", "0.4512", 1.0),  # and an odd last digit rounds up to it
        (0.4512, "0.4512 shares", 1.0),
    ],
)
def test_a_ratio_scores_one_only_when_equal_at_the_labels_precision(predicted, expected, score):
    """Strict equality after rounding the prediction to the places the label was written with."""
    assert score_ratio(predicted, expected) == score


def test_an_unparsable_expected_ratio_is_unscorable_not_zero():
    """A silver collar label (two ratios) cannot be scored: the scorer says so instead of returning 0."""
    with pytest.raises(UnscorableExpected, match="expected value is not a ratio"):
        score_ratio("0.4", "0.40 to 0.45")
    assert issubclass(UnscorableExpected, ValueError)
