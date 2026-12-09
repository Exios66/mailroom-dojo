"""The committed threshold registry, config/thresholds.yaml (threshold method plan, Task 1, step 5).

Guards: the registry loads, every ``source`` value equals its file, every ``source_doc`` names a
document that exists, and every numeric leaf of a tuned config file is registered, so a number
added to one of those files without a registry entry fails here.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from mailroom_common.thresholds import Registry, check_sources, load_registry
from mailroom_common.yamlio import loads_yaml

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "config" / "thresholds.yaml"

# The config files whose every numeric leaf must be registered.
TUNED_FILES = (
    "config/clients/mailroom-dataset/scoring.yaml",
    "config/review/default.yaml",
    "config/clients/mailroom-dataset/extraction-schema/evidence-rules.yaml",
    "config/clients/mailroom-dataset/extraction-schema/derivation-rules.yaml",
    "config/clients/mailroom-dataset/extraction-schema/contracts.yaml",
    "config/clients/mailroom-dataset/overlay-import.yaml",
    "config/release/policy.json",
    "config/intake-classifier.yaml",
    # Every policy and the toggle registry (engine plan, G11: a policy holds no number, so a
    # policy's numeric leaves are none; the toggle caps are registered).
    *sorted(f"config/policies/{path.name}" for path in (ROOT / "config" / "policies").glob("*.yaml")),
)

_DERIVATION = "config/clients/mailroom-dataset/extraction-schema/derivation-rules.yaml"
_GRID = "a value grid the calibration sweeps, not a value in force"
_INTAKE = "config/intake-classifier.yaml"
_TRAINING = "how the offline intake classifier is trained (issue #79), not a decision; hashed into each model"

# Numeric leaves that are not decision numbers, or that have no clean dotted key yet. ``[]``
# stands for "any item of this list". Each must still exist (a stale exemption fails).
NOT_REGISTERED = {
    (
        "config/clients/mailroom-dataset/scoring.yaml",
        "profile_format",
    ): "the file format's version, not a decision",
    ("config/review/default.yaml", "causes[].sla_hours"): (
        "per-cause SLA hours sit in a list keyed by token, with no clean dotted key; an open question"
    ),
    ("config/review/default.yaml", "view.max_text_chars"): (
        "a display cap on blob text in the case view, not a decision"
    ),
    ("config/clients/mailroom-dataset/overlay-import.yaml", "evidence_excerpt_max_chars"): (
        "a public-safety cap on quoted document text, not a decision"
    ),
    (_DERIVATION, "calibration.resamples"): "bootstrap draws of the sweep, a method input",
    (_DERIVATION, "calibration.seed"): "the sweep's seed, not a decision",
    (_DERIVATION, "calibration.grid.family_min_share_gap"): _GRID,
    (_DERIVATION, "calibration.grid.family_min_lift"): _GRID,
    (_DERIVATION, "calibration.grid.family_member_min_share"): _GRID,
    (_DERIVATION, "calibration.grid.family_member_quorum"): _GRID,
    (_DERIVATION, "calibration.grid.family_member_min_docs"): _GRID,
    (_DERIVATION, "calibration.grid.family_max_adds"): _GRID,
    (_DERIVATION, "calibration.grid.subclass_max_adds"): _GRID,
    (_INTAKE, "training.max_chars"): _TRAINING,
    (_INTAKE, "training.min_word_length"): _TRAINING,
    (_INTAKE, "training.min_doc_freq"): _TRAINING,
    (_INTAKE, "training.vocab_size"): _TRAINING,
    (_INTAKE, "training.steps"): _TRAINING,
    (_INTAKE, "training.learning_rate"): _TRAINING,
    (_INTAKE, "training.l2"): _TRAINING,
    (_INTAKE, "training.folds"): _TRAINING,
    (_INTAKE, "training.seed"): _TRAINING,
    (_INTAKE, "training.temperature_low"): _TRAINING,
    (_INTAKE, "training.temperature_high"): _TRAINING,
    (_INTAKE, "training.temperature_points"): _TRAINING,
}


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def numeric_leaves(data: Any, path: str = "") -> Iterator[str]:
    """Dotted paths of every number, or non-empty list of numbers, in ``data``."""
    if _is_number(data) or (isinstance(data, list) and data and all(_is_number(item) for item in data)):
        yield path
    elif isinstance(data, dict):
        for key, value in data.items():
            yield from numeric_leaves(value, f"{path}.{key}" if path else str(key))
    elif isinstance(data, list):
        for item in data:
            yield from numeric_leaves(item, f"{path}[]")


@pytest.fixture(scope="module")
def registry() -> Registry:
    return load_registry(REGISTRY)


def test_committed_registry_matches_its_sources(registry: Registry) -> None:
    assert check_sources(registry, ROOT) == []
    for entry_id, entry in registry.owner_entries().items():
        if entry.source_doc is not None:
            assert (ROOT / entry.source_doc).is_file(), f"{entry_id}: {entry.source_doc} does not exist"


@pytest.mark.parametrize("tuned_file", TUNED_FILES)
def test_every_numeric_leaf_of_a_tuned_config_file_is_registered(registry: Registry, tuned_file: str) -> None:
    data = loads_yaml((ROOT / tuned_file).read_text(encoding="utf-8"), source=tuned_file)
    leaves = set(numeric_leaves(data))
    registered = {entry.key for entry in registry.owner_entries().values() if entry.source == tuned_file}
    exempt = {path for (file, path) in NOT_REGISTERED if file == tuned_file}
    assert sorted(leaves - registered - exempt) == [], f"numbers in {tuned_file} missing from {REGISTRY.name}"
    assert sorted(exempt - leaves) == [], "stale exemption"


def test_gold_gate_audit_size_follows_its_bar(registry: Registry) -> None:
    """audit_min_per_class is the smallest audit whose one-sided Clopper-Pearson upper bound,
    with no wrong accept, is at most the gate's bar: 1 - (1 - confidence)**(1/n) <= bar."""
    bar = registry.value("policy.gold_gate.gate_wrong_accept_upper_95")
    assert isinstance(bar, float)
    smallest = math.ceil(math.log(0.05) / math.log(1 - bar))
    assert registry.value("policy.gold_gate.audit_min_per_class") == smallest
