"""The ``mailroom`` command: one entry point over every package (ADR-0025, decision 1).

It mounts each package's own command group (``mailroom record ...``, ``mailroom labels ...``,
``mailroom dojo ...``) and adds the launcher's own groups; today that is ``commands``, the
registry itself. Before anything runs, :func:`main` resolves the invocation to its registry
entry and applies the gate for its effect class, so a mounted command is gated the same way
as a launcher command::

    mailroom commands list [--group <group>] [--json]
    mailroom commands show <name ...> [--json]
    mailroom commands check [--json]
    mailroom commands reference [--out <path>] [--check] [--json]
    mailroom record ... | mailroom labels ... | mailroom dojo ...

Exit status (:mod:`mailroom_launcher.envelope`): 0 done, 1 a check or an operation failed,
2 a usage error, 3 refused by a gate (a person has to act), 141 the reader went away. A
mounted command keeps its package's own codes, which use the same table.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any

import typer
import typer.main

from mailroom_common.errors import ConfigError
from mailroom_dojo.cli import main as dojo_main
from mailroom_labels.cli import app as labels_app
from mailroom_record.cli import app as record_app

from .envelope import EXIT_FAILED, EXIT_GATE, EXIT_OK, EXIT_PIPE, EXIT_USAGE, Envelope, ErrorRow
from .gate import check_gate, is_interactive
from .registry import Registry, default_registry_path, effective_effect, load_registry, resolve
from .surface import compare, live_commands, render_reference

__all__ = ["app", "main"]

_REFERENCE_RELATIVE = Path("packages") / "launcher" / "docs" / "cli-reference.md"

app = typer.Typer(
    name="mailroom",
    add_completion=False,
    no_args_is_help=True,
    help="The Mailroom workspace: one command over the record, labels, Dojo and launcher.",
)
commands_app = typer.Typer(help="The command registry: list, show and check it.", no_args_is_help=True)
app.add_typer(commands_app, name="commands")
app.add_typer(record_app, name="record", help="The run record (mailroom-record).")
app.add_typer(labels_app, name="labels", help="Label snapshots (mailroom-labels).")


@app.command(
    "dojo",
    context_settings={"allow_extra_args": True, "ignore_unknown_options": True, "help_option_names": []},
    add_help_option=False,
    help="The Dojo's own command line (mailroom-dojo), mounted as it is.",
)
def dojo(ctx: typer.Context) -> None:
    """Hand the arguments to ``mailroom-dojo`` unchanged (its parser is argparse)."""
    raise typer.Exit(dojo_main(list(ctx.args)))


@lru_cache(maxsize=1)
def _registry() -> Registry:
    return load_registry()


def _repository_root() -> Path:
    # The registry is <root>/config/commands/registry.v1.yaml.
    return default_registry_path().resolve().parents[2]


AsJson = Annotated[bool, typer.Option("--json", help="Print one mailroom.cli/v1 envelope.")]


def _emit(envelope: Envelope, as_json: bool, text: str) -> None:
    typer.echo(envelope.to_json() if as_json else text)


@commands_app.command("list")
def commands_list(
    group: Annotated[str | None, typer.Option("--group", help="Only this group.")] = None,
    as_json: AsJson = False,
) -> None:
    """List the registered commands with their effect class and status."""
    registry = _registry()
    entries = [e for e in registry.commands if group is None or e.group == group]
    data = [{"name": e.name, "effect": e.effect, "status": e.status, "owner": e.owner} for e in entries]
    width = max((len(e.name) for e in entries), default=0)
    text = "\n".join(f"{e.name:<{width}}  {e.effect:<12}  {e.status}" for e in entries)
    _emit(Envelope("commands list", "read", True, data, read={"registry": registry.hash}), as_json, text)


@commands_app.command("show")
def commands_show(
    name: Annotated[list[str], typer.Argument(help="The command's words, e.g. `record verify`.")],
    as_json: AsJson = False,
) -> None:
    """Show one registered command: owner, effect, variants, output schema, gateway tool."""
    registry = _registry()
    wanted = " ".join(name)
    try:
        entry = registry.entry(wanted)
    except KeyError:
        row = ErrorRow(kind="usage", reason="unknown_command", message=f"no registered command {wanted!r}")
        _emit(Envelope("commands show", "read", False, errors=(row,)), as_json, f"error: {row.message}")
        raise typer.Exit(EXIT_FAILED) from None
    data = entry.model_dump(by_alias=True, mode="json")
    text = "\n".join(f"{key}: {value}" for key, value in data.items() if value not in (None, [], ()))
    _emit(Envelope("commands show", "read", True, data, read={"registry": registry.hash}), as_json, text)


@commands_app.command("check")
def commands_check(as_json: AsJson = False) -> None:
    """Compare the registry with the commands that exist and with the reference; exit 1 on any difference."""
    registry = _registry()
    problems = compare(registry, live_commands(app)).problems()
    reference = _repository_root() / _REFERENCE_RELATIVE
    if not reference.is_file() or reference.read_text(encoding="utf-8") != render_reference(registry):
        problems.append(f"{_REFERENCE_RELATIVE}: out of date (run `mailroom commands reference`)")
    rows = tuple(ErrorRow(kind="contract", reason="surface", message=p) for p in problems)
    text = "\n".join(problems) or f"ok: {len(registry.commands)} registered commands match the surface"
    envelope = Envelope(
        "commands check",
        "read",
        not problems,
        {"commands": len(registry.commands)},
        rows,
        {"registry": registry.hash},
    )
    _emit(envelope, as_json, text)
    if problems:
        raise typer.Exit(EXIT_FAILED)


@commands_app.command("reference")
def commands_reference(
    out: Annotated[
        Path | None, typer.Option("--out", help="Where to write it (default: the committed reference).")
    ] = None,
    check: Annotated[bool, typer.Option("--check", help="Compare only; write nothing.")] = False,
    as_json: AsJson = False,
) -> None:
    """Write the generated command reference, or with --check compare it and write nothing."""
    registry = _registry()
    target = out or _repository_root() / _REFERENCE_RELATIVE
    text = render_reference(registry)
    current = target.is_file() and target.read_text(encoding="utf-8") == text
    effect = "read" if check else "write-local"
    if check:
        message = "current" if current else "out of date"
        row = () if current else (ErrorRow(kind="contract", reason="stale_reference", message=message),)
        _emit(Envelope("commands reference", effect, current, {"current": current}, row), as_json, message)
        if not current:
            raise typer.Exit(EXIT_FAILED)
        return
    if not current:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    data = {"written": not current}
    _emit(
        Envelope("commands reference", effect, True, data), as_json, "written" if not current else "current"
    )


def _report(command: str, effect: str, row: ErrorRow, as_json: bool) -> None:
    """Print a refusal: the envelope with --json, else one line on stderr."""
    if as_json:
        print(Envelope(command, effect, False, errors=(row,)).to_json())
    else:
        action = f" {row.action}." if row.action else ""
        print(f"refused: {row.message}.{action}", file=sys.stderr)


def _target(words: Sequence[str], rest: Sequence[str]) -> str | None:
    """The command's first positional argument, parsed by the command's own parser, or ``None``.

    Only Typer commands can be read this way; any other command (the Dojo's argparse group)
    gives ``None``, so a destructive command there is refused until it can be read.
    """
    command: Any = typer.main.get_command(app)
    for word in words:
        subcommands = getattr(command, "commands", None)
        if not subcommands or word not in subcommands:
            return None
        command = subcommands[word]
    try:
        context = command.make_context(" ".join(words), list(rest), resilient_parsing=True)
    except Exception:  # noqa: BLE001 - an unreadable target is refused, never guessed
        return None
    for parameter in command.params:
        if getattr(parameter, "param_type_name", "") == "argument":
            value = context.params.get(parameter.name)
            if isinstance(value, str):
                return value
            if isinstance(value, (list, tuple)) and value and isinstance(value[0], str):
                return value[0]
            return None
    return None


def _run(argv: Sequence[str]) -> int:
    command = typer.main.get_command(app)
    try:
        command.main(args=list(argv), prog_name="mailroom", standalone_mode=True)
    except SystemExit as stop:
        code = stop.code
        if code is None:
            return EXIT_OK
        return code if isinstance(code, int) else EXIT_FAILED
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    """Resolve, gate, then run one ``mailroom`` invocation; returns the exit status."""
    args = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in args
    if not args or "--help" in args or "-h" in args:
        return _run(args)  # help reads nothing and runs nothing
    try:
        registry = _registry()
    except ConfigError as error:
        print(f"error: the command registry is invalid: {error}", file=sys.stderr)
        return EXIT_USAGE
    found = resolve(args, registry)
    if found is None:
        groups = {e.group for e in registry.commands}
        if args[0] not in groups or len(args) == 1:
            return _run(args)  # no group (the parser reports it), or a bare group (its help)
        # Fail closed: a group followed by anything that is not a registered command never runs,
        # so an option placed before the command's name cannot slip past the gate.
        words = " ".join(a for a in args if not a.startswith("-"))
        if any(words == leaf or words.startswith(leaf + " ") for leaf in live_commands(app)):
            row = ErrorRow(kind="internal", reason="unregistered", message=f"{words!r} has no registry entry")
            _report(words, "read", row, as_json)
            return EXIT_FAILED
        row = ErrorRow(
            kind="usage",
            reason="unresolved",
            message=f"no registered command starts {args[0]!r} here; name the command before its options",
        )
        _report(args[0], "read", row, as_json)
        return EXIT_USAGE
    entry = found.entry
    if entry.status != "built":
        row = ErrorRow(kind="usage", reason="planned", message=f"{entry.name!r} is planned and not built yet")
        _report(entry.name, entry.effect, row, as_json)
        return EXIT_USAGE
    effect = effective_effect(entry, found.rest)
    refusal = check_gate(
        entry.name, effect, _target(entry.words, found.rest), interactive=is_interactive(), ask=input
    )
    if refusal is not None:
        _report(entry.name, effect, refusal.row, as_json)
        return EXIT_GATE
    try:
        return _run(args)
    except BrokenPipeError:
        return EXIT_PIPE


def entry_point() -> None:  # pragma: no cover - console script
    raise SystemExit(main())
