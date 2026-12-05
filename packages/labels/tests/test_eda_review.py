"""mailroom_labels.eda.review: the revision catalog, revision diffs and planning a new label set.

Guards: the catalog lists every committed snapshot and set; a diff counts added, removed and
changed cells per class and field and documents that changed subclass, never values; a planned
set is refused for an existing name, a missing snapshot, two snapshots of a single-snapshot
layer or one snapshot named twice; writing appends only a clean
plan to an unchanged file and leaves the file untouched otherwise; every command that names a
committed snapshot folder as its output only compares (``--check``).
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from labels_testkit import eda_data
from mailroom_labels.eda.data import ClientPaths, client_paths
from mailroom_labels.eda.review import (
    catalog,
    diff_revisions,
    plan_label_set,
    revision_commands,
    write_label_set,
)
from mailroom_labels.errors import ConfigError
from mailroom_labels.labelset import load_label_set_names

ROOT = Path(__file__).resolve().parents[3]
PATHS = client_paths(ROOT)


def test_the_catalog_lists_every_committed_snapshot_and_set() -> None:
    got = catalog(PATHS)
    on_disk = sorted(p.parent.name for p in (ROOT / "labels").glob("*/manifest.json"))
    assert [s["snapshot_id"] for s in got["snapshots"]] == on_disk
    assert [s["name"] for s in got["label_sets"]] == list(load_label_set_names(PATHS.label_sets))
    hub = next(s for s in got["snapshots"] if s["kind"] == "hub")
    assert hub["date"] is None and hub["source_pin"] and "current" in hub["in_sets"]
    assert all(len(s["manifest_hash"]) == 64 for s in got["snapshots"])


def test_a_diff_counts_cells_per_class_and_field_never_values() -> None:
    fields = {"k": {"f": ("name", None), "g": ("name", None)}}
    a = eda_data(
        [("D1", "k", "s", "dev", {"f": "SENTINEL-OLD", "g": "same"}), ("D2", "k", "s", "dev", {"f": "x"})],
        fields,
    )
    b = eda_data(
        [
            ("D1", "k", "s", "dev", {"f": "SENTINEL-NEW", "g": "same"}),
            ("D2", "k", "t", "dev", {"g": "y"}),  # moved to another subclass
            ("D3", "k", "s", "dev", {}),
        ],
        fields,
    )
    got = diff_revisions(a, b)
    assert got["documents"] == {"only_in_a": 0, "only_in_b": 1, "in_both": 2, "subclass_changed": 1}
    zero = {"added": 0, "removed": 0, "value_changed": 0, "tier_or_presence_changed": 0, "unchanged": 0}
    assert got["classes"]["k"] == {
        "f": zero | {"value_changed": 1, "removed": 1},
        "g": zero | {"unchanged": 1, "added": 1},
    }
    assert "SENTINEL" not in json.dumps(got)


@pytest.mark.parametrize(
    ("kwargs", "problem"),
    [
        ({"name": "current"}, "exists"),
        ({"add": ["no-such-snapshot"]}, "no committed snapshot"),
        ({"add": ["near-gold-2026-11-17"]}, "two near_gold snapshots"),
        ({"replace": {"interim-2026-11-01": "near-gold-2026-11-17"}}, "two near_gold snapshots"),
        ({"remove": ["hub-not-a-member"]}, "not a member"),
        ({"add": ["gold-review-2026-11-18-r2"]}, "named twice"),  # review: not a single-snapshot kind
    ],
    ids=[
        "existing-name",
        "missing-snapshot",
        "two-near-gold-added",
        "two-near-gold-swapped",
        "not-a-member",
        "snapshot-twice",
    ],
)
def test_a_planned_set_names_its_problems(kwargs: dict[str, Any], problem: str) -> None:
    args: dict[str, Any] = {"base": "current", "name": "eda-test", "description": "test"} | kwargs
    plan = plan_label_set(PATHS, **args)
    assert any(problem in p for p in plan["problems"]), plan["problems"]


def _copy(tmp_path: Path) -> ClientPaths:
    client = tmp_path / "client"
    client.mkdir()
    shutil.copy(PATHS.label_sets, client / "label-sets.yaml")
    return ClientPaths(root=tmp_path, client=client, labels=PATHS.labels)


def test_writing_appends_only_a_clean_plan_to_an_unchanged_file(tmp_path: Path) -> None:
    paths = _copy(tmp_path)
    plan = plan_label_set(
        paths,
        base="current",
        name="eda-swap",
        description="current with the older near-gold import",
        replace={"near-gold-2026-11-30-r4": "near-gold-2026-11-17"},
    )
    assert plan["problems"] == []
    before = paths.label_sets.read_bytes()
    write_label_set(paths, plan)
    sets = load_label_set_names(paths.label_sets)
    assert sets["eda-swap"] == tuple(plan["snapshots"]) and "near-gold-2026-11-17" in sets["eda-swap"]
    assert paths.label_sets.read_bytes().startswith(before)  # appended, nothing above it touched
    bad = plan_label_set(paths, base="current", name="eda-swap", description="again")
    late = plan_label_set(paths, base="current", name="eda-late", description="planned before an edit")
    with paths.label_sets.open("a", encoding="utf-8") as handle:
        handle.write("# an edit made after the plan\n")
    after = paths.label_sets.read_bytes()
    for refused in (bad, late):  # a plan with problems; a plan made before the file changed
        with pytest.raises(ConfigError):
            write_label_set(paths, refused)
    assert paths.label_sets.read_bytes() == after
    assert sorted(p.name for p in paths.client.iterdir()) == ["label-sets.yaml"]  # no partial left


@pytest.mark.parametrize(
    "snapshot_id", sorted(p.parent.name for p in (ROOT / "labels").glob("*/manifest.json"))
)
def test_a_command_writing_to_a_committed_snapshot_only_compares(snapshot_id: str) -> None:
    commands = revision_commands(PATHS, snapshot_id)
    assert commands[0]["command"].startswith("mailroom-labels verify --strict")
    for c in commands:
        if f"--out labels/{snapshot_id} " in c["command"] + " ":
            assert c["command"].endswith("--check"), c
