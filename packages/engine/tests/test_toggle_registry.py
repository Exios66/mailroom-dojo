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

from engine_testkit import POLICIES, WORKSPACE_ROOT, registry, runnable_policy, toggle, write_policy
from mailroom_common.clock import ManualClock, SystemClock
from mailroom_common.errors import ConfigError
from mailroom_engine.policy import ToggleRegistry, check_registry, load_policy, load_toggles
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


def named_test_problems(reg: ToggleRegistry, root: Path) -> list[str]:
    """G5: each toggle's test id names a file under ``root`` that defines that test function."""
    problems: list[str] = []
    for entry in reg.toggles:
        file, _, name = entry.test.partition("::")
        path = root / file
        if not path.is_file():
            problems.append(f"{entry.id}: {file} does not exist")
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = {
            node.name for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        if name not in names:
            problems.append(f"{entry.id}: {file} defines no {name}")
    return problems


def caps_adr_problems(reg: ToggleRegistry, root: Path) -> list[str]:
    """G7: a cap above the plan's start names an ADR under ``root/docs/adr/`` that states both caps."""
    if reg.caps_adr is None:
        raised = [key for key, start in RATCHET_START.items() if getattr(reg, key) > start]
        return [f"{', '.join(raised)} above the plan's start with no caps_adr"] if raised else []
    number = reg.caps_adr.split("-")[1]
    matches = sorted((root / "docs" / "adr").glob(f"{number}-*.md"))
    if not matches:
        return [f"{reg.caps_adr} has no file under docs/adr/"]
    text = matches[0].read_text(encoding="utf-8")
    wanted = (f"max_experimental: {reg.max_experimental}", f"max_per_node: {reg.max_per_node}")
    return [f"{reg.caps_adr} does not state {line!r}" for line in wanted if line not in text]


def policy_agreement_problems(reg: ToggleRegistry, policies: Path) -> list[str]:
    """Every toggle a policy under ``policies`` sets is registered, and every live registered
    toggle is set by at least one of them, so no switch is dead."""
    used: set[str] = set()
    for path in sorted(policies.glob("*.yaml")):
        if path.stem != "toggles":
            used.update(load_policy(path).toggles)
    declared = {entry.id for entry in reg.toggles}
    live = {entry.id for entry in reg.toggles if entry.state == "experimental"}
    return [f"{toggle_id}: set by a policy, not registered" for toggle_id in sorted(used - declared)] + [
        f"{toggle_id}: registered and live, set by no policy" for toggle_id in sorted(live - used)
    ]


def test_named_test_problems_finds_a_missing_file_and_a_missing_function(tmp_path: Path) -> None:
    (tmp_path / "t").mkdir()
    (tmp_path / "t" / "test_x.py").write_text("def test_both_states():\n    pass\n", encoding="utf-8")
    good = toggle("fast", test="t/test_x.py::test_both_states")
    assert named_test_problems(registry(good), tmp_path) == []
    missing_function = toggle("slow", test="t/test_x.py::test_gone")
    missing_file = toggle("odd", test="t/test_y.py::test_both_states")
    assert named_test_problems(registry(good, missing_function, missing_file), tmp_path) == [
        "slow: t/test_x.py defines no test_gone",
        "odd: t/test_y.py does not exist",
    ]


def test_caps_adr_problems_needs_an_adr_that_states_both_caps(tmp_path: Path) -> None:
    assert caps_adr_problems(registry(), tmp_path) == []
    raised = registry(max_experimental=RATCHET_START["max_experimental"] + 2)
    assert caps_adr_problems(raised, tmp_path) == ["max_experimental above the plan's start with no caps_adr"]
    named = raised.model_copy(update={"caps_adr": "ADR-0099"})
    assert caps_adr_problems(named, tmp_path) == ["ADR-0099 has no file under docs/adr/"]
    (tmp_path / "docs" / "adr").mkdir(parents=True)
    adr = tmp_path / "docs" / "adr" / "0099-toggle-caps.md"
    adr.write_text("max_experimental: 8\n", encoding="utf-8")
    assert caps_adr_problems(named, tmp_path) == ["ADR-0099 does not state 'max_per_node: 3'"]
    adr.write_text("max_experimental: 8\nmax_per_node: 3\n", encoding="utf-8")
    assert caps_adr_problems(named, tmp_path) == []


def test_policy_agreement_problems_finds_unregistered_and_dead_toggles(tmp_path: Path) -> None:
    data = runnable_policy()
    data["toggles"] = {"fast": True}
    data["routes"]["extract"]["rules"][1]["when"] = {"toggle": "fast"}
    write_policy(tmp_path, data)
    assert policy_agreement_problems(registry(toggle("fast")), tmp_path) == []
    assert policy_agreement_problems(registry(toggle("idle")), tmp_path) == [
        "fast: set by a policy, not registered",
        "idle: registered and live, set by no policy",
    ]
    assert (
        policy_agreement_problems(registry(toggle("fast"), toggle("old", state="promoted")), tmp_path) == []
    )


def test_every_named_test_exists() -> None:
    """G5 on the committed registry (the same check, exercised above on a synthetic one)."""
    assert named_test_problems(load_toggles(REGISTRY_FILE), WORKSPACE_ROOT) == []


def test_a_raised_cap_names_an_adr_that_states_it() -> None:
    """G7 on the committed registry (the same check, exercised above on a synthetic one)."""
    assert caps_adr_problems(load_toggles(REGISTRY_FILE), WORKSPACE_ROOT) == []


def test_the_registry_and_the_committed_policies_agree_both_ways() -> None:
    """The committed registry and policies (the same check, exercised above on synthetic ones)."""
    assert policy_agreement_problems(load_toggles(REGISTRY_FILE), POLICIES) == []
