"""The 2026-12-07 phrase cut-off fit (docs/label-roadmap/2026-12-07/) never reads held-out documents and
reads calibration for ground truth only (.claude/rules/label-work.md; owner ruling 2026-12-07)."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import random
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
        [sys.executable, "-I", "-B", str(FIT / script), *args], capture_output=True, text=True, check=False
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


# --- the fit's own correctness (PR #113 bot review) ---------------------------------------------------


def _script_module(name: str) -> ModuleType:
    """Import a dated script by path, leaving sys.path and the modules it pulls in as they were."""
    spec = importlib.util.spec_from_file_location(f"grounding_fit_{name}", FIT / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    path, modules = list(sys.path), set(sys.modules)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path[:] = path
        for added in set(sys.modules) - modules:
            if added in {spec.name, "pairs", "sources"}:
                sys.modules.pop(added, None)
    return module


DEV_TEXT = "synthetic dev document"


def _tiny_corpus(tmp_path: Path) -> tuple[Path, Path]:
    """A one-shard parquet of two synthetic documents and its Hub-style index. The dev row's text matches
    its index hash; the held-out row's does not, so hashing it would list it as unverified."""
    pa = pytest.importorskip("pyarrow")
    pq = pytest.importorskip("pyarrow.parquet")
    parquet = tmp_path / "parquet"
    parquet.mkdir()
    pq.write_table(
        pa.table({"doc_text": [DEV_TEXT, "synthetic held-out text"], "filename": ["dev.txt", "held.txt"]}),
        parquet / "part-0.parquet",
    )
    index = tmp_path / "documents.jsonl"
    entries = (
        ("DOC-DEV", "dev.txt", hashlib.sha256(DEV_TEXT.encode()).hexdigest()),
        ("DOC-HELD", "held.txt", "0" * 64),
    )
    index.write_text(
        "".join(
            json.dumps({"document_id": doc_id, "filename": name, "content_sha256": sha}) + "\n"
            for doc_id, name, sha in entries
        )
    )
    return parquet, index


def _row(phrase: float, label: int, kind: str = "positive") -> dict[str, Any]:
    return {"phrase": phrase, "label": label, "kind": kind}


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        # a raw score is its own candidate: rounding 0.91666... to 0.9167 rejected the only positive
        ([_row(11 / 12, 1), _row(0.0, 0, "near_miss")], 11 / 12),
        # 48 of 49 is 0.9796: below 0.98, though it rounds to 0.98
        ([_row(1.0, 1)] * 48 + [_row(1.0, 0, "near_miss")], None),
        # nothing passes: no cut-off, not a traceback from min()
        ([_row(0.5, 0, "cross_doc")], None),
    ],
    ids=["raw-candidate", "unrounded-precision", "none-passes"],
)
def test_the_cutoff_fit_compares_raw_scores_and_unrounded_precision(
    rows: list[dict[str, Any]], expected: float | None
) -> None:
    """Regression (PR #113 bot review): the fit rounded candidates to 4 places and precision to 3 before
    comparing, and raised from min() when no cut-off passed."""
    assert _script_module("calibrate_phrase").fit_cutoff(rows, 0.98) == expected


def test_the_fit_exits_cleanly_when_no_cutoff_passes(tmp_path: Path) -> None:
    """Regression (PR #113 bot review): with no passing cut-off, main() died in min() with a traceback; it
    now exits with a clear message. One dev row and no calibration rows leave nothing to fit."""
    parquet, index = _tiny_corpus(tmp_path)
    pairs = tmp_path / "pairs.jsonl"
    row = {"set": "dev", "tier": "ground_truth", "doc_id": "DOC-DEV", "kind": "positive", "label": 1}
    pairs.write_text(json.dumps({**row, "value": "synthetic dev", "doc_class": "c", "field": "f"}) + "\n")
    result = _run(
        "calibrate_phrase.py",
        *("--parquet-dir", str(parquet), "--hub-index", str(index), "--pairs", str(pairs)),
        *("--profile", str(ROOT / "config" / "clients" / "mailroom-dataset" / "scoring.yaml")),
        *("--out", str(tmp_path / "out.json")),
    )
    assert result.returncode == 1 and "no cut-off reaches precision" in result.stderr
    assert "Traceback" not in result.stderr


def _positive(pairs: ModuleType, doc_id: str, split: str, value: str) -> Any:
    return pairs.Pair(
        "test",
        doc_id,
        "insurance_claim",
        None,
        split,
        "insurer",
        "name",
        value,
        1,
        "positive",
        "ground_truth",
    )


def test_a_near_miss_never_gives_back_the_true_value() -> None:
    """Regression (PR #113 bot review): the donor word could equal the word it replaced, so a positive whose
    word is not in the text was written again as a negative. Every seed is tried on such a case."""
    pairs = _pairs_module()
    positives = [
        _positive(pairs, "DOC-1", "dev", "Acme Insurance"),
        _positive(pairs, "DOC-2", "dev", "Insurance Co"),
    ]
    texts = {"DOC-1": "acme ltd", "DOC-2": "beta ltd"}
    for seed in range(200):
        made = pairs.negatives(positives, texts.get, random.Random(seed))
        for negative in made:
            truth = next(p.value for p in positives if p.doc_id == negative.doc_id)
            assert pairs._norm(negative.value) != pairs._norm(truth), (seed, negative.kind)


def test_negatives_draw_donors_from_their_own_split_only() -> None:
    """Regression (PR #113 bot review): one donor pool per class and field mixed splits, so a dev value
    could become a calibration negative and enter the fit."""
    pairs = _pairs_module()
    positives = [
        _positive(pairs, "DOC-1", "calibration", "Acme Mutual Insurance"),
        _positive(pairs, "DOC-2", "dev", "Beta Casualty Company"),
    ]
    texts = {"DOC-1": "acme mutual insurance", "DOC-2": "beta casualty company"}
    for seed in range(50):
        made = pairs.negatives(positives, texts.get, random.Random(seed))
        assert not [n for n in made if n.set == "calibration"], seed


def test_positives_follow_the_asked_tiers() -> None:
    """Regression (PR #113 bot review): Hub ground truth was added whatever --tiers said; an unknown tier
    name is refused rather than dropped."""
    pairs = _pairs_module()
    hub = [
        {
            "document_id": "DOC-1",
            "doc_class": "insurance_claim",
            "fields": {"insurer": {"presence": "populated", "value": "Synthetic Mutual"}},
        }
    ]
    fields = {("insurance_claim", "insurer"): "name"}
    split = {"DOC-1": "dev"}
    assert pairs.select_positives({"silver"}, [], hub, split, {"dev"}, fields, "t") == []
    assert len(pairs.select_positives({"ground_truth"}, [], hub, split, {"dev"}, fields, "t")) == 1
    with pytest.raises(ValueError, match="--tiers"):
        pairs.select_positives({"gold"}, [], hub, split, {"dev"}, fields, "t")


def test_the_text_source_never_hashes_a_document_outside_the_asked_ids(tmp_path: Path) -> None:
    """Regression (PR #113 bot review): every document's text was read and hashed before the split was
    applied. With doc_ids, other rows are filtered out by filename first: the held-out row below, whose text
    does not match the index, would otherwise be listed as unverified."""
    parquet, index = _tiny_corpus(tmp_path)
    sources = _script_module("sources")
    source = sources.MailroomParquetSource(str(parquet), "x" * 8, str(index), doc_ids={"DOC-DEV"})
    assert source.text("DOC-DEV") == DEV_TEXT
    assert source.text("DOC-HELD") is None and source.unverified == [] and source.missing == []
