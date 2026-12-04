"""Hostile configuration: a malformed rules file, label-set manifest or scoring profile raises the
documented ``ConfigError`` naming the problem, never a bare ``TypeError`` or ``RecursionError``;
and a loaded ``SplitAssignments`` copies, deep-copies and pickles like ``DocumentLabels``."""

from __future__ import annotations

import copy
import json
import pickle
from pathlib import Path
from typing import Any

import pytest
import yaml

from mailroom_labels.errors import ConfigError
from mailroom_labels.evidence import read_scoring_fields
from mailroom_labels.evidence_rules import load_evidence_rules
from mailroom_labels.importers.overlay import load_excerpt_policy
from mailroom_labels.labelset import label_set_directories, load_label_set_names
from mailroom_labels.splits import load_splits

ROOT = Path(__file__).resolve().parents[3]
CLIENT = ROOT / "config/clients/mailroom-dataset"


def _rules_with(tmp_path: Path, edit: Any) -> Path:
    raw = yaml.safe_load((CLIENT / "extraction-schema/evidence-rules.yaml").read_text(encoding="utf-8"))
    edit(raw)
    path = tmp_path / "evidence-rules.yaml"
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    return path


def _set(raw: dict[str, Any], keys: tuple[Any, ...], value: Any) -> None:
    for key in keys[:-1]:
        raw = raw[key]
    raw[keys[-1]] = value


@pytest.mark.parametrize(
    ("keys", "value", "problem"),
    [
        (("count_tiers",), [["gold"], "silver"], "count_tiers"),
        (("count_tiers",), [{"gold": 1}], "count_tiers"),
        (("rules", "free_text", "applies_to"), [["class"]], "applies_to"),
        (("rules", "near_constant", "applies_to"), [{"class": 1}], "applies_to"),
    ],
)
def test_nested_lists_in_the_rules_are_a_config_error(
    tmp_path: Path, keys: tuple[Any, ...], value: Any, problem: str
) -> None:
    path = _rules_with(tmp_path, lambda raw: _set(raw, keys, value))
    with pytest.raises(ConfigError, match=problem):
        load_evidence_rules(path)


def test_a_deeply_nested_snapshot_manifest_is_a_config_error(tmp_path: Path) -> None:
    sets = tmp_path / "label-sets.yaml"
    sets.write_text(
        "schema: mailroom-labels/label-sets/v1\nsets:\n  x:\n    snapshots: [near-gold-2026-11-30]\n",
        encoding="utf-8",
    )
    snap = tmp_path / "labels" / "near-gold-2026-11-30"
    snap.mkdir(parents=True)
    (snap / "manifest.json").write_text("[" * 100_000 + "]" * 100_000, encoding="utf-8")
    with pytest.raises(ConfigError, match="no readable manifest"):
        label_set_directories(sets, "x", tmp_path / "labels")


@pytest.mark.parametrize("subclasses", [[["a"]], [1], [None], ["a", {"b": 1}], [""]])
def test_non_text_subclasses_in_the_scoring_profile_are_a_config_error(
    tmp_path: Path, subclasses: list[Any]
) -> None:
    path = tmp_path / "scoring.yaml"
    path.write_text(
        yaml.safe_dump(
            {"classes": [{"key": "c", "fields": {"f": {"type": "date", "subclasses": subclasses}}}]}
        ),
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="subclasses"):
        read_scoring_fields(path)


def test_a_split_copies_deep_copies_and_pickles() -> None:
    split = load_splits(CLIENT / "splits/runbook-v2")
    for twin in (copy.copy(split), copy.deepcopy(split), pickle.loads(pickle.dumps(split))):
        assert twin == split
        assert twin.assignments() == split.assignments()
        assert twin.counts() == split.counts()
        assert twin.retired() == split.retired() and twin.is_retired(split.retired()["heldout"][0])
        with pytest.raises(TypeError):
            twin._by_id["x"] = "dev"  # type: ignore[index]  # still a read-only view
    assert json.dumps(pickle.loads(pickle.dumps(split)).counts(), sort_keys=True) == json.dumps(
        split.counts(), sort_keys=True
    )


_DEEP_YAML = "[" * 100_000 + "]" * 100_000


def _deep(tmp_path: Path, name: str) -> Path:
    path = tmp_path / name
    path.write_text(_DEEP_YAML, encoding="utf-8")
    return path


def test_a_deeply_nested_scoring_profile_is_a_config_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="cannot read"):
        read_scoring_fields(_deep(tmp_path, "scoring.yaml"))


def test_a_deeply_nested_label_sets_file_is_a_config_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="cannot read"):
        load_label_set_names(_deep(tmp_path, "label-sets.yaml"))


def test_a_deeply_nested_excerpt_policy_is_a_config_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="cannot read"):
        load_excerpt_policy(_deep(tmp_path, "overlay-import.yaml"))
