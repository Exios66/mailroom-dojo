"""The 2026-12-07 phrase cut-off fit (docs/label-roadmap/2026-12-07/) never reads held-out documents and
reads calibration for ground truth only (.claude/rules/label-work.md; owner ruling 2026-12-07)."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
FIT = ROOT / "docs" / "label-roadmap" / "2026-12-07"


def _pairs_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("grounding_fit_pairs", FIT / "pairs.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up by name
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(spec.name, None)
    return module


def _run(script: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", str(FIT / script), *args], capture_output=True, text=True, check=False
    )


@pytest.mark.parametrize("held_out", ["heldout", "heldout-retired"])
def test_pair_building_refuses_a_held_out_set(held_out: str) -> None:
    """check_sets raises on either held-out bucket, alone or beside an allowed set."""
    pairs = _pairs_module()
    with pytest.raises(ValueError, match="held-out"):
        pairs.check_sets({"dev", held_out})
    pairs.check_sets({"pool", "dev", "calibration"})


def test_positives_skip_a_document_outside_the_asked_sets() -> None:
    """A held-out document's ground truth never becomes a pair, even on a schema name field."""
    pairs = _pairs_module()
    row = {
        "document_id": "DOC-1",
        "doc_class": "insurance_claim",
        "fields": {"insurer": {"presence": "populated", "value": "Synthetic Mutual"}},
    }
    fields = {("insurance_claim", "insurer"): "name"}
    assert list(pairs.positives_from_hub([row], {"DOC-1": "heldout"}, {"dev"}, fields, "test")) == []
    assert len(list(pairs.positives_from_hub([row], {"DOC-1": "dev"}, {"dev"}, fields, "test"))) == 1


def test_calibration_is_built_for_ground_truth_only(tmp_path: Path) -> None:
    """build_pairs.py refuses calibration with silver before it reads any label."""
    result = _run(
        "build_pairs.py",
        *("--repo", str(tmp_path), "--parquet-dir", str(tmp_path), "--revision", "x"),
        *("--sets", "calibration", "--out", str(tmp_path / "out.jsonl")),
    )
    assert result.returncode == 1 and "ground truth only" in result.stderr


@pytest.mark.parametrize(
    ("row", "words"),
    [
        ({"set": "heldout", "tier": "ground_truth"}, "held-out"),
        ({"set": "calibration", "tier": "silver"}, "ground truth only"),
    ],
    ids=["held-out-row", "calibration-silver-row"],
)
def test_the_fit_refuses_a_forbidden_row(tmp_path: Path, row: dict[str, Any], words: str) -> None:
    """calibrate_phrase.py refuses a held-out row and a calibration row that is not ground truth."""
    pairs = tmp_path / "pairs.jsonl"
    pairs.write_text(json.dumps({**row, "doc_id": "DOC-1", "kind": "positive", "label": 1}) + "\n")
    result = _run(
        "calibrate_phrase.py",
        *("--parquet-dir", str(tmp_path), "--hub-index", str(tmp_path / "none.jsonl")),
        *("--pairs", str(pairs), "--out", str(tmp_path / "out.json")),
    )
    assert result.returncode == 1 and words in result.stderr


def test_role_swaps_refuse_held_out_pairs(tmp_path: Path) -> None:
    """build_swaps.py refuses an input that holds a held-out pair."""
    pairs = tmp_path / "pairs.jsonl"
    pairs.write_text(json.dumps({"set": "heldout", "kind": "positive", "doc_id": "DOC-1"}) + "\n")
    result = _run("build_swaps.py", str(pairs), str(tmp_path / "swaps.jsonl"))
    assert result.returncode == 1 and "held-out" in result.stderr
