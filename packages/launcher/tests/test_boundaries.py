"""mailroom_launcher may import every workspace package, and never the sandbox (ADR-0029).

The launcher is the one package that composes the others (``scripts/check_boundaries.py``,
row ``launcher``). The sandbox bridge reaches ``local-mailroom-sandbox`` only through its
command line and run folders, so no source file imports ``mailroom_sandbox`` or names it in
a string a loader could use.
"""

from __future__ import annotations

import ast
from pathlib import Path

import mailroom_launcher

SRC = Path(mailroom_launcher.__file__).parent
WORKSPACE = frozenset(
    {
        "mailroom_common",
        "mailroom_dictionaries",
        "mailroom_record",
        "mailroom_labels",
        "mailroom_desk",
        "mailroom_dojo",
        "mailroom_engine",
        "mailroom_launcher",
    }
)


def _mailroom_imports_and_names(root: Path) -> tuple[set[str], set[str]]:
    imported: set[str] = set()
    named: set[str] = set()
    for path in sorted(root.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                imported.add(node.module.split(".")[0])
            elif (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and "mailroom_sandbox" in node.value
            ):
                named.add(path.name)
    return {name for name in imported if name.startswith("mailroom")}, named


def test_the_launcher_imports_only_workspace_packages_and_never_the_sandbox() -> None:
    imported, named = _mailroom_imports_and_names(SRC)
    assert imported <= WORKSPACE, sorted(imported - WORKSPACE)
    assert "mailroom_sandbox" not in imported
    assert not named, f"a string names mailroom_sandbox in {sorted(named)}"


def test_the_scan_sees_a_planted_sandbox_import(tmp_path: Path) -> None:
    (tmp_path / "planted.py").write_text(
        "import mailroom_sandbox.job\nx = 'mailroom_sandbox'\n", encoding="utf-8"
    )
    imported, named = _mailroom_imports_and_names(tmp_path)
    assert "mailroom_sandbox" in imported
    assert named == {"planted.py"}
