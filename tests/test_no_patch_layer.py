"""Guardrails G1 and G2 (no patch layer, ADR-0014): the real workspace scans clean, every
planted pattern is reported (positive controls), and ordinary code is not (negative controls)."""

from __future__ import annotations

import ast
import keyword
import os
import string
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from check_no_patch_layer import (
    AllowlistError,
    Finding,
    apply_allowlist,
    default_roots,
    main,
    read_allowlist,
    scan_roots,
    scan_source,
)

ROOT = Path(__file__).resolve().parent.parent


def plant(root: Path, relative: str, text: str | bytes) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8")
    return path


def patterns(findings: list[Finding]) -> list[str]:
    return [f"{f.rule} {f.pattern}" for f in findings]


def scan(text: str) -> list[Finding]:
    return scan_source(text.encode("utf-8"), Path("m.py"))


# --- the real workspace -------------------------------------------------------------------


def test_the_real_workspace_scans_clean(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--root", str(ROOT)]) == 0
    out = capsys.readouterr().out
    assert out.startswith("check_no_patch_layer: 0 finding(s)")


def test_the_default_scan_covers_every_package_src_tree() -> None:
    roots = {p.parent.name for p in default_roots(ROOT)}
    present = {p.name for p in (ROOT / "packages").iterdir() if (p / "src").is_dir()}
    assert roots == present
    assert {"common", "record", "engine"} <= roots  # positive control: the glob found packages


def test_every_allowlist_entry_still_matches_a_real_finding() -> None:
    entries = read_allowlist(ROOT / "scripts/no_patch_layer_allow.txt")
    findings = scan_roots(default_roots(ROOT))
    assert findings, "positive control: the allowlisted findings exist"
    left = apply_allowlist(findings, entries, ROOT, "scripts/no_patch_layer_allow.txt")
    assert left == []


def test_no_engine_finding_is_allowlisted() -> None:
    entries = read_allowlist(ROOT / "scripts/no_patch_layer_allow.txt")
    assert entries  # positive control: the file was read
    assert [e for e in entries if e.path.startswith("packages/engine/")] == []


# --- G1 positive controls: one fixture per pattern, each must be reported -------------------

POSITIVE: list[tuple[str, str, str]] = [
    ("module-attr", "import json\njson.dumps = len\n", "G1 attribute-assignment"),
    ("module-attr-alias", "import os.path as p\np.join = max\n", "G1 attribute-assignment"),
    ("dotted-import", "import xml.etree\nxml.etree.parse = min\n", "G1 attribute-assignment"),
    ("from-import-class", "from decimal import Decimal\nDecimal.__str__ = repr\n", "G1 attribute-assignment"),
    ("nested-attr", "import logging\nlogging.Logger.info = print\n", "G1 attribute-assignment"),
    ("aug-assign", "import math\nmath.tau += 1\n", "G1 attribute-assignment"),
    ("ann-assign", "import math\nmath.tau: float = 1.0\n", "G1 attribute-assignment"),
    ("delete", "import math\ndel math.pi\n", "G1 attribute-assignment"),
    ("for-target", "import math\nfor math.e in [1]:\n    pass\n", "G1 attribute-assignment"),
    ("in-function", "def install():\n    import json\n    json.loads = eval\n", "G1 attribute-assignment"),
    (
        "import-module",
        "import importlib\nm = importlib.import_module('json')\nm.dumps = len\n",
        "G1 attribute-assignment",
    ),
    ("dunder-import", "m = __import__('json')\nm.dumps = len\n", "G1 attribute-assignment"),
    ("module-dict", "import json\njson.__dict__['dumps'] = len\n", "G1 attribute-assignment"),
    ("vars-module", "import json\nvars(json)['dumps'] = len\n", "G1 attribute-assignment"),
    ("setattr-module", "import json\nsetattr(json, 'dumps', len)\n", "G1 setattr"),
    ("setattr-param", "def install(target):\n    setattr(target, 'f', len)\n", "G1 setattr"),
    ("delattr", "import json\ndelattr(json, 'dumps')\n", "G1 setattr"),
    ("builtins-setattr", "import builtins, json\nbuiltins.setattr(json, 'dumps', len)\n", "G1 setattr"),
    ("object-setattr-other", "def f(obj):\n    object.__setattr__(obj, 'x', 1)\n", "G1 setattr"),
    (
        "object-setattr-self-outside-class",
        "def f(self):\n    object.__setattr__(self, 'x', 1)\n",
        "G1 setattr",
    ),
    (
        "object-setattr-self-in-nested-function",
        "class A:\n    def m(self):\n        def inner():\n            object.__setattr__(self, 'x', 1)\n",
        "G1 setattr",
    ),
    (
        "object-setattr-other-in-method",
        "class A:\n    def m(self, other):\n        object.__setattr__(other, 'x', 1)\n",
        "G1 setattr",
    ),
    ("type-setattr", "import json\ntype.__setattr__(json.JSONDecoder, 'x', 1)\n", "G1 setattr"),
    ("sys-modules-item", "import sys\nsys.modules['json'] = object()\n", "G1 sys-modules-write"),
    ("sys-modules-alias", "import sys as s\ns.modules['json'] = object()\n", "G1 sys-modules-write"),
    ("sys-modules-from", "from sys import modules\nmodules['json'] = object()\n", "G1 sys-modules-write"),
    ("sys-modules-del", "import sys\ndel sys.modules['json']\n", "G1 sys-modules-write"),
    ("sys-modules-update", "import sys\nsys.modules.update({'json': None})\n", "G1 sys-modules-write"),
    ("sys-modules-setdefault", "import sys\nsys.modules.setdefault('j', None)\n", "G1 sys-modules-write"),
    ("reload", "import importlib, json\nimportlib.reload(json)\n", "G1 importlib-reload"),
    ("reload-from", "from importlib import reload\nimport json\nreload(json)\n", "G1 importlib-reload"),
    ("reload-alias", "from importlib import reload as r\n", "G1 importlib-reload"),
    ("reload-handed-on", "import importlib\nf = importlib.reload\n", "G1 importlib-reload"),
    ("unittest-mock", "import unittest.mock\n", "G1 mock-import"),
    ("unittest-mock-from", "from unittest.mock import patch\n", "G1 mock-import"),
    ("unittest-import-mock", "from unittest import mock\n", "G1 mock-import"),
    ("mock", "import mock\n", "G1 mock-import"),
    ("mock-from", "from mock import MagicMock\n", "G1 mock-import"),
    ("unparsed", "def broken(:\n", "G1 unparsed"),
    # an importlib submodule import binds importlib too; an aliased reload is reported where called
    (
        "reload-submodule-import",
        "import importlib.util\nimport json\nimportlib.reload(json)\n",
        "G1 importlib-reload",
    ),
    (
        "reload-alias-called",
        "from importlib import reload as r\nimport json\nr(json)\n",
        "G1 importlib-reload",
    ),
    ("reload-rebound-importlib", "import importlib\nil = importlib\nil.reload(x)\n", "G1 importlib-reload"),
    # writes into an imported name's namespace through a mutating mapping method
    *[
        (f"{spelling}-{method}", f"import json\n{target}.{method}({args})\n", "G1 attribute-assignment")
        for spelling, target in (("module-dict", "json.__dict__"), ("vars-module", "vars(json)"))
        for method, args in (
            ("update", "dumps=len"),
            ("__setitem__", "'dumps', len"),
            ("setdefault", "'dumps', len"),
            ("pop", "'dumps'"),
            ("popitem", ""),
            ("clear", ""),
            ("__delitem__", "'dumps'"),
            ("__ior__", "{'dumps': len}"),
        )
    ],
    ("module-dict-del", "import json\ndel json.__dict__['dumps']\n", "G1 attribute-assignment"),
    (
        "from-import-dict-update",
        "from json import decoder\ndecoder.__dict__.update(x=1)\n",
        "G1 attribute-assignment",
    ),
    # an attribute assignment whose root is a loader call
    (
        "import-module-root",
        "import importlib\nimportlib.import_module('json').dumps = len\n",
        "G1 attribute-assignment",
    ),
    ("dunder-import-root", "__import__('json').dumps = len\n", "G1 attribute-assignment"),
    ("dunder-import-root-dict", "__import__('json').__dict__['dumps'] = len\n", "G1 attribute-assignment"),
    ("dunder-import-root-del", "del __import__('json').dumps\n", "G1 attribute-assignment"),
    (
        "import-module-from-alias-root",
        "from importlib import import_module as im\nim('json').dumps = len\n",
        "G1 attribute-assignment",
    ),
    (
        "rebound-loader",
        "import importlib\nload = importlib.import_module\nm = load('json')\nm.dumps = len\n",
        "G1 attribute-assignment",
    ),
    # importlib or builtins bound from a loader call: its loader and setters are followed
    (
        "importlib-from-loader-root",
        "il = __import__('importlib')\nil.import_module('json').dumps = len\n",
        "G1 attribute-assignment",
    ),
    (
        "importlib-from-loader-bound",
        "il = __import__('importlib')\nm = il.import_module('json')\nm.dumps = len\n",
        "G1 attribute-assignment",
    ),
    (
        "builtins-from-loader-setattr",
        "import importlib, json\nb = importlib.import_module('builtins')\nb.setattr(json, 'dumps', len)\n",
        "G1 setattr",
    ),
    # plain rebinding of an imported name, of sys or of sys.modules before the write
    ("rebound-module", "import json\nj = json\nj.dumps = len\n", "G1 attribute-assignment"),
    (
        "rebound-chain-out-of-order",
        "import json\n\ndef f():\n    k = j\n    k.dumps = len\n\nj = json\n",
        "G1 attribute-assignment",
    ),
    ("rebound-tuple", "import json, os\nj, o = json, os\nj.dumps = len\n", "G1 attribute-assignment"),
    ("rebound-walrus", "import json\nif (j := json):\n    j.dumps = len\n", "G1 attribute-assignment"),
    ("rebound-annotated", "import json\nj: object = json\nj.dumps = len\n", "G1 attribute-assignment"),
    ("rebound-dict", "import json\nj = json\nvars(j).update(dumps=len)\n", "G1 attribute-assignment"),
    ("rebound-sys-modules", "import sys\nm = sys.modules\nm['json'] = None\n", "G1 sys-modules-write"),
    (
        "rebound-from-sys-modules",
        "from sys import modules\nm = modules\nm.update({})\n",
        "G1 sys-modules-write",
    ),
    ("rebound-sys", "import sys\ns = sys\ns.modules['json'] = None\n", "G1 sys-modules-write"),
    # only self: a classmethod that writes its class at run time is a patch vector
    (
        "setattr-cls",
        "class A:\n    @classmethod\n    def set(cls, k, v):\n        setattr(cls, k, v)\n",
        "G1 setattr",
    ),
    (
        "cls-dunder-setattr",
        "class A:\n    @classmethod\n    def set(cls, k, v):\n        cls.__setattr__(k, v)\n",
        "G1 setattr",
    ),
    (
        "object-setattr-cls",
        "class A:\n    @classmethod\n    def set(cls, v):\n        object.__setattr__(cls, 'x', v)\n",
        "G1 setattr",
    ),
    # a first parameter named self is not the instance in a classmethod or staticmethod
    (
        "setattr-classmethod-self",
        "class A:\n    @classmethod\n    def set(self, k, v):\n        setattr(self, k, v)\n",
        "G1 setattr",
    ),
    (
        "object-setattr-classmethod-self",
        "class A:\n    @classmethod\n    def set(self, v):\n        object.__setattr__(self, 'x', v)\n",
        "G1 setattr",
    ),
    (
        "self-dunder-setattr-in-classmethod",
        "class A:\n    @builtins.classmethod\n    def set(self, k, v):\n        self.__setattr__(k, v)\n",
        "G1 setattr",
    ),
    (
        "super-setattr-in-classmethod",
        "class A:\n    @classmethod\n    def set(cls, k, v):\n        super().__setattr__(k, v)\n",
        "G1 setattr",
    ),
    (
        "setattr-staticmethod-self",
        "class A:\n    @staticmethod\n    def set(self, k, v):\n        setattr(self, k, v)\n",
        "G1 setattr",
    ),
    (
        "setattr-init-subclass-self",
        "class A:\n    def __init_subclass__(self, **kw):\n        setattr(self, 'x', 1)\n",
        "G1 setattr",
    ),
    # setattr and delattr under another name: rebound, imported from builtins, builtins aliased
    ("setattr-rebound", "import json\ns = setattr\ns(json, 'dumps', len)\n", "G1 setattr"),
    ("delattr-rebound", "import json\nd = delattr\nd(json, 'dumps')\n", "G1 setattr"),
    ("setattr-rebound-chain", "import json\ns = setattr\nt = s\nt(json, 'dumps', len)\n", "G1 setattr"),
    (
        "setattr-from-builtins",
        "from builtins import setattr as s\nimport json\ns(json, 'dumps', len)\n",
        "G1 setattr",
    ),
    (
        "delattr-from-builtins",
        "from builtins import delattr\nimport json\ndelattr(json, 'dumps')\n",
        "G1 setattr",
    ),
    ("builtins-aliased", "import builtins as b, json\nb.setattr(json, 'dumps', len)\n", "G1 setattr"),
    ("builtins-rebound", "import builtins, json\nb = builtins\nb.delattr(json, 'dumps')\n", "G1 setattr"),
    (
        "builtins-setattr-rebound",
        "import builtins, json\ns = builtins.setattr\ns(json, 'dumps', len)\n",
        "G1 setattr",
    ),
    ("object-setattr-rebound", "import json\ns = object.__setattr__\ns(json, 'dumps', len)\n", "G1 setattr"),
    # only a zero-argument super() inside a method counts as self
    (
        "super-with-arguments",
        "import types, json\nclass A:\n    def m(self):\n"
        "        super(types.ModuleType, json).__setattr__('dumps', len)\n",
        "G1 setattr",
    ),
    (
        "super-with-arguments-delattr",
        "import types, json\nclass A:\n    def m(self):\n"
        "        super(types.ModuleType, json).__delattr__('dumps')\n",
        "G1 setattr",
    ),
    # sys.modules merged in place with |= or __ior__
    ("sys-modules-ior", "import sys\nsys.modules |= {'json': None}\n", "G1 sys-modules-write"),
    ("sys-modules-from-ior", "from sys import modules\nmodules |= {'json': None}\n", "G1 sys-modules-write"),
    ("sys-modules-rebound-ior", "import sys\nm = sys.modules\nm |= {'json': None}\n", "G1 sys-modules-write"),
    ("sys-modules-ior-method", "import sys\nsys.modules.__ior__({'json': None})\n", "G1 sys-modules-write"),
    ("module-dict-ior", "import json\njson.__dict__ |= {'dumps': len}\n", "G1 attribute-assignment"),
    # the operator module's item setters on sys.modules or an imported name's namespace
    (
        "operator-setitem-sys-modules",
        "import operator, sys\noperator.setitem(sys.modules, 'json', None)\n",
        "G1 sys-modules-write",
    ),
    (
        "operator-delitem-sys-modules",
        "import operator, sys\noperator.delitem(sys.modules, 'json')\n",
        "G1 sys-modules-write",
    ),
    (
        "operator-ior-sys-modules",
        "import operator, sys\noperator.ior(sys.modules, {'json': None})\n",
        "G1 sys-modules-write",
    ),
    (
        "operator-dunder-setitem-sys-modules",
        "import operator, sys\noperator.__setitem__(sys.modules, 'json', None)\n",
        "G1 sys-modules-write",
    ),
    (
        "operator-setitem-module-dict",
        "import operator, json\noperator.setitem(json.__dict__, 'dumps', len)\n",
        "G1 attribute-assignment",
    ),
    (
        "operator-delitem-vars",
        "import operator, json\noperator.delitem(vars(json), 'dumps')\n",
        "G1 attribute-assignment",
    ),
    (
        "operator-aliased",
        "import operator as op, sys\nop.setitem(sys.modules, 'json', None)\n",
        "G1 sys-modules-write",
    ),
    (
        "operator-rebound",
        "import operator, sys\no = operator\no.setitem(sys.modules, 'j', None)\n",
        "G1 sys-modules-write",
    ),
    (
        "operator-setitem-from",
        "from operator import setitem\nimport sys\nsetitem(sys.modules, 'json', None)\n",
        "G1 sys-modules-write",
    ),
    (
        "operator-delitem-from-alias",
        "from operator import delitem as d\nimport json\nd(json.__dict__, 'dumps')\n",
        "G1 attribute-assignment",
    ),
    (
        "operator-setitem-rebound",
        "import operator, sys\nsi = operator.setitem\nsi(sys.modules, 'json', None)\n",
        "G1 sys-modules-write",
    ),
    (
        "private-operator",
        "import _operator, sys\n_operator.setitem(sys.modules, 'j', None)\n",
        "G1 sys-modules-write",
    ),
    # a loader method counts only on importlib or builtins (any alias) or a module a loader returned
    (
        "aliased-importlib-loader",
        "import importlib as il\nil.import_module('json').dumps = len\n",
        "G1 attribute-assignment",
    ),
    (
        "rebound-importlib-loader",
        "import importlib\nil = importlib\nm = il.import_module('json')\nm.dumps = len\n",
        "G1 attribute-assignment",
    ),
    (
        "builtins-dunder-import",
        "import builtins\nbuiltins.__import__('json').dumps = len\n",
        "G1 attribute-assignment",
    ),
    (
        "loader-through-loader",
        "__import__('importlib').import_module('json').dumps = len\n",
        "G1 attribute-assignment",
    ),
    (
        "loader-bound-through-loader",
        "load = __import__('importlib').import_module\nload('json').dumps = len\n",
        "G1 attribute-assignment",
    ),
    # the module name given by keyword binds importlib or builtins as well
    (
        "builtins-from-loader-keyword-setattr",
        "b = __import__(name='builtins')\nimport json\nb.setattr(json, 'dumps', len)\n",
        "G1 setattr",
    ),
    (
        "importlib-from-loader-keyword",
        "import importlib\nil = importlib.import_module(name='importlib')\n"
        "il.import_module('json').dumps = len\n",
        "G1 attribute-assignment",
    ),
    # vars under another name: rebound, imported from builtins, on builtins
    ("vars-rebound", "import json\nv = vars\nv(json)['loads'] = len\n", "G1 attribute-assignment"),
    (
        "vars-from-builtins",
        "from builtins import vars as v\nimport json\nv(json).update(dumps=len)\n",
        "G1 attribute-assignment",
    ),
    (
        "builtins-vars",
        "import builtins, json\nbuiltins.vars(json)['dumps'] = len\n",
        "G1 attribute-assignment",
    ),
    (
        "vars-rebound-operator",
        "import json, operator\nv = vars\nw = v\noperator.setitem(w(json), 'dumps', len)\n",
        "G1 attribute-assignment",
    ),
]


@pytest.mark.parametrize(
    ("source", "want"), [(s, w) for _, s, w in POSITIVE], ids=[i for i, _, _ in POSITIVE]
)
def test_each_planted_g1_pattern_is_reported(tmp_path: Path, source: str, want: str) -> None:
    src = tmp_path / "packages/demo/src"
    path = plant(src, "mailroom_demo/planted.py", source)
    findings = scan_roots([src])
    assert want in patterns(findings), findings
    assert all(f.path == path for f in findings)
    assert all(f.line >= 1 for f in findings)


def test_a_nul_byte_is_reported_not_raised() -> None:
    findings = scan_source(b"x = 1\x00\n", Path("m.py"))
    assert patterns(findings) == ["G1 unparsed"]


def test_a_too_deeply_nested_expression_is_reported_not_raised() -> None:
    source = "x = " + " + ".join(["1"] * 20_000) + "\n"
    findings = scan_source(source.encode("utf-8"), Path("m.py"))
    assert patterns(findings) == ["G1 unparsed"]
    assert "RecursionError" in findings[0].detail


def test_running_out_of_memory_while_parsing_is_reported_not_raised(monkeypatch: pytest.MonkeyPatch) -> None:
    def exhausted(*args: object, **kwargs: object) -> ast.Module:
        raise MemoryError

    monkeypatch.setattr(ast, "parse", exhausted)  # the scanner looks ast.parse up at call time
    findings = scan_source(b"x = 1\n", Path("m.py"))
    assert patterns(findings) == ["G1 unparsed"]
    assert "MemoryError" in findings[0].detail


def test_findings_name_the_line_and_the_enclosing_function() -> None:
    findings = scan("import json\n\n\nclass Installer:\n    def run(self):\n        json.dumps = len\n")
    assert [(f.line, f.text) for f in findings] == [
        (
            6,
            "G1 attribute-assignment: assigns to json.dumps, an attribute of imported 'json' "
            "in Installer.run",
        )
    ]


# --- G2 positive controls -------------------------------------------------------------------

G2_NAMES = [
    "mailroom_demo/hotfixes.py",
    "mailroom_demo/vendor_patch.py",
    "mailroom_demo/Overrides.py",
    "mailroom_demo/compat_shim.py",
    "mailroom_demo/hotfix/__init__.py",
    "mailroom_demo/patches/judge.py",
    "mailroom_demo/vendor_hotfixes.py",
    "mailroom_demo/patch_layer.py",
    "mailroom_demo/shim.py",
    "mailroom_demo/overrides.py",
    "mailroom_demo/monkeypatch_utils.py",
    "mailroom_demo/monkeypatches.py",
    "mailroom_demo/MonkeyPatches/__init__.py",
    "mailroom_demo/HotFix.py",
    "mailroom_demo/vendorPatch.py",
]


@pytest.mark.parametrize("relative", G2_NAMES)
def test_each_planted_g2_name_is_reported(tmp_path: Path, relative: str) -> None:
    src = tmp_path / "src"
    plant(src, relative, "x = 1\n")
    findings = scan_roots([src])
    assert patterns(findings) == ["G2 patch-module-name"], findings
    assert findings[0].line == 0


def test_g2_skips_caches_and_metadata_and_names_outside_the_root(tmp_path: Path) -> None:
    src = tmp_path / "patched_checkout/src"  # the root's own path is not a module name
    plant(src, "mailroom_demo/__pycache__/patch.cpython-311.py", "x = 1\n")
    plant(src, "mailroom_demo.egg-info/hotfix.py", "x = 1\n")
    plant(src, "mailroom_demo/data/patch.yaml", "x: 1\n")
    plant(src, "mailroom_demo/ok.py", "x = 1\n")
    assert scan_roots([src]) == []


@pytest.mark.parametrize(
    "relative",
    [
        "mailroom_demo/dispatch.py",
        "mailroom_demo/dispatcher.py",
        "mailroom_demo/dispatching/__init__.py",
        "mailroom_demo/overridden_by.py",
        "mailroom_demo/shimmer.py",
    ],
)
def test_g2_does_not_flag_a_word_that_only_contains_a_patch_word(tmp_path: Path, relative: str) -> None:
    src = tmp_path / "src"
    plant(src, relative, "x = 1\n")
    assert scan_roots([src]) == []


# --- negative controls: ordinary code is not reported ---------------------------------------

NEGATIVE: list[tuple[str, str]] = [
    ("plain", "import json\n\ndef dump(x):\n    return json.dumps(x)\n"),
    ("self-attr", "class A:\n    def __init__(self):\n        self.x = 1\n        self.y: int = 2\n"),
    (
        "frozen-dataclass-post-init",
        "from dataclasses import dataclass\n\n@dataclass(frozen=True)\nclass A:\n    xs: tuple[int, ...]\n"
        "    def __post_init__(self):\n        object.__setattr__(self, 'xs', tuple(self.xs))\n",
    ),
    ("own-class-attr-in-class", "class A:\n    count = 0\n    def bump(self):\n        A.count += 1\n"),
    ("own-class-attr-at-module", "class A:\n    pass\n\nA.label = 'a'\n"),
    ("setattr-self", "class A:\n    def set(self, k, v):\n        setattr(self, k, v)\n"),
    (
        "setattr-self-in-decorated-method",
        "import functools\nclass A:\n    @property\n    def x(self):\n        return 1\n\n    @x.setter\n"
        "    def x(self, v):\n        object.__setattr__(self, '_x', v)\n\n    @functools.cache\n"
        "    def y(self):\n        setattr(self, '_y', 1)\n",
    ),
    (
        "super-setattr",
        "class A:\n    def __setattr__(self, k, v):\n        super().__setattr__(k, v)\n",
    ),
    ("param-attr", "def f(obj):\n    obj.x = 1\n"),
    ("local-dict", "import json\nd = {}\nd['json'] = json\n"),
    ("read-sys-modules", "import sys\nm = sys.modules.get('json')\nhave = 'json' in sys.modules\n"),
    ("read-imported-attr", "import math\nx = math.pi\n"),
    ("importlib-other", "import importlib\nm = importlib.import_module('json')\nx = m.dumps\n"),
    ("unittest-other", "import unittest\nfrom unittest import TestCase\n"),
    ("other-mock-name", "import mockingbird\nfrom mockingbird import x\n"),
    ("relative-import", "from . import patch_helpers\nfrom .mock import x\n"),
    ("importlib-submodule-use", "import importlib.util\nspec = importlib.util.find_spec('json')\n"),
    ("read-namespace", "import json\nd = dict(json.__dict__)\nx = vars(json).get('dumps')\n"),
    (
        "read-through-rebinding",
        "import json, sys\nj = json\nx = j.dumps({})\nm = sys.modules\ny = m.get('json')\n",
    ),
    ("local-dict-update", "d = {}\nd.update(x=1)\nd.pop('x')\n"),
    ("rebound-plain-variable", "x = object()\ny = x\ny.attr = 2\n"),
    ("loader-result-read", "x = __import__('json').dumps({})\n"),
    ("vars-rebound-read", "import json\nv = vars\nx = v(json).get('dumps')\n"),
    (
        "own-import-module-method",
        "class Factory:\n    def import_module(self):\n        return object()\n\n\n"
        "record = Factory().import_module()\nrecord.value = 1\nFactory().import_module().other = 2\n",
    ),
    ("import-module-method-on-local-name", "f = Factory()\nr = f.import_module()\nr.value = 1\n"),
    # a local named self in a classmethod or __new__ is the instance it built (a frozen constructor)
    (
        "classmethod-local-self",
        "class A:\n    @classmethod\n    def build(cls, v):\n        self = cls()\n"
        "        object.__setattr__(self, 'v', v)\n        return self\n",
    ),
    (
        "new-local-self",
        "class A:\n    def __new__(cls, v):\n        self = super().__new__(cls)\n"
        "        object.__setattr__(self, 'v', v)\n        return self\n",
    ),
    (
        "classmethod-local-self-dunder-setattr",
        "class A:\n    @classmethod\n    def build(cls, v):\n        self = cls()\n"
        "        self.__setattr__('v', v)\n        setattr(self, 'w', v)\n        return self\n",
    ),
    (
        "setattr-alias-on-self",
        "class A:\n    def m(self):\n        s = setattr\n        s(self, 'x', 1)\n",
    ),
    ("local-dict-ior", "d = {}\nd |= {'k': 1}\nd.__ior__({'j': 2})\n"),
    (
        "operator-on-local-dict",
        "import operator\nd = {}\noperator.setitem(d, 'k', 1)\noperator.delitem(d, 'k')\n",
    ),
    ("operator-other", "import operator\nx = operator.add(1, 2)\nf = operator.itemgetter(0)\n"),
    ("operator-read-sys-modules", "import operator, sys\nm = operator.getitem(sys.modules, 'json')\n"),
]


@pytest.mark.parametrize("source", [s for _, s in NEGATIVE], ids=[i for i, _ in NEGATIVE])
def test_ordinary_code_is_not_reported(source: str) -> None:
    assert scan(source) == []


# --- property tests -------------------------------------------------------------------------

#: Names the scanner treats specially (a mock import, the targets setattr may write, the
#: modules and builtins it tracks): a drawn identifier is never one of them, so the
#: properties below hold exactly.
_SPECIAL = frozenset(
    {"self", "cls", "mock", "unittest", "sys", "modules", "importlib", "reload", "builtins", "vars"}
    | {"setattr", "delattr", "import_module", "__import__", "super", "object"}
    | {"operator", "setitem", "delitem", "ior"}
)
_IDENT = st.text(alphabet=string.ascii_lowercase, min_size=1, max_size=8).filter(
    lambda s: not keyword.iskeyword(s) and s not in _SPECIAL
)


@settings(max_examples=60, deadline=None)
@given(module=_IDENT, alias=_IDENT, attr=_IDENT)
def test_any_assignment_to_an_imported_name_is_reported(module: str, alias: str, attr: str) -> None:
    findings = scan(f"import {module} as {alias}\n\ndef install():\n    {alias}.{attr} = None\n")
    assert patterns(findings) == ["G1 attribute-assignment"]
    assert findings[0].line == 4


@settings(max_examples=60, deadline=None)
@given(
    names=st.lists(_IDENT, min_size=2, max_size=5, unique=True).flatmap(
        lambda names: st.tuples(st.just(names), st.permutations(range(len(names) - 1)))
    ),
    attr=_IDENT,
)
def test_any_chain_of_plain_rebindings_of_an_imported_name_is_followed(
    names: tuple[list[str], list[int]], attr: str
) -> None:
    chain, order = names
    rebindings = [f"{chain[i + 1]} = {chain[i]}\n" for i in order]  # written in any order
    source = (
        f"import {chain[0]}\n" + "".join(rebindings) + f"\ndef install():\n    {chain[-1]}.{attr} = None\n"
    )
    assert patterns(scan(source)) == ["G1 attribute-assignment"]


@settings(max_examples=60, deadline=None)
@given(name=_IDENT, attr=_IDENT)
def test_any_assignment_to_a_parameter_or_self_is_not_reported(name: str, attr: str) -> None:
    source = f"class A:\n    def m(self, {name}_p):\n        self.{attr} = 1\n        {name}_p.{attr} = 2\n"
    assert scan(source) == []


# --- the allowlist --------------------------------------------------------------------------


def test_an_allowlist_entry_drops_exactly_its_finding_and_a_stale_one_is_reported(tmp_path: Path) -> None:
    src = tmp_path / "src"
    plant(src, "m.py", "import json\njson.dumps = len\njson.loads = eval\n")
    allow = plant(
        tmp_path,
        "allow.txt",
        "# comment\n\n"
        "src/m.py | G1 attribute-assignment: assigns to json.dumps, an attribute of imported 'json' in "
        "<module> | test reason\n"
        "src/gone.py | G1 setattr: whatever | an entry that matches nothing\n",
    )
    assert main(["--root", str(tmp_path), "--paths", str(src), "--allow", str(allow)]) == 1
    findings = apply_allowlist(scan_roots([src]), read_allowlist(allow), tmp_path, "allow.txt")
    assert [f.render(tmp_path) for f in findings] == [
        "allow.txt:4: G1 stale-allowlist-entry: src/gone.py | G1 setattr: whatever matches no finding; "
        "delete the entry",
        "src/m.py:3: G1 attribute-assignment: assigns to json.loads, an attribute of imported 'json' "
        "in <module>",
    ]


_STAMP_ENTRY = (
    "src/m.py | G1 setattr: setattr(record, key, ...) targets 'record' (not self) in stamp | test reason\n"
)


@pytest.mark.parametrize(("entries", "left"), [(1, 2), (2, 1), (3, 0)])
def test_each_allowlist_entry_absorbs_exactly_one_finding(tmp_path: Path, entries: int, left: int) -> None:
    src = tmp_path / "src"
    plant(
        src,
        "m.py",
        "def stamp(record, key, n):\n"
        "    setattr(record, key, n)\n"
        "    setattr(record, key, n)\n"
        "    setattr(record, key, n)\n",
    )
    allow = plant(tmp_path, "allow.txt", _STAMP_ENTRY * entries)
    findings = apply_allowlist(scan_roots([src]), read_allowlist(allow), tmp_path, "allow.txt")
    assert patterns(findings) == ["G1 setattr"] * left
    assert main(["--root", str(tmp_path), "--paths", str(src), "--allow", str(allow)]) == (1 if left else 0)


def test_two_identical_calls_on_one_line_are_two_findings_and_need_two_entries(tmp_path: Path) -> None:
    src = tmp_path / "src"
    plant(src, "m.py", "def stamp(record, key):\n    setattr(record, key, 1); setattr(record, key, 2)\n")
    findings = scan_roots([src])
    assert [(f.pattern, f.line) for f in findings] == [("setattr", 2), ("setattr", 2)]
    assert findings[0].text == findings[1].text  # the allowlist text stays line- and column-free
    allow = plant(tmp_path, "allow.txt", _STAMP_ENTRY)
    left = apply_allowlist(findings, read_allowlist(allow), tmp_path, "allow.txt")
    assert patterns(left) == ["G1 setattr"]
    assert main(["--root", str(tmp_path), "--paths", str(src), "--allow", str(allow)]) == 1


def test_overlapping_roots_report_each_finding_once(tmp_path: Path) -> None:
    src = tmp_path / "src"
    plant(src, "pkg/m.py", "import json\njson.dumps = len\n")
    assert patterns(scan_roots([src, src / "pkg", src / "pkg/m.py"])) == ["G1 attribute-assignment"]


def test_an_identical_entry_beyond_the_findings_is_stale(tmp_path: Path) -> None:
    src = tmp_path / "src"
    plant(src, "m.py", "def stamp(record, key, n):\n    setattr(record, key, n)\n")
    allow = plant(tmp_path, "allow.txt", _STAMP_ENTRY * 2)
    findings = apply_allowlist(scan_roots([src]), read_allowlist(allow), tmp_path, "allow.txt")
    assert [(f.pattern, f.line) for f in findings] == [("stale-allowlist-entry", 2)]


def test_an_allowlist_that_is_not_utf8_is_refused(tmp_path: Path) -> None:
    allow = plant(tmp_path, "allow.txt", b"src/m.py | G1 setattr: x | caf\xe9\n")
    with pytest.raises(AllowlistError, match=r"allow\.txt: not UTF-8"):
        read_allowlist(allow)
    plant(tmp_path, "src/ok.py", "x = 1\n")
    assert main(["--root", str(tmp_path), "--paths", str(tmp_path / "src"), "--allow", str(allow)]) == 2


@pytest.mark.parametrize(
    "line",
    ["src/m.py | G1 setattr: x", "src/m.py | G1 setattr: x | ", " | G1 setattr: x | reason", "just text"],
)
def test_an_allowlist_line_without_three_fields_is_refused(tmp_path: Path, line: str) -> None:
    allow = plant(tmp_path, "allow.txt", line + "\n")
    with pytest.raises(AllowlistError, match="allow.txt:1"):
        read_allowlist(allow)
    plant(tmp_path, "src/ok.py", "x = 1\n")
    assert main(["--root", str(tmp_path), "--paths", str(tmp_path / "src"), "--allow", str(allow)]) == 2


# --- the command line -----------------------------------------------------------------------


def test_cli_prints_one_line_per_finding_and_exits_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    src = tmp_path / "src"
    plant(src, "pkg/hotfix_judge.py", "import sys\nsys.modules['x'] = None\n")
    assert main(["--root", str(tmp_path), "--paths", str(src)]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert lines == [
        "src/pkg/hotfix_judge.py:0: G2 patch-module-name: module name 'hotfix_judge' has the word 'hotfix' "
        "(hotfix, patch, monkeypatch, override or shim, or a plural)",
        "src/pkg/hotfix_judge.py:2: G1 sys-modules-write: writes sys.modules['x'] in <module>",
        "check_no_patch_layer: 2 finding(s) in 1 root(s), 0 allowlist entries",
    ]


def test_cli_exit_codes_for_clean_and_missing_roots(tmp_path: Path) -> None:
    plant(tmp_path, "src/ok.py", "x = 1\n")
    assert main(["--root", str(tmp_path), "--paths", str(tmp_path / "src")]) == 0
    assert main(["--root", str(tmp_path), "--paths", str(tmp_path / "missing")]) == 2


def test_the_default_scan_reads_packages_src_under_root(tmp_path: Path) -> None:
    plant(tmp_path, "packages/demo/src/mailroom_demo/a.py", "import json\njson.dumps = len\n")
    plant(tmp_path, "packages/demo/tests/test_a.py", "from unittest import mock\n")  # tests are not scanned
    assert main(["--root", str(tmp_path)]) == 1
    plant(tmp_path, "packages/demo/src/mailroom_demo/a.py", "import json\n")
    assert main(["--root", str(tmp_path)]) == 0


def test_a_default_scan_that_finds_no_package_src_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    plant(tmp_path, "packages/demo/tests/test_a.py", "x = 1\n")  # a package without src/
    assert main(["--root", str(tmp_path)]) == 2
    err = capsys.readouterr().err.splitlines()
    assert len(err) == 1 and "no packages/*/src" in err[0]
    plant(tmp_path, "packages/demo/src/mailroom_demo/a.py", "x = 1\n")  # positive control
    assert main(["--root", str(tmp_path)]) == 0


# --- unreadable inputs and symlinks ----------------------------------------------------------


def test_an_allowlist_that_is_a_folder_exits_2_with_one_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    plant(tmp_path, "src/ok.py", "x = 1\n")
    folder = tmp_path / "allow.d"
    folder.mkdir()
    assert main(["--root", str(tmp_path), "--paths", str(tmp_path / "src"), "--allow", str(folder)]) == 2
    err = capsys.readouterr().err.splitlines()
    assert len(err) == 1 and err[0].startswith("check_no_patch_layer: ")


def test_an_unreadable_source_file_exits_2_with_one_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    src = tmp_path / "src"
    plant(src, "ok.py", "x = 1\n")
    locked = plant(src, "locked.py", "x = 1\n")
    real_read_bytes = Path.read_bytes

    def read_bytes(self: Path) -> bytes:  # the fault, injected where the scanner reads at call time
        if self == locked:
            raise PermissionError(13, "Permission denied", str(self))
        return real_read_bytes(self)

    assert main(["--root", str(tmp_path), "--paths", str(src)]) == 0  # positive control: readable
    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    assert main(["--root", str(tmp_path), "--paths", str(src)]) == 2
    err = capsys.readouterr().err.splitlines()
    assert len(err) == 1 and "Permission denied" in err[0]


def _refuse(monkeypatch: pytest.MonkeyPatch, name: str, locked: Path) -> None:
    """Inject a PermissionError into ``os.<name>`` (``scandir`` or ``stat``) for one path only."""
    real = getattr(os, name)

    def refusing(path: object = ".", *args: object, **kwargs: object) -> object:
        if isinstance(path, (str, os.PathLike)) and Path(path) == locked:
            raise PermissionError(13, "Permission denied", str(path))
        return real(path, *args, **kwargs)

    monkeypatch.setattr(os, name, refusing)  # looked up at call time by the walk and pathlib


def test_an_unlistable_source_folder_exits_2_with_one_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Path.rglob drops a folder it cannot list (CPython 3.11 swallows PermissionError there,
    # 3.13 any OSError), which would leave its files unchecked behind a clean result.
    src = tmp_path / "src"
    plant(src, "ok.py", "x = 1\n")
    plant(src, "locked/hidden.py", "x = 1\n")
    assert main(["--root", str(tmp_path), "--paths", str(src)]) == 0  # positive control: readable
    _refuse(monkeypatch, "scandir", src / "locked")
    assert main(["--root", str(tmp_path), "--paths", str(src)]) == 2
    err = capsys.readouterr().err.splitlines()
    assert len(err) == 1 and "Permission denied" in err[0]


@pytest.mark.parametrize(
    ("call", "locked"),
    [("scandir", "packages"), ("stat", "packages/other/src")],
    ids=["packages-unlistable", "package-src-unreadable"],
)
def test_a_default_scan_that_cannot_read_a_package_folder_exits_2(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    call: str,
    locked: str,
) -> None:
    plant(tmp_path, "packages/demo/src/mailroom_demo/a.py", "x = 1\n")
    plant(tmp_path, "packages/other/src/mailroom_other/a.py", "x = 1\n")
    assert main(["--root", str(tmp_path)]) == 0  # positive control: readable
    _refuse(monkeypatch, call, tmp_path / locked)
    assert main(["--root", str(tmp_path)]) == 2
    err = capsys.readouterr().err.splitlines()
    assert len(err) == 1 and "Permission denied" in err[0]


@pytest.mark.parametrize("mode", [0o000, 0o300, 0o444], ids=["no-access", "not-listable", "not-searchable"])
def test_a_source_folder_without_permissions_exits_2(tmp_path: Path, mode: int) -> None:
    src = tmp_path / "src"
    plant(src, "ok.py", "x = 1\n")
    locked = src / "locked"
    plant(locked, "hidden.py", "x = 1\n")
    assert main(["--root", str(tmp_path), "--paths", str(src)]) == 0  # positive control: readable
    locked.chmod(mode)
    try:
        if os.access(locked, os.R_OK | os.X_OK):  # root with CAP_DAC_OVERRIDE ignores the mode
            pytest.skip("folder permissions do not bind here; the injected-fault tests above cover it")
        assert main(["--root", str(tmp_path), "--paths", str(src)]) == 2
    finally:
        locked.chmod(0o755)


def _symlink(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target, target_is_directory=target.is_dir())
    except (OSError, NotImplementedError) as exc:  # pragma: no cover - platform dependent
        pytest.skip(f"symlinks not supported here: {exc}")


def test_every_symlink_under_a_root_is_reported(tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    target = plant(elsewhere, "hidden.py", "import json\njson.dumps = len\n")
    src = tmp_path / "src"
    plant(src, "pkg/ok.py", "x = 1\n")
    _symlink(src / "pkg/linked_folder", elsewhere)
    _symlink(src / "pkg/linked_file.py", target)
    _symlink(src / "pkg/dangling", tmp_path / "missing")
    findings = scan_roots([src])
    assert [(f.rule, f.pattern, f.path.name) for f in findings] == [
        ("G1", "symlink", "dangling"),
        ("G1", "symlink", "linked_file.py"),
        ("G1", "symlink", "linked_folder"),
    ]
    assert all("symbolic link" in f.detail for f in findings)
    assert all(str(tmp_path) not in f.text for f in findings)  # the link target is not printed
    assert main(["--root", str(tmp_path), "--paths", str(src)]) == 1
