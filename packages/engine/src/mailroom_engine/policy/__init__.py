"""Policies: the schema, the condition evaluator, the toggle registry and the compiler (step E2).

A policy file under ``config/policies/`` is the whole graph (ADR-0013). This subpackage loads
and validates one (:mod:`~mailroom_engine.policy.schema`), compiles it against the threshold
registry, the toggle registry and the review causes
(:mod:`~mailroom_engine.policy.compiler`), routes a handoff through it with the one condition
evaluator (:mod:`~mailroom_engine.policy.conditions`), checks the toggles' owners, expiries and
caps (:mod:`~mailroom_engine.policy.toggles`, G5 to G7) and draws it
(:mod:`~mailroom_engine.policy.drawing`).
"""

from __future__ import annotations

from mailroom_engine.policy.compiler import (
    CompileContext,
    CompiledPolicy,
    CompiledRoute,
    PolicyError,
    Problem,
    RouteDecision,
    compile_policy,
    decide,
    load_policy,
)
from mailroom_engine.policy.conditions import (
    HANDOFF_FIELDS,
    EvaluationError,
    FieldKind,
    evaluate,
    parse_condition,
)
from mailroom_engine.policy.drawing import to_mermaid
from mailroom_engine.policy.schema import END, START, Policy
from mailroom_engine.policy.toggles import ToggleRegistry, check_registry, load_toggles

__all__ = [
    "END",
    "HANDOFF_FIELDS",
    "START",
    "CompileContext",
    "CompiledPolicy",
    "CompiledRoute",
    "EvaluationError",
    "FieldKind",
    "Policy",
    "PolicyError",
    "Problem",
    "RouteDecision",
    "ToggleRegistry",
    "check_registry",
    "compile_policy",
    "decide",
    "evaluate",
    "load_policy",
    "load_toggles",
    "parse_condition",
    "to_mermaid",
]
