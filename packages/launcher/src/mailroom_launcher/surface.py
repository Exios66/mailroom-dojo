"""The live command surface, compared with the registry, and the generated reference.

``mailroom commands check`` (ADR-0025, decision 7) fails when a command exists that the
registry does not list, when a ``built`` entry has no command behind it, or when a
``planned`` entry already exists. The surface is read from the parsers themselves: the Typer
tree of the ``mailroom`` app and, for the mounted ``dojo`` group, the Dojo's argparse parser.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import typer
import typer.main

from .registry import CommandEntry, Registry

REFERENCE_TITLE = "# The `mailroom` command reference"
"""The first line of every generated reference; only a file starting with it is replaced."""

__all__ = ["REFERENCE_TITLE", "SurfaceDiff", "compare", "live_commands", "render_reference"]

#: Groups mounted through an adapter rather than as Typer apps: their leaves come from argparse.
_ARGPARSE_MOUNTS = ("dojo",)


def _typer_leaves(command: Any, prefix: tuple[str, ...]) -> Iterator[tuple[str, ...]]:
    subcommands = getattr(command, "commands", None)
    if subcommands:
        for name, sub in subcommands.items():
            yield from _typer_leaves(sub, (*prefix, name))
    else:
        yield prefix


def _argparse_leaves(parser: argparse.ArgumentParser, prefix: tuple[str, ...]) -> Iterator[tuple[str, ...]]:
    groups = [action for action in parser._actions if isinstance(action, argparse._SubParsersAction)]
    if not groups:
        yield prefix
        return
    for group in groups:
        for name, sub in group.choices.items():
            yield from _argparse_leaves(sub, (*prefix, name))


def live_commands(app: typer.Typer) -> set[str]:
    """Every leaf command the ``mailroom`` app really offers, as registry names."""
    from mailroom_dojo.cli import build_parser

    leaves: set[str] = set()
    for words in _typer_leaves(typer.main.get_command(app), ()):
        if words and words[0] in _ARGPARSE_MOUNTS:
            continue
        leaves.add(" ".join(words))
    for words in _argparse_leaves(build_parser(), ("dojo",)):
        leaves.add(" ".join(words))
    return leaves


@dataclass(frozen=True)
class SurfaceDiff:
    """What differs between the registry and the live surface."""

    unregistered: tuple[str, ...]  # exists, not registered
    missing: tuple[str, ...]  # registered as built, does not exist
    built_but_planned: tuple[str, ...]  # registered as planned, already exists

    @property
    def ok(self) -> bool:
        return not (self.unregistered or self.missing or self.built_but_planned)

    def problems(self) -> list[str]:
        return (
            [f"{name}: exists but is not registered" for name in self.unregistered]
            + [f"{name}: registered as built but does not exist" for name in self.missing]
            + [f"{name}: registered as planned but already exists" for name in self.built_but_planned]
        )


def compare(registry: Registry, live: set[str]) -> SurfaceDiff:
    """Compare the registry with the live surface."""
    built = {e.name for e in registry.commands if e.status == "built"}
    planned = {e.name for e in registry.commands if e.status == "planned"}
    return SurfaceDiff(
        unregistered=tuple(sorted(live - built - planned)),
        missing=tuple(sorted(built - live)),
        built_but_planned=tuple(sorted(planned & live)),
    )


def _effect_cell(entry: CommandEntry) -> str:
    cell = f"`{entry.effect}`"
    for variant in entry.variants:
        cell += f"; `{variant.flag}`: `{variant.effect}`"
    return cell


def _cell(text: str) -> str:
    """Text safe inside one Markdown table cell: pipes escaped, line breaks joined."""
    return " ".join(text.replace("|", "\\|").split())


def render_reference(registry: Registry) -> str:
    """The generated command reference (``packages/launcher/docs/cli-reference.md``)."""
    lines = [
        REFERENCE_TITLE,
        "",
        "Generated from `config/commands/registry.v1.yaml` by `mailroom commands reference`; do not",
        "edit by hand. `mailroom commands reference --check` fails when this file is out of date.",
        "Each command declares one effect class (ADR-0025, decision 2); a variant flag changes it.",
        "",
        f"Registry hash: `{registry.hash}`",
    ]
    groups: dict[str, list[CommandEntry]] = {}
    for entry in registry.commands:
        groups.setdefault(entry.group, []).append(entry)
    for group in sorted(groups):
        lines += [
            "",
            f"## `{group}`",
            "",
            "| Command | Effect | Status | Owner | Gateway tool | Purpose |",
            "|:--|:--|:--|:--|:--|:--|",
        ]
        for entry in sorted(groups[group], key=lambda e: e.name):
            tool = f"`{entry.gateway_tool}`" if entry.gateway_tool else ""
            lines.append(
                f"| `mailroom {entry.name}` | {_effect_cell(entry)} | {entry.status} | {entry.owner} "
                f"| {tool} | {_cell(entry.purpose)} |"
            )
    return "\n".join(lines) + "\n"
