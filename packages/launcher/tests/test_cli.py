"""The ``mailroom`` command end to end: every invocation is resolved and gated before it runs."""

from __future__ import annotations

import copy
import errno
import json
import types
from pathlib import Path
from typing import Any

import pytest

from launcher_testkit import committed_registry_data, write_registry
from mailroom_launcher import cli
from mailroom_launcher.envelope import ENVELOPE_SCHEMA, EXIT_FAILED, EXIT_GATE, EXIT_OK, EXIT_PIPE, EXIT_USAGE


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
    err = capsys.readouterr().err
    assert "'record verify' has no registry entry" in err
    assert str(tmp_path) not in err and "run-1" not in err  # our own tokens only, never argv values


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


@pytest.fixture
def pruned(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    """Replace the record's prune with a recorder, so a test sees whether it ran."""
    import mailroom_record.cli as record_cli

    calls: list[object] = []
    monkeypatch.setattr(record_cli, "_Store", lambda root: types.SimpleNamespace(log=None))
    monkeypatch.setattr(record_cli, "require_run", lambda log, run_id: run_id)
    monkeypatch.setattr(record_cli, "prune_run", lambda *a, **k: calls.append((a, k)))
    return calls


@pytest.mark.parametrize("token", ["-h", "--help"])
def test_regression_a_help_token_as_an_option_value_cannot_skip_the_gate(
    token: str, agent: None, pruned: list[object], capsys: pytest.CaptureFixture[str]
) -> None:
    # Before the fix, any -h or --help skipped the gate and click read it as --root's value.
    cli.main(["record", "prune", "run-1", "--root", token])
    capsys.readouterr()
    assert pruned == []


def test_regression_a_lowering_flag_as_an_option_value_does_not_lower_the_gate(
    agent: None, capsys: pytest.CaptureFixture[str]
) -> None:
    # Click reads `--check` here as --snapshot-id's value: the import would run for real.
    argv = ["labels", "import-hub", "--out", "snap", "--snapshot-id", "--check", "--json"]
    assert cli.main(argv) == EXIT_GATE
    assert _envelope(capsys.readouterr().out)["effect"] == "write-config"


def test_a_live_group_with_no_registry_entries_never_runs(
    tmp_path: Path, use_registry: Any, agent: None, pruned: list[object], capsys: pytest.CaptureFixture[str]
) -> None:
    data = copy.deepcopy(committed_registry_data())
    commands = data["commands"]
    assert isinstance(commands, list)
    commands[:] = [c for c in commands if not c["name"].startswith("record ")]
    use_registry(write_registry(tmp_path, data))
    assert cli.main(["record", "prune", "run-1", "--root", "store"]) == EXIT_FAILED
    assert pruned == []
    assert "'record prune' has no registry entry" in capsys.readouterr().err


def test_end_of_input_at_the_confirmation_prompt_is_a_refusal(
    person: None, monkeypatch: pytest.MonkeyPatch, pruned: list[object], capsys: pytest.CaptureFixture[str]
) -> None:
    def closed(_prompt: str) -> str:
        raise EOFError

    monkeypatch.setattr("builtins.input", closed)
    assert cli.main(["record", "prune", "run-1"]) == EXIT_GATE
    assert pruned == []
    assert "did not match" in capsys.readouterr().err


@pytest.mark.parametrize("mounted", [False, True], ids=["launcher", "mounted-record"])
def test_a_reader_that_goes_away_exits_141(
    mounted: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Regression (#131 review): a mounted package's broad error handler turned the closed pipe
    # into "error" and exit 1; the record's own pipe handler must see it as a broken pipe.
    class Closed:
        def write(self, _text: str) -> int:
            raise BrokenPipeError(errno.EPIPE, "Broken pipe")

        def flush(self) -> None:
            raise BrokenPipeError(errno.EPIPE, "Broken pipe")

        def isatty(self) -> bool:
            return False

    argv = ["record", "reindex", "--root", str(tmp_path)] if mounted else ["commands", "list"]
    monkeypatch.setattr("sys.stdout", Closed())
    assert cli.main(argv) == EXIT_PIPE


@pytest.mark.parametrize(
    ("change", "message"),
    [
        pytest.param(
            "planned", "record verify: registered as planned but already exists", id="planned-but-live"
        ),
        pytest.param(None, "cli-reference.md: out of date", id="stale-reference"),
    ],
)
def test_check_fails_on_a_planned_entry_that_exists_and_on_a_stale_reference(
    change: str | None, message: str, tmp_path: Path, use_registry: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    data = copy.deepcopy(committed_registry_data())
    commands = data["commands"]
    assert isinstance(commands, list)
    if change:
        for command in commands:
            if command["name"] == "record verify":
                command["status"] = change
    use_registry(write_registry(tmp_path, data))
    reference = tmp_path / "packages" / "launcher" / "docs" / "cli-reference.md"
    reference.parent.mkdir(parents=True)
    assert cli.main(["commands", "reference", "--out", str(reference)]) == EXIT_OK
    if not change:
        reference.write_text(reference.read_text(encoding="utf-8") + "stale\n", encoding="utf-8")
    capsys.readouterr()
    assert cli.main(["commands", "check"]) == EXIT_FAILED
    out = capsys.readouterr().out
    assert message in out
    assert ("out of date" in out) is (change is None)


def test_regression_reference_never_overwrites_a_file_it_did_not_generate(
    tmp_path: Path, use_registry: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    # Regression (#131 review): --out could name the registry, replacing the effect policy.
    registry = write_registry(tmp_path, committed_registry_data())
    use_registry(registry)
    before = registry.read_bytes()
    other = tmp_path / "notes.md"
    other.write_text("hand-written\n", encoding="utf-8")
    for target in (registry, other):
        assert cli.main(["commands", "reference", "--out", str(target)]) == EXIT_USAGE
    assert registry.read_bytes() == before
    assert other.read_text(encoding="utf-8") == "hand-written\n"
    assert "not a generated command reference" in capsys.readouterr().err


def test_regression_a_json_refusal_to_a_closed_reader_exits_141(
    agent: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Regression (#131 review): refusals printed outside the pipe guard escaped main.
    class Closed:
        def write(self, _text: str) -> int:
            raise BrokenPipeError(errno.EPIPE, "Broken pipe")

        def flush(self) -> None:
            raise BrokenPipeError(errno.EPIPE, "Broken pipe")

    monkeypatch.setattr("sys.stdout", Closed())
    assert cli.main(["record", "prune", "run-1", "--json"]) == EXIT_PIPE
