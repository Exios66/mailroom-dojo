"""Capture the vendored llm-mailroom route table as data, for the ``legacy`` topology test.

Reads ``vendor/llm-mailroom/src/graph/route_spec.py`` from a local-mailroom-sandbox checkout
with :mod:`ast` (the file is parsed, never imported or run, and nothing of the sandbox is
copied here) and writes ``packages/engine/tests/fixtures/vendored_route_topology.json``: every
``RouteSpec`` of ``ROUTE_SPECS`` (its source, router function name and destination map) and
every pair of ``PLAIN_EDGES``, with the sandbox commit, the vendored llm-mailroom commit read
from ``vendor/llm-mailroom/VENDOR.md`` and the file's sha256. The engine's
``tests/test_legacy_topology.py`` compares the ``legacy`` skeleton policy with it.

``START`` and ``END`` (LangGraph's constants in the vendored file) are recorded by those
names. ``_same("a", "b")`` destination maps are expanded to ``{"a": "a", "b": "b"}``. Any
other construct in those two declarations is refused, so a change in the vendored file's
shape fails loudly instead of being captured wrong.

The pin is provisional: the engine plan's open question 1 proposes vendored llm-mailroom
``8cebcd86`` plus the default-on hotfixes at sandbox ``6cc8f74``, pending the owner's answer.
The capture's ``pin_status`` says whether ``6cc8f74`` resolves in the clone and whether the
capture was taken at it. Run it read-only against the checkout, never in CI::

    .venv/bin/python packages/engine/scripts/capture_vendored_routes.py \\
        --sandbox <local-mailroom-sandbox checkout> \\
        --output packages/engine/tests/fixtures/vendored_route_topology.json

Exit status: 0 written, 2 a missing or unexpected input or an output that cannot be written (the
message names it).
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

ROUTE_FILE = Path("vendor/llm-mailroom/src/graph/route_spec.py")
VENDOR_NOTE = Path("vendor/llm-mailroom/VENDOR.md")
_SYMBOLS = {"START": "START", "END": "END"}
_EXACT_COMMIT = re.compile(r"Exact source commit: `([0-9a-f]{40})`")
#: The sandbox commit the engine plan's open question 1 proposes as the pin.
PROPOSED_SANDBOX_COMMIT = "6cc8f74"
_PIN_PROPOSAL = (
    "provisional: engine plan open question 1 proposes vendored llm-mailroom 8cebcd86 plus the "
    f"default-on hotfixes at sandbox {PROPOSED_SANDBOX_COMMIT}; the owner has not answered."
)


class CaptureError(Exception):
    """The input is missing or its shape is not what this script can capture faithfully."""


def _name(node: ast.expr, where: str) -> str:
    """A destination or source: a string constant, or the START or END symbol."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name) and node.id in _SYMBOLS:
        return _SYMBOLS[node.id]
    raise CaptureError(f"{where}: expected a string or START/END, got {ast.dump(node)[:80]}")


def _destinations(node: ast.expr, where: str) -> dict[str, str]:
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_same":
        if node.keywords:
            raise CaptureError(f"{where}: _same() with keywords")
        names = [_name(arg, where) for arg in node.args]
        return {name: name for name in names}
    if isinstance(node, ast.Dict):
        found: dict[str, str] = {}
        for key, value in zip(node.keys, node.values, strict=True):
            if key is None:
                raise CaptureError(f"{where}: a ** expansion in a destination map")
            found[_name(key, where)] = _name(value, where)
        return found
    raise CaptureError(f"{where}: unexpected destination map {ast.dump(node)[:80]}")


def _assigned(tree: ast.Module, name: str) -> ast.expr:
    """The one module-level value of ``name``; a second assignment or a ``+=`` is refused,
    because the capture would then read a value the module does not end with."""
    values: list[ast.expr | None] = []
    for node in tree.body:
        if isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name) and node.target.id == name:
            raise CaptureError(f"{name} is extended by +=; only one plain assignment can be captured")
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == name:
            values.append(node.value)
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == name for t in node.targets
        ):
            values.append(node.value)
    if len(values) > 1:
        raise CaptureError(f"{name} is assigned more than once; only one assignment can be captured")
    if not values or values[0] is None:
        raise CaptureError(f"no module-level assignment to {name}")
    return values[0]


def parse_route_spec(source: str) -> dict[str, Any]:
    """The ``routes`` and ``plain_edges`` declared in a ``route_spec.py`` source text."""
    tree = ast.parse(source)
    specs = _assigned(tree, "ROUTE_SPECS")
    if not isinstance(specs, ast.Tuple):
        raise CaptureError("ROUTE_SPECS is not a tuple literal")
    routes = []
    for index, call in enumerate(specs.elts):
        where = f"ROUTE_SPECS[{index}]"
        if not (
            isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == "RouteSpec"
        ):
            raise CaptureError(f"{where}: not a RouteSpec(...) call")
        if call.keywords or len(call.args) != 3:
            raise CaptureError(f"{where}: expected RouteSpec(node, router, destinations) by position")
        source_node, router, destinations = call.args
        if not isinstance(router, ast.Name):
            raise CaptureError(f"{where}: the router is not a plain name")
        routes.append(
            {
                "source": _name(source_node, where),
                "router": router.id,
                "destinations": _destinations(destinations, where),
            }
        )
    edges_node = _assigned(tree, "PLAIN_EDGES")
    if not isinstance(edges_node, ast.Tuple):
        raise CaptureError("PLAIN_EDGES is not a tuple literal")
    edges = []
    for index, pair in enumerate(edges_node.elts):
        where = f"PLAIN_EDGES[{index}]"
        if not (isinstance(pair, ast.Tuple) and len(pair.elts) == 2):
            raise CaptureError(f"{where}: not a (source, target) pair")
        edges.append([_name(pair.elts[0], where), _name(pair.elts[1], where)])
    return {"routes": routes, "plain_edges": edges}


def _git_head(checkout: Path) -> str:
    """The checkout's HEAD sha. ``checkout`` must be a checkout's own root: git walks up from a
    plain folder to an enclosing repository, whose HEAD would be recorded by mistake."""
    top = subprocess.run(
        ["git", "-C", str(checkout), "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        check=False,
    )
    if top.returncode != 0:
        raise CaptureError("the sandbox path is not a git checkout")
    if Path(top.stdout.strip()).resolve() != checkout.resolve():
        raise CaptureError(
            "the sandbox path is inside a git repository but is not the root of a git checkout"
        )
    result = subprocess.run(
        ["git", "-C", str(checkout), "rev-parse", "HEAD"], capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        raise CaptureError("the sandbox path is not a git checkout")
    return result.stdout.strip()


def _resolve(checkout: Path, revision: str) -> str | None:
    """The full sha ``revision`` names in the clone, or None when the clone lacks it."""
    result = subprocess.run(
        ["git", "-C", str(checkout), "rev-parse", "--verify", "--quiet", f"{revision}^{{commit}}"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def pin_status(proposed: str | None, *, head: str) -> str:
    """The capture's pin note: the open proposal, and whether the clone holds the proposed
    sandbox commit (``proposed``, its full sha, or None) and was captured at it."""
    short = PROPOSED_SANDBOX_COMMIT
    if proposed is None:
        where = f"{short} is not in the capturing clone, so this capture is taken at the clone's HEAD."
    elif proposed == head:
        where = f"this capture is taken at {short}."
    else:
        where = (
            f"{short} is in the capturing clone, but this capture is taken at the clone's HEAD {head[:12]}."
        )
    return f"{_PIN_PROPOSAL} {where}"


def capture(checkout: Path) -> dict[str, Any]:
    """The capture document for a sandbox checkout (see the module docstring)."""
    route_file = checkout / ROUTE_FILE
    note_file = checkout / VENDOR_NOTE
    if not route_file.is_file():
        raise CaptureError(f"missing {ROUTE_FILE}")
    data = route_file.read_bytes()
    vendored_commit = None
    if note_file.is_file():
        match = _EXACT_COMMIT.search(note_file.read_text(encoding="utf-8"))
        vendored_commit = match.group(1) if match else None
    declared = parse_route_spec(data.decode("utf-8"))
    head = _git_head(checkout)
    return {
        "what": "the vendored llm-mailroom route table (ROUTE_SPECS and PLAIN_EDGES), captured as data",
        "generated_by": "packages/engine/scripts/capture_vendored_routes.py",
        "source": {
            "repository": "local-mailroom-sandbox",
            "commit": head,
            "file": ROUTE_FILE.as_posix(),
            "sha256": hashlib.sha256(data).hexdigest(),
            "vendored_repository": "llm-mailroom",
            "vendored_commit": vendored_commit,
            "vendored_commit_from": VENDOR_NOTE.as_posix(),
        },
        "pin_status": pin_status(_resolve(checkout, PROPOSED_SANDBOX_COMMIT), head=head),
        "symbols": {"START": "langgraph.graph.START", "END": "langgraph.graph.END"},
        "counts": {
            "routes": len(declared["routes"]),
            "conditional_routes_excluding_entry": sum(
                1 for r in declared["routes"] if r["source"] != "START"
            ),
            "plain_edges": len(declared["plain_edges"]),
        },
        **declared,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--sandbox", required=True, type=Path, help="a local-mailroom-sandbox checkout")
    parser.add_argument("--output", required=True, type=Path, help="the JSON file to write")
    args = parser.parse_args(argv)
    output: Path = args.output
    if output.resolve().is_relative_to(args.sandbox.resolve()):
        print(
            "capture_vendored_routes: --output is inside the sandbox checkout; nothing written",
            file=sys.stderr,
        )
        return 2
    try:
        document = capture(args.sandbox)
    except (CaptureError, OSError, UnicodeDecodeError, SyntaxError) as exc:
        print(f"capture_vendored_routes: {exc}", file=sys.stderr)
        return 2
    try:
        output.write_text(json.dumps(document, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    except OSError as exc:
        print(f"capture_vendored_routes: cannot write the output: {exc.strerror or exc}", file=sys.stderr)
        return 2
    counts = document["counts"]
    print(
        f"wrote {output}: {counts['routes']} routes "
        f"({counts['conditional_routes_excluding_entry']} plus the entry), "
        f"{counts['plain_edges']} plain edges, sandbox {document['source']['commit'][:12]}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
