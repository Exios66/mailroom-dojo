"""The condition language of a policy, and its one evaluator (guardrail G4, ADR-0013).

A conditional edge of a policy is an ordered list of rules; each rule's ``when`` is a
condition over the typed fields of the handoff that reached the edge. The language is closed:

``{field: F, op: <|<=|>|>=, threshold: ID}``
    a number or count field against a registry id (``config/thresholds.yaml``). A numeric
    literal is never accepted (guardrail G11, design integration notes, section 2.1).
``{field: F, op: ==|!=, value: V}``
    a token field against a lower-case snake_case token, or a flag field against ``true`` or
    ``false``.
``{field: F, op: in|not_in, values: [V, ...]}``
    a token field against a non-empty list of distinct lower-case snake_case tokens.
``{field: F, op: is_null|not_null}``
    whether a nullable field is absent (``None``). Absent and zero are different values
    (HF-006).
``{all: [C, ...]}``, ``{any: [C, ...]}``, ``{not: C}``
    combinators; ``all`` and ``any`` take a non-empty list.
``{toggle: ID}``
    true when the policy switches the declared toggle ``ID`` on (G5).

Parsing (:func:`parse_condition`) checks the shape only and raises :class:`ValueError` whose
message starts with a bracketed problem token (``[unknown_operator]``), so a test can name
the exact refusal. Which fields exist, which operators suit their kind, which threshold ids
and toggles exist is checked by the compiler (:mod:`mailroom_engine.policy.compiler`).

Evaluation (:func:`evaluate`) is pure: it reads a mapping of handoff fields, a threshold
resolver and the policy's toggle states, and writes nothing. An ordered comparison with a
``None`` number is false (use ``is_null`` to route on absence). Before any leaf is evaluated,
every field the condition reads is checked (:func:`check_fields`): a field missing from the
mapping, even one a short-circuit would skip, or a value that does not fit its field's kind
(a number is a finite ``int`` or ``float`` or ``None``; a count a non-bool ``int``; a token a
``str`` or ``None``; a flag a ``bool``) is an :class:`EvaluationError`. So is a rule whose
value's type differs from the field's. A typed handoff always carries every field, so each of
these is a defect, never a route.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import Any, TypeAlias

from mailroom_common.errors import MailroomError

__all__ = [
    "HANDOFF_FIELDS",
    "OPERATORS",
    "AllOf",
    "AnyOf",
    "Compare",
    "Condition",
    "EvaluationError",
    "FieldKind",
    "IsNull",
    "Matches",
    "Member",
    "Not",
    "ToggleOn",
    "check_fields",
    "condition_to_data",
    "evaluate",
    "fields_read",
    "parse_condition",
    "walk",
]

_ID = re.compile(r"[a-z0-9_]+(\.[a-z0-9_]+)*")
_TOKEN = re.compile(r"[a-z0-9_]+")


class FieldKind(Enum):
    """The type of a handoff field, which fixes the operators it accepts."""

    NUMBER = "number"  # float or None: a confidence or a score
    COUNT = "count"  # int, never None: attempts so far
    TOKEN = "token"  # str or None: one of our own tokens (a class, a verdict, a failure kind)
    FLAG = "flag"  # bool


#: The handoff fields a rule may read, with their kinds. This is the E2 catalog; step E3's
#: typed handoff envelope must carry exactly these fields (its test checks the two agree).
HANDOFF_FIELDS: Mapping[str, FieldKind] = MappingProxyType(
    {
        "confidence": FieldKind.NUMBER,  # the sender's own confidence (HF-006: None is not 0.0)
        "score": FieldKind.NUMBER,  # a verifier's score (the judge's, the arbiter's)
        "attempt": FieldKind.COUNT,  # how many times the sending node has run for this document
        "doc_class": FieldKind.TOKEN,  # the class the sorter assigned
        "doc_subclass": FieldKind.TOKEN,  # the subclass the sorter assigned
        "verdict": FieldKind.TOKEN,  # a verifier's verdict token
        "decision": FieldKind.TOKEN,  # an arbiter's or a desk's decision token
        "failure": FieldKind.TOKEN,  # the typed failure kind of the sending node, None when it succeeded
        "refused": FieldKind.FLAG,  # the receiver refused the hand-off (HF-028)
    }
)

ORDERED_OPS = ("<", "<=", ">", ">=")
EQUALITY_OPS = ("==", "!=")
MEMBER_OPS = ("in", "not_in")
NULL_OPS = ("is_null", "not_null")

#: Every operator the language has, and the field kinds each one accepts.
OPERATORS: Mapping[str, frozenset[FieldKind]] = MappingProxyType(
    {
        **{op: frozenset({FieldKind.NUMBER, FieldKind.COUNT}) for op in ORDERED_OPS},
        **{op: frozenset({FieldKind.TOKEN, FieldKind.FLAG}) for op in EQUALITY_OPS},
        **{op: frozenset({FieldKind.TOKEN}) for op in MEMBER_OPS},
        **{op: frozenset({FieldKind.NUMBER, FieldKind.TOKEN}) for op in NULL_OPS},
    }
)


class EvaluationError(MailroomError):
    """A condition met a handoff it cannot read (a missing field or a wrong type): a defect."""

    code = "evaluation_error"


@dataclass(frozen=True)
class Compare:
    """An ordered comparison of a number or count field with a registry threshold."""

    field: str
    op: str
    threshold: str


@dataclass(frozen=True)
class Matches:
    """``==`` or ``!=`` of a token field with a string, or of a flag field with a bool."""

    field: str
    op: str
    value: str | bool


@dataclass(frozen=True)
class Member:
    """``in`` or ``not_in`` of a token field against a set of strings."""

    field: str
    op: str
    values: tuple[str, ...]


@dataclass(frozen=True)
class IsNull:
    """``is_null`` or ``not_null`` of a nullable field."""

    field: str
    op: str


@dataclass(frozen=True)
class AllOf:
    items: tuple[Condition, ...]


@dataclass(frozen=True)
class AnyOf:
    items: tuple[Condition, ...]


@dataclass(frozen=True)
class Not:
    item: Condition


@dataclass(frozen=True)
class ToggleOn:
    """True when the policy switches toggle ``toggle`` on."""

    toggle: str


Condition: TypeAlias = Compare | Matches | Member | IsNull | AllOf | AnyOf | Not | ToggleOn

_MAX_DEPTH = 16


def _fail(token: str, where: str, message: str) -> ValueError:
    return ValueError(f"[{token}] at {where or 'when'}: {message}")


def _keys(data: Mapping[str, Any], allowed: set[str], where: str) -> None:
    extra = sorted(set(data) - allowed)
    if extra:
        raise _fail("unknown_condition_key", where, f"unexpected key(s) {extra}; allowed {sorted(allowed)}")
    missing = sorted(allowed - set(data))
    if missing:
        raise _fail("missing_condition_key", where, f"missing key(s) {missing}")


def parse_condition(data: Any, where: str = "", depth: int = 0) -> Condition:
    """Parse one condition from its file form (see the module docstring for the grammar).

    ``where`` is the dotted path inside the ``when`` value, used in messages. Raises
    :class:`ValueError` with a bracketed problem token. A condition already parsed (a model
    built in Python) is checked again through its file form, so it meets the same rules (G11
    included) as one read from a file.
    """
    if isinstance(data, (Compare, Matches, Member, IsNull, AllOf, AnyOf, Not, ToggleOn)):
        return parse_condition(condition_to_data(data), where, depth)
    if depth > _MAX_DEPTH:
        raise _fail("condition_too_deep", where, f"conditions nest at most {_MAX_DEPTH} levels")
    if not isinstance(data, Mapping):
        raise _fail("bad_condition", where, f"a condition is a mapping, got {type(data).__name__}")
    if "all" in data or "any" in data:
        key = "all" if "all" in data else "any"
        _keys(data, {key}, where)
        items = data[key]
        if not isinstance(items, (list, tuple)) or not items:
            raise _fail("bad_condition", f"{where}.{key}".lstrip("."), f"'{key}' takes a non-empty list")
        parsed = tuple(
            parse_condition(item, f"{where}.{key}.{index}".lstrip("."), depth + 1)
            for index, item in enumerate(items)
        )
        return AllOf(parsed) if key == "all" else AnyOf(parsed)
    if "not" in data:
        _keys(data, {"not"}, where)
        return Not(parse_condition(data["not"], f"{where}.not".lstrip("."), depth + 1))
    if "toggle" in data:
        _keys(data, {"toggle"}, where)
        toggle = data["toggle"]
        if not isinstance(toggle, str) or not _TOKEN.fullmatch(toggle):
            raise _fail("bad_toggle_id", where, "a toggle id is a lower-case snake_case token")
        return ToggleOn(toggle)
    if "field" not in data or "op" not in data:
        raise _fail(
            "bad_condition",
            where,
            "a condition has 'field' and 'op', or one of 'all', 'any', 'not', 'toggle'",
        )
    field, op = data["field"], data["op"]
    if not isinstance(field, str) or not _TOKEN.fullmatch(field):
        raise _fail("bad_field_name", where, "a field name is a lower-case snake_case token")
    if not isinstance(op, str) or op not in OPERATORS:
        raise _fail("unknown_operator", where, f"operator {str(op)[:40]!r} is not one of {sorted(OPERATORS)}")
    if op in ORDERED_OPS:
        _keys(data, {"field", "op", "threshold"}, where)
        threshold = data["threshold"]
        if not isinstance(threshold, str) or not _ID.fullmatch(threshold):
            raise _fail(
                "bad_threshold_ref",
                where,
                "'threshold' names a registry id (dotted lower-case), never a number (G11)",
            )
        return Compare(field, op, threshold)
    if op in EQUALITY_OPS:
        _keys(data, {"field", "op", "value"}, where)
        value = data["value"]
        if not isinstance(value, bool) and not (isinstance(value, str) and _TOKEN.fullmatch(value)):
            raise _fail("bad_value", where, "'value' is a lower-case snake_case token or true or false")
        return Matches(field, op, value)
    if op in MEMBER_OPS:
        _keys(data, {"field", "op", "values"}, where)
        values = data["values"]
        if (
            not isinstance(values, (list, tuple))
            or not values
            or not all(isinstance(item, str) and _TOKEN.fullmatch(item) for item in values)
            or len(set(values)) != len(values)
        ):
            raise _fail(
                "bad_value", where, "'values' is a non-empty list of distinct lower-case snake_case tokens"
            )
        return Member(field, op, tuple(values))
    _keys(data, {"field", "op"}, where)
    return IsNull(field, op)


def condition_to_data(condition: Condition) -> dict[str, Any]:
    """The file form of a parsed condition (the inverse of :func:`parse_condition`)."""
    if isinstance(condition, Compare):
        return {"field": condition.field, "op": condition.op, "threshold": condition.threshold}
    if isinstance(condition, Matches):
        return {"field": condition.field, "op": condition.op, "value": condition.value}
    if isinstance(condition, Member):
        return {"field": condition.field, "op": condition.op, "values": list(condition.values)}
    if isinstance(condition, IsNull):
        return {"field": condition.field, "op": condition.op}
    if isinstance(condition, AllOf):
        return {"all": [condition_to_data(item) for item in condition.items]}
    if isinstance(condition, AnyOf):
        return {"any": [condition_to_data(item) for item in condition.items]}
    if isinstance(condition, Not):
        return {"not": condition_to_data(condition.item)}
    return {"toggle": condition.toggle}


def walk(condition: Condition, where: str = "") -> list[tuple[str, Condition]]:
    """Every leaf condition with its dotted path inside ``when``, in file order."""
    if isinstance(condition, (AllOf, AnyOf)):
        key = "all" if isinstance(condition, AllOf) else "any"
        found: list[tuple[str, Condition]] = []
        for index, item in enumerate(condition.items):
            found.extend(walk(item, f"{where}.{key}.{index}".lstrip(".")))
        return found
    if isinstance(condition, Not):
        return walk(condition.item, f"{where}.not".lstrip("."))
    return [(where, condition)]


ThresholdResolver = Callable[[str], float]


def _number(value: Any, what: str, name: str) -> float | None:
    if value is None:
        return None
    problem = EvaluationError(f"{what} is not a finite number", field=name, type=type(value).__name__)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise problem
    try:
        number = float(value)  # an int past the float range raises OverflowError here
    except OverflowError:
        raise problem from None
    if not math.isfinite(number):
        raise problem
    return number


def _compare(left: float, op: str, right: float) -> bool:
    if op == "<":
        return left < right
    if op == "<=":
        return left <= right
    if op == ">":
        return left > right
    return left >= right


def fields_read(condition: Condition) -> frozenset[str]:
    """Every handoff field a leaf of ``condition`` reads."""
    return frozenset(
        leaf.field for _, leaf in walk(condition) if isinstance(leaf, (Compare, Matches, Member, IsNull))
    )


def _fits(kind: FieldKind, value: Any) -> bool:
    if kind is FieldKind.COUNT:
        return isinstance(value, int) and not isinstance(value, bool)
    if kind is FieldKind.FLAG:
        return isinstance(value, bool)
    if kind is FieldKind.TOKEN:
        return value is None or isinstance(value, str)
    return True  # a number is checked by _number, which also refuses an infinite or huge value


def check_fields(fields: Mapping[str, Any], names: Iterable[str]) -> None:
    """Raise :class:`EvaluationError` unless ``fields`` carries each of ``names`` with a value
    that fits its kind in :data:`HANDOFF_FIELDS` (see the module docstring)."""
    for name in sorted(names):
        if name not in fields:
            raise EvaluationError("the handoff lacks a field a rule reads", field=name)
        kind = HANDOFF_FIELDS.get(name)
        if kind is None:
            raise EvaluationError("a rule reads a field the handoff catalog lacks", field=name)
        value = fields[name]
        if kind is FieldKind.NUMBER:
            _number(value, "the field", name)
        elif not _fits(kind, value):
            raise EvaluationError(
                f"a {kind.value} field holds a value of the wrong type", field=name, type=type(value).__name__
            )


def evaluate(
    condition: Condition,
    fields: Mapping[str, Any],
    thresholds: ThresholdResolver,
    toggles: Mapping[str, bool],
) -> bool:
    """Evaluate ``condition`` over ``fields`` (see the module docstring for the semantics).

    Every field the condition reads is checked first (:func:`check_fields`), so a short-circuit
    cannot hide a missing or wrong-typed field.
    """
    check_fields(fields, fields_read(condition))
    return _evaluate(condition, fields, thresholds, toggles)


def _evaluate(
    condition: Condition,
    fields: Mapping[str, Any],
    thresholds: ThresholdResolver,
    toggles: Mapping[str, bool],
) -> bool:
    if isinstance(condition, AllOf):
        return all(_evaluate(item, fields, thresholds, toggles) for item in condition.items)
    if isinstance(condition, AnyOf):
        return any(_evaluate(item, fields, thresholds, toggles) for item in condition.items)
    if isinstance(condition, Not):
        return not _evaluate(condition.item, fields, thresholds, toggles)
    if isinstance(condition, ToggleOn):
        if condition.toggle not in toggles:
            raise EvaluationError("a rule reads a toggle the policy does not set", toggle=condition.toggle)
        return toggles[condition.toggle]
    value = fields[condition.field]  # checked by check_fields
    if isinstance(condition, IsNull):
        return (value is None) == (condition.op == "is_null")
    if isinstance(condition, Compare):
        left = _number(value, "the field", condition.field)
        right = _number(thresholds(condition.threshold), "the threshold", condition.threshold)
        if right is None:
            raise EvaluationError("a threshold resolved to nothing", threshold=condition.threshold)
        return left is not None and _compare(left, condition.op, right)
    if isinstance(condition, Matches):
        if value is not None and type(value) is not type(condition.value):
            raise EvaluationError(
                "the field's type does not match the rule's value",
                field=condition.field,
                type=type(value).__name__,
            )
        return (value == condition.value) == (condition.op == "==")
    return (value in condition.values) == (condition.op == "in")
