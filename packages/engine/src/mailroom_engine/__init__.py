"""mailroom_engine: the Mailroom engine (project 5, plan ``docs/plans/2026-12-02-engine-plan.md``).

A multi-agent graph whose shape lives in one policy file (ADR-0013), with the run record as its
only state. This package imports ``mailroom_common``, ``mailroom_dictionaries`` and
``mailroom_record`` and nothing else of the workspace (a test enforces it), and has no patch
layer (ADR-0014, ``scripts/check_no_patch_layer.py``).

Step E2 adds the policy schema, the compiler, the one condition evaluator and the toggle
registry (:mod:`mailroom_engine.policy`), and the ``mailroom-engine`` command
(:mod:`mailroom_engine.cli`). There is no function that registers a route or a rule: routing is
data (guardrail G4).
"""

from __future__ import annotations

from mailroom_engine.policy import (
    END,
    START,
    CompileContext,
    CompiledPolicy,
    EvaluationError,
    Policy,
    PolicyError,
    RouteDecision,
    ToggleRegistry,
    check_registry,
    compile_policy,
    decide,
    load_policy,
    load_toggles,
    to_mermaid,
)

__version__ = "0.1.0"

__all__ = [
    "END",
    "START",
    "CompileContext",
    "CompiledPolicy",
    "EvaluationError",
    "Policy",
    "PolicyError",
    "RouteDecision",
    "ToggleRegistry",
    "check_registry",
    "compile_policy",
    "decide",
    "load_policy",
    "load_toggles",
    "to_mermaid",
]
