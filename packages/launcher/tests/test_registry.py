"""The command registry: the committed file loads, bad entries are refused, invocations resolve."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest

from launcher_testkit import committed_registry_data, write_registry
from mailroom_common.errors import ConfigError
from mailroom_launcher.registry import EFFECTS, effective_effect, load_registry, resolve
from mailroom_launcher.surface import render_reference


def test_the_committed_registry_loads_and_every_effect_is_from_the_closed_list() -> None:
    registry = load_registry()
    assert registry.commands
    for entry in registry.commands:
        assert entry.effect in EFFECTS
        assert all(v.effect in EFFECTS for v in entry.variants)


def _with(change: Any) -> dict[str, Any]:
    data = copy.deepcopy(committed_registry_data())
    change(data["commands"])
    return data


def _entry(**fields: Any) -> dict[str, Any]:
    base = {
        "name": "x y",
        "owner": "launcher",
        "purpose": "p",
        "effect": "read",
        "output": "o",
        "status": "planned",
    }
    return {**base, **fields}


@pytest.mark.parametrize(
    ("change", "message"),
    [
        pytest.param(
            lambda c: c.append(_entry(effect="delete")), "effect", id="effect-outside-the-closed-list"
        ),
        pytest.param(lambda c: c.append(dict(c[0])), "registered twice", id="duplicate-name"),
        pytest.param(
            lambda c: c.append(_entry(effect="destructive", gateway_tool="t")),
            "cannot be a gateway tool",
            id="gateway-tool-on-a-person-only-effect",
        ),
        pytest.param(
            lambda c: c.append(
                _entry(variants=[{"flag": "--go", "effect": "write-config"}], gateway_tool="t")
            ),
            "cannot be a gateway tool",
            id="gateway-tool-whose-variant-is-person-only",
        ),
        pytest.param(
            lambda c: c.extend([_entry(name="x y", gateway_tool="t"), _entry(name="x z", gateway_tool="t")]),
            "named twice",
            id="duplicate-gateway-tool",
        ),
        pytest.param(
            lambda c: c.append(_entry(variants=[{"flag": "--a", "effect": "read"}] * 2)),
            "variant flag twice",
            id="duplicate-variant-flag",
        ),
        pytest.param(
            lambda c: c.append(_entry(name="record")), "both a command and a group", id="group-and-leaf"
        ),
        pytest.param(
            lambda c: c.append(_entry(variants=[{"flag": "check", "effect": "read"}])),
            "long option",
            id="bad-flag",
        ),
        pytest.param(lambda c: c.append(_entry(name="x  y")), "single spaces", id="double-space-name"),
        pytest.param(lambda c: c.append(_entry(purpose=" ")), "blank", id="blank-purpose"),
        pytest.param(lambda c: c[0].pop("effect"), "effect", id="missing-effect"),
    ],
)
def test_an_inconsistent_registry_is_refused_naming_the_problem(
    tmp_path: Path, change: Any, message: str
) -> None:
    path = write_registry(tmp_path, _with(change))
    with pytest.raises(ConfigError, match=message):
        load_registry(path)


def test_resolve_takes_the_longest_registered_name_before_the_first_option() -> None:
    registry = load_registry()
    found = resolve(["record", "trace", "run", "r1", "--json"], registry)
    assert found is not None
    assert found.entry.name == "record trace run"
    assert found.rest == ("r1", "--json")
    # Words after an option are arguments, never part of the command's name.
    assert resolve(["record", "--root", "x", "prune", "r1"], registry) is None
    assert resolve(["nothing", "here"], registry) is None


@pytest.mark.parametrize(
    ("argv", "parsed", "effect"),
    [
        (["dojo", "fit", "--rows", "r"], frozenset(), "write-config"),
        (["dojo", "fit", "--rows", "r", "--check"], frozenset({"--check"}), "read"),
        # Fail closed: a lowering flag the parser did not read as given (another option's value,
        # or unreadable input) never lowers the class.
        (["dojo", "fit", "--rows", "--check"], frozenset(), "write-config"),
        (["dojo", "fit", "--rows", "r", "--check"], None, "write-config"),
        # A raising flag counts as a raw token even when the parser could not read the input.
        (["dojo", "intake-classifier", "diagnose", "--out=report.json"], None, "write-local"),
        (["dojo", "intake-classifier", "diagnose"], frozenset(), "read"),
    ],
    ids=["base", "lowered", "lowering-flag-as-value", "unreadable", "raising-raw", "no-flag"],
)
def test_a_variant_flag_sets_the_effect_of_that_invocation(
    argv: list[str], parsed: frozenset[str] | None, effect: str
) -> None:
    found = resolve(argv, load_registry())
    assert found is not None
    assert effective_effect(found.entry, found.rest, parsed) == effect


def test_with_two_variant_flags_the_most_consequential_effect_wins(tmp_path: Path) -> None:
    entry = _entry(
        name="x y",
        variants=[{"flag": "--dry", "effect": "read"}, {"flag": "--push", "effect": "hosted-write"}],
    )
    registry = load_registry(write_registry(tmp_path, _with(lambda c: c.append(entry))))
    found = resolve(["x", "y", "--dry", "--push"], registry)
    assert found is not None
    assert effective_effect(found.entry, found.rest, frozenset({"--dry", "--push"})) == "hosted-write"


def test_regression_a_purpose_with_a_pipe_or_newline_keeps_its_table_row() -> None:
    # Regression (#131 review): a "|" or newline in a purpose split the reference's table row.
    registry = load_registry()
    entry = registry.commands[0].model_copy(update={"purpose": "a | b\nc"})
    text = render_reference(registry.model_copy(update={"commands": (entry, *registry.commands[1:])}))
    row = next(line for line in text.splitlines() if line.startswith(f"| `mailroom {entry.name}`"))
    assert row.endswith("| a \\| b c |")
