"""Client profile loading: the valid synthetic profile loads; every invalid shape is refused
with every problem listed; a new class is a profile entry only (R4)."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml

from labels_testkit import PROFILE_PATH, hub_row, make_snapshot, near_gold_row
from mailroom_labels.coverage import coverage
from mailroom_labels.errors import ProfileError
from mailroom_labels.layers import corpus_index, read_layers
from mailroom_labels.models import STATUS_WORDS, TIERS
from mailroom_labels.profile import FIELD_TYPES, load_profile, parse_profile
from mailroom_labels.quality import check
from mailroom_labels.resolve import resolve
from mailroom_labels.snapshot import load_snapshot_set


def raw() -> dict:
    return yaml.safe_load(PROFILE_PATH.read_text(encoding="utf-8"))


def test_synthetic_profile_loads() -> None:
    prof = load_profile(PROFILE_PATH)
    assert prof.client == "synthetic-client"
    assert prof.rank_index("review:gold") == 0
    assert prof.rank_index("interim:disputed") is None
    assert prof.field_spec("letter", "urgency").vocabulary == "urgency"
    assert prof.field_spec("letter", "nope") is None
    assert prof.field_spec("nope", "sender") is None


def test_dojo_field_type_vocabulary() -> None:
    assert set(FIELD_TYPES) == {
        "name",
        "label",
        "date",
        "money",
        "id",
        "free_text",
        "containment",
        "cms_doc_ref",
        "entity_list",
        "entity_list:name",
        "entity_list:free_text",
        "entity_list:id",
        "entity_list:cms_doc_ref",
    }


def _mutate(path: str, value: object) -> dict:
    data = copy.deepcopy(raw())
    keys = path.split(".")
    node = data
    for key in keys[:-1]:
        node = node[key]
    if value is KeyError:
        del node[keys[-1]]
    else:
        node[keys[-1]] = value
    return data


@pytest.mark.parametrize(
    ("path", "value", "expected"),
    [
        ("classes.letter.fields.sender.type", "person", "is not a Dojo field type"),
        ("classes.letter.fields.sender.type", "entity_list:date", "is not a Dojo field type"),
        ("classes.letter.fields.urgency.vocabulary", "missing_vocab", "is not defined under vocabularies"),
        ("classes.letter.fields.sender.vocabulary", "urgency", "only a label is closed"),
        ("classes.letter.fields.sender.colour", "blue", "unknown key 'colour'"),
        ("precedence", ["review:gold", "hub", "interim:disputed"], "never truth"),
        ("precedence", ["review:gold", "hub", "hub"], "lists 'hub' twice"),
        ("precedence", ["hub", "made_up"], "unknown rank 'made_up'"),
        ("precedence", [], "precedence is empty"),
        ("scorable_statuses", ["hub", "silver"], "unknown status 'silver'"),
        ("vocabularies.urgency", [], "vocabularies.urgency is empty"),
        ("vocabularies.urgency", ["a", "a"], "lists 'a' twice"),
        ("classes", {}, "classes must be a non-empty mapping"),
        ("classes.letter.fields", {}, "fields must be a non-empty mapping"),
        ("classes.letter.subclasses", ["email", "email"], "lists 'email' twice"),
        ("client", " padded ", "client must be a non-empty name"),
        ("dataset", KeyError, "missing key 'dataset'"),
        ("extra_top", 1, "unknown key 'extra_top'"),
        ("classes.letter.fields.urgency.vocabulary", ["urgency"], "vocabulary must be a name"),
        ("classes.letter.fields.urgency.vocabulary", {"a": 1}, "vocabulary must be a name"),
        ("legacy_gold_reviews", ["review-x"], "legacy_gold_reviews must be a mapping"),
        ("legacy_gold_reviews", {"review-x": "ABC"}, "64 lowercase hex manifest hash"),
        ("legacy_gold_reviews", {" padded ": "0" * 64}, "not a name"),
    ],
)
def test_invalid_profile_is_refused_with_the_reason(path: str, value: object, expected: str) -> None:
    with pytest.raises(ProfileError) as info:
        parse_profile(_mutate(path, value))
    assert any(expected in p for p in info.value.problems), info.value.problems


def test_every_problem_is_listed_at_once() -> None:
    data = _mutate("classes.letter.fields.sender.type", "person")
    data["precedence"] = ["hub", "made_up"]
    data["scorable_statuses"] = ["silver"]
    with pytest.raises(ProfileError) as info:
        parse_profile(data)
    assert len(info.value.problems) == 3


def test_duplicate_yaml_key_is_refused(tmp_path: Path) -> None:
    text = PROFILE_PATH.read_text(encoding="utf-8").replace(
        "      recipient: {type: name, tier: tier1}\n",
        "      recipient: {type: name, tier: tier1}\n      sender: {type: id}\n",
    )
    path = tmp_path / "profile.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ProfileError, match="duplicate key 'sender'"):
        load_profile(path)


def test_unhashable_yaml_key_is_a_profile_error_not_a_crash(tmp_path: Path) -> None:
    text = PROFILE_PATH.read_text(encoding="utf-8").replace(
        "      recipient: {type: name, tier: tier1}\n",
        "      recipient: {type: name, tier: tier1}\n      ? [a, b]\n      : {type: id}\n",
    )
    path = tmp_path / "profile.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ProfileError, match="unhashable mapping key"):
        load_profile(path)


def test_unreadable_and_non_yaml_profiles(tmp_path: Path) -> None:
    with pytest.raises(ProfileError, match="cannot read"):
        load_profile(tmp_path / "absent.yaml")
    bad = tmp_path / "bad.yaml"
    bad.write_text("client: [unclosed\n", encoding="utf-8")
    with pytest.raises(ProfileError, match="not valid YAML"):
        load_profile(bad)
    bad.write_text("- a list\n", encoding="utf-8")
    with pytest.raises(ProfileError, match="must be a mapping"):
        load_profile(bad)


def test_a_new_document_class_is_a_profile_entry_only(tmp_path: Path) -> None:
    """R4 end to end: add a class nobody coded for; its labels load, check, resolve and
    show up in coverage with no code change."""
    data = raw()
    data["vocabularies"]["invoice_state"] = ["open", "paid"]
    data["classes"]["invoice"] = {
        "specialist": "invoice_specialist",
        "subclasses": ["utility"],
        "fields": {"total": {"type": "money"}, "state": {"type": "label", "vocabulary": "invoice_state"}},
    }
    prof = parse_profile(data)
    dirs = [
        make_snapshot(tmp_path, "hub", [hub_row("INV1", "invoice", "utility", {"total": "$5.00"})]),
        make_snapshot(
            tmp_path, "near_gold", [near_gold_row("INV1", {"state": "paid"}, "invoice", "utility")]
        ),
    ]
    snaps = load_snapshot_set(dirs)
    assert check(snaps, prof).findings == ()
    read = read_layers(snaps)
    (doc,) = resolve(read.records, prof, corpus_index(read.corpus))
    assert doc.scorable_fields == frozenset({"total", "state"})
    report = coverage([doc], prof)
    assert report["classes"]["invoice"]["fields"]["state"]["by_status"]["near_gold"] == 1


# --- review follow-ups: odd YAML that must still exit through ProfileError --------------------


def test_unknown_keys_of_mixed_types_are_all_reported(tmp_path: Path) -> None:
    data = raw()
    data[1] = "an integer key"
    data["typo"] = "a string key"
    data["classes"][next(iter(data["classes"]))][2] = "x"
    data["classes"][next(iter(data["classes"]))]["typo"] = "x"
    with pytest.raises(ProfileError) as info:
        parse_profile(data)
    text = str(info.value)
    assert "unknown key 1" in text and "unknown key 'typo'" in text
    assert "has unknown key 2" in text and "has unknown key 'typo'" in text


def test_dataset_value_that_is_not_json_is_a_profile_error(tmp_path: Path) -> None:
    text = PROFILE_PATH.read_text(encoding="utf-8")
    pinned = 'revision: "0000000000000000000000000000000000000000"'
    path = tmp_path / "profile.yaml"
    path.write_text(text.replace(pinned, "revision: 2026-11-18"))
    with pytest.raises(ProfileError, match="dataset.revision"):
        load_profile(path)
    path.write_text(text.replace(pinned, 'revision: "2026-11-18"'))
    assert load_profile(path).dataset["revision"] == "2026-11-18"


def test_invalid_utf8_is_a_profile_error(tmp_path: Path) -> None:
    path = tmp_path / "profile.yaml"
    path.write_bytes(PROFILE_PATH.read_bytes() + b"# \xff\xfe\n")
    with pytest.raises(ProfileError, match="profile.yaml"):
        load_profile(path)


# --- G1: label tiers ----------------------------------------------------------------------


def test_every_status_maps_to_exactly_one_tier() -> None:
    prof = load_profile(PROFILE_PATH)
    assert TIERS == ("gold", "ground_truth", "silver")
    assert {s: prof.tier_of(s) for s in STATUS_WORDS} == {
        "gold": "gold",
        "hub": "ground_truth",
        "interim": "silver",
        "near_gold": "silver",
        "staged": "silver",
        "transformed_exact": "ground_truth",
        "transformed_heuristic": "silver",
    }
    assert "silver" not in STATUS_WORDS  # a tier, never a status word
    assert "staged" in prof.scorable_statuses


@pytest.mark.parametrize(
    ("tiers", "expected"),
    [
        (
            {"gold": ["gold"], "ground_truth": ["hub"], "silver": ["interim", "near_gold"]},
            "'staged' is in no tier",
        ),
        (
            {"gold": ["gold"], "ground_truth": ["hub"], "silver": ["interim", "near_gold", "staged", "hub"]},
            "'hub' is in more than one tier",
        ),
        (
            {
                "gold": ["gold"],
                "ground_truth": ["hub"],
                "silver": ["interim", "near_gold", "staged", "silver"],
            },
            "unknown status 'silver'",
        ),
        (
            {
                "gold": ["gold"],
                "ground_truth": ["hub"],
                "silver": ["interim", "near_gold", "staged"],
                "bronze": [],
            },
            "unknown tier 'bronze'",
        ),
        (
            {"gold": ["gold"], "silver": ["hub", "interim", "near_gold", "staged"]},
            "lacks tier 'ground_truth'",
        ),
        (["gold"], "tiers must be a mapping"),
        (KeyError, "missing key 'tiers'"),
    ],
)
def test_an_unmapped_or_badly_mapped_status_fails_the_profile_load(tiers: object, expected: str) -> None:
    with pytest.raises(ProfileError) as info:
        parse_profile(_mutate("tiers", tiers))
    assert any(expected in p for p in info.value.problems), info.value.problems


def test_legacy_gold_reviews_is_optional_and_pins_id_to_hash() -> None:
    assert parse_profile(raw()).legacy_gold_reviews == {}
    pinned = parse_profile({**raw(), "legacy_gold_reviews": {"review-x": "a" * 64}})
    assert pinned.legacy_gold_reviews == {"review-x": "a" * 64}


# --- MAUD and CUAD Task 1: the transformed ranks and tiers (ADR-0017) ------------------------

COMMITTED_PROFILE = Path(__file__).resolve().parents[3] / "config/clients/mailroom-dataset/profile.yaml"


def test_precedence_places_transformed_ranks() -> None:
    """The generated profile puts an exact transformed label just above the staged cut and below
    an interim correction, and a heuristic one last, below near_gold (until the rank evaluation
    and the owner move it)."""
    assert list(load_profile(COMMITTED_PROFILE).precedence) == [
        "review:gold",
        "interim:correction",
        "transformed:exact",
        "staged",
        "hub",
        "review:near_gold",
        "interim:gap_fill",
        "interim:derived",
        "hub:absent",
        "near_gold",
        "transformed:heuristic",
    ]


def test_transformed_tiers() -> None:
    """An exact transformed label is ground truth, a heuristic one silver (ADR-0011), and both are
    scorable: the resolver scores only ``scorable_statuses``."""
    prof = load_profile(COMMITTED_PROFILE)
    assert dict(prof.tiers) == {
        "gold": ("gold",),
        "ground_truth": ("hub", "transformed_exact"),
        "silver": ("interim", "near_gold", "staged", "transformed_heuristic"),
    }
    assert {"transformed_exact", "transformed_heuristic"} <= set(prof.scorable_statuses)
