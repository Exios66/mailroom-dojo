"""No patch layer: guardrails G1 and G2 of the engine plan (ADR-0010).

Parses (never imports or runs) every ``.py`` file under every ``packages/*/src/`` tree, or
under the roots given with ``--paths``, and reports one line per finding::

    <path>:<line>: G1 <pattern>: <detail>
    <path>:<line>: G2 <pattern>: <detail>

G1, no runtime monkeypatching. Patterns:

- ``attribute-assignment``: a store or delete on an attribute of a name bound by an import
  (``import m``, ``from m import C``, ``x = importlib.import_module(...)``, ``__import__``),
  at any depth (``m.f = g``, ``m.C.f = g``, ``del m.f``, ``m.f += 1``, ``for m.f in ...``),
  and a write into such a name's ``__dict__`` or ``vars(...)``. A class defined in the same
  module and a plain variable or parameter are not imported names.
- ``setattr``: ``setattr(x, ...)`` or ``delattr(x, ...)`` and ``X.__setattr__(x, ...)`` or
  ``X.__delattr__(x, ...)`` (``object.__setattr__`` included) whose target is not ``self`` or
  ``cls`` inside a method of a class (a function defined directly in a class body). So a
  frozen dataclass's own ``__post_init__`` may call ``object.__setattr__(self, ...)``;
  ``super().__setattr__(...)`` and ``self.__setattr__(...)`` count as targeting ``self``.
- ``sys-modules-write``: an item store or delete on ``sys.modules`` (any import spelling) or
  a mutating method call on it (``update``, ``setdefault``, ``pop``, ``popitem``, ``clear``,
  ``__setitem__``, ``__delitem__``).
- ``importlib-reload``: any reference to ``importlib.reload`` (called, handed on, or imported
  with ``from importlib import reload``).
- ``mock-import``: an import of ``unittest.mock`` or ``mock`` (any spelling).
- ``unparsed``: a file that cannot be parsed is reported, because an unparsed file is an
  unchecked file.

G2, no hotfix or patch module: ``patch-module-name``, a folder or ``.py`` module under a
scanned root whose name contains ``hotfix``, ``patch``, ``override`` or ``shim`` (any case).

Folders named ``__pycache__`` or ending in ``.egg-info`` are skipped. Tests are not scanned:
they may use ``unittest.mock`` and pytest's ``monkeypatch``.

Exceptions live only in the allowlist file ``scripts/no_patch_layer_allow.txt`` (read for
the default scan, or given with ``--allow``). Each line is ``<path> | <finding text> |
<reason>``, where the finding text is what follows ``<line>: `` in the report; a line
without a reason is refused, and an entry that matches no finding is reported as stale.

Exit status: 0 clean, 1 findings, 2 bad usage (a missing root or a malformed allowlist).
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

__all__ = [
    "AllowEntry",
    "AllowlistError",
    "Finding",
    "apply_allowlist",
    "default_roots",
    "main",
    "read_allowlist",
    "scan_roots",
    "scan_source",
]

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ALLOWLIST = ROOT / "scripts" / "no_patch_layer_allow.txt"

#: G2: a module or package whose name says it patches something.
PATCH_NAME = re.compile(r"hotfix|patch|override|shim", re.IGNORECASE)
#: Mutating methods of the ``sys.modules`` dict.
_SYS_MODULES_MUTATORS = frozenset(
    {"update", "setdefault", "pop", "popitem", "clear", "__setitem__", "__delitem__"}
)
_LOADERS = frozenset({"import_module", "__import__"})
_ATTR_SETTERS = frozenset({"setattr", "delattr"})
_DUNDER_SETTERS = frozenset({"__setattr__", "__delattr__"})


@dataclass(frozen=True, order=True)
class Finding:
    """One guardrail violation: the file, the line, the rule (``G1`` or ``G2``) and what it is."""

    path: Path
    line: int
    rule: str
    pattern: str
    detail: str

    @property
    def text(self) -> str:
        """The finding without its place: what an allowlist entry matches."""
        return f"{self.rule} {self.pattern}: {self.detail}"

    def shown_path(self, root: Path) -> str:
        try:
            return self.path.relative_to(root).as_posix()
        except ValueError:
            return self.path.as_posix()

    def render(self, root: Path) -> str:
        return f"{self.shown_path(root)}:{self.line}: {self.text}"


class AllowlistError(ValueError):
    """The allowlist file has a line that is not ``<path> | <finding text> | <reason>``."""


@dataclass(frozen=True)
class AllowEntry:
    """One allowlisted finding, with the reason it is not a patch."""

    path: str
    text: str
    reason: str
    line: int


# --- G1: the AST scan -----------------------------------------------------------------------


def _root_name(node: ast.expr) -> ast.Name | None:
    """The name at the base of ``a.b[c].d``, or None when the base is not a plain name."""
    while isinstance(node, (ast.Attribute, ast.Subscript)):
        node = node.value
    return node if isinstance(node, ast.Name) else None


def _is_loader_call(node: ast.expr) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    return (isinstance(func, ast.Name) and func.id in _LOADERS) or (
        isinstance(func, ast.Attribute) and func.attr in _LOADERS
    )


@dataclass
class _Bindings:
    """Names bound by imports in one module, in any scope (the scan is per file)."""

    imported: set[str]
    sys_names: set[str]
    sys_modules_names: set[str]
    importlib_names: set[str]
    reload_names: set[str]


def _bindings(tree: ast.Module) -> _Bindings:
    found = _Bindings(set(), set(), set(), set(), set())
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                bound = alias.asname or alias.name.split(".")[0]
                found.imported.add(bound)
                if alias.name == "sys":
                    found.sys_names.add(bound)
                if alias.name == "importlib":
                    found.importlib_names.add(bound)
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                bound = alias.asname or alias.name
                found.imported.add(bound)
                if node.level == 0 and node.module == "sys" and alias.name == "modules":
                    found.sys_modules_names.add(bound)
                if node.level == 0 and node.module == "importlib" and alias.name == "reload":
                    found.reload_names.add(bound)
        elif (
            isinstance(node, (ast.Assign, ast.AnnAssign))
            and node.value is not None
            and _is_loader_call(node.value)
        ):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            found.imported.update(t.id for t in targets if isinstance(t, ast.Name))
    return found


class _Scanner(ast.NodeVisitor):
    def __init__(self, path: Path, tree: ast.Module) -> None:
        self.path = path
        self.names = _bindings(tree)
        self.findings: list[Finding] = []
        # (kind, name) for each enclosing class or function, outermost first.
        self.scope: list[tuple[str, str]] = []

    # scope tracking

    def _where(self) -> str:
        return ".".join(name for _, name in self.scope) or "<module>"

    def _in_method(self) -> bool:
        return len(self.scope) >= 2 and self.scope[-1][0] == "def" and self.scope[-2][0] == "class"

    def _visit_scoped(self, kind: str, node: ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self.scope.append((kind, node.name))
        self.generic_visit(node)
        self.scope.pop()

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._visit_scoped("class", node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_scoped("def", node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_scoped("def", node)

    def _add(self, node: ast.AST, pattern: str, detail: str) -> None:
        line = getattr(node, "lineno", 0)
        self.findings.append(Finding(self.path, line, "G1", pattern, f"{detail} in {self._where()}"))

    # helpers

    def _is_sys_modules(self, node: ast.expr) -> bool:
        if isinstance(node, ast.Name):
            return node.id in self.names.sys_modules_names
        return (
            isinstance(node, ast.Attribute)
            and node.attr == "modules"
            and isinstance(node.value, ast.Name)
            and node.value.id in self.names.sys_names
        )

    def _imported_namespace(self, node: ast.expr) -> str | None:
        """``m.__dict__`` or ``vars(m)`` for an imported ``m``: the name ``m``, else None."""
        if isinstance(node, ast.Attribute) and node.attr == "__dict__":
            root = _root_name(node.value)
            if root is not None and root.id in self.names.imported:
                return root.id
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "vars"
            and node.args
        ):
            root = _root_name(node.args[0])
            if root is not None and root.id in self.names.imported:
                return root.id
        return None

    # G1 patterns

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            root = _root_name(node.value)
            if root is not None and root.id in self.names.imported:
                verb = "deletes" if isinstance(node.ctx, ast.Del) else "assigns to"
                self._add(
                    node,
                    "attribute-assignment",
                    f"{verb} {ast.unparse(node)}, an attribute of imported {root.id!r}",
                )
        elif (
            isinstance(node.ctx, ast.Load)
            and node.attr == "reload"
            and isinstance(node.value, ast.Name)
            and node.value.id in self.names.importlib_names
        ):
            self._add(node, "importlib-reload", f"{ast.unparse(node)}")
        self.generic_visit(node)

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, ast.Load) and node.id in self.names.reload_names:
            self._add(node, "importlib-reload", f"{node.id} (importlib.reload)")

    def visit_Subscript(self, node: ast.Subscript) -> None:
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            if self._is_sys_modules(node.value):
                self._add(node, "sys-modules-write", f"writes {ast.unparse(node)}")
            namespace = self._imported_namespace(node.value)
            if namespace is not None:
                self._add(
                    node,
                    "attribute-assignment",
                    f"writes {ast.unparse(node)}, the namespace of imported {namespace!r}",
                )
        self.generic_visit(node)

    def _target_is_self(self, target: ast.expr) -> bool:
        return self._in_method() and isinstance(target, ast.Name) and target.id in {"self", "cls"}

    @staticmethod
    def _describe(node: ast.Call, target: ast.expr | None) -> str:
        """``setattr(x, name, ...) targets 'x' (not self)``: the call up to the attribute name."""
        shown = [ast.unparse(arg) for arg in node.args[:2]]
        target_text = ast.unparse(target) if target is not None else "nothing"
        return f"{ast.unparse(node.func)}({', '.join([*shown, '...'])}) targets {target_text!r} (not self)"

    def visit_Call(self, node: ast.Call) -> None:
        func = node.func
        if (isinstance(func, ast.Name) and func.id in _ATTR_SETTERS) or (
            isinstance(func, ast.Attribute)
            and func.attr in _ATTR_SETTERS
            and isinstance(func.value, ast.Name)
            and func.value.id == "builtins"
        ):
            target = node.args[0] if node.args else None
            if target is None or not self._target_is_self(target):
                self._add(node, "setattr", self._describe(node, target))
        elif isinstance(func, ast.Attribute) and func.attr in _DUNDER_SETTERS:
            receiver = func.value
            bound_to_self = (
                isinstance(receiver, ast.Call)
                and isinstance(receiver.func, ast.Name)
                and receiver.func.id == "super"
            ) or (isinstance(receiver, ast.Name) and receiver.id in {"self", "cls"})
            if bound_to_self:
                if not self._in_method():
                    self._add(node, "setattr", f"{ast.unparse(func)}(...) outside a method of its own class")
            else:
                target = node.args[0] if node.args else None
                if target is None or not self._target_is_self(target):
                    self._add(node, "setattr", self._describe(node, target))
        elif (
            isinstance(func, ast.Attribute)
            and func.attr in _SYS_MODULES_MUTATORS
            and self._is_sys_modules(func.value)
        ):
            self._add(node, "sys-modules-write", f"calls {ast.unparse(func)}(...)")
        self.generic_visit(node)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.name in {"mock", "unittest.mock"} or alias.name.startswith(("mock.", "unittest.mock.")):
                self._add(node, "mock-import", f"import {alias.name}")

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.level != 0 or node.module is None:
            return
        module = node.module
        if module in {"mock", "unittest.mock"} or module.startswith(("mock.", "unittest.mock.")):
            self._add(node, "mock-import", f"from {module} import ...")
        elif module == "unittest" and any(alias.name == "mock" for alias in node.names):
            self._add(node, "mock-import", "from unittest import mock")
        elif module == "importlib" and any(alias.name == "reload" for alias in node.names):
            self._add(node, "importlib-reload", "from importlib import reload")


def scan_source(source: bytes, path: Path) -> list[Finding]:
    """Return the G1 findings in one file's source, in line order.

    A file that cannot be parsed (syntax error, NUL byte, bad encoding) gives one
    ``unparsed`` finding instead of raising.
    """
    try:
        tree = ast.parse(source, filename=str(path))
    except (SyntaxError, ValueError) as exc:
        line = getattr(exc, "lineno", None) or 0
        return [Finding(path, line, "G1", "unparsed", f"cannot parse, so it is unchecked: {exc}")]
    scanner = _Scanner(path, tree)
    scanner.visit(tree)
    return sorted(scanner.findings)


# --- walking the trees and G2 ---------------------------------------------------------------


def _skipped(name: str) -> bool:
    return name == "__pycache__" or name.endswith(".egg-info")


def _walk(root: Path) -> Iterator[Path]:
    """Every folder and ``.py`` file under ``root``, sorted, skipping caches and metadata."""
    for path in sorted(root.rglob("*")):
        parts = path.relative_to(root).parts
        if any(_skipped(part) for part in parts):
            continue
        if path.is_dir() or path.suffix == ".py":
            yield path


def _name_findings(path: Path, root: Path) -> list[Finding]:
    name = path.name if path.is_dir() else path.stem
    if PATCH_NAME.search(name) is None:
        return []
    kind = "package" if path.is_dir() else "module"
    detail = f"{kind} name {name!r} matches *hotfix*, *patch*, *override* or *shim*"
    return [Finding(path, 0, "G2", "patch-module-name", detail)]


def default_roots(root: Path = ROOT) -> list[Path]:
    """Every ``packages/<name>/src`` folder under ``root``, sorted."""
    return sorted(p for p in (root / "packages").glob("*/src") if p.is_dir())


def scan_roots(roots: Sequence[Path]) -> list[Finding]:
    """Scan each root for G1 and G2 findings. Raises ``FileNotFoundError`` for a missing root."""
    findings: list[Finding] = []
    for root in roots:
        if not root.exists():
            raise FileNotFoundError(f"no such path: {root}")
        paths = [root] if root.is_file() else list(_walk(root))
        for path in paths:
            if path != root or root.is_file():
                findings.extend(_name_findings(path, root))
            if path.is_file():
                findings.extend(scan_source(path.read_bytes(), path))
    return sorted(set(findings))


# --- the allowlist --------------------------------------------------------------------------


def read_allowlist(path: Path) -> list[AllowEntry]:
    """Read ``<path> | <finding text> | <reason>`` lines; ``#`` lines and blank lines are skipped.

    Raises :class:`AllowlistError` for a line with a missing field or an empty reason.
    """
    entries: list[AllowEntry] = []
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        fields = [field.strip() for field in line.split(" | ")]
        if len(fields) != 3 or not all(fields):
            raise AllowlistError(f"{path.name}:{number}: expected '<path> | <finding text> | <reason>'")
        entries.append(AllowEntry(fields[0], fields[1], fields[2], number))
    return entries


def apply_allowlist(
    findings: Sequence[Finding], entries: Sequence[AllowEntry], root: Path, allowlist_name: str
) -> list[Finding]:
    """Drop the findings an entry allows; add one finding per entry that allows nothing."""
    used: set[int] = set()
    kept: list[Finding] = []
    for finding in findings:
        shown = finding.shown_path(root)
        match = next((e for e in entries if e.path == shown and e.text == finding.text), None)
        if match is None:
            kept.append(finding)
        else:
            used.add(match.line)
    for entry in entries:
        if entry.line not in used:
            kept.append(
                Finding(
                    root / allowlist_name,
                    entry.line,
                    "G1",
                    "stale-allowlist-entry",
                    f"{entry.path} | {entry.text} matches no finding; delete the entry",
                )
            )
    return sorted(kept)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--root", type=Path, default=ROOT, help="workspace root (paths are shown from it)")
    parser.add_argument(
        "--paths", type=Path, nargs="+", help="scan these roots instead of every packages/*/src"
    )
    parser.add_argument(
        "--allow",
        type=Path,
        help="allowlist file (default: scripts/no_patch_layer_allow.txt for the default scan)",
    )
    args = parser.parse_args(argv)
    root: Path = args.root
    roots: list[Path] = args.paths if args.paths else default_roots(root)
    allow: Path | None = args.allow
    if allow is None and not args.paths:
        candidate = root / "scripts" / "no_patch_layer_allow.txt"
        allow = candidate if candidate.is_file() else None
    try:
        findings = scan_roots(roots)
        entries = read_allowlist(allow) if allow is not None else []
    except (FileNotFoundError, AllowlistError) as exc:
        print(f"check_no_patch_layer: {exc}", file=sys.stderr)
        return 2
    if allow is not None:
        try:
            allow_name = allow.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            allow_name = allow.name
        findings = apply_allowlist(findings, entries, root, allow_name)
    for finding in findings:
        print(finding.render(root))
    print(
        f"check_no_patch_layer: {len(findings)} finding(s) in {len(roots)} root(s), "
        f"{len(entries)} allowlist entr{'y' if len(entries) == 1 else 'ies'}"
    )
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
