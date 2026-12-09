"""Shared helpers for the engine's policy tests: paths, a compile context and policy builders.

The context is synthetic (a fixed set of threshold ids and review causes, a toggle registry
built in the test) so a test never depends on the committed registry's contents; the tests of
the committed files load the real ones (``CompileContext.from_workspace``).
"""

from __future__ import annotations

import copy
import json
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from mailroom_engine.policy import CompileContext, ToggleRegistry
from mailroom_engine.policy.toggles import Toggle

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = PACKAGE_ROOT.parents[1]
POLICIES = WORKSPACE_ROOT / "config" / "policies"
FIXTURES = PACKAGE_ROOT / "tests" / "fixtures"

THRESHOLD_IDS = frozenset(
    {
        "fitted.route.archive_cutoff",
        "policy.retry.extract",
        "policy.governor.calls",
        "reproduced.legacy.floor",
    }
)
#: Review causes and whether a production policy may park on each (the real dictionary's
#: families: `class_miss` reads labels).
CAUSES = {
    "sorter_low_confidence": True,
    "judge_partial": True,
    "arbiter_escalated": True,
    "class_miss": False,
}


#: The test id the synthetic toggles name: it runs a toggle condition in both states.
TOGGLE_BOTH_STATES_TEST = (
    "packages/engine/tests/test_conditions.py::test_a_toggle_condition_reads_the_policys_toggle_state"
)


def toggle(
    toggle_id: str,
    *,
    nodes: tuple[str, ...] = ("extract",),
    state: str = "experimental",
    expires: date = date(2027, 1, 31),
    test: str = TOGGLE_BOTH_STATES_TEST,
) -> Toggle:
    return Toggle.model_validate(
        {
            "id": toggle_id,
            "owner": "ABC",
            "introduced": "2026-12-01",
            "expires": expires.isoformat(),
            "state": state,
            "nodes": list(nodes),
            "test": test,
            "description": "a test toggle",
        },
        strict=False,
    )


def registry(*toggles: Toggle, max_experimental: int = 6, max_per_node: int = 3) -> ToggleRegistry:
    return ToggleRegistry.model_validate(
        {
            "schema": "mailroom.policy-toggles/v1",
            "max_experimental": max_experimental,
            "max_per_node": max_per_node,
            "toggles": toggles,
        },
        strict=False,
    )


def context(*toggles: Toggle) -> CompileContext:
    return CompileContext(threshold_ids=THRESHOLD_IDS, toggles=registry(*toggles), causes=dict(CAUSES))


def runnable_policy() -> dict[str, Any]:
    """A small runnable policy that uses every part of the schema (a fresh copy each call)."""
    return copy.deepcopy(_RUNNABLE)


_RUNNABLE: dict[str, Any] = {
    "schema": "mailroom.policy/v1",
    "name": "sample",
    "lineage": "sample",
    "status": "runnable",
    "description": "a synthetic policy for tests",
    "review_node": "review",
    "nodes": ["sort", "extract", "judge", "review", "archive"],
    "entry": {
        "to": ["sort", "review"],
        "rules": [
            {"when": {"field": "decision", "op": "not_null"}, "to": "review", "cause": "arbiter_escalated"}
        ],
        "default": {"to": "sort"},
    },
    "routes": {
        "sort": {
            "to": ["extract", "review"],
            "rules": [
                {
                    "when": {"field": "confidence", "op": ">=", "threshold": "fitted.route.archive_cutoff"},
                    "to": "extract",
                }
            ],
            "default": {"to": "review", "cause": "sorter_low_confidence"},
        },
        "extract": {
            "to": ["extract", "judge", "review"],
            "rules": [
                {
                    "when": {
                        "all": [
                            {"field": "failure", "op": "==", "value": "transient"},
                            {"field": "attempt", "op": "<", "threshold": "policy.retry.extract"},
                        ]
                    },
                    "to": "extract",
                },
                {
                    "when": {"field": "refused", "op": "==", "value": True},
                    "to": "review",
                    "cause": "arbiter_escalated",
                },
            ],
            "default": {"to": "judge"},
        },
        "judge": {
            "to": ["archive", "review"],
            "rules": [{"when": {"field": "verdict", "op": "in", "values": ["complete"]}, "to": "archive"}],
            "default": {"to": "review", "cause": "judge_partial"},
        },
        "review": {
            "to": ["extract", "archive", "END"],
            "rules": [
                {"when": {"field": "decision", "op": "==", "value": "re_extract"}, "to": "extract"},
                {"when": {"field": "decision", "op": "==", "value": "fail"}, "to": "END"},
            ],
            "default": {"to": "archive"},
        },
    },
    "edges": {"archive": "END"},
    "budgets": {"extract.retries": "policy.retry.extract", "document.calls": "policy.governor.calls"},
    "toggles": {},
}


def workspace_policy() -> dict[str, Any]:
    """The sample policy with its synthetic threshold ids swapped for ids the committed registry
    holds, so it compiles against ``CompileContext.from_workspace``."""
    text = json.dumps(runnable_policy())
    for synthetic in ("policy.retry.extract", "policy.governor.calls"):
        text = text.replace(synthetic, "policy.judge_band_class_pool")
    data: dict[str, Any] = json.loads(text)
    return data


def write_policy(directory: Path, data: dict[str, Any], *, fmt: str = "yaml") -> Path:
    """Write ``data`` as ``<name>.<fmt>`` under ``directory`` and return the path."""
    path = directory / f"{data.get('name', 'unnamed')}.{fmt}"
    text = json.dumps(data, indent=1) if fmt == "json" else yaml.safe_dump(data, sort_keys=False)
    path.write_text(text, encoding="utf-8")
    return path
