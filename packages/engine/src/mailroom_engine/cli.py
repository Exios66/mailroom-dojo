"""The engine's command line, ``mailroom-engine``.

``mailroom-engine graph --policy <name>`` compiles ``config/policies/<name>.yaml`` against the
workspace's threshold registry and toggle registry and the review causes of the installed
dictionaries data (``mailroom_dictionaries``, not the workspace), and prints the graph as a
Mermaid flowchart drawn from that compiled policy (ADR-0013: the picture comes from the same
file the run compiles). ``mailroom-engine check --policy <name>`` compiles it, checks the
toggle registry (G5 to G7) on today's date and prints the policy's hash::

    mailroom-engine graph --policy legacy [--root .] [--out graph.mmd]
    mailroom-engine check --policy legacy [--root .]

Exit status: 0 done; 1 the policy does not compile (its name differs from its file's stem
included) or the toggle registry fails a guardrail, with every problem printed; 2 a bad
argument, a refusal at load (a policy, threshold registry or toggle registry that cannot be
read or that its schema refuses) or an ``--out`` that cannot be written. ``--root`` is the
workspace root (default: the working directory). A policy name is lower-case letters, digits and ``-``;
anything else, a path included, is refused.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Sequence
from pathlib import Path

from mailroom_common.clock import SystemClock
from mailroom_common.errors import ConfigError
from mailroom_engine.policy.compiler import (
    CompileContext,
    CompiledPolicy,
    PolicyError,
    compile_policy,
    load_policy,
)
from mailroom_engine.policy.drawing import to_mermaid
from mailroom_engine.policy.toggles import check_registry

__all__ = ["main"]

_POLICY_NAME = re.compile(r"[a-z0-9][a-z0-9-]*")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mailroom-engine", description="The Mailroom engine.")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (
        ("graph", "draw a policy's graph as a Mermaid flowchart"),
        ("check", "compile a policy, check the toggle registry and print the policy hash"),
    ):
        command = commands.add_parser(name, help=text)
        command.add_argument(
            "--policy", required=True, help="the policy's name (config/policies/<name>.yaml)"
        )
        command.add_argument(
            "--root", default=".", help="the workspace root (default: the working directory)"
        )
        if name == "graph":
            command.add_argument("--out", help="write the flowchart here instead of standard output")
    return parser


def _compile(root: Path, name: str) -> tuple[CompiledPolicy, CompileContext]:
    context = CompileContext.from_workspace(root)
    path = root / "config" / "policies" / f"{name}.yaml"
    compiled = compile_policy(load_policy(path), context, source=str(path))
    return compiled, context


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if not _POLICY_NAME.fullmatch(args.policy):
        print(f"mailroom-engine: --policy takes a policy name, not {args.policy[:60]!r}", file=sys.stderr)
        return 2
    root = Path(args.root)
    try:
        compiled, context = _compile(root, args.policy)
    except PolicyError as exc:
        print(f"mailroom-engine: {exc}", file=sys.stderr)
        return 1
    except ConfigError as exc:
        print(f"mailroom-engine: {exc}", file=sys.stderr)
        return 2
    if args.command == "graph":
        text = to_mermaid(compiled)
        if args.out:
            try:
                Path(args.out).write_text(text, encoding="utf-8")
            except OSError as exc:
                print(f"mailroom-engine: cannot write --out: {exc.strerror or exc}", file=sys.stderr)
                return 2
        else:
            sys.stdout.write(text)
        return 0
    problems = check_registry(context.toggles, SystemClock())
    for problem in problems:
        print(f"mailroom-engine: {problem}", file=sys.stderr)
    print(f"policy {compiled.name} ({compiled.status}) policy_hash {compiled.policy_hash}")
    return 1 if problems else 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
