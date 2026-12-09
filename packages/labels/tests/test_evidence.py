"""Field evidence (core extraction schema plan, step 1): synthetic cases for every number the
report gives, its refusals, its determinism, and the committed report on the ``current`` set."""

from __future__ import annotations

import importlib.util
import json
import random
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from typer.testing import CliRunner

from mailroom_labels.cli import app
from mailroom_labels.errors import ConfigError
from mailroom_labels.evidence import (
    field_evidence,
    read_scoring_fields,
    render_evidence_markdown,
    report_json,
    scoring_fields_ref,
    value_token,
)
from mailroom_labels.evidence_rules import judged_evidence_from_files
from mailroom_labels.models import DocumentLabels, FieldLabel
from mailroom_labels.profile import parse_profile
from mailroom_labels.splits import SplitAssignments

ROOT = Path(__file__).resolve().parents[3]
CLIENT = ROOT / "config/clients/mailroom-dataset"
REPORTS = ROOT / "docs/reports/labels"
REPORT_DATE = "2026-12-09"
TIER_OF = {"hub": "ground_truth", "near_gold": "silver", "interim": "silver", "gold": "gold"}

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
            "letter": {
                "subclasses": ["memo", "notice"],
                "fields": {
                    "sender": {"type": "name"},
                    "sent_on": {"type": "date"},
                    "kind": {"type": "label"},
                    "stamp": {"type": "id"},
                },
            }
        },
    }
)
#: ``stamp`` is offered by ``notice`` only; the rest by every subclass.
SCORING = {
    "letter": {
        "sender": ("name", None),
        "sent_on": ("date", None),
        "kind": ("label", None),
        "stamp": ("id", ("notice",)),
    }
}


def label(value: Any, status: str = "hub", presence: str | None = None) -> FieldLabel:
    if presence is None:
        presence = "schema_documented_absence" if value in (None, "", []) else "populated"
    return FieldLabel(
        value=value,
        status=status,
        tier=TIER_OF[status],
        presence=presence,
        source="test",
        rank=status,
        layers_seen=(),
    )


def doc(doc_id: str, subclass: str, verified: bool = True, **fields: FieldLabel) -> DocumentLabels:
    return DocumentLabels(
        document_id=doc_id,
        doc_class="letter",
        subclass=subclass,
        verified=verified,
        unverified_reasons=() if verified else ("stale_label",),
        fields=fields,
        scorable_fields=frozenset(fields) if verified else frozenset(),
    )


def split(assign: dict[str, str]) -> SplitAssignments:
    return SplitAssignments(
        split_id="example",
        manifest_hash="0" * 64,
        sets=("dev", "heldout", "pool"),
        _by_id=dict(sorted(assign.items())),
    )


def corpus() -> list[DocumentLabels]:
    """Twelve letters: sender valued on four only (the rest documented absent); sent_on valued
    on three; kind fixed by subclass (memo -> a, notice -> b) though split half and half across
    the class; stamp on notices only; one unverified document."""
    docs = []
    for i in range(12):
        sub = "memo" if i < 6 else "notice"
        fields = {
            "sender": label(f"P{i}" if i < 4 else None),
            "sent_on": label(f"2020-01-0{i + 1}" if i < 3 else None, status="near_gold"),
            "kind": label("a" if sub == "memo" else "b"),
        }
        if sub == "notice":
            fields["stamp"] = label(f"S{i % 2}", status="near_gold")
        docs.append(doc(f"D{i:02d}", sub, **fields))
    docs.append(doc("U01", "memo", verified=False, sender=label("P9")))
    return docs


def assignments() -> dict[str, str]:
    out = {f"D{i:02d}": ("dev" if i % 3 == 0 else "heldout" if i % 3 == 1 else "pool") for i in range(12)}
    return {**out, "U01": "dev"}


def report(docs: list[DocumentLabels] | None = None, **kw: Any) -> dict[str, Any]:
    kw.setdefault("pooled_exclude_sets", ())  # every set pooled, as the cases below count them
    return field_evidence(corpus() if docs is None else docs, PROFILE, split(assignments()), SCORING, **kw)


def test_valued_is_counted_apart_from_labelled() -> None:
    f = report()["classes"]["letter"]["fields"]["sender"]
    assert (f["labelled"], f["valued"]) == (12, 4)
    assert f["labelled_by_set"] == {"dev": 4, "heldout": 4, "pool": 4}
    assert f["valued_by_set"] == {"dev": 2, "heldout": 1, "pool": 1}
    assert f["dominant_share"] == round(8 / 12, 6) and f["dominant_value"] == "(empty)"


def test_a_field_with_few_values_gets_a_dominant_share_with_no_minimum() -> None:
    f = report()["classes"]["letter"]["fields"]["sent_on"]
    assert (f["labelled"], f["valued"]) == (12, 3)
    assert f["dominant_share"] == 0.75


def test_a_field_fixed_by_subclass_has_a_within_subclass_share_of_one() -> None:
    f = report()["classes"]["letter"]["fields"]["kind"]
    assert f["dominant_share"] == 0.5
    assert f["within_subclass_dominant_share"] == 1.0
    assert f["by_subclass"]["memo"]["dominant_share"] == 1.0
    assert f["dominant_value"] == value_token("a")  # a tie breaks on the value key, deterministically


def test_a_subclass_only_field_is_reported_per_offering_subclass() -> None:
    f = report()["classes"]["letter"]["fields"]["stamp"]
    assert (f["scope"], f["offered_by"]) == ("subclass", ["notice"])
    assert f["within_subclass_dominant_share"] is None
    notice = f["by_subclass"]["notice"]
    assert (notice["documents"], notice["labelled"], notice["valued"], notice["dominant_share"]) == (
        6,
        6,
        6,
        0.5,
    )
    assert f["by_subclass"]["memo"]["labelled"] == 0
    assert report()["classes"]["letter"]["fields"]["sender"]["scope"] == "class"


def test_set_and_subclass_counts_carry_a_tier_breakdown() -> None:
    """Every per-set count and every by_subclass row shows its tiers (the evidence rules read
    tier-weighted and truth-only counts from them), and each breakdown sums to its count."""
    zero = {"gold": 0, "ground_truth": 0, "silver": 0}
    c = report()["classes"]["letter"]
    sender, sent_on = c["fields"]["sender"], c["fields"]["sent_on"]
    assert sender["valued_by_set_by_tier"] == {
        "dev": {**zero, "ground_truth": 2},
        "heldout": {**zero, "ground_truth": 1},
        "pool": {**zero, "ground_truth": 1},
    }
    assert sent_on["valued_by_set_by_tier"]["dev"] == {**zero, "silver": 1}
    memo = sender["by_subclass"]["memo"]
    assert memo["valued_by_tier"] == {**zero, "ground_truth": 4}
    assert memo["labelled_by_tier"] == {**zero, "ground_truth": 6}
    assert memo["valued_by_set_by_tier"]["dev"] == {**zero, "ground_truth": 2}
    assert memo["documents_by_set"] == {"dev": 2, "heldout": 2, "pool": 2}
    notice = c["fields"]["stamp"]["by_subclass"]["notice"]
    assert notice["valued_by_tier"] == {**zero, "silver": 6}
    assert c["fields"]["stamp"]["by_subclass"]["memo"]["valued_by_set_by_tier"]["dev"] == zero
    for f in c["fields"].values():
        for row in (f, *f["by_subclass"].values()):
            for set_name, tiers in row["valued_by_set_by_tier"].items():
                assert sum(tiers.values()) == row["valued_by_set"][set_name]
            assert sum(row["valued_by_tier"].values()) == row["valued"]


def test_unverified_documents_are_counted_and_listed_never_used() -> None:
    c = report()["classes"]["letter"]
    assert (c["verified_documents"], c["unverified_documents"], c["unverified_document_ids"]) == (
        12,
        1,
        ["U01"],
    )
    assert c["fields"]["sender"]["labelled"] == 12  # U01's sender label is not counted


def test_a_document_missing_from_the_split_is_an_error_not_a_skip() -> None:
    assign = assignments()
    del assign["D05"]
    with pytest.raises(ConfigError) as info:
        field_evidence(corpus(), PROFILE, split(assign), SCORING, pooled_exclude_sets=())
    assert info.value.problems == ["D05: has no set in split 'example'"]


def test_retired_members_are_counted_apart_from_their_set() -> None:
    """A retired held-out document (the sandbox's ``heldout-retired.ids``) keeps its labels but
    is counted under ``heldout-retired``, never in ``heldout``; the buckets still sum to the
    class."""
    retiring = SplitAssignments(
        split_id="example",
        manifest_hash="0" * 64,
        sets=("dev", "heldout", "pool"),
        _by_id=dict(sorted(assignments().items())),
        _retired={"D01": "heldout", "D04": "heldout"},
    )
    out = field_evidence(corpus(), PROFILE, retiring, SCORING, pooled_exclude_sets=())
    plain = report()
    assert out["sets"] == ["dev", "heldout", "heldout-retired", "pool"]
    c, p = out["classes"]["letter"], plain["classes"]["letter"]
    assert c["verified_documents_by_set"]["heldout-retired"] == 2
    assert c["verified_documents_by_set"]["heldout"] == p["verified_documents_by_set"]["heldout"] - 2
    assert sum(c["verified_documents_by_set"].values()) == c["verified_documents"] == 12
    sender, plain_sender = c["fields"]["sender"], p["fields"]["sender"]
    assert sender["valued_by_set"]["heldout-retired"] == 1  # D01 holds a sender, D04 does not
    assert sender["valued_by_set"]["heldout"] == plain_sender["valued_by_set"]["heldout"] - 1
    assert sender["valued"] == plain_sender["valued"]


def test_counted_tiers_choose_what_the_counts_rest_on() -> None:
    every = report()["classes"]["letter"]["fields"]["sent_on"]
    gold_gt = report(counted_tiers=("gold", "ground_truth"))["classes"]["letter"]["fields"]["sent_on"]
    assert every["valued_by_tier"] == gold_gt["valued_by_tier"] == {"gold": 0, "ground_truth": 0, "silver": 3}
    assert (every["valued"], gold_gt["valued"], gold_gt["labelled"]) == (3, 0, 0)
    assert gold_gt["dominant_share"] is None
    assert report(counted_tiers=("gold", "ground_truth"))["counted_tiers"] == ["gold", "ground_truth"]
    with pytest.raises(ValueError):
        report(counted_tiers=("bronze",))


def test_a_list_value_is_compared_as_a_multiset() -> None:
    docs = [
        doc("D00", "memo", sender=label(["x", "y"])),
        doc("D01", "memo", sender=label(["y", "x"])),
        doc("D02", "memo", sender=label(["x"])),
    ]
    f = field_evidence(
        docs, PROFILE, split({"D00": "dev", "D01": "dev", "D02": "pool"}), SCORING, pooled_exclude_sets=()
    )
    assert f["classes"]["letter"]["fields"]["sender"]["dominant_share"] == round(2 / 3, 6)


#: Exclusion set the committed evidence rules name (Task 0 of the MAUD/CUAD plan).
HELDOUT_SETS = ("heldout", "heldout-retired")


def heldout_only_report() -> dict[str, Any]:
    """Five memos whose only sender values sit in held-out (D02) and retired held-out (D03); the
    dev and pool memos document an absence. Notices never hold a sender."""
    docs = [
        doc("D00", "memo", sender=label(None)),
        doc("D01", "memo", sender=label(None)),
        doc("D02", "memo", sender=label("P2")),
        doc("D03", "memo", sender=label("P3")),
        doc("D04", "notice", sender=label(None)),
        doc("D05", "notice", sender=label(None)),
    ]
    assign = {"D00": "dev", "D01": "pool", "D02": "heldout", "D03": "heldout", "D04": "dev", "D05": "heldout"}
    splits = SplitAssignments(
        split_id="example",
        manifest_hash="0" * 64,
        sets=("dev", "heldout", "pool"),
        _by_id=dict(sorted(assign.items())),
        _retired={"D03": "heldout"},
    )
    return field_evidence(docs, PROFILE, splits, SCORING, pooled_exclude_sets=HELDOUT_SETS)


def test_heldout_documents_never_enter_the_pooled_counts() -> None:
    """Regression (MAUD/CUAD plan, Task 0): the evidence rules count only pool, calibration and
    dev, so a held-out or retired held-out document adds to its per-set columns only, never to
    the pooled labelled, valued, per-tier or value counts the rules and the derivation read."""
    r = heldout_only_report()
    assert r["pooled_exclude_sets"] == ["heldout", "heldout-retired"]
    zero = {"gold": 0, "ground_truth": 0, "silver": 0}
    sender = r["classes"]["letter"]["fields"]["sender"]
    memo = sender["by_subclass"]["memo"]
    for row in (sender, memo):
        assert row["valued"] == 0
        assert row["valued_by_tier"] == zero
        assert row["valued_by_set"]["heldout"] == 1
        assert row["valued_by_set"]["heldout-retired"] == 1
        assert row["valued_by_set_by_tier"]["heldout"] == {**zero, "ground_truth": 1}
        assert row["dominant_share"] == 1.0  # only the documented absences are pooled
    assert (sender["labelled"], memo["labelled"]) == (3, 2)
    assert sender["labelled_by_tier"] == {**zero, "ground_truth": 3}
    assert sender["labelled_by_set"] == {"dev": 2, "heldout": 2, "heldout-retired": 1, "pool": 1}
    assert sender["dominant_value"] == "(empty)"
    assert sender["within_subclass_dominant_share"] == 1.0
    # documents stay counted per set; only the pooled field counts leave held-out out
    assert r["classes"]["letter"]["verified_documents"] == 6
    assert memo["documents_by_set"] == {"dev": 1, "heldout": 1, "heldout-retired": 1, "pool": 1}


def test_the_subclass_table_shows_the_pooled_documents_the_bars_are_sized_on() -> None:
    """The Markdown subclass table shows each subclass's documents over every set and in the
    pooled sets, which its scaled bars are sized on (owner's ruling of 2026-12-05), so a reader
    can re-derive a subclass bar. The six notices hold stamp; two of them are held-out."""
    md = render_evidence_markdown(report(pooled_exclude_sets=("heldout",)))
    assert "| Field | Subclass | Documents | Pooled documents | Labelled | Valued |" in md
    (row,) = [line for line in md.splitlines() if line.startswith("| stamp | notice |")]
    assert row.startswith("| stamp | notice | 6 | 4 | 4 | 4 |")
    # Control: with every set pooled, both columns are the same.
    every_set = render_evidence_markdown(report()).splitlines()
    (row,) = [line for line in every_set if line.startswith("| stamp | notice |")]
    assert row.startswith("| stamp | notice | 6 | 6 | 6 | 6 |")


def test_an_excluded_set_the_split_does_not_have_is_an_error() -> None:
    """A misspelt excluded set would silently pool held-out again: refuse it."""
    with pytest.raises(ConfigError) as info:
        report(pooled_exclude_sets=("held-out",))
    assert info.value.problems == ["pooled_exclude_sets: 'held-out' is not a set of split 'example'"]


def test_the_replication_test_still_reads_heldout() -> None:
    """The subclass-add replication check (``schema_families.heldout_failing``) reads the
    held-out set's own columns, which the pooled exclusion keeps: the memos' held-out sender
    replicates against the notices (share 1 against 0), not ``heldout_too_few``."""
    from fractions import Fraction

    from mailroom_labels.schema_families import FamilyPolicy, field_meta, heldout_failing

    row = heldout_only_report()["classes"]["letter"]["fields"]["sender"]
    policy = FamilyPolicy(Fraction(15, 100), Fraction(3, 2), Fraction(3, 10), Fraction(2, 3), 3, 3, 1)
    meta = field_meta("letter", "sender", row)
    assert heldout_failing(meta, row["by_subclass"], "memo", ["notice"], "heldout", policy) == []
    assert heldout_failing(meta, row["by_subclass"], "notice", ["memo"], "heldout", policy) != []


def test_the_report_json_is_compact_and_parses_back() -> None:
    r = report()
    text = report_json(r)
    assert json.loads(text) == r and text == report_json(json.loads(text)) and text.endswith("}\n")
    assert '"valued_by_tier": {"gold": 0, "ground_truth": 4, "silver": 0}' in text  # a leaf, one line


def _dumps(r: dict[str, Any]) -> str:
    return json.dumps(r, indent=2, sort_keys=True)


@settings(max_examples=30, deadline=None)
@given(seed=st.integers(min_value=0, max_value=2**32 - 1))
def test_the_report_does_not_depend_on_input_order(seed: int) -> None:
    docs = corpus()
    random.Random(seed).shuffle(docs)
    shuffled = dict(random.Random(seed + 1).sample(sorted(assignments().items()), k=len(assignments())))
    again = field_evidence(docs, PROFILE, split(shuffled), SCORING, pooled_exclude_sets=())
    assert _dumps(again) == _dumps(report())
    assert render_evidence_markdown(again) == render_evidence_markdown(report())


def test_no_value_text_reaches_the_report() -> None:
    """A sentinel value is the dominant value of a field (positive control: it is in the data)
    and must not appear in either output; its token does."""
    sentinel = "SENTINEL-TEXT-7f3a"
    docs = [doc(f"D{i:02d}", "memo", sender=label(sentinel)) for i in range(3)]
    r = field_evidence(
        docs, PROFILE, split({d.document_id: "dev" for d in docs}), SCORING, pooled_exclude_sets=()
    )
    assert docs[0].fields["sender"].value == sentinel
    text = _dumps(r) + render_evidence_markdown(r)
    assert sentinel not in text and value_token(sentinel) in text


def test_the_value_token_is_the_labels_reports_token() -> None:
    spec = importlib.util.spec_from_file_location(
        "labels_report_for_tokens", ROOT / "packages/labels/scripts/labels_report.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    for value in (None, True, "Ann", "", [], ["a", "b"], {"k": 1}, 3.5, 0):
        assert value_token(value) == module._token(value)


def test_read_scoring_fields_reads_types_and_subclasses(tmp_path: Path) -> None:
    path = tmp_path / "scoring.yaml"
    path.write_text(
        "classes:\n  - key: letter\n    fields:\n      sender: name\n"
        "      stamp: {type: id, subclasses: [notice]}\n",
        encoding="utf-8",
    )
    assert read_scoring_fields(path) == {"letter": {"sender": ("name", None), "stamp": ("id", ("notice",))}}
    path.write_text(
        "classes:\n  - key: letter\n    fields:\n      sender: {subclasses: [x]}\n", encoding="utf-8"
    )
    with pytest.raises(ConfigError, match="letter.sender: no type"):
        read_scoring_fields(path)


SCORING_YAML = (
    "audit:\n  token_coverage: 0.7\n"
    "classes:\n  - key: letter\n    fields:\n      sender: name\n      sent_on: date\n"
    "      kind: label\n      stamp: {type: id, subclasses: [notice, memo]}\n"
    "      unprofiled: name\n"
)


@pytest.mark.parametrize(
    ("old", "new", "moves"),
    [
        ("token_coverage: 0.7", "token_coverage: 0.75", False),  # an audit threshold
        ("[notice, memo]", "[memo, notice, memo]", False),  # the same subclasses, reordered
        ("      unprofiled: name\n", "      unprofiled: date\n", False),  # a field the profile lacks
        ("sent_on: date", "sent_on: name", True),  # a field type
        ("stamp: {type: id,", "stamp: {type: label,", True),  # a mapping field's type
        ("[notice, memo]", "[notice]", True),  # the subclasses that offer it
        ("      kind: label\n", "", True),  # a field the scoring profile stops declaring
    ],
    ids=["audit", "reorder", "unprofiled", "type", "mapping-type", "subclasses", "undeclared"],
)
def test_the_scoring_fields_hash_moves_only_with_what_the_report_reads(
    tmp_path: Path, old: str, new: str, moves: bool
) -> None:
    """Owner ruling 2026-12-09: the report hashes only the scoring profile's field types and
    offering subclasses of the client profile's fields, never the whole file, so an edit to a
    threshold or an audit setting leaves the hash alone and a type change moves it."""
    path = tmp_path / "scoring.yaml"
    path.write_text(SCORING_YAML, encoding="utf-8")
    before = scoring_fields_ref("scoring.yaml", read_scoring_fields(path), PROFILE)
    assert old in SCORING_YAML
    path.write_text(SCORING_YAML.replace(old, new), encoding="utf-8")
    after = scoring_fields_ref("scoring.yaml", read_scoring_fields(path), PROFILE)
    assert (before != after) is moves
    assert set(before) == {"name", "canonical_form", "fields_sha256"}
    assert before["name"] == "scoring.yaml" and len(before["fields_sha256"]) == 64


# --- the committed report on the current set ----------------------------------------------------


@lru_cache(maxsize=1)
def committed_inputs_report() -> dict[str, Any]:
    """The report the script commits: the current set, judged by the committed evidence rules."""
    return judged_evidence_from_files(
        rules=CLIENT / "extraction-schema/evidence-rules.yaml",
        profile=CLIENT / "profile.yaml",
        label_sets=CLIENT / "label-sets.yaml",
        label_set="current",
        labels_root=ROOT / "labels",
        splits=CLIENT / "splits/runbook-v2",
        scoring=CLIENT / "scoring.yaml",
        subclass_names=CLIENT / "extraction-schema/subclass-names.yaml",
    )


def test_the_committed_report_matches_a_fresh_build() -> None:
    fresh = committed_inputs_report()
    assert (REPORTS / f"field-evidence-{REPORT_DATE}.json").read_text(encoding="utf-8") == report_json(fresh)
    assert (REPORTS / f"field-evidence-{REPORT_DATE}.md").read_text(
        encoding="utf-8"
    ) == render_evidence_markdown(fresh)


def test_a_scoring_edit_that_changes_no_field_type_leaves_the_report_byte_identical(tmp_path: Path) -> None:
    """Regression (PR #113's phrase cut-off re-versioned all 62 lineages with no field change):
    an edit to the scoring profile's audit settings leaves the committed report's bytes, and so
    every lineage that pins the report's sha256, unchanged."""
    text = (CLIENT / "scoring.yaml").read_text(encoding="utf-8")
    edited = text.replace("  token_coverage: 0.7\n", "  token_coverage: 0.65\n", 1)
    assert edited != text
    (tmp_path / "scoring.yaml").write_text(edited, encoding="utf-8")
    fresh = judged_evidence_from_files(
        rules=CLIENT / "extraction-schema/evidence-rules.yaml",
        profile=CLIENT / "profile.yaml",
        label_sets=CLIENT / "label-sets.yaml",
        label_set="current",
        labels_root=ROOT / "labels",
        splits=CLIENT / "splits/runbook-v2",
        scoring=tmp_path / "scoring.yaml",
        subclass_names=CLIENT / "extraction-schema/subclass-names.yaml",
    )
    assert report_json(fresh) == (REPORTS / f"field-evidence-{REPORT_DATE}.json").read_text(encoding="utf-8")


def test_the_report_header_names_the_current_set_and_every_input_hash() -> None:
    r = committed_inputs_report()
    assert r["label_set"]["name"] == "current"
    assert {s["snapshot_id"]: s["manifest_hash"][:12] for s in r["label_set"]["snapshots"]} == {
        "gold-review-2026-11-18-r2": "4e8266d64f0d",
        "hub-ccd040f6": "9b4eec646758",
        "interim-2026-11-01": "1ddc940d6320",
        "near-gold-2026-11-30-r4": "e13f04d2bb86",
        "subclass-corrections-df4dfd1": "842e432b6d1c",
    }
    assert r["split"] == {
        "split_id": "runbook-v2",
        "manifest_hash": "4c48481a551f728e1dbe1ad60e401ac1c96a4f3184e73abc342d045dafa80f13",
    }
    assert r["counted_tiers"] == ["gold", "ground_truth", "silver"]
    assert "/" not in r["profile"]["name"] and "/" not in r["scoring_fields"]["name"]
    assert "scoring_profile" not in r  # the whole-file hash of the old reports (owner ruling 2026-12-09)


def test_the_design_worked_cases_on_the_committed_data() -> None:
    """Merger effective_date: many labels, few values. A CMS claim field fixed by subclass. The
    pooled counts leave held-out out (2026-12-05): effective_date's 8 held-out values stay in its
    held-out column only, and the claim fields' pooled 1,100 drop to the 820 outside held-out."""
    c = committed_inputs_report()["classes"]
    eff = c["merger_agreement"]["fields"]["effective_date"]
    assert (eff["labelled"], eff["valued"], eff["valued_by_set"]["dev"]) == (61, 15, 12)
    assert eff["valued_by_set"]["heldout"] == 8
    claim_type = c["insurance_claim"]["fields"]["claim_type"]
    assert (claim_type["valued"], claim_type["within_subclass_dominant_share"]) == (820, 1.0)
    assert claim_type["dominant_share"] == 0.545122
    coverage = c["insurance_claim"]["fields"]["coverage_determination"]
    assert coverage["within_subclass_dominant_share"] == 0.907317
    assert {cls: (x["verified_documents"], x["unverified_documents"]) for cls, x in c.items()} == {
        "contract": (600, 0),
        "corporate_record": (444, 6),
        "correspondence": (1000, 0),
        "insurance_claim": (1100, 0),
        "merger_agreement": (152, 0),
    }


def test_every_reported_type_equals_the_scoring_profiles_type() -> None:
    """The type is the client profile's; wherever the scoring profile declares the field, its
    type is the same. The fields it does not declare are the five annotation or overlay keys
    the Dojo never scores as an extraction field."""
    undeclared = []
    for cls, c in committed_inputs_report()["classes"].items():
        for name, f in c["fields"].items():
            if f["scoring_type"] is None:
                undeclared.append(f"{cls}.{name}")
            else:
                assert f["scoring_type"] == f["type"], f"{cls}.{name}"
    assert sorted(undeclared) == [
        "contract.cuad_clause_labels",
        "correspondence.content_topic",
        "correspondence.sentiment_label",
        "insurance_claim.cms_source_table",
        "merger_agreement.maud_clause_labels",
    ]


def test_the_cli_writes_the_report(tmp_path: Path) -> None:
    args = [
        "evidence",
        "--profile",
        str(CLIENT / "profile.yaml"),
        "--label-sets",
        str(CLIENT / "label-sets.yaml"),
        "--labels-root",
        str(ROOT / "labels"),
        "--splits",
        str(CLIENT / "splits/runbook-v2"),
        "--scoring",
        str(CLIENT / "scoring.yaml"),
        "--rules",
        str(CLIENT / "extraction-schema/evidence-rules.yaml"),
        "--subclass-names",
        str(CLIENT / "extraction-schema/subclass-names.yaml"),
        "--json-out",
        str(tmp_path / "e.json"),
        "--md-out",
        str(tmp_path / "e.md"),
    ]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, result.output
    assert json.loads((tmp_path / "e.json").read_text()) == committed_inputs_report()
    bad = CliRunner().invoke(app, [*args[:-4], "--label-set", "nope", *args[-4:]])
    assert bad.exit_code == 1 and not (tmp_path / "nope.json").exists()
