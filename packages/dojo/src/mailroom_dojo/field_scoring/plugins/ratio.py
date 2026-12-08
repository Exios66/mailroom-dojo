"""Scalar scorer for an exchange ratio (the ``ratio`` type), MAUD and CUAD design section 5a.

A ratio is written as a decimal (``0.4512``), a fraction (``3/4``) or either with a unit word
(``0.4512 shares``, ``1.25x``). A prediction scores 1 when, rounded half-even to the decimal
places the label was written with, it equals the label; a fraction label compares as an exact
rational. There is no partial credit: a near miss is a different price, as with ``money``.

A range or a collar (two ratios) is not a ratio. As a prediction it scores 0; as a label it
cannot be scored, and :func:`score_ratio` raises
:class:`~mailroom_dojo.field_scoring.scorer_registry.UnscorableExpected` so the caller leaves
the field unscored instead of counting a 0.

The parser never hands its input to ``Decimal`` or ``float`` (``Fraction(Decimal("1e99999999"))``
does not return): it accepts only a short, whole match of the pattern below and builds the
``Fraction`` from the digits.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction

from ..similarity_backend import EmbeddingRescue

__all__ = ["RATIO_TYPE", "ParsedRatio", "parse_ratio", "score_ratio"]

#: The field type name this plug-in registers.
RATIO_TYPE = "ratio"

#: The most digits a ratio may have in all; longer text is not a ratio.
MAX_DIGITS = 30

# A whole decimal or fraction of ASCII digits, then an optional unit word (surrounding space is
# stripped first).
_RATIO = re.compile(
    r"(?:(?P<whole>\d+)(?:\.(?P<places>\d+))?|(?P<numerator>\d+)/(?P<denominator>\d+))"
    r"\s*(?:shares?|x)?",
    flags=re.ASCII | re.IGNORECASE,
)
# Longer text is refused unread; a ratio of MAX_DIGITS digits with a unit word is far shorter.
_MAX_TEXT = 4 * MAX_DIGITS


@dataclass(frozen=True)
class ParsedRatio:
    """A ratio read from text: its exact ``value`` and the decimal ``places`` written (None for a
    fraction)."""

    value: Fraction
    places: int | None


def parse_ratio(text: object) -> ParsedRatio | None:
    """Read one ratio from ``text``, or return None when it is not exactly one ratio.

    A string must match the whole pattern (a decimal or a fraction of ASCII digits, at most
    ``MAX_DIGITS`` digits, no sign, an optional ``share``, ``shares`` or ``x`` in any case). A
    float is read through its ``repr`` (an exponent form, NaN or infinity gives None). An ``int``
    (a JSON whole number) is read through ``str``, so ``2`` and ``"2"`` agree, as the audit's
    text comparison has them; a negative one or one of more than ``MAX_DIGITS`` digits gives None,
    checked before ``str`` runs. A bool (whose ``str`` is ``True`` or ``False``) and every other
    type give None. A zero denominator gives None.
    """
    if isinstance(text, int):
        if not 0 <= text < 10**MAX_DIGITS:
            return None
        text = str(text)
    elif isinstance(text, float):
        text = repr(text)
    elif not isinstance(text, str):
        return None
    text = text.strip()
    if len(text) > _MAX_TEXT:
        return None
    match = _RATIO.fullmatch(text)
    if match is None:
        return None
    if match.group("numerator") is not None:
        numerator, denominator = match.group("numerator"), match.group("denominator")
        if len(numerator) + len(denominator) > MAX_DIGITS or int(denominator) == 0:
            return None
        return ParsedRatio(Fraction(int(numerator), int(denominator)), None)
    whole, places = match.group("whole"), match.group("places") or ""
    if len(whole) + len(places) > MAX_DIGITS:
        return None
    return ParsedRatio(Fraction(int(whole + places), 10 ** len(places)), len(places))


def score_ratio(predicted: object, expected: object, rescue: EmbeddingRescue | None = None) -> float:
    """Return 1.0 when ``predicted`` equals ``expected`` at the label's precision, else 0.0.

    The prediction is rounded half-even to the decimal places the label was written with; a
    fraction label is compared exactly. An unreadable prediction scores 0.0. An unreadable label
    raises :class:`~mailroom_dojo.field_scoring.scorer_registry.UnscorableExpected`. ``rescue`` is
    accepted for the scorer signature and never used.
    """
    label = parse_ratio(expected)
    if label is None:
        # Imported here: scorer_registry imports this package to bundle the plug-in.
        from ..scorer_registry import UnscorableExpected

        # The message names no value: a label is document text and stays out of logs.
        raise UnscorableExpected("expected value is not a ratio (a range, a collar or other text)")
    prediction = parse_ratio(predicted)
    if prediction is None:
        return 0.0
    if label.places is None:
        return 1.0 if prediction.value == label.value else 0.0
    return 1.0 if round(prediction.value, label.places) == label.value else 0.0
