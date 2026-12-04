"""No patch layer: guardrails G1 and G2 of the engine plan (ADR-0014).

Parses (never imports or runs) every ``.py`` file under every ``packages/*/src/`` tree, or
under the roots given with ``--paths``, and reports one line per finding::

    <path>:<line>: G1 <pattern>: <detail>
    <path>:<line>: G2 <pattern>: <detail>

G1, no runtime monkeypatching. Patterns:

- ``attribute-assignment``: a store or delete on an attribute of an imported name, at any
  depth (``m.f = g``, ``m.C.f = g``, ``del m.f``, ``m.f += 1``, ``m.f: T = g``,
  ``for m.f in ...``); the same on an attribute of a loader call
  (``importlib.import_module('m').f = g``, ``__import__('m').f = g``); and a write into an
  imported name's ``__dict__`` or ``vars(...)``, by item store or delete, by a mutating
  mapping method (``update``, ``setdefault``, ``pop``, ``popitem``, ``clear``,
  ``__setitem__``, ``__delitem__``, ``__ior__``), or by an ``operator`` item setter
  (``operator.setitem``, ``delitem``, ``ior`` or their dunder forms) whose first argument is
  that namespace.
- ``setattr``: ``setattr(x, ...)`` or ``delattr(x, ...)`` under any spelling followed (see
  below: ``builtins.setattr``, ``s = setattr``, ``from builtins import setattr as s``,
  ``b = builtins; b.setattr``, ``s = object.__setattr__``) and ``X.__setattr__(x, ...)`` or
  ``X.__delattr__(x, ...)`` (``object.__setattr__`` included) whose target is not ``self``
  inside a method of a class (a function defined directly in a class body). So a frozen
  dataclass's own ``__post_init__`` may call ``object.__setattr__(self, ...)``;
  ``self.__setattr__(...)`` and a zero-argument ``super().__setattr__(...)`` count as
  targeting ``self``. A ``super(T, obj).__setattr__(...)`` (any ``super`` with arguments) is
  reported, since it binds to any object. ``cls`` is not ``self``: a classmethod that writes
  its own class at run time is reported, and so is a ``self`` that is the first parameter of
  a classmethod or staticmethod (decorated, under any module prefix) or of
  ``__init_subclass__``, ``__class_getitem__`` or ``__new__``. A ``self`` bound inside one of
  those (``self = cls()``, then ``object.__setattr__(self, ...)``: the usual frozen-instance
  constructor) is the instance it built and is not reported; a zero-argument ``super()``
  there is bound to the class and is.
- ``sys-modules-write``: an item store or delete on ``sys.modules`` (any import spelling), a
  mutating method call on it (the mapping methods above), an in-place merge
  ``sys.modules |= {...}``, or an ``operator`` item setter whose first argument is it.
- ``symlink``: a symbolic link (to a file or a folder, or dangling) anywhere under a scanned
  root. The walk does not follow links, so what one points to would go unchecked; replace it
  with the real file or folder. The link target is not printed.
- ``importlib-reload``: any reference to ``importlib.reload`` (called, handed on, or imported
  with ``from importlib import reload``, under any alias).
- ``mock-import``: an import of ``unittest.mock`` or ``mock`` (any spelling).
- ``unparsed``: a file that cannot be parsed or scanned (a syntax error, a NUL byte, a bad
  encoding, nesting too deep for the parser or the scan, or no memory left) is reported,
  because an unparsed file is an unchecked file.

An imported name is one bound in the file, in any scope, by ``import m`` (``import a.b``
binds ``a``), ``from m import C``, or an assignment from a loader call
(``x = importlib.import_module(...)``, ``x = __import__(...)``; a loader call whose first
argument is the string ``'importlib'`` or ``'builtins'`` binds that module), followed through plain
rebindings to a fixpoint: ``j = m``, ``j: T = m``, ``(j := m)`` and ``j, k = m, n``, in any
order in the file. ``sys``, ``sys.modules``, ``importlib``, the loaders (``import_module``,
``__import__``), ``builtins``, ``setattr``, ``delattr`` and ``vars``, ``operator`` (and
``_operator``) and its item setters are followed the same way, from ``import`` and
``from ... import`` under any alias and through plain rebindings, so ``s = sys``,
``m = sys.modules``, ``il = importlib``, ``load = importlib.import_module``,
``s = setattr``, ``s = builtins.setattr``, ``s = object.__setattr__``, ``v = vars``,
``op = operator`` and ``si = operator.setitem`` are seen through. A class defined in the
same module and a plain variable or parameter are not imported names.

Not covered: these are the known gaps, not an exhaustive list (a syntactic scan cannot
follow data flow; review, guardrail G10 in ADR-0014, is the backstop). A module or class
reached through a container, an attribute or a call result (``mods = [json];
mods[0].f = g``, ``x = json.decoder; x.f = g``, ``getattr(json, 'decoder').f = g``). A
name bound other than by a plain rebinding (``with ... as j``, ``for j in (json,)``, a
comprehension or a function argument). A namespace bound to a plain name
(``d = json.__dict__``, then ``d['f'] = g``, ``d |= {...}``, ``d.update(...)`` or
``operator.setitem(d, ...)``); ``sys.modules`` bound to a name is followed, a namespace is
not. ``sys.modules`` reached other than through ``sys`` (``importlib.sys.modules``). A
loader reached other than through ``importlib``, ``builtins``, a name bound to a loader or a
loader call (``sys.modules['importlib'].import_module('m').f = g``): a method merely named
``import_module`` on any other object is not a loader. A mapping
method called unbound on its type (``dict.__setitem__(sys.modules, ...)``,
``dict.update(vars(json), ...)``). ``setattr``, ``delattr``, ``vars``, ``builtins``,
``operator`` or an item setter reached through an attribute, a loader call, ``getattr`` or
a container (``getattr(builtins, 'setattr')``,
``importlib.import_module('operator').setitem``); only ``importlib`` and ``builtins`` bound
to a name from a loader call are followed. A name rebound through ``global`` from
another module, ``exec``, ``eval`` or ``compile``, ``gc.get_referents`` and other
reflection. A ``self`` that is not the instance: ``self`` rebound inside a method, or bound
inside a classmethod-like function, to something else (``self = json``), a parameter named
``self`` that is not the first positional one (``def m(this, self)``, or ``def m(cls, self)``
in a classmethod), a classmethod or
staticmethod made other than by a decorator (``f = classmethod(f)``) or behind another
decorator's name, or a method of a metaclass. A
symlink above a scanned root, or a root that is itself a symlink. The names are per file,
not per scope, so a name imported (or a setter bound) anywhere in a file counts everywhere
in it.

G2, no hotfix or patch module: ``patch-module-name``, a folder or ``.py`` module under a
scanned root whose name, split into words on ``_``, ``-``, ``.``, digits and camelCase
boundaries, has one of the words ``hotfix``, ``hotfixes``, ``patch``, ``patches``,
``monkeypatch``, ``monkeypatches``, ``override``, ``overrides``, ``shim`` or ``shims`` (any
case), or is one of them once its separators are dropped (``Hot_Fix``). A word that merely contains one
(``dispatch``, ``dispatcher``, ``overridden``, ``shimmer``) is not flagged, and neither are
other forms (``patched``, ``patching``).

Folders named ``__pycache__`` or ending in ``.egg-info`` are skipped. Tests are not scanned:
they may use ``unittest.mock`` and pytest's ``monkeypatch``.

Exceptions live only in the allowlist file ``scripts/no_patch_layer_allow.txt`` (read for
the default scan, or given with ``--allow``). Each line is ``<path> | <finding text> |
<reason>``, where the finding text is what follows ``<line>: `` in the report. Each entry
allows exactly one finding, so two identical findings need two identical entries. A line
without a reason, or a file that is not UTF-8, is refused, and an entry that allows no
finding is reported as stale.

Exit status: 0 clean, 1 findings, 2 bad usage (a missing root, a default scan that finds no
``packages/*/src`` folder, a folder that cannot be listed or read, a source file or allowlist
that cannot be read, or a malformed allowlist), with one line on standard error.
"""

from __future__ import annotations

import argparse
import ast
import os
import re
import stat
import sys
from collections.abc import Sequence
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

#: G2: the words that say a module or package patches something.
PATCH_WORDS = frozenset(
    {
        "hotfix",
        "hotfixes",
        "patch",
        "patches",
        "monkeypatch",
        "monkeypatches",
        "override",
        "overrides",
        "shim",
        "shims",
    }
)
#: A word in a name: an upper-case run (``HTTP`` in ``HTTPPatch``), a capitalised or lower-case
#: run, or digits. Everything else (``_``, ``-``, ``.``) separates words.
_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+")
#: Mutating methods of a mapping: ``sys.modules``, a module's ``__dict__`` or ``vars(...)``.
_MAPPING_MUTATORS = frozenset(
    {"update", "setdefault", "pop", "popitem", "clear", "__setitem__", "__delitem__", "__ior__"}
)
_LOADERS = frozenset({"import_module", "__import__"})
_ATTR_SETTERS = frozenset({"setattr", "delattr"})
_DUNDER_SETTERS = frozenset({"__setattr__", "__delattr__"})
#: The ``operator`` module (and its C twin) and its functions that write into a mapping.
_OPERATOR_MODULES = frozenset({"operator", "_operator"})
_ITEM_SETTERS = frozenset({"setitem", "delitem", "ior", "__setitem__", "__delitem__", "__ior__"})
#: Decorators and implicit forms whose first parameter is a class or nothing, never the instance.
_NOT_INSTANCE_DECORATORS = frozenset({"classmethod", "staticmethod"})
_IMPLICIT_CLASSMETHODS = frozenset({"__init_subclass__", "__class_getitem__", "__new__"})


@dataclass(frozen=True, order=True)
class Finding:
    """One guardrail violation: the file, the line, the rule (``G1`` or ``G2``) and what it is."""

    path: Path
    line: int
    rule: str
    pattern: str
    detail: str
    #: The column, so two identical calls on one line stay two findings. Not printed and not
    #: matched by the allowlist, so an entry survives a reformat.
    column: int = 0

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


def _base(node: ast.expr) -> ast.expr:
    """The expression at the base of ``a.b[c].d``: ``a``, or a call such as ``f()`` in ``f().b``."""
    while isinstance(node, (ast.Attribute, ast.Subscript)):
        node = node.value
    return node


@dataclass
class _Bindings:
    """Names bound in one module, in any scope (the scan is per file), by what they hold."""

    imported: set[str]
    sys_names: set[str]
    sys_modules_names: set[str]
    importlib_names: set[str]
    reload_names: set[str]
    loader_names: set[str]
    builtins_names: set[str]
    attr_setter_names: set[str]
    operator_names: set[str]
    item_setter_names: set[str]
    vars_names: set[str]

    def all_sets(self) -> tuple[set[str], ...]:
        return (
            self.imported,
            self.sys_names,
            self.sys_modules_names,
            self.importlib_names,
            self.reload_names,
            self.loader_names,
            self.builtins_names,
            self.attr_setter_names,
            self.operator_names,
            self.item_setter_names,
            self.vars_names,
        )

    def is_vars(self, func: ast.expr) -> bool:
        """``vars`` under any spelling followed so far (``v = vars``, ``builtins.vars``)."""
        if isinstance(func, ast.Name):
            return func.id in self.vars_names
        return (
            isinstance(func, ast.Attribute)
            and func.attr == "vars"
            and isinstance(func.value, ast.Name)
            and func.value.id in self.builtins_names
        )

    def is_attr_setter(self, func: ast.expr) -> bool:
        """``setattr`` or ``delattr`` under any spelling followed so far (``builtins.setattr``,
        ``s = setattr``, ``from builtins import setattr as s``, ``s = object.__setattr__``)."""
        if isinstance(func, ast.Name):
            return func.id in self.attr_setter_names
        return (
            isinstance(func, ast.Attribute)
            and func.attr in _ATTR_SETTERS
            and isinstance(func.value, ast.Name)
            and func.value.id in self.builtins_names
        )

    def is_item_setter(self, func: ast.expr) -> bool:
        """``operator.setitem``, ``delitem`` or ``ior`` (or a dunder form) under any spelling."""
        if isinstance(func, ast.Name):
            return func.id in self.item_setter_names
        return (
            isinstance(func, ast.Attribute)
            and func.attr in _ITEM_SETTERS
            and isinstance(func.value, ast.Name)
            and func.value.id in self.operator_names
        )

    def is_loader(self, func: ast.expr) -> bool:
        """``import_module`` or ``__import__`` under any spelling followed so far: a bound name,
        or the attribute on ``importlib`` or ``builtins`` (any alias) or on a module a loader
        call returned (``__import__('importlib').import_module``). A method of that name on
        anything else (``Factory().import_module``) is not a loader."""
        if isinstance(func, ast.Name):
            return func.id in self.loader_names
        if not (isinstance(func, ast.Attribute) and func.attr in _LOADERS):
            return False
        receiver = func.value
        if isinstance(receiver, ast.Name):
            return receiver.id in self.importlib_names or receiver.id in self.builtins_names
        return self.is_loader_call(receiver)

    def is_loader_call(self, node: ast.expr) -> bool:
        """``import_module(...)`` or ``__import__(...)`` under any spelling followed so far."""
        return isinstance(node, ast.Call) and self.is_loader(node.func)

    def is_sys_modules(self, node: ast.expr) -> bool:
        if isinstance(node, ast.Name):
            return node.id in self.sys_modules_names
        return (
            isinstance(node, ast.Attribute)
            and node.attr == "modules"
            and isinstance(node.value, ast.Name)
            and node.value.id in self.sys_names
        )

    def kinds(self, value: ast.expr) -> list[set[str]]:
        """The name sets a plain rebinding ``x = value`` adds ``x`` to."""
        sets: list[set[str]] = []
        if isinstance(value, ast.Name):
            for names in self.all_sets():
                if value.id in names:
                    sets.append(names)
        elif isinstance(value, ast.Attribute) and isinstance(value.value, ast.Name):
            if self.is_sys_modules(value):
                sets.append(self.sys_modules_names)
            if value.attr == "reload" and value.value.id in self.importlib_names:
                sets.append(self.reload_names)
            # ``s = object.__setattr__`` (an unbound setter), but not ``s = self.__setattr__``
            if self.is_attr_setter(value) or (value.attr in _DUNDER_SETTERS and value.value.id != "self"):
                sets.append(self.attr_setter_names)
            if self.is_item_setter(value):
                sets.append(self.item_setter_names)
            if self.is_vars(value):
                sets.append(self.vars_names)
        # ``load = importlib.import_module`` and ``load = __import__('importlib').import_module``
        if isinstance(value, ast.Attribute) and self.is_loader(value):
            sets.append(self.loader_names)
        if isinstance(value, ast.Call) and self.is_loader_call(value):
            sets.append(self.imported)
            # ``il = __import__('importlib')``, ``b = import_module(name='builtins')``
            first = value.args[0] if value.args else _keyword(value, "name")
            if isinstance(first, ast.Constant) and first.value == "importlib":
                sets.append(self.importlib_names)
            if isinstance(first, ast.Constant) and first.value == "builtins":
                sets.append(self.builtins_names)
        return sets


def _keyword(call: ast.Call, name: str) -> ast.expr | None:
    """The value passed to ``call`` as ``name=...``, or None."""
    return next((kw.value for kw in call.keywords if kw.arg == name), None)


def _rebindings(tree: ast.Module) -> list[tuple[str, ast.expr]]:
    """Every plain ``name = value`` pair: ``=`` (chained or tuple to tuple), ``x: T = v``, ``:=``."""
    pairs: list[tuple[str, ast.expr]] = []

    def add(target: ast.expr, value: ast.expr) -> None:
        if isinstance(target, ast.Name):
            pairs.append((target.id, value))
        elif (
            isinstance(target, (ast.Tuple, ast.List))
            and isinstance(value, (ast.Tuple, ast.List))
            and len(target.elts) == len(value.elts)
            and not any(isinstance(e, ast.Starred) for e in (*target.elts, *value.elts))
        ):
            for t, v in zip(target.elts, value.elts, strict=True):
                add(t, v)

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                add(target, node.value)
        elif isinstance(node, (ast.AnnAssign, ast.NamedExpr)) and node.value is not None:
            add(node.target, node.value)
    return pairs


def _bindings(tree: ast.Module) -> _Bindings:
    found = _Bindings(
        imported=set(),
        sys_names=set(),
        sys_modules_names=set(),
        importlib_names=set(),
        reload_names=set(),
        loader_names={"__import__"},
        builtins_names={"builtins"},
        attr_setter_names=set(_ATTR_SETTERS),
        operator_names=set(),
        item_setter_names=set(),
        vars_names={"vars"},
    )
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                bound = alias.asname or top
                found.imported.add(bound)
                # ``import importlib.util`` binds ``importlib``; ``import a.b as x`` binds ``a.b``.
                holds = alias.name if alias.asname else top
                if holds == "sys":
                    found.sys_names.add(bound)
                if holds == "importlib":
                    found.importlib_names.add(bound)
                if holds == "builtins":
                    found.builtins_names.add(bound)
                if holds in _OPERATOR_MODULES:
                    found.operator_names.add(bound)
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                bound = alias.asname or alias.name
                found.imported.add(bound)
                if node.level == 0 and node.module == "sys" and alias.name == "modules":
                    found.sys_modules_names.add(bound)
                if node.level == 0 and node.module == "importlib" and alias.name == "reload":
                    found.reload_names.add(bound)
                if node.level == 0 and node.module in {"importlib", "builtins"} and alias.name in _LOADERS:
                    found.loader_names.add(bound)
                if node.level == 0 and node.module == "builtins" and alias.name in _ATTR_SETTERS:
                    found.attr_setter_names.add(bound)
                if node.level == 0 and node.module in _OPERATOR_MODULES and alias.name in _ITEM_SETTERS:
                    found.item_setter_names.add(bound)
                if node.level == 0 and node.module == "builtins" and alias.name == "vars":
                    found.vars_names.add(bound)
    pairs = _rebindings(tree)
    changed = True
    while changed:
        changed = False
        for name, value in pairs:
            for names in found.kinds(value):
                if name not in names:
                    names.add(name)
                    changed = True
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
        """Directly in a function of a class body whose first parameter may be the instance."""
        return len(self.scope) >= 2 and self.scope[-1][0] == "def" and self.scope[-2][0] == "class"

    def _self_is_instance(self) -> bool:
        """Directly in a function of a class body where a name ``self`` is the instance: a method,
        or a classmethod-like function whose ``self`` is a local it built (``self = cls()``)."""
        return (
            len(self.scope) >= 2 and self.scope[-1][0] in {"def", "classdef"} and self.scope[-2][0] == "class"
        )

    def _visit_scoped(self, kind: str, node: ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self.scope.append((kind, node.name))
        self.generic_visit(node)
        self.scope.pop()

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._visit_scoped("class", node)

    @staticmethod
    def _def_kind(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
        """``def`` for a function whose first parameter may be the instance. For a classmethod,
        staticmethod or implicit classmethod (``__init_subclass__``, ``__new__``): ``classdef-self``
        when its first parameter is named ``self`` (a class or anything at all, never the
        instance), else ``classdef``, where a local ``self`` (``self = cls()``) is the instance it
        built but a zero-argument ``super()`` is bound to the class."""
        decorators = {
            d.id if isinstance(d, ast.Name) else d.attr
            for d in node.decorator_list
            if isinstance(d, (ast.Name, ast.Attribute))
        }
        if decorators & _NOT_INSTANCE_DECORATORS or node.name in _IMPLICIT_CLASSMETHODS:
            positional = [*node.args.posonlyargs, *node.args.args]
            return "classdef-self" if positional and positional[0].arg == "self" else "classdef"
        return "def"

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_scoped(self._def_kind(node), node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_scoped(self._def_kind(node), node)

    def _add(self, node: ast.AST, pattern: str, detail: str) -> None:
        line = getattr(node, "lineno", 0)
        column = getattr(node, "col_offset", 0)
        self.findings.append(
            Finding(self.path, line, "G1", pattern, f"{detail} in {self._where()}", column=column)
        )

    # helpers

    def _imported_root(self, node: ast.expr) -> str | None:
        """What ``node`` is rooted in when that is an imported name or a loader call, else None."""
        base = _base(node)
        if isinstance(base, ast.Name) and base.id in self.names.imported:
            return f"imported {base.id!r}"
        if self.names.is_loader_call(base):
            return f"the module loaded by {ast.unparse(base)}"
        return None

    def _imported_namespace(self, node: ast.expr) -> str | None:
        """For ``m.__dict__`` or ``vars(m)`` with ``m`` rooted in an import: what ``m`` is."""
        if isinstance(node, ast.Attribute) and node.attr == "__dict__":
            return self._imported_root(node.value)
        if isinstance(node, ast.Call) and self.names.is_vars(node.func) and node.args:
            return self._imported_root(node.args[0])
        return None

    # G1 patterns

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            root = self._imported_root(node.value)
            if root is not None:
                verb = "deletes" if isinstance(node.ctx, ast.Del) else "assigns to"
                self._add(node, "attribute-assignment", f"{verb} {ast.unparse(node)}, an attribute of {root}")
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
            if self.names.is_sys_modules(node.value):
                self._add(node, "sys-modules-write", f"writes {ast.unparse(node)}")
            namespace = self._imported_namespace(node.value)
            if namespace is not None:
                self._add(
                    node, "attribute-assignment", f"writes {ast.unparse(node)}, the namespace of {namespace}"
                )
        self.generic_visit(node)

    def _target_is_self(self, target: ast.expr) -> bool:
        return self._self_is_instance() and isinstance(target, ast.Name) and target.id == "self"

    @staticmethod
    def _describe(node: ast.Call, target: ast.expr | None) -> str:
        """``setattr(x, name, ...) targets 'x' (not self)``: the call up to the attribute name."""
        shown = [ast.unparse(arg) for arg in node.args[:2]]
        target_text = ast.unparse(target) if target is not None else "nothing"
        return f"{ast.unparse(node.func)}({', '.join([*shown, '...'])}) targets {target_text!r} (not self)"

    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        if isinstance(node.op, ast.BitOr) and self.names.is_sys_modules(node.target):
            # ``sys.modules |= {...}`` merges in place; reported once, not also as an attribute store
            self._add(node, "sys-modules-write", f"merges into {ast.unparse(node.target)} with |=")
            self.visit(node.value)
            return
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        func = node.func
        if self.names.is_attr_setter(func):
            target = node.args[0] if node.args else None
            if target is None or not self._target_is_self(target):
                self._add(node, "setattr", self._describe(node, target))
        elif self.names.is_item_setter(func):
            first = node.args[0] if node.args else None
            if first is not None and self.names.is_sys_modules(first):
                self._add(node, "sys-modules-write", f"calls {ast.unparse(func)}({ast.unparse(first)}, ...)")
            elif first is not None and (namespace := self._imported_namespace(first)) is not None:
                self._add(
                    node,
                    "attribute-assignment",
                    f"calls {ast.unparse(func)}({ast.unparse(first)}, ...), a write into the namespace of "
                    f"{namespace}",
                )
        elif isinstance(func, ast.Attribute) and func.attr in _DUNDER_SETTERS:
            receiver = func.value
            is_super = (
                isinstance(receiver, ast.Call)
                and isinstance(receiver.func, ast.Name)
                and receiver.func.id == "super"
            )
            if is_super and isinstance(receiver, ast.Call) and (receiver.args or receiver.keywords):
                # ``super(T, obj)`` binds to any object; only a zero-argument super() is self
                self._add(node, "setattr", f"{ast.unparse(func)}(...) on a super() with arguments")
                self.generic_visit(node)
                return
            on_self = isinstance(receiver, ast.Name) and receiver.id == "self"
            if is_super or on_self:
                # a zero-argument super() is the instance only in a method; a self also in a
                # classmethod-like function that built it
                if not (self._in_method() if is_super else self._self_is_instance()):
                    self._add(node, "setattr", f"{ast.unparse(func)}(...) outside a method of its own class")
            else:
                target = node.args[0] if node.args else None
                if target is None or not self._target_is_self(target):
                    self._add(node, "setattr", self._describe(node, target))
        elif isinstance(func, ast.Attribute) and func.attr in _MAPPING_MUTATORS:
            if self.names.is_sys_modules(func.value):
                self._add(node, "sys-modules-write", f"calls {ast.unparse(func)}(...)")
            else:
                namespace = self._imported_namespace(func.value)
                if namespace is not None:
                    self._add(
                        node,
                        "attribute-assignment",
                        f"calls {ast.unparse(func)}(...), a write into the namespace of {namespace}",
                    )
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

    A file that cannot be parsed (syntax error, NUL byte, bad encoding) or scanned (nesting
    too deep for the parser or the recursive scan, no memory left) gives one ``unparsed``
    finding instead of raising.
    """
    try:
        tree = ast.parse(source, filename=str(path))
        scanner = _Scanner(path, tree)
        scanner.visit(tree)
    except (SyntaxError, ValueError) as exc:
        line = getattr(exc, "lineno", None) or 0
        return [Finding(path, line, "G1", "unparsed", f"cannot parse, so it is unchecked: {exc}")]
    except (RecursionError, MemoryError) as exc:
        detail = f"too deeply nested or too large to parse and scan, so it is unchecked: {type(exc).__name__}"
        return [Finding(path, 0, "G1", "unparsed", detail)]
    return sorted(scanner.findings)


# --- walking the trees and G2 ---------------------------------------------------------------


def _skipped(name: str) -> bool:
    return name == "__pycache__" or name.endswith(".egg-info")


def _walk(root: Path) -> list[tuple[Path, str]]:
    """Every folder, ``.py`` file and symlink under ``root`` with its kind (``dir``, ``file`` or
    ``symlink``), sorted, skipping caches and metadata.

    A symlink is listed (and reported) rather than followed. A folder that cannot be listed
    raises ``OSError``: ``Path.rglob`` would drop it silently (CPython 3.11 swallows
    ``PermissionError`` there, 3.13 any ``OSError``) and leave its files unchecked.
    """
    found: list[tuple[Path, str]] = []
    pending = [root]
    while pending:
        folder = pending.pop()
        with os.scandir(folder) as entries:  # raises for a folder it cannot list
            for entry in entries:
                if _skipped(entry.name):
                    continue
                path = folder / entry.name
                if entry.is_symlink():
                    found.append((path, "symlink"))
                elif entry.is_dir(follow_symlinks=False):
                    found.append((path, "dir"))
                    pending.append(path)
                elif entry.name.endswith(".py") and entry.is_file(follow_symlinks=False):
                    found.append((path, "file"))
    return sorted(found)


def _is_dir(path: Path) -> bool:
    """Whether ``path`` is a folder; unlike ``Path.is_dir``, an error other than "no such
    folder" (a ``PermissionError``) is raised, not read as False."""
    try:
        return stat.S_ISDIR(path.stat().st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return False


def _symlink_finding(path: Path) -> Finding:
    kind = "folder" if path.is_dir() else "file" if path.exists() else "dangling entry"
    detail = (
        f"{kind} {path.name!r} is a symbolic link, which the scan does not follow, so what it "
        "points to is unchecked; replace it with the real file or folder"
    )
    return Finding(path, 0, "G1", "symlink", detail)


def _patch_word(name: str) -> str | None:
    """The first patch word in ``name`` (the whole name first, then each word), or None."""
    words = [word.lower() for word in _WORD.findall(name)]
    return next((word for word in ("".join(words), *words) if word in PATCH_WORDS), None)


def _name_findings(path: Path, is_dir: bool) -> list[Finding]:
    name = path.name if is_dir else path.stem
    word = _patch_word(name)
    if word is None:
        return []
    kind = "package" if is_dir else "module"
    detail = (
        f"{kind} name {name!r} has the word {word!r} "
        "(hotfix, patch, monkeypatch, override or shim, or a plural)"
    )
    return [Finding(path, 0, "G2", "patch-module-name", detail)]


def default_roots(root: Path = ROOT) -> list[Path]:
    """Every ``packages/<name>/src`` folder under ``root``, sorted.

    Raises ``OSError`` when ``packages`` or a package folder cannot be read, rather than
    leaving that package out of the scan.
    """
    packages = root / "packages"
    if not _is_dir(packages):
        return []
    with os.scandir(packages) as entries:
        names = [entry.name for entry in entries]
    return sorted(src for name in names if _is_dir(src := packages / name / "src"))


def scan_roots(roots: Sequence[Path]) -> list[Finding]:
    """Scan each root for G1 and G2 findings.

    Raises ``FileNotFoundError`` for a missing root and lets any other ``OSError`` from listing a
    folder or reading a file escape. A file under two overlapping roots is reported once (the
    findings are a set; the column keeps two identical calls on one line apart).
    """
    findings: list[Finding] = []
    for root in roots:
        if not root.exists():
            raise FileNotFoundError(f"no such path: {root}")
        if root.is_file():
            findings.extend(_name_findings(root, is_dir=False))
            findings.extend(scan_source(root.read_bytes(), root))
            continue
        for path, kind in _walk(root):
            if kind == "symlink":
                findings.append(_symlink_finding(path))
                continue
            findings.extend(_name_findings(path, is_dir=kind == "dir"))
            if kind == "file":
                findings.extend(scan_source(path.read_bytes(), path))
    return sorted(set(findings))


# --- the allowlist --------------------------------------------------------------------------


def read_allowlist(path: Path) -> list[AllowEntry]:
    """Read ``<path> | <finding text> | <reason>`` lines; ``#`` lines and blank lines are skipped.

    Raises :class:`AllowlistError` for a file that is not UTF-8 and for a line with a missing
    field or an empty reason.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise AllowlistError(f"{path.name}: not UTF-8 ({exc.reason} at byte {exc.start})") from exc
    entries: list[AllowEntry] = []
    for number, raw in enumerate(text.splitlines(), start=1):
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
    """Drop the findings the entries allow, each entry exactly one; add a finding per unused entry."""
    unused = list(entries)
    kept: list[Finding] = []
    for finding in findings:
        shown = finding.shown_path(root)
        match = next((i for i, e in enumerate(unused) if e.path == shown and e.text == finding.text), None)
        if match is None:
            kept.append(finding)
        else:
            del unused[match]
    for entry in unused:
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
    try:
        roots: list[Path] = args.paths if args.paths else default_roots(root)
    except OSError as exc:  # packages/ or a package folder that cannot be read
        print(f"check_no_patch_layer: {exc}", file=sys.stderr)
        return 2
    if not roots:
        print(
            f"check_no_patch_layer: no packages/*/src folder under {root}, nothing to scan", file=sys.stderr
        )
        return 2
    allow: Path | None = args.allow
    if allow is None and not args.paths:
        candidate = root / "scripts" / "no_patch_layer_allow.txt"
        allow = candidate if candidate.is_file() else None
    try:
        findings = scan_roots(roots)
        entries = read_allowlist(allow) if allow is not None else []
    except (OSError, AllowlistError) as exc:  # a missing root, an unreadable file, a bad allowlist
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
