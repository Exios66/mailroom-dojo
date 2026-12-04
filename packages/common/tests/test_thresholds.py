"""The threshold registry loader (threshold method plan, Task 1).

Guards: an owner-set number never loads without a reason, provisional entries are listed,
the registry's shape is closed (sections, fitted entries, source references), owner-set ids
read back their values, and ``check_sources`` reports every ``source`` entry whose file
value differs or cannot be read.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from mailroom_common.errors import ConfigError
from mailroom_common.thresholds import Registry, check_sources, load_registry


def _registry(**sections: Any) -> dict[str, Any]:
    """A minimal valid registry document with ``sections`` laid over it."""
    doc: dict[str, Any] = {
        "schema": "mailroom.thresholds/v1",
        "costs": {
            "units": "review",
            "wrong_archive": {"value": 20, "provisional": True, "sweep": [5, 20], "reason": "placeholder"},
        },
        "method": {"folds": {"value": 5, "reason": "five folds"}},
        "fitted": {"route.archive_cutoff": {"per": "class", "fit": "cost_min", "score": "confidence"}},
        "measures": {},
        "policy": {},
        "targets": {},
    }
    doc.update(sections)
    return doc


def _write(path: Path, doc: dict[str, Any]) -> Path:
    path.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    return path


def _load(tmp_path: Path, **sections: Any) -> Registry:
    return load_registry(_write(tmp_path / "thresholds.yaml", _registry(**sections)))


@pytest.mark.parametrize(
    ("section", "entry"),
    [
        ("costs", {"value": 2}),
        ("method", {"value": 42, "reason": ""}),
        ("policy", {"value": 0.02, "reason": "   ", "source_doc": "docs/x.md"}),
    ],
    ids=["costs-absent", "method-empty", "policy-blank"],
)
def test_owner_set_entry_without_reason_is_refused(
    tmp_path: Path, section: str, entry: dict[str, Any]
) -> None:
    sections = _registry()
    body = dict(sections[section])
    body["desk.sample.rate"] = entry
    with pytest.raises(ConfigError) as info:
        _load(tmp_path, **{section: body})
    assert f"{section}.desk.sample.rate" in str(info.value)
    assert "reason" in str(info.value)


def test_provisional_ids_lists_marked_entries(tmp_path: Path) -> None:
    registry = _load(
        tmp_path,
        measures={"scoring.a": {"value": 0.6, "reason": "r", "provisional": False}},
        policy={"desk.rate": {"value": 0.02, "reason": "r", "provisional": True}},
    )
    assert registry.provisional_ids() == ["costs.wrong_archive", "policy.desk.rate"]


def test_unknown_section_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ConfigError) as info:
        _load(tmp_path, cutoffs={"x": {"value": 1, "reason": "r"}})
    assert "cutoffs" in str(info.value)


@pytest.mark.parametrize("missing", ["per", "fit", "score"])
def test_fitted_entry_needs_per_fit_score(tmp_path: Path, missing: str) -> None:
    entry = {"per": "class", "fit": "cost_min", "score": "specialist_confidence"}
    del entry[missing]
    with pytest.raises(ConfigError) as info:
        _load(tmp_path, fitted={"route.judge_band": entry})
    assert f"route.judge_band.{missing}" in str(info.value)


@pytest.mark.parametrize(
    "entry",
    [
        {"value": 0.6, "reason": "r", "source": "a.yaml"},
        {"value": 0.6, "reason": "r", "key": "a.b"},
        {"value": 0.6, "reason": "r", "source": "a.yaml", "key": "a.b", "source_doc": "docs/x.md"},
        {"value": 0.6, "reason": "r", "source": "a.yaml", "key": "a..b"},
    ],
    ids=["source-without-key", "key-without-source", "source-and-source-doc", "empty-key-part"],
)
def test_source_reference_must_be_a_file_and_dotted_key_or_a_doc(
    tmp_path: Path, entry: dict[str, Any]
) -> None:
    with pytest.raises(ConfigError) as info:
        _load(tmp_path, measures={"scoring.x": entry})
    assert "measures.scoring.x" in str(info.value)


@pytest.mark.parametrize(
    ("section", "key"),
    [("policy", "Desk.rate"), ("measures", "scoring..x"), ("fitted", "route archive")],
    ids=["upper-case", "empty-part", "space"],
)
def test_entry_id_must_be_a_dotted_key(tmp_path: Path, section: str, key: str) -> None:
    entry: dict[str, Any] = {"value": 0.5, "reason": "r"}
    if section == "fitted":
        entry = {"per": "class", "fit": "cost_min", "score": "confidence"}
    with pytest.raises(ConfigError) as info:
        _load(tmp_path, **{section: {key: entry}})
    assert repr(key) in str(info.value)


def test_value_reads_owner_set_ids_and_refuses_the_rest(tmp_path: Path) -> None:
    registry = _load(tmp_path, measures={"scoring.band": {"value": [0.5, 0.85], "reason": "r"}})
    assert registry.value("costs.wrong_archive") == 20.0
    assert registry.value("measures.scoring.band") == [0.5, 0.85]
    for entry_id in ("fitted.route.archive_cutoff", "costs.units", "costs.missing", "nowhere"):
        with pytest.raises(ConfigError, match="no owner-set entry"):
            registry.value(entry_id)


_numbers = st.floats(allow_nan=False, allow_infinity=False, width=64)
_values = _numbers | st.lists(_numbers, min_size=1, max_size=3)


@settings(max_examples=60, suppress_health_check=[HealthCheck.function_scoped_fixture], deadline=None)
@given(registered=_values, in_file=_values)
def test_source_mismatch_names_entry_and_both_values(tmp_path: Path, registered: Any, in_file: Any) -> None:
    """check_sources is empty exactly when the file holds the registered value; otherwise one
    message names the entry and both values."""
    _write(tmp_path / "scoring.yaml", {"thresholds": {"list_match_threshold": in_file}})
    registry = _load(
        tmp_path,
        measures={
            "scoring.list_match_threshold": {
                "value": registered,
                "reason": "r",
                "source": "scoring.yaml",
                "key": "thresholds.list_match_threshold",
            }
        },
    )
    same = registered == in_file  # floats or lists of floats; -0.0 == 0.0 as in the loader
    messages = check_sources(registry, tmp_path)
    if same:
        assert messages == []
    else:
        assert len(messages) == 1
        assert "measures.scoring.list_match_threshold" in messages[0]
        assert repr(registry.value("measures.scoring.list_match_threshold")) in messages[0]
        assert repr(in_file) in messages[0]


@pytest.mark.parametrize(
    ("file_text", "expected"),
    [
        (None, "cannot read"),
        ("thresholds: {other: 0.6}\n", "no key thresholds.list_match_threshold"),
        ("thresholds: [0.6]\n", "no key thresholds.list_match_threshold"),
        ("thresholds: {list_match_threshold: true}\n", "not a number"),
        ("thresholds: {list_match_threshold: '0.6'}\n", "not a number"),
        ("thresholds: {list_match_threshold: 0.6\n", "cannot read"),
    ],
    ids=["file-missing", "key-missing", "path-through-list", "bool", "string", "bad-yaml"],
)
def test_unreadable_source_is_reported_not_raised(
    tmp_path: Path, file_text: str | None, expected: str
) -> None:
    if file_text is not None:
        (tmp_path / "scoring.yaml").write_text(file_text, encoding="utf-8")
    registry = _load(
        tmp_path,
        measures={
            "scoring.list_match_threshold": {
                "value": 0.6,
                "reason": "r",
                "source": "scoring.yaml",
                "key": "thresholds.list_match_threshold",
            }
        },
    )
    messages = check_sources(registry, tmp_path)
    assert len(messages) == 1
    assert messages[0].startswith("measures.scoring.list_match_threshold: ")
    assert expected in messages[0]
