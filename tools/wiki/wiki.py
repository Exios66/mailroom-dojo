#!/usr/bin/env python3
"""Run the vendored wiki lint and graph tools against this repository's ``knowledge/``.

The two tools under ``tools/wiki/vendor/research-superpowers/scripts/`` are kept byte for
byte as upstream ships them. They resolve ``knowledge/`` against the current directory, so
this wrapper runs them from the repository root, and it points the linter at the vendored
frontmatter schema (upstream expects ``schema/`` at the project root).

Usage:
    python tools/wiki/wiki.py lint [--verbose]
    python tools/wiki/wiki.py graph                 # writes knowledge/_meta/graph/
    python tools/wiki/wiki.py graph stats           # or any other query sub-command
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[2]
UPSTREAM = Path(__file__).resolve().parent / "vendor" / "research-superpowers"
SCRIPTS = {"lint": "lint-wiki.py", "graph": "wiki-to-graph.py"}


def load(name: str) -> ModuleType:
    path = UPSTREAM / "scripts" / SCRIPTS[name]
    spec = importlib.util.spec_from_file_location(f"_wiki_vendor_{name}", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args or args[0] not in SCRIPTS:
        print(__doc__)
        return 2
    command, rest = args[0], args[1:]
    os.chdir(REPO_ROOT)
    module = load(command)
    if command == "lint":
        module.SCHEMA_PATH = UPSTREAM / "schema" / "knowledge-frontmatter.schema.json"
    sys.argv = [SCRIPTS[command], *rest]
    try:
        result = module.main()
    except SystemExit as exc:  # the linter exits instead of returning
        code = exc.code
        return code if isinstance(code, int) else (0 if code is None else 1)
    return int(result or 0)


if __name__ == "__main__":
    sys.exit(main())
