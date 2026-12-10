"""The ``mailroom`` command end to end: every invocation is resolved and gated before it runs."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from launcher_testkit import committed_registry_data, write_registry
from mailroom_launcher import cli
from mailroom_launcher.envelope import ENVELOPE_SCHEMA, EXIT_FAILED, EXIT_GATE, EXIT_OK, EXIT_USAGE


@pytest.fixture
def agent(monkeypatch: pytest.MonkeyPatch) -> None:
    """The caller has no terminal, as an agent or a script."""
    monkeypatch.setattr(cli, "is_interactive", lambda: False)


@pytest.fixture
def person(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "is_interactive", lambda: True)


def _envelope(out: str) -> dict[str, Any]:
    lines = [line for line in out.splitlines() if line.strip()]
    assert len(lines) == 1, out
    data: dict[str, Any] = json.loads(lines[0])
    assert data["schema"] == ENVELOPE_SCHEMA
    return data


def test_the_committed_registry_matches_the_live_surface_and_the_reference(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert cli.main(["commands", "check", "--json"]) == EXIT_OK
    data = _envelope(capsys.readouterr().out)
    assert data["ok"] is True and data["errors"] == []


def test_check_names_a_built_entry_with_no_command_and_a_command_with_no_entry(
    tmp_path: Path, use_registry: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    data = copy.deepcopy(committed_registry_data())
    commands = data["commands"]
    assert isinstance(commands, list)
    commands[:] = [c for c in commands if c["name"] != "record verify"]
    commands.append({**commands[0], "name": "commands ghost"})
    use_registry(write_registry(tmp_path, data))
    assert cli.main(["commands", "check"]) == EXIT_FAILED
    out = capsys.readouterr().out
    assert "record verify: exists but is not registered" in out
    assert "commands ghost: registered as built but does not exist" in out


def test_an_agent_is_refused_a_destructive_mounted_command_with_exit_3(
    agent: None, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["record", "prune", "run-1", "--json"]) == EXIT_GATE
    data = _envelope(capsys.readouterr().out)
    assert data["ok"] is False
    assert data["effect"] == "destructive"
    assert data["errors"][0]["kind"] == "gate"


def test_an_agent_is_refused_a_write_config_command_but_may_run_its_check_variant(
    agent: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["dojo", "fit", "--rows", "r.jsonl"]) == EXIT_GATE
    capsys.readouterr()
    # With --check the same command is read-only: it passes the gate and the Dojo runs (and
    # reports on the absent rows file itself, with its own exit code).
    assert cli.main(["dojo", "fit", "--check", "--rows", str(tmp_path / "absent.jsonl")]) != EXIT_GATE
    assert "refused" not in capsys.readouterr().err


def test_regression_an_option_before_the_command_name_cannot_skip_the_gate(
    agent: None, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["record", "--root", "store", "prune", "run-1"]) == EXIT_USAGE
    assert "name the command before its options" in capsys.readouterr().err


def test_a_command_the_registry_does_not_list_never_runs(
    tmp_path: Path, use_registry: Any, agent: None, capsys: pytest.CaptureFixture[str]
) -> None:
    data = copy.deepcopy(committed_registry_data())
    commands = data["commands"]
    assert isinstance(commands, list)
    commands[:] = [c for c in commands if c["name"] != "record verify"]
    use_registry(write_registry(tmp_path, data))
    assert cli.main(["record", "verify", "run-1", "--root", str(tmp_path)]) == EXIT_FAILED
    assert "has no registry entry" in capsys.readouterr().err


def test_a_planned_command_is_a_usage_error(agent: None, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["run", "start", "spec.yaml"]) == EXIT_USAGE
    assert "planned" in capsys.readouterr().err


def test_a_person_must_type_the_target_of_a_destructive_command(
    person: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("builtins.input", lambda _prompt: "another-run")
    assert cli.main(["record", "prune", "run-1"]) == EXIT_GATE
    assert "did not match" in capsys.readouterr().err


def test_regression_the_target_is_the_parsed_argument_not_an_option_value(
    person: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    prompts: list[str] = []

    def answer(prompt: str) -> str:
        prompts.append(prompt)
        return "nope"

    monkeypatch.setattr("builtins.input", answer)
    assert cli.main(["record", "prune", "--root", "store", "run-1"]) == EXIT_GATE
    assert prompts and "(run-1)" in prompts[0]


def test_show_and_list_return_the_registered_entry(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["commands", "show", "dojo", "fit", "--json"]) == EXIT_OK
    data = _envelope(capsys.readouterr().out)
    assert data["data"]["effect"] == "write-config"
    assert data["data"]["variants"] == [{"flag": "--check", "effect": "read"}]
    assert cli.main(["commands", "list", "--group", "dojo", "--json"]) == EXIT_OK
    names = [row["name"] for row in _envelope(capsys.readouterr().out)["data"]]
    assert names and all(name.startswith("dojo ") for name in names)


def test_the_reference_is_written_and_then_current(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "reference.md"
    assert cli.main(["commands", "reference", "--out", str(out), "--check"]) == EXIT_FAILED
    assert not out.exists()
    assert cli.main(["commands", "reference", "--out", str(out)]) == EXIT_OK
    assert cli.main(["commands", "reference", "--out", str(out), "--check"]) == EXIT_OK
    assert "`mailroom record prune` | `destructive`" in out.read_text(encoding="utf-8")
