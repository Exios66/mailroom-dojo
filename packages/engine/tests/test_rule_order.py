"""Rule order is explicit and first match wins (ADR-0013; engine plan risk "order-dependent stacks").

The two documented orders: on ``arbiter`` HF-034's parking rule comes before HF-014's archive
rule (finding F13), and on ``judge_verify`` HF-055's archive-minimum rule comes before HF-011's
partial-verdict rule. Each is checked with a synthetic runnable policy of the same shape: the
documented order gives the documented route, the reverse order a different one, so a policy
that swapped them would be caught. Also: the router reads the policy's own toggle states, the
default applies when no rule matches, and the router refuses a skeleton and a node with no conditional route.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from engine_testkit import POLICIES, WORKSPACE_ROOT, context, runnable_policy, toggle, write_policy
from mailroom_common.errors import ConfigError
from mailroom_engine.policy import START, CompileContext, compile_policy, decide, load_policy
from mailroom_engine.policy.conditions import HANDOFF_FIELDS, EvaluationError

#: HF-034 (park a caveated acceptance for a class that sets it) and HF-014 (archive a caveated
#: acceptance with enough confidence), as rules on the arbiter's route.
HF_034 = {
    "when": {
        "all": [
            {"field": "decision", "op": "==", "value": "accept_with_caveats"},
            {"field": "doc_class", "op": "in", "values": ["merger"]},
        ]
    },
    "to": "review",
    "cause": "arbiter_escalated",
}
HF_014 = {
    "when": {
        "all": [
            {"field": "decision", "op": "==", "value": "accept_with_caveats"},
            {"field": "confidence", "op": ">=", "threshold": "fitted.route.archive_cutoff"},
        ]
    },
    "to": "archive",
}
#: HF-055 (archive at or above the judge archive minimum) and HF-011 (a partial verdict goes on).
HF_055 = {"when": {"field": "score", "op": ">=", "threshold": "fitted.route.archive_cutoff"}, "to": "archive"}
HF_011 = {
    "when": {"field": "verdict", "op": "==", "value": "partial"},
    "to": "review",
    "cause": "judge_partial",
}


def _policy_with(rules: list[dict[str, Any]]) -> dict[str, Any]:
    data = runnable_policy()
    data["routes"]["judge"] = {
        "to": ["archive", "review"],
        "rules": rules,
        "default": {"to": "review", "cause": "judge_partial"},
    }
    return data


def _route(tmp_path: Path, rules: list[dict[str, Any]], **fields: Any) -> str:
    compiled = compile_policy(load_policy(write_policy(tmp_path, _policy_with(rules))), context())
    handoff: dict[str, Any] = dict.fromkeys(HANDOFF_FIELDS)
    handoff.update(attempt=0, refused=False, **fields)
    return decide(compiled, "judge", handoff, lambda _id: 0.8).target


@pytest.mark.parametrize(
    ("documented", "fields", "documented_target"),
    [
        (
            [HF_034, HF_014],
            {"decision": "accept_with_caveats", "doc_class": "merger", "confidence": 0.9},
            "review",
        ),
        ([HF_055, HF_011], {"verdict": "partial", "score": 0.9}, "archive"),
    ],
    ids=["hf034-before-hf014", "hf055-before-hf011"],
)
def test_the_documented_order_wins_and_the_reverse_routes_differently(
    tmp_path: Path, documented: list[dict[str, Any]], fields: dict[str, Any], documented_target: str
) -> None:
    assert _route(tmp_path, documented, **fields) == documented_target
    assert _route(tmp_path, list(reversed(documented)), **fields) != documented_target


@pytest.mark.parametrize(("state", "target"), [(True, "archive"), (False, "review")], ids=["on", "off"])
def test_decide_routes_by_the_policys_own_toggle_state(tmp_path: Path, state: bool, target: str) -> None:
    """G5: ``decide`` reads the state the policy sets for a toggle, so on and off route apart."""
    data = _policy_with([{"when": {"toggle": "fast_archive"}, "to": "archive"}])
    data["toggles"] = {"fast_archive": state}
    registered = context(toggle("fast_archive", nodes=("judge",)))
    compiled = compile_policy(load_policy(write_policy(tmp_path, data)), registered)
    handoff: dict[str, Any] = dict.fromkeys(HANDOFF_FIELDS)
    handoff.update(attempt=0, refused=False)
    assert decide(compiled, "judge", handoff, lambda _id: 0.8).target == target


def test_the_default_applies_when_no_rule_matches_and_names_its_cause(tmp_path: Path) -> None:
    compiled = compile_policy(load_policy(write_policy(tmp_path, runnable_policy())), context())
    handoff: dict[str, Any] = dict.fromkeys(HANDOFF_FIELDS)
    handoff.update(attempt=0, refused=False, verdict="partial")
    decision = decide(compiled, "judge", handoff, lambda _id: 0.8)
    assert (decision.target, decision.cause, decision.rule) == ("review", "judge_partial", None)
    entry = decide(compiled, START, handoff, lambda _id: 0.8)
    assert (entry.target, entry.rule) == ("sort", None)


def test_decide_refuses_a_handoff_missing_a_field_any_rule_of_the_policy_reads(tmp_path: Path) -> None:
    """Regression (E2 review): the judge's rules read only ``verdict``, but the policy's other
    routes read ``decision``; a handoff without it is a defect, refused before any rule runs."""
    compiled = compile_policy(load_policy(write_policy(tmp_path, runnable_policy())), context())
    handoff: dict[str, Any] = dict.fromkeys(HANDOFF_FIELDS)
    handoff.update(attempt=0, refused=False, verdict="complete")
    assert decide(compiled, "judge", handoff, lambda _id: 0.8).target == "archive"
    del handoff["decision"]
    with pytest.raises(EvaluationError, match="lacks a field"):
        decide(compiled, "judge", handoff, lambda _id: 0.8)


def test_the_router_refuses_a_skeleton_and_a_plain_edge(tmp_path: Path) -> None:
    compiled = compile_policy(load_policy(write_policy(tmp_path, runnable_policy())), context())
    with pytest.raises(ConfigError, match="no conditional route"):
        decide(compiled, "archive", {}, lambda _id: 0.0)
    legacy = compile_policy(
        load_policy(POLICIES / "legacy.yaml"), CompileContext.from_workspace(WORKSPACE_ROOT)
    )
    with pytest.raises(ConfigError, match="skeleton"):
        decide(legacy, "classify", {}, lambda _id: 0.0)
