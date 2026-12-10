"""The person-only gate: agents are refused the consequential effects; people meet each command's own gate."""

from __future__ import annotations

import pytest

from mailroom_launcher.gate import NONINTERACTIVE_ENV, check_gate, is_interactive
from mailroom_launcher.registry import EFFECTS, GATED_EFFECTS


def _never_asked(prompt: str) -> str:
    raise AssertionError(f"no prompt expected, got {prompt!r}")


@pytest.mark.parametrize("effect", EFFECTS)
def test_without_a_terminal_exactly_the_person_only_effects_are_refused(effect: str) -> None:
    refusal = check_gate("x", effect, "t", interactive=False, ask=_never_asked)
    if effect in {"spend", "write-config", "hosted-write", "destructive"}:
        assert refusal is not None
        assert (refusal.row.kind, refusal.row.reason, refusal.row.gate) == ("gate", "person_only", effect)
    else:
        assert refusal is None


def test_the_gated_set_is_the_four_person_only_effects() -> None:
    assert frozenset({"spend", "write-config", "hosted-write", "destructive"}) == GATED_EFFECTS


def test_a_destructive_command_runs_only_when_the_person_types_its_target_back() -> None:
    assert check_gate("record prune", "destructive", "run-1", interactive=True, ask=lambda _: "run-1") is None
    refused = check_gate("record prune", "destructive", "run-1", interactive=True, ask=lambda _: "run-2")
    assert refused is not None and refused.row.reason == "not_confirmed"
    no_target = check_gate("record prune", "destructive", None, interactive=True, ask=_never_asked)
    assert no_target is not None and no_target.row.reason == "no_target"


@pytest.mark.parametrize("effect", ["spend", "hosted-write"])
def test_spend_and_hosted_writes_stay_refused_until_their_gates_are_built(effect: str) -> None:
    refusal = check_gate("x", effect, "t", interactive=True, ask=_never_asked)
    assert refusal is not None and refusal.row.reason == "gate_not_built"


def test_a_person_may_run_a_write_config_command() -> None:
    assert check_gate("dojo fit", "write-config", None, interactive=True, ask=_never_asked) is None


class _Terminal:
    def isatty(self) -> bool:
        return True


def test_the_environment_variable_declares_a_caller_at_a_terminal_non_interactive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("sys.stdin", _Terminal())
    monkeypatch.delenv(NONINTERACTIVE_ENV, raising=False)
    assert is_interactive() is True
    monkeypatch.setenv(NONINTERACTIVE_ENV, "1")
    assert is_interactive() is False
