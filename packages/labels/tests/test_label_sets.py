"""Named label snapshot sets (``label-sets.yaml``): the loader and its refusals, and the
committed file (core extraction schema plan, decision 3)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mailroom_labels import label_set_directories, load_label_set_names
from mailroom_labels.errors import ConfigError

ROOT = Path(__file__).resolve().parents[3]
COMMITTED = ROOT / "config/clients/mailroom-dataset/label-sets.yaml"

GOOD = """schema: mailroom-labels/label-sets/v1
sets:
  current:
    description: d
    snapshots: [hub-a, near-gold-b]
  older:
    snapshots: [hub-a, near-gold-a]
"""


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "label-sets.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def _snapshot(root: Path, sid: str, kind: str) -> None:
    (root / sid).mkdir(parents=True)
    (root / sid / "manifest.json").write_text(json.dumps({"kind": kind}), encoding="utf-8")


def test_sets_load_in_file_order(tmp_path: Path) -> None:
    sets = load_label_set_names(_write(tmp_path, GOOD))
    assert sets == {"current": ("hub-a", "near-gold-b"), "older": ("hub-a", "near-gold-a")}
    assert list(sets) == ["current", "older"]


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        (GOOD.replace("/v1", "/v2"), "schema must be"),
        (GOOD + "extra: 1\n", "top-level keys must be schema and sets"),
        (GOOD.replace("    description: d\n", "    notes: d\n"), "current: a set has snapshots"),
        (GOOD.replace("[hub-a, near-gold-b]", "[]"), "current: snapshots must be a non-empty list"),
        (GOOD.replace("near-gold-b", "Near/Gold"), "current: 'Near/Gold' is not a snapshot id"),
        (GOOD.replace("near-gold-b", "hub-a"), "current: a snapshot is named twice"),
        (GOOD.replace("  older:\n", "  current:\n"), "duplicate key 'current'"),
        ("schema: mailroom-labels/label-sets/v1\nsets: {}\n", "sets must be a non-empty mapping"),
    ],
    ids=["schema", "top_key", "set_key", "empty", "bad_id", "twice", "duplicate_set", "no_sets"],
)
def test_a_bad_file_is_refused_naming_the_set(tmp_path: Path, text: str, problem: str) -> None:
    with pytest.raises(ConfigError) as info:
        load_label_set_names(_write(tmp_path, text))
    assert any(problem in p for p in info.value.problems), info.value.problems


def test_directories_are_resolved_under_the_labels_root(tmp_path: Path) -> None:
    path = _write(tmp_path, GOOD)
    root = tmp_path / "labels"
    _snapshot(root, "hub-a", "hub")
    _snapshot(root, "near-gold-a", "near_gold")
    _snapshot(root, "near-gold-b", "near_gold")
    assert label_set_directories(path, "current", root) == [root / "hub-a", root / "near-gold-b"]
    with pytest.raises(ConfigError, match="no set named 'latest'"):
        label_set_directories(path, "latest", root)


@pytest.mark.parametrize("kind", ["near_gold", "transformed"])
def test_a_set_with_two_snapshots_of_a_single_layer_is_refused(tmp_path: Path, kind: str) -> None:
    """Two near_gold, or two transformed (MAUD and CUAD Task 1), snapshots would label the same
    (document, field) twice at the same rank: a set holds one of each."""
    path = _write(tmp_path, GOOD.replace("[hub-a, near-gold-b]", "[hub-a, near-gold-a, near-gold-b]"))
    root = tmp_path / "labels"
    _snapshot(root, "hub-a", "hub")
    _snapshot(root, "near-gold-a", kind)
    _snapshot(root, "near-gold-b", kind)
    with pytest.raises(ConfigError, match=f"two {kind} snapshots"):
        label_set_directories(path, "current", root)


def test_a_set_naming_a_missing_snapshot_is_refused(tmp_path: Path) -> None:
    path = _write(tmp_path, GOOD)
    root = tmp_path / "labels"
    _snapshot(root, "hub-a", "hub")
    with pytest.raises(ConfigError, match="near-gold-b: no readable manifest"):
        label_set_directories(path, "current", root)


def test_the_committed_sets() -> None:
    """``current`` replaces the 2026-11-17 near-gold snapshot with the 2026-11-30 one; the
    ``2026-11-18`` set is the one behind the committed reports. Both resolve to committed
    snapshots."""
    sets = load_label_set_names(COMMITTED)
    assert sets == {
        "current": (
            "hub-ccd040f6",
            "interim-2026-11-01",
            "near-gold-2026-11-30-r4",
            "gold-review-2026-11-18-r2",
            "subclass-corrections-df4dfd1",
        ),
        "2026-11-18": (
            "hub-ccd040f6",
            "interim-2026-11-01",
            "near-gold-2026-11-17",
            "gold-review-2026-11-18-r2",
        ),
    }
    for name in sets:
        assert all(d.is_dir() for d in label_set_directories(COMMITTED, name, ROOT / "labels"))
