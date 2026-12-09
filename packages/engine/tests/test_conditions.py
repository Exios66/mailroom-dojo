"""The one condition evaluator: the closed operator set over typed handoff fields (G4).

Guards: an ordered comparison against a registry threshold equals Python's comparison for any
finite numbers; a ``None`` field never passes an ordered comparison (absent is not zero, HF-006);
equality, membership, nulls, combinators and toggles mean what the docstring says; a missing
field, a wrong type or a non-finite threshold is an ``EvaluationError``, never a route; parsing
and the file form round-trip.
"""

from __future__ import annotations

import operator
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from mailroom_engine.policy.conditions import (
    HANDOFF_FIELDS,
    EvaluationError,
    condition_to_data,
    evaluate,
    parse_condition,
)

_PY = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge}
_FINITE = st.floats(allow_nan=False, allow_infinity=False, width=64)


def _fields(**values: Any) -> dict[str, Any]:
    fields: dict[str, Any] = dict.fromkeys(HANDOFF_FIELDS)
    fields.update(attempt=0, refused=False)
    fields.update(values)
    return fields


def _eval(when: dict[str, Any], fields: dict[str, Any], value: float = 0.5, toggles: Any = None) -> bool:
    return evaluate(parse_condition(when), fields, lambda _id: value, toggles or {})


@given(op=st.sampled_from(sorted(_PY)), left=_FINITE, right=_FINITE)
def test_an_ordered_comparison_equals_pythons_for_any_finite_numbers(
    op: str, left: float, right: float
) -> None:
    when = {"field": "confidence", "op": op, "threshold": "fitted.route.archive_cutoff"}
    assert _eval(when, _fields(confidence=left), right) is _PY[op](left, right)


@given(op=st.sampled_from(sorted(_PY)), right=_FINITE)
def test_a_null_number_never_passes_an_ordered_comparison(op: str, right: float) -> None:
    when = {"field": "confidence", "op": op, "threshold": "x.y"}
    assert _eval(when, _fields(confidence=None), right) is False
    assert _eval({"not": when}, _fields(confidence=None), right) is True


def test_zero_confidence_is_a_value_not_an_absence() -> None:
    """HF-006: an explicit 0.0 is kept; only None is absent."""
    assert _eval({"field": "confidence", "op": "is_null"}, _fields(confidence=0.0)) is False
    assert _eval({"field": "confidence", "op": "not_null"}, _fields(confidence=0.0)) is True
    assert _eval({"field": "confidence", "op": "<", "threshold": "x"}, _fields(confidence=0.0), 0.1) is True


@pytest.mark.parametrize(
    ("when", "fields", "expected"),
    [
        ({"field": "verdict", "op": "==", "value": "complete"}, {"verdict": "complete"}, True),
        ({"field": "verdict", "op": "!=", "value": "complete"}, {"verdict": "complete"}, False),
        ({"field": "verdict", "op": "!=", "value": "complete"}, {"verdict": None}, True),
        ({"field": "refused", "op": "==", "value": True}, {"refused": True}, True),
        ({"field": "refused", "op": "!=", "value": True}, {"refused": True}, False),
        ({"field": "doc_class", "op": "in", "values": ["merger", "auto"]}, {"doc_class": "auto"}, True),
        ({"field": "doc_class", "op": "in", "values": ["merger"]}, {"doc_class": None}, False),
        ({"field": "doc_class", "op": "not_in", "values": ["merger"]}, {"doc_class": "auto"}, True),
        ({"field": "failure", "op": "is_null"}, {"failure": None}, True),
        (
            {"all": [{"field": "refused", "op": "==", "value": True}, {"field": "failure", "op": "is_null"}]},
            {"refused": True, "failure": "transient"},
            False,
        ),
        (
            {"any": [{"field": "refused", "op": "==", "value": True}, {"field": "failure", "op": "is_null"}]},
            {"refused": False},
            True,
        ),
        ({"field": "attempt", "op": "<", "threshold": "policy.retry.extract"}, {"attempt": 0}, True),
    ],
    ids=[
        "eq",
        "ne",
        "ne-null",
        "flag-eq",
        "flag-ne",
        "in",
        "in-null",
        "not-in",
        "is-null",
        "all",
        "any",
        "count",
    ],
)
def test_each_operator_and_combinator(when: dict[str, Any], fields: dict[str, Any], expected: bool) -> None:
    assert _eval(when, _fields(**fields), 1) is expected


def test_a_toggle_condition_reads_the_policys_toggle_state() -> None:
    assert _eval({"toggle": "fast"}, _fields(), toggles={"fast": True}) is True
    assert _eval({"toggle": "fast"}, _fields(), toggles={"fast": False}) is False
    with pytest.raises(EvaluationError, match="does not set"):
        _eval({"toggle": "fast"}, _fields())


@pytest.mark.parametrize(
    ("when", "fields", "threshold", "message"),
    [
        ({"field": "verdict", "op": "is_null"}, {"verdict": "gone"}, 0.5, "lacks a field"),
        (
            {"field": "confidence", "op": ">", "threshold": "x"},
            {"confidence": "0.9"},
            0.5,
            "not a finite number",
        ),
        (
            {"field": "confidence", "op": ">", "threshold": "x"},
            {"confidence": True},
            0.5,
            "not a finite number",
        ),
        (
            {"field": "confidence", "op": ">", "threshold": "x"},
            {"confidence": 0.9},
            float("nan"),
            "not a finite",
        ),
        (
            {"field": "confidence", "op": ">", "threshold": "x"},
            {"confidence": 10**400},
            0.5,
            "not a finite number",
        ),
        ({"field": "refused", "op": "==", "value": True}, {"refused": "yes"}, 0.5, "wrong type"),
        ({"field": "doc_class", "op": "in", "values": ["a"]}, {"doc_class": 3}, 0.5, "wrong type"),
        ({"field": "refused", "op": "!=", "value": True}, {"refused": None}, 0.5, "wrong type"),
        ({"field": "attempt", "op": "<", "threshold": "x"}, {"attempt": None}, 3, "wrong type"),
        ({"field": "attempt", "op": "<", "threshold": "x"}, {"attempt": 1.5}, 3, "wrong type"),
        ({"field": "attempt", "op": "<", "threshold": "x"}, {"attempt": True}, 3, "wrong type"),
        ({"field": "verdict", "op": "==", "value": True}, {"verdict": "complete"}, 0.5, "the rule's value"),
        (
            {"all": [{"field": "refused", "op": "==", "value": True}, {"field": "verdict", "op": "is_null"}]},
            {"refused": False},
            0.5,
            "lacks a field",
        ),
    ],
    ids=[
        "missing-field",
        "string-number",
        "bool-number",
        "nan-threshold",
        "huge-int",
        "flag-type",
        "token-type",
        "flag-none",
        "count-none",
        "count-float",
        "count-bool",
        "rule-value-type",
        "missing-behind-a-short-circuit",
    ],
)
def test_an_unreadable_handoff_is_an_error_never_a_route(
    when: dict[str, Any], fields: dict[str, Any], threshold: float, message: str
) -> None:
    """A field missing from the handoff (even one a short-circuit would skip), a value that does
    not fit its field's kind (a ``None`` flag or count, a float or bool count) or a rule's value
    of the wrong type raises; regression (E2 review): each of these used to route."""
    handoff = _fields(**fields)
    if message == "lacks a field":
        del handoff["verdict"]
    with pytest.raises(EvaluationError, match=message):
        _eval(when, handoff, threshold)


def test_a_condition_nested_too_deep_is_refused() -> None:
    when: dict[str, Any] = {"field": "failure", "op": "is_null"}
    for _ in range(20):
        when = {"not": when}
    with pytest.raises(ValueError, match=r"\[condition_too_deep\]"):
        parse_condition(when)


@given(
    when=st.recursive(
        st.sampled_from(
            [
                {"field": "confidence", "op": ">=", "threshold": "a.b"},
                {"field": "verdict", "op": "in", "values": ["x", "y"]},
                {"field": "refused", "op": "==", "value": False},
                {"field": "failure", "op": "not_null"},
                {"toggle": "t"},
            ]
        ),
        lambda c: st.one_of(
            st.builds(lambda xs: {"all": xs}, st.lists(c, min_size=1, max_size=3)),
            st.builds(lambda xs: {"any": xs}, st.lists(c, min_size=1, max_size=3)),
            st.builds(lambda x: {"not": x}, c),
        ),
        max_leaves=8,
    )
)
def test_the_file_form_round_trips(when: dict[str, Any]) -> None:
    assert condition_to_data(parse_condition(when)) == when
