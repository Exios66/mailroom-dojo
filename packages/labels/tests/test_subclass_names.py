"""Schema subclass names (``mailroom_labels.subclass_names``): the file's checks, the profile
view the lineages are derived on, the evidence report counted by schema name, and the committed
names for contracts against the Dojo scoring profile's subclass catalog."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from mailroom_labels.errors import ConfigError
from mailroom_labels.evidence import field_evidence
from mailroom_labels.extraction_schema import slug
from mailroom_labels.models import DocumentLabels, FieldLabel
from mailroom_labels.profile import load_profile, parse_profile
from mailroom_labels.splits import SplitAssignments
from mailroom_labels.subclass_names import (
    SUBCLASS_NAMES_SCHEMA,
    SubclassNames,
    load_subclass_names,
    parse_subclass_names,
)

ROOT = Path(__file__).resolve().parents[3]
CLIENT = ROOT / "config/clients/mailroom-dataset"

PROFILE = parse_profile(
    {
        "client": "example",
        "dataset": {},
        "precedence": ["review:gold", "hub", "near_gold"],
        "scorable_statuses": ["hub", "near_gold", "gold", "interim", "staged"],
        "tiers": {
            "gold": ["gold"],
            "ground_truth": ["hub", "transformed_exact"],
            "silver": ["interim", "near_gold", "staged", "transformed_heuristic"],
        },
        "vocabularies": {},
        "classes": {
            "deal": {
                "subclasses": ["Joint Venture", "Joint Venture _ Filing", "License_Agreements"],
                "fields": {"parties": {"type": "entity_list:name"}},
            },
            "letter": {"subclasses": ["memo"], "fields": {"sender": {"type": "name"}}},
        },
    }
)

NAMES_RAW: dict[str, Any] = {
    "schema": SUBCLASS_NAMES_SCHEMA,
    "classes": {
        "deal": {
            "Joint Venture": "joint_venture",
            "Joint Venture _ Filing": "joint_venture",
            "License_Agreements": "license",
        }
    },
}


def names(raw: dict[str, Any] | None = None) -> SubclassNames:
    return parse_subclass_names(raw or NAMES_RAW, profile=PROFILE)


# --- the file -------------------------------------------------------------------------------


def test_dataset_names_map_to_schema_names_and_others_pass_through() -> None:
    n = names()
    assert n.schema_name("deal", "Joint Venture _ Filing") == "joint_venture"
    assert n.schema_name("deal", "license") == "license"  # a schema name passes through
    assert n.schema_name("letter", "memo") == "memo"  # a class the file does not name
    assert n.schema_name("deal", None) is None


def test_the_profile_view_lists_each_schema_name_once() -> None:
    view = names().apply(PROFILE)
    assert view.classes["deal"].subclasses == ("joint_venture", "license")
    assert view.classes["letter"].subclasses == ("memo",)
    assert PROFILE.classes["deal"].subclasses[0] == "Joint Venture"  # the original is unchanged


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        (lambda r: r["classes"]["deal"].pop("License_Agreements"), "have no schema name"),
        (lambda r: r["classes"]["deal"].update({"Retired Folder": "retired"}), "not subclasses the profile"),
        (lambda r: r["classes"]["deal"].update({"License_Agreements": "License"}), "must be lowercase"),
        (
            lambda r: r["classes"].update({"memo_class": {"memo": "memo"}}),
            "not a class of the client profile",
        ),
        (lambda r: r["classes"].update({"letter": {}}), "non-empty mapping"),
        (lambda r: r.update({"schema": "other/v9"}), "schema must be"),
        (lambda r: r.update({"extra": 1}), "unknown key"),
    ],
)
def test_a_bad_names_file_is_refused(edit: Any, message: str) -> None:
    raw = yaml.safe_load(yaml.safe_dump(NAMES_RAW))
    edit(raw)
    with pytest.raises(ConfigError, match=message):
        names(raw)


def test_an_absent_file_is_the_empty_table(tmp_path: Path) -> None:
    n = load_subclass_names(tmp_path / "subclass-names.yaml", PROFILE)
    assert n.classes == {} and n.ref == {"name": "subclass-names.yaml", "sha256": None}
    assert n.apply(PROFILE).classes["deal"].subclasses == PROFILE.classes["deal"].subclasses


def test_a_repeated_dataset_name_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "subclass-names.yaml"
    path.write_text(
        f"schema: {SUBCLASS_NAMES_SCHEMA}\nclasses:\n  deal:\n    IP: ip\n    IP: license\n", encoding="utf-8"
    )
    with pytest.raises(ConfigError, match="cannot read"):
        load_subclass_names(path)


# --- the committed names --------------------------------------------------------------------


def test_the_committed_contract_names_are_the_scoring_catalog_keys() -> None:
    """Every contract subclass the profile lists has a schema name, and the schema names are
    exactly the Dojo scoring profile's 25 canonical contract subclasses (the merger and contract
    design, section 4b): the raw joint-venture filing folder folds into joint_venture."""
    profile = load_profile(CLIENT / "profile.yaml")
    n = load_subclass_names(CLIENT / "extraction-schema/subclass-names.yaml", profile)
    scoring = yaml.safe_load((CLIENT / "scoring.yaml").read_text(encoding="utf-8"))
    contract = next(c for c in scoring["classes"] if c["key"] == "contract")
    catalog = {e["key"] for e in contract["subclasses"]["catalog"]}
    view = n.apply(profile)
    assert set(view.classes["contract"].subclasses) == catalog and len(catalog) == 25
    assert len(profile.classes["contract"].subclasses) == 26
    assert n.schema_name("contract", "Joint Venture _ Filing") == "joint_venture"
    # each dataset spelling maps to the key the scoring profile's own fold gives it, so a
    # swapped pair cannot pass on the set of names alone
    aliases = contract["subclasses"]["aliases"]
    for dataset_name, schema_name in n.classes["contract"].items():
        assert aliases.get(slug(dataset_name), slug(dataset_name)) == schema_name, dataset_name
    # the other classes already use their schema names
    assert set(n.classes) == {"contract"}


# --- the evidence report counted by schema name ---------------------------------------------


def _doc(doc_id: str, sub: str, valued: bool) -> DocumentLabels:
    value = ["A", "B"] if valued else []
    lab = FieldLabel(
        value=value,
        status="hub",
        tier="ground_truth",
        presence="populated" if valued else "schema_documented_absence",
        source="test",
        rank="hub",
        layers_seen=(),
    )
    return DocumentLabels(
        document_id=doc_id,
        doc_class="deal",
        subclass=sub,
        verified=True,
        unverified_reasons=(),
        fields={"parties": lab},
        scorable_fields=frozenset({"parties"}),
    )


def _evidence(documents: list[DocumentLabels], subclass_names: SubclassNames | None) -> dict[str, Any]:
    split = SplitAssignments(
        split_id="example",
        manifest_hash="0" * 64,
        sets=("dev", "heldout"),
        _by_id={d.document_id: ("heldout" if d.document_id.endswith("h") else "dev") for d in documents},
    )
    scoring = {"deal": {"parties": ("entity_list:name", None)}}
    return field_evidence(
        documents, PROFILE, split, scoring, subclass_names=subclass_names, pooled_exclude_sets=()
    )


def test_the_report_counts_two_dataset_spellings_as_one_schema_subclass() -> None:
    docs = [_doc("J1", "Joint Venture", True), _doc("J2h", "Joint Venture _ Filing", True)]
    docs.append(_doc("L1", "License_Agreements", False))
    c = _evidence(docs, names())["classes"]["deal"]
    assert c["subclass_documents"] == {"joint_venture": 2, "license": 1}
    jv = c["fields"]["parties"]["by_subclass"]["joint_venture"]
    assert (jv["documents"], jv["labelled"], jv["valued"]) == (2, 2, 2)
    assert jv["documents_by_set"] == {"dev": 1, "heldout": 1}
    # without the names the dataset spellings stay apart
    raw = _evidence(docs, None)["classes"]["deal"]
    assert set(raw["subclass_documents"]) == {"Joint Venture", "Joint Venture _ Filing", "License_Agreements"}


def test_a_subclass_row_counts_its_labelled_documents_per_set() -> None:
    """Regression: a subclass row had no ``labelled_by_set``, so the held-out check spread the
    subclass's labelled documents over its sets by document count and a held-out set that is
    mostly unlabelled diluted the share (corporate add-ons failed heldout_share_gap on it)."""
    docs = [
        _doc("J1", "Joint Venture", True),
        _doc("J2", "Joint Venture", True),
        _doc("J3h", "Joint Venture", True),
    ]
    docs.append(_doc("J4h", "Joint Venture", False))
    row = _evidence(docs, names())["classes"]["deal"]["fields"]["parties"]["by_subclass"]["joint_venture"]
    assert row["labelled_by_set"] == {"dev": 2, "heldout": 2}
    assert row["valued_by_set"] == {"dev": 2, "heldout": 1}


def test_a_named_names_file_that_does_not_exist_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="does not exist"):
        load_subclass_names(tmp_path / "subclas-names.yaml", PROFILE, required=True)


def test_the_loaded_tables_are_read_only() -> None:
    n = names()
    with pytest.raises(TypeError):
        n.classes["deal"]["License_Agreements"] = "joint_venture"  # type: ignore[index]
    with pytest.raises(TypeError):
        n.classes["other"] = {}  # type: ignore[index]


def test_offered_by_in_a_dataset_spelling_is_read_as_the_schema_name() -> None:
    """A scoring profile that names an offering subclass as the dataset does still offers the
    field on the schema subclass, with no empty row left under the dataset spelling."""
    docs = [_doc("J1", "Joint Venture", True), _doc("L1", "License_Agreements", False)]
    split = SplitAssignments(
        split_id="example", manifest_hash="0" * 64, sets=("dev",), _by_id={"J1": "dev", "L1": "dev"}
    )
    scoring = {"deal": {"parties": ("entity_list:name", ("Joint Venture _ Filing",))}}
    f = field_evidence(docs, PROFILE, split, scoring, subclass_names=names(), pooled_exclude_sets=())[
        "classes"
    ]["deal"]["fields"]["parties"]
    assert f["offered_by"] == ["joint_venture"]
    assert set(f["by_subclass"]) == {"joint_venture", "license"}
