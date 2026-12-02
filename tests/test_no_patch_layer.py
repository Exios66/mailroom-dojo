"""Guardrails G1 and G2 (no patch layer, ADR-0010): the real workspace scans clean, every
planted pattern is reported (positive controls), and ordinary code is not (negative controls)."""

from __future__ import annotations

import keyword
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
    ("setattr-cls", "class A:\n    @classmethod\n    def set(cls, k, v):\n        setattr(cls, k, v)\n"),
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
]


@pytest.mark.parametrize("source", [s for _, s in NEGATIVE], ids=[i for i, _ in NEGATIVE])
def test_ordinary_code_is_not_reported(source: str) -> None:
    assert scan(source) == []


# --- property tests -------------------------------------------------------------------------

_IDENT = st.text(alphabet=string.ascii_lowercase, min_size=1, max_size=8).filter(
    lambda s: not keyword.iskeyword(s) and s not in {"self", "cls"}
)


@settings(max_examples=60, deadline=None)
@given(module=_IDENT, alias=_IDENT, attr=_IDENT)
def test_any_assignment_to_an_imported_name_is_reported(module: str, alias: str, attr: str) -> None:
    findings = scan(f"import {module} as {alias}\n\ndef install():\n    {alias}.{attr} = None\n")
    assert patterns(findings) == ["G1 attribute-assignment"]
    assert findings[0].line == 4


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
        "src/pkg/hotfix_judge.py:0: G2 patch-module-name: module name 'hotfix_judge' matches *hotfix*, "
        "*patch*, *override* or *shim*",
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
