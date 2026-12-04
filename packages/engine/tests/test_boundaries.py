"""mailroom_engine imports common, dictionaries and record and no other workspace package.

Derived from ``packages/record/tests/test_boundaries.py`` (dynamic imports included), with
the engine's forbidden list and two additions the record copy lacks: a loader fetched by
``getattr`` with a constant name, and a loader stored in an attribute (a rebound target).
The launcher composes the engine; the Dojo, the labels and the desk never come in through an
import (the desk's node loads through an entry point, step E3).
"""

from __future__ import annotations

import ast
from importlib.metadata import version
from pathlib import Path

import pytest

import mailroom_engine

SRC = Path(mailroom_engine.__file__).parent
FORBIDDEN = ("mailroom_dojo", "mailroom_labels", "mailroom_desk", "mailroom_launcher")
ALLOWED = frozenset({"mailroom_common", "mailroom_dictionaries", "mailroom_record", "mailroom_engine"})
_LOADERS = frozenset({"__import__", "import_module"})


def imports_in_tree(root: Path) -> list[str]:
    """Return every absolute module name imported by any .py file under root.

    Dynamic imports count too: ``__import__`` and ``importlib.import_module`` under any
    spelling (``builtins.__import__``, an alias from ``import ... as`` or
    ``from ... import ... as``, ``getattr(importlib, "import_module")`` with the name as a
    string constant, a name the function was assigned to), with the module name
    given by position or as ``name=``. A string constant is a name; any other argument, or
    the function handed on without being called or stored anywhere but a plain name, cannot
    be checked statically and is reported as ``<dynamic>``. Known gaps include a ``getattr``
    whose attribute name is not a string constant, ``getattr`` aliased or qualified
    (``g = getattr``, ``builtins.getattr``), reflection through ``__dict__`` or ``vars``
    (``vars(importlib)["import_module"]``), and ``exec`` or ``eval`` of a string.
    """
    found: list[str] = []
    for path in sorted(root.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        loaders = _loader_names(tree)
        called: set[int] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                found.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                found.append(node.module)
            elif isinstance(node, ast.Call) and _is_loader(node.func, loaders):
                called.add(id(node.func))
                found.append(_module_arg(node))
        rebound = _rebound_values(tree)
        for node in ast.walk(tree):
            # A loader referenced but not called here: handed on (map, a callback), so
            # whatever it loads cannot be checked. A plain rebinding is followed instead.
            if _is_loader(node, loaders) and id(node) not in called and id(node) not in rebound:
                found.append("<dynamic>")
    return found


def _is_loader(node: ast.AST, names: set[str]) -> bool:
    if isinstance(node, ast.Name):
        return node.id in names and isinstance(node.ctx, ast.Load)
    if isinstance(node, ast.Call):  # getattr(importlib, "import_module")
        return (
            isinstance(node.func, ast.Name)
            and node.func.id == "getattr"
            and len(node.args) >= 2
            and isinstance(node.args[1], ast.Constant)
            and node.args[1].value in _LOADERS
        )
    return isinstance(node, ast.Attribute) and node.attr in _LOADERS


def _module_arg(call: ast.Call) -> str:
    arg = call.args[0] if call.args else next((k.value for k in call.keywords if k.arg == "name"), None)
    return arg.value if isinstance(arg, ast.Constant) and isinstance(arg.value, str) else "<dynamic>"


def _rebound_values(tree: ast.AST) -> set[int]:
    """The ids of the values of plain assignments (``x = value``, ``x: T = value``) whose every
    target is a plain name, the only kind ``_loader_names`` follows. A value also stored in an
    attribute, an item or a tuple (``holder.load = __import__``) is not counted, so a loader
    stored there is reported as ``<dynamic>``."""
    out: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets = [node.target]
        else:
            continue
        if all(isinstance(t, ast.Name) for t in targets):
            out.add(id(node.value))
    return out


def _loader_names(tree: ast.AST) -> set[str]:
    """Every name bound to ``__import__`` or ``import_module`` in a module, to a fixpoint."""
    names = set(_LOADERS)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level == 0:
            names.update(a.asname for a in node.names if a.name in _LOADERS and a.asname)
    changed = True
    while changed:
        changed = False
        for node in ast.walk(tree):
            targets: list[ast.expr]
            if isinstance(node, ast.Assign):
                targets, value = node.targets, node.value
            elif isinstance(node, ast.AnnAssign) and node.value is not None:
                targets, value = [node.target], node.value
            else:
                continue
            if _is_loader(value, names):
                for t in targets:
                    if isinstance(t, ast.Name) and t.id not in names:
                        names.add(t.id)
                        changed = True
    return names


def _workspace(names: list[str]) -> set[str]:
    return {m.split(".")[0] for m in names if m.split(".")[0].startswith("mailroom_")}


def test_engine_imports_no_forbidden_sibling_package() -> None:
    offenders = [m for m in imports_in_tree(SRC) if m.split(".")[0] in FORBIDDEN]
    assert offenders == []


def test_engine_imports_only_common_dictionaries_and_record() -> None:
    assert _workspace(imports_in_tree(SRC)) - ALLOWED == set()


def test_engine_has_no_import_that_cannot_be_checked() -> None:
    assert "<dynamic>" not in imports_in_tree(SRC)


def test_the_walker_reads_the_engine_source() -> None:
    # Positive control: the tree is the installed package and holds its own module.
    assert (SRC / "__init__.py").is_file()
    assert "__future__" in imports_in_tree(SRC)


@pytest.mark.parametrize("forbidden", FORBIDDEN)
def test_a_planted_forbidden_import_is_caught(tmp_path: Path, forbidden: str) -> None:
    # Positive control for each forbidden package, in each import spelling.
    (tmp_path / "a.py").write_text(f"import {forbidden}.x\n", encoding="utf-8")
    (tmp_path / "b.py").write_text(f"from {forbidden} import y\n", encoding="utf-8")
    (tmp_path / "c.py").write_text(
        f"import importlib\nimportlib.import_module('{forbidden}.z')\n", encoding="utf-8"
    )
    found = [m for m in imports_in_tree(tmp_path) if m.split(".")[0] in FORBIDDEN]
    assert found == [f"{forbidden}.x", forbidden, f"{forbidden}.z"]


def test_imports_in_tree_sees_dynamic_imports(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text(
        "import importlib\n"
        "from importlib import import_module\n"
        "__import__('mailroom_dojo.a')\n"
        "importlib.import_module('mailroom_desk.b')\n"
        "import_module('mailroom_labels')\n"
        "importlib.import_module(name)\n",
        encoding="utf-8",
    )
    found = imports_in_tree(tmp_path)
    assert found == [
        "importlib",
        "importlib",
        "mailroom_dojo.a",
        "mailroom_desk.b",
        "mailroom_labels",
        "<dynamic>",
    ]


@pytest.mark.parametrize(
    ("source", "want"),
    [
        ("import importlib\nimportlib.import_module(name='mailroom_dojo.k')\n", "mailroom_dojo.k"),
        ("from importlib import import_module as im\nim('mailroom_labels.a')\n", "mailroom_labels.a"),
        ("from builtins import __import__ as imp\nimp('mailroom_launcher.a')\n", "mailroom_launcher.a"),
        ("import importlib\nload = importlib.import_module\nload('mailroom_desk.c')\n", "mailroom_desk.c"),
        ("load = __import__\nagain = load\nagain('mailroom_dojo.c')\n", "mailroom_dojo.c"),
        ("import builtins as b\nb.__import__(name='mailroom_dojo.d')\n", "mailroom_dojo.d"),
        ("import importlib\nimportlib.import_module(name=n)\n", "<dynamic>"),
        ("import importlib\nlist(map(importlib.import_module, names))\n", "<dynamic>"),
        # a loader fetched by getattr with a constant name
        ("import importlib\ngetattr(importlib, 'import_module')('mailroom_dojo.e')\n", "mailroom_dojo.e"),
        (
            "import importlib\nload = getattr(importlib, 'import_module')\nload('mailroom_desk.f')\n",
            "mailroom_desk.f",
        ),
        ("import builtins\ngetattr(builtins, '__import__')(name='mailroom_labels.g')\n", "mailroom_labels.g"),
        ("import importlib\nhooks = [getattr(importlib, 'import_module')]\n", "<dynamic>"),
        # a loader stored anywhere but a plain name cannot be followed
        (
            "import types\nholder = types.SimpleNamespace()\nholder.load = __import__\n"
            "holder.load('mailroom_dojo')\n",
            "<dynamic>",
        ),
        ("import importlib\nholder.load: object = importlib.import_module\n", "<dynamic>"),
        ("load = holder.x = __import__\nload('mailroom_dojo.h')\n", "<dynamic>"),
        ("table['load'] = __import__\n", "<dynamic>"),
    ],
)
def test_imports_in_tree_sees_every_spelling_of_a_dynamic_import(
    tmp_path: Path, source: str, want: str
) -> None:
    (tmp_path / "a.py").write_text(source, encoding="utf-8")
    assert want in imports_in_tree(tmp_path)
    if want != "<dynamic>":
        assert "<dynamic>" not in imports_in_tree(tmp_path)


def test_package_version_matches_the_installed_metadata() -> None:
    assert mailroom_engine.__version__ == version("mailroom-engine")


def test_public_surface_is_empty_until_e2() -> None:
    # E1 is the scaffold. A public name arrives with the step that builds and tests it; G4
    # (engine plan) later forbids any rule-registration function in this list.
    assert mailroom_engine.__all__ == []
