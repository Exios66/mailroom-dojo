"""mailroom_labels.eda.review: the revision catalog, revision diffs and planning a new label set.

Guards: the catalog lists every committed snapshot and set; a diff counts added, removed and
changed cells per class and field (a document only one revision holds counts its cells as
added or removed) and documents that changed subclass, never values, and
counts a document that changed class under each of its classes; a planned
set is refused for an existing name, a missing snapshot, two snapshots of a single-snapshot
layer or one snapshot named twice; writing appends only a clean
plan to an unchanged file (checked again just before the replace, so a concurrent edit is
kept), keeps the file's permission bits and leaves no partial file on any failure; every command that names a
committed snapshot folder as its output only compares (``--check``).
"""

from __future__ import annotations

import json
import shutil
import stat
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
    assert got["documents"] == {
        "only_in_a": 0,
        "only_in_b": 1,
        "in_both": 2,
        "class_changed": 0,
        "subclass_changed": 1,
    }
    zero = {"added": 0, "removed": 0, "value_changed": 0, "tier_or_presence_changed": 0, "unchanged": 0}
    assert got["classes"]["k"] == {
        "f": zero | {"value_changed": 1, "removed": 1},
        "g": zero | {"unchanged": 1, "added": 1},
    }
    assert "SENTINEL" not in json.dumps(got)


def test_a_diff_counts_a_document_that_changed_class_under_each_class() -> None:
    """Regression (PR #90 review): every cell change was counted under the first revision's class,
    so a document moved to another class showed its new class's cells as changes of the old one."""
    fields = {"k": {"f": ("name", None)}, "j": {"f": ("name", None), "g": ("name", None)}}
    a = eda_data([("D1", "k", "s", "dev", {"f": "x"})], fields)
    b = eda_data([("D1", "j", "t", "dev", {"f": "x", "g": "y"})], fields)
    got = diff_revisions(a, b)
    zero = {"added": 0, "removed": 0, "value_changed": 0, "tier_or_presence_changed": 0, "unchanged": 0}
    assert got["classes"] == {
        "j": {"f": zero | {"added": 1}, "g": zero | {"added": 1}},
        "k": {"f": zero | {"removed": 1}},
    }
    assert got["documents"]["class_changed"] == 1


def test_a_diff_counts_the_cells_of_a_document_only_one_revision_holds() -> None:
    """Regression (PR #90 review): only documents in both revisions were walked, so a document
    added or dropped by a revision showed in the document totals but none of its cells did."""
    fields = {"k": {"f": ("name", None), "g": ("name", None)}}
    a = eda_data([("D1", "k", "s", "dev", {"f": "x"}), ("D2", "k", "s", "dev", {"f": "x", "g": "y"})], fields)
    b = eda_data([("D1", "k", "s", "dev", {"f": "x"}), ("D3", "k", "s", "dev", {"g": "z"})], fields)
    got = diff_revisions(a, b)
    zero = {"added": 0, "removed": 0, "value_changed": 0, "tier_or_presence_changed": 0, "unchanged": 0}
    assert got["classes"]["k"] == {
        "f": zero | {"unchanged": 1, "removed": 1},
        "g": zero | {"removed": 1, "added": 1},
    }
    assert (got["documents"]["only_in_a"], got["documents"]["only_in_b"]) == (1, 1)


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


def _swap_plan(paths: ClientPaths) -> dict[str, Any]:
    return plan_label_set(
        paths,
        base="current",
        name="eda-swap",
        description="current with the older near-gold import",
        replace={"near-gold-2026-11-30-r4": "near-gold-2026-11-17"},
    )


@pytest.mark.parametrize("mode", [0o644, 0o664, 0o600], ids=oct)
def test_writing_keeps_the_files_permission_bits(tmp_path: Path, mode: int) -> None:
    """Regression: the appended file was the 0600 temporary file, so a write narrowed the mode."""
    paths = _copy(tmp_path)
    paths.label_sets.chmod(mode)
    write_label_set(paths, _swap_plan(paths))
    assert stat.S_IMODE(paths.label_sets.stat().st_mode) == mode


@pytest.mark.parametrize("fault", ["concurrent-edit", "replace-fails"])
def test_a_write_that_fails_late_loses_no_edit_and_leaves_no_partial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    """An edit made while the new file is being checked is kept (the target is hashed again just
    before the replace); a failing replace leaves the file as it was; neither leaves a temp file."""
    from mailroom_labels import labelset

    paths = _copy(tmp_path)
    plan = _swap_plan(paths)
    edit = "# an edit made while the new file was checked\n"
    if fault == "concurrent-edit":
        real = labelset.load_label_set_names

        def edit_then_read(path: Any) -> Any:
            with paths.label_sets.open("a", encoding="utf-8") as handle:
                handle.write(edit)
            return real(path)

        monkeypatch.setattr(labelset, "load_label_set_names", edit_then_read)
    else:

        def no_replace(*_a: Any) -> None:
            raise OSError("injected")

        monkeypatch.setattr("mailroom_labels.eda.review.os.replace", no_replace)
    before = paths.label_sets.read_bytes()
    with pytest.raises(ConfigError if fault == "concurrent-edit" else OSError):
        write_label_set(paths, plan)
    expected = before + edit.encode() if fault == "concurrent-edit" else before
    assert paths.label_sets.read_bytes() == expected
    assert sorted(p.name for p in paths.client.iterdir()) == ["label-sets.yaml"]


@pytest.mark.parametrize(
    "snapshot_id", sorted(p.parent.name for p in (ROOT / "labels").glob("*/manifest.json"))
)
def test_a_command_writing_to_a_committed_snapshot_only_compares(snapshot_id: str) -> None:
    commands = revision_commands(PATHS, snapshot_id)
    assert commands[0]["command"].startswith("mailroom-labels verify --strict")
    for c in commands:
        if f"--out labels/{snapshot_id} " in c["command"] + " ":
            assert c["command"].endswith("--check"), c
        if c["command"].endswith("--check"):
            # regression: a compare-only command compared with a folder that does not exist
            out = c["command"].split("--out ", 1)[1].split()[0]
            assert (ROOT / out / "manifest.json").is_file(), c


def test_a_derived_review_snapshot_is_checked_against_its_own_source() -> None:
    """Its derivation is compared again from the snapshot it was derived from (the script
    refuses to derive from a snapshot that is itself a derivation). Regression: it was also
    offered the review importer, whose ``--check`` can never match (importers write no
    ``derived_from``) and whose import would bring back the scrubbed reviewer initials."""
    sid = "gold-review-2026-11-18-r2"
    source = json.loads((ROOT / "labels" / sid / "manifest.json").read_text(encoding="utf-8"))["source"]
    commands = revision_commands(PATHS, sid)
    assert not [c for c in commands if c["command"].startswith("mailroom-labels import-")]
    (derive,) = [c for c in commands if "derive_review_snapshot.py" in c["command"]]
    words = derive["command"].split()
    assert words[words.index("--source") + 1].endswith("/" + source["derived_from"]["snapshot_id"])
    assert words[words.index("--out") + 1] == f"labels/{sid}" and words[-1] == "--check"
