"""The toggle registry: every switch has an owner, a test and an expiry (G5), promotion deletes
the key (G6), and live experiments are capped (G7). ADR-0014; engine plan, section 2.

Guards: an experimental toggle past its expiry fails on an injected clock and an expired
promoted one does not; the experimental and per-node caps hold; raising a cap above the plan's
start needs an ADR; the committed registry holds today, its named tests exist, its ADR (if any)
states the caps, and it agrees both ways with the committed policies.
"""

from __future__ import annotations

import ast
import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from engine_testkit import POLICIES, WORKSPACE_ROOT, registry, toggle
from mailroom_common.clock import ManualClock, SystemClock
from mailroom_common.errors import ConfigError
from mailroom_engine.policy import check_registry, load_policy, load_toggles
from mailroom_engine.policy.conditions import evaluate, parse_condition
from mailroom_engine.policy.toggles import RATCHET_START, Toggle

REGISTRY_FILE = POLICIES / "toggles.yaml"


def _on(day: date) -> ManualClock:
    return ManualClock(datetime(day.year, day.month, day.day, 12, tzinfo=UTC))


def test_a_toggle_runs_both_states() -> None:
    """The test id the testkit's toggles name: a toggle condition is false off and true on."""
    condition = parse_condition({"toggle": "fast"})
    assert [evaluate(condition, {}, lambda _id: 0.0, {"fast": state}) for state in (False, True)] == [
        False,
        True,
    ]


def test_an_experimental_toggle_fails_the_day_after_it_expires() -> None:
    """G5 on an injected clock: valid on the expiry date, refused the next day."""
    reg = registry(toggle("fast", expires=date(2027, 1, 31)))
    assert check_registry(reg, _on(date(2027, 1, 31))) == []
    assert check_registry(reg, _on(date(2027, 2, 1))) == [
        "G5: toggle fast expired on 2027-01-31: promote it or remove it"
    ]


def test_a_promoted_toggle_past_its_expiry_is_history_not_a_failure() -> None:
    reg = registry(toggle("fast", state="promoted", expires=date(2027, 1, 31)))
    assert check_registry(reg, _on(date(2028, 1, 1))) == []


@pytest.mark.parametrize(("count", "cap", "fails"), [(2, 2, False), (3, 2, True)], ids=["at-cap", "over-cap"])
def test_the_experimental_cap_holds(count: int, cap: int, fails: bool) -> None:
    toggles = [toggle(f"t{i}", nodes=(f"n{i}",)) for i in range(count)]
    problems = check_registry(registry(*toggles, max_experimental=cap), _on(date(2026, 12, 8)))
    assert problems == ([f"G7: {count} experimental toggles, above max_experimental {cap}"] if fails else [])


def test_the_per_node_cap_counts_only_live_toggles() -> None:
    live = [toggle(f"t{i}", nodes=("judge",)) for i in range(4)]
    problems = check_registry(registry(*live), _on(date(2026, 12, 8)))
    assert problems == [
        "G7: node judge is touched by 4 experimental toggles (t0, t1, t2, t3), above max_per_node 3"
    ]
    promoted = [
        toggle(f"t{i}", nodes=("judge",), state="promoted" if i == 0 else "experimental") for i in range(4)
    ]
    assert check_registry(registry(*promoted), _on(date(2026, 12, 8))) == []


def test_a_cap_above_the_plans_start_needs_an_adr() -> None:
    raised = registry(max_experimental=RATCHET_START["max_experimental"] + 1)
    assert check_registry(raised, _on(date(2026, 12, 8))) == [
        "G7: max_experimental above the plan's start {'max_experimental': 6, 'max_per_node': 3} "
        "needs caps_adr naming an owner-approved ADR"
    ]
    with_adr = raised.model_copy(update={"caps_adr": "ADR-0099"})
    assert check_registry(with_adr, _on(date(2026, 12, 8))) == []


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("owner", "someone", "initials"),
        ("expires", "2026-11-30", "expires after it is introduced"),
        ("test", "tests/test_x.py", "pytest id"),
        ("id", "Fast-Path", "snake_case"),
        ("nodes", ["a", "a"], "each node once"),
        ("state", "retired", "Input should be"),
    ],
    ids=["owner", "expiry-order", "test-id", "id", "nodes", "state"],
)
def test_an_incomplete_toggle_entry_is_refused(field: str, value: object, message: str) -> None:
    entry = toggle("fast").model_dump(mode="json")
    entry[field] = value
    with pytest.raises(ValidationError, match=message):
        Toggle.model_validate(entry, strict=False)


def test_duplicate_toggle_ids_are_refused(tmp_path: Path) -> None:
    entry = toggle("fast").model_dump(mode="json")
    path = tmp_path / "toggles.json"
    path.write_text(
        json.dumps(
            {
                "schema": "mailroom.policy-toggles/v1",
                "max_experimental": 6,
                "max_per_node": 3,
                "toggles": [entry, entry],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="toggle ids are unique"):
        load_toggles(path)


# --- the committed registry -----------------------------------------------------------------


def test_the_committed_registry_holds_today() -> None:
    """G5 and G7 on the build date: an expired experiment fails the build."""
    assert check_registry(load_toggles(REGISTRY_FILE), SystemClock()) == []


def test_every_named_test_exists() -> None:
    """G5: each toggle's test id names a file in the workspace that defines that test function."""
    for entry in load_toggles(REGISTRY_FILE).toggles:
        file, _, name = entry.test.partition("::")
        path = WORKSPACE_ROOT / file
        assert path.is_file(), f"{entry.id}: {file} does not exist"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
        assert name in names, f"{entry.id}: {file} defines no {name}"


def test_a_raised_cap_names_an_adr_that_states_it() -> None:
    reg = load_toggles(REGISTRY_FILE)
    if reg.caps_adr is None:
        assert reg.max_experimental <= RATCHET_START["max_experimental"]
        assert reg.max_per_node <= RATCHET_START["max_per_node"]
        return
    number = reg.caps_adr.split("-")[1]
    matches = sorted((WORKSPACE_ROOT / "docs" / "adr").glob(f"{number}-*.md"))
    assert matches, f"{reg.caps_adr} has no file under docs/adr/"
    text = matches[0].read_text(encoding="utf-8")
    assert f"max_experimental: {reg.max_experimental}" in text and f"max_per_node: {reg.max_per_node}" in text


def test_the_registry_and_the_committed_policies_agree_both_ways() -> None:
    """Every toggle a policy sets is registered (the compiler refuses it otherwise), and every live
    registered toggle is set by at least one committed policy, so no switch is dead."""
    registered = {entry.id for entry in load_toggles(REGISTRY_FILE).toggles if entry.state == "experimental"}
    used: set[str] = set()
    for path in sorted(POLICIES.glob("*.yaml")):
        if path.stem != "toggles":
            used.update(load_policy(path).toggles)
    assert used <= {entry.id for entry in load_toggles(REGISTRY_FILE).toggles}
    assert registered <= used
