"""mailroom_labels.eda.profiling: completeness bands, quality flags and the no-value-text rule.

Guards: a share lands in its band at the edges; each quality flag fires on the cells it names
and only there (a presence contradiction either way: populated but empty, or absent with a
value); only the field types the settings name get a format check; completeness counts only
the subclasses that offer a field, in its numerator too; a value never appears in a profile,
only its token (with a positive control that the token is there).
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from labels_testkit import eda_data
from mailroom_labels.eda.profiling import band, field_profile, segments, subclass_presence, value_shape
from mailroom_labels.evidence import value_token

EDGES = (0.99, 0.95, 0.80)
FORMAT_TYPES = frozenset({"date", "money", "id"})


@pytest.mark.parametrize(
    ("share", "expected"),
    [
        (1.0, ">99%"),
        (0.995, ">99%"),
        (0.99, "95-99%"),
        (0.95, "95-99%"),
        (0.9, "80-95%"),
        (0.8, "80-95%"),
        (0.79, "<80%"),
        (0.0, "<80%"),
        (None, None),
    ],
)
def test_a_share_lands_in_its_completeness_band(share: float | None, expected: str | None) -> None:
    assert band(share, EDGES) == expected


@pytest.mark.parametrize(
    ("value", "shape"),
    [
        ("2024-01-31", "9-9-9"),
        ("31 Jan 2024", "9 a 9"),
        ("$1,200.50", "$9,9.9"),
        (1200, "number"),
        (None, "literal"),
    ],
)
def test_a_value_shape_hides_digits_and_letters(value: Any, shape: str) -> None:
    assert value_shape(value) == shape


FIELDS = {
    "k": {
        "clean": ("name", None),
        "ph": ("name", None),
        "const": ("label", None),
        "when": ("date", None),
        "odd": ("name", None),
        "empty": ("name", None),
        "only_a": ("name", ("a",)),
    }
}


def _profile_data() -> Any:
    docs = []
    for i in range(20):
        sub = "a" if i < 10 else "b"
        cells: dict[str, Any] = {
            "clean": f"name {i}",
            "ph": "N/A" if i == 0 else f"p{i}",
            "const": "same",
            "when": f"2024-01-{i:02d}" if i else "1 Jan 2024",
            "odd": ("populated", "") if i == 0 else ("schema_documented_absence", None),
            "empty": None,
        }
        if sub == "a" and i < 5:
            cells["only_a"] = f"x{i}"
        docs.append((f"D{i:02d}", "k", sub, "dev", cells))
    return eda_data(docs, FIELDS)


def _profile(format_types: frozenset[str] = FORMAT_TYPES) -> dict[str, dict[str, Any]]:
    rows = field_profile(
        _profile_data(),
        "k",
        bands=EDGES,
        placeholders=frozenset({"n/a"}),
        near_constant=0.9,
        format_min_dominant_shape=0.96,
        format_types=format_types,
    )
    return {r["field"]: r for r in rows}


def test_each_quality_flag_fires_on_its_field_only() -> None:
    got = {name: row["flags"] for name, row in _profile().items()}
    assert got == {
        "clean": [],
        "ph": ["placeholder"],
        "const": ["near_constant"],
        "when": ["format_inconsistent"],  # 19 of 20 share one shape: 0.95 < 0.96
        "odd": ["near_constant", "presence_contradiction", "never_valued"],
        "empty": ["near_constant", "never_valued"],
        "only_a": [],
    }


def test_only_the_configured_field_types_get_a_format_check() -> None:
    """Regression (PR #90 review): the format-checked types were fixed in code; they are
    ``format_types`` in label-eda.yaml, so a type left out there is never flagged."""
    assert "format_inconsistent" in _profile()["when"]["flags"]
    assert _profile(frozenset({"money", "id"}))["when"]["flags"] == []


@pytest.mark.parametrize(
    ("cell", "contradictions"),
    [
        (("populated", ""), 1),  # populated with an empty value
        (("schema_documented_absence", "x"), 1),  # documented absent yet carrying a value
        (("schema_documented_absence", None), 0),
        (("populated", "x"), 0),
    ],
    ids=["populated-empty", "absent-with-value", "absent-empty", "populated-valued"],
)
def test_a_presence_contradiction_is_counted_in_both_directions(
    cell: tuple[str, Any], contradictions: int
) -> None:
    data = eda_data([("D1", "k", "a", "dev", {"f": cell})], {"k": {"f": ("name", None)}})
    (row,) = field_profile(
        data,
        "k",
        bands=EDGES,
        placeholders=frozenset(),
        near_constant=0.9,
        format_min_dominant_shape=0.9,
        format_types=FORMAT_TYPES,
    )
    assert row["presence_contradictions"] == contradictions
    assert ("presence_contradiction" in row["flags"]) is bool(contradictions)


def test_completeness_counts_only_the_subclasses_offering_the_field() -> None:
    row = _profile()["only_a"]
    assert (row["offered_documents"], row["valued"], row["completeness"]) == (10, 5, 0.5)
    assert row["completeness_all_documents"] == 0.25
    presence = subclass_presence(_profile_data(), "k")
    assert presence["a"]["fields"]["only_a"] == 0.5 and presence["b"]["fields"]["only_a"] is None


def test_completeness_counts_only_valued_cells_on_offering_subclasses() -> None:
    """Regression (PR #90 review): valued cells on a subclass not offered the field raised the
    numerator over the offered documents, so completeness could exceed 1."""
    docs = [("A1", "k", "a", "dev", {"only_a": "x"}), ("A2", "k", "a", "dev", {})]
    docs += [(f"B{i}", "k", "b", "dev", {"only_a": f"y{i}"}) for i in range(3)]
    data = eda_data(docs, {"k": {"only_a": ("name", ("a",))}})
    (row,) = field_profile(
        data,
        "k",
        bands=EDGES,
        placeholders=frozenset(),
        near_constant=0.9,
        format_min_dominant_shape=0.9,
        format_types=FORMAT_TYPES,
    )
    assert (row["completeness"], row["band"]) == (0.5, "<80%")
    assert (row["offered_documents"], row["valued"], row["valued_not_offered"]) == (2, 4, 3)


def test_a_profile_shows_value_tokens_never_values() -> None:
    sentinel = "SENTINEL-VALUE-7f3a"
    data = eda_data(
        [(f"D{i}", "k", "a", "dev", {"clean": sentinel}) for i in range(3)],
        {"k": {"clean": ("name", None)}},
    )
    rows = field_profile(
        data,
        "k",
        bands=EDGES,
        placeholders=frozenset(),
        near_constant=0.9,
        format_min_dominant_shape=0.9,
        format_types=FORMAT_TYPES,
    )
    text = json.dumps(rows)
    assert sentinel not in text
    assert value_token(sentinel) in text  # positive control: the value is there, as its token


def test_segments_count_documents_per_subclass_and_set() -> None:
    data = eda_data(
        [("D1", "k", "a", "dev", {}), ("D2", "k", "a", "pool", {}), ("D3", "k", None, "dev", {})],
        {"k": {}},
        sets=("dev", "pool"),
    )
    assert segments(data)["k"] == {
        "(none)": {"documents": 1, "by_set": {"dev": 1, "pool": 0}},
        "a": {"documents": 2, "by_set": {"dev": 1, "pool": 1}},
    }
