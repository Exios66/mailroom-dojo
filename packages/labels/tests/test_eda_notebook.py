"""docs/notebooks/label-eda/label-eda.ipynb: the committed label EDA notebook.

Guards (the notebook is public and never executed in CI): it is valid nbformat 4 JSON; it is
committed without outputs or execution counts (outputs would carry label counts of a moment and
could carry values); it holds no machine path; its code calls ``mailroom_labels.eda`` and defines
no function of its own (the analyses live in the tested module); it reads no digest list at a fixed
position (a revision with fewer rows would raise); and its write step is off unless a person turns
it on.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[3]
NOTEBOOK = ROOT / "docs/notebooks/label-eda/label-eda.ipynb"
MACHINE_PATH = re.compile(
    r"/(?:home|Users|private/tmp|tmp|var/folders|mnt)/|[A-Za-z]:\\\\(?:Users|Documents)"
)


def _notebook(path: Path = NOTEBOOK) -> dict[str, Any]:
    return dict(json.loads(path.read_text(encoding="utf-8")))


def _source(cell: dict[str, Any]) -> str:
    return "".join(cell["source"])


def problems(nb: dict[str, Any]) -> list[str]:
    """Every rule the committed notebook breaks (empty when clean)."""
    found = []
    if nb.get("nbformat") != 4:
        found.append("not nbformat 4")
    code = [c for c in nb["cells"] if c["cell_type"] == "code"]
    for i, cell in enumerate(nb["cells"]):
        if cell.get("outputs"):
            found.append(f"cell {i} has outputs")
        if cell.get("execution_count") is not None:
            found.append(f"cell {i} has an execution count")
        if MACHINE_PATH.search(_source(cell)):
            found.append(f"cell {i} names a machine path")
    if any(re.search(r"^\s*def \w+\(", _source(c), re.M) for c in code):
        found.append("a code cell defines a function")
    if any(re.search(r"\]\[-?\d+\]", _source(c)) for c in code):
        # Regression (PR #90 review): ``dp["deal_points"][2]`` raised IndexError on a revision
        # with fewer than three answered deal points; the module picks such rows instead.
        found.append("a code cell reads a digest list at a fixed position")
    if not any("mailroom_labels.eda" in _source(c) for c in code):
        found.append("no cell calls mailroom_labels.eda")
    flags = [m.group(1) for c in code for m in re.finditer(r"^WRITE_NEW_LABEL_SET = (\w+)", _source(c), re.M)]
    if flags != ["False"]:
        found.append(f"the write flag is not off once: {flags}")
    return found


def test_the_committed_notebook_is_clean() -> None:
    assert problems(_notebook()) == []


@pytest.mark.parametrize(
    ("edit", "problem"),
    [
        (
            lambda c: c.update(outputs=[{"output_type": "stream", "name": "stdout", "text": ["1"]}]),
            "has outputs",
        ),
        (lambda c: c.update(execution_count=3), "execution count"),
        (lambda c: c.update(source=["ROOT = '/" + "home/someone/repo'\n"]), "machine path"),
        (lambda c: c.update(source=["def helper(x):\n", "    return x\n"]), "defines a function"),
        (lambda c: c.update(source=["WRITE_NEW_LABEL_SET = True\n"]), "write flag"),
        (lambda c: c.update(source=['POINT = dp["deal_points"][2]["deal_point"]\n']), "fixed position"),
    ],
    ids=["outputs", "execution-count", "machine-path", "function", "write-on", "fixed-position"],
)
def test_the_check_sees_each_broken_rule(edit: Any, problem: str) -> None:
    """Positive controls: each rule the clean test relies on fires on a notebook that breaks it."""
    nb = _notebook()
    cell = next(c for c in nb["cells"] if c["cell_type"] == "code" and "WRITE_NEW_LABEL_SET" in _source(c))
    edit(cell)
    assert any(problem in p for p in problems(nb))
