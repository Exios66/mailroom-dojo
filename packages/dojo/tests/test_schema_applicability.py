"""G3: the Dojo scores each document on its effective extraction schema and reports label tiers.

Gold gate design, sections 1 and 2 (ADR-0010, ADR-0011): a field outside a document's
effective schema is not requested (never a miss, never in an average); a misrouted document
is scored on its true subclass's schema, so an error there is a zero; a schema the profile
cannot score is refused by name; and every scored field carries its label tier, so silver
is reported apart from gold and ground truth. The schemas here are stand-ins with the
labels package's ``EffectiveSchema`` attributes; one test reads the committed lineages.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from mailroom_dojo.field_scoring import (
    MissingTierError,
    PlaceholderSchemaError,
    SchemaMismatchError,
    ScoringSchema,
    check_scoring_schema,
    score_extraction,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
SCHEMA_DIR = REPO_ROOT / "config/clients/mailroom-dataset/extraction-schema"


@dataclass(frozen=True)
class FakeSchemaField:
    name: str
    type: str
    status: str = "confirmed"


@dataclass(frozen=True)
class FakeSchema:
    """The labels package's EffectiveSchema shape (extra attributes included)."""

    id: str
    hash: str
    doc_class: str
    subclass: str | None
    fields: tuple[FakeSchemaField, ...]
    selection_status: str = "selected"
    warnings: tuple[str, ...] = ()


#: The insurance_claim v1 core: five fields, typed as the profile types them.
INSURANCE_CORE = FakeSchema(
    id="insurance_claim/property@v1",
    hash="f" * 64,
    doc_class="insurance_claim",
    subclass="property",
    fields=(
        FakeSchemaField("claim_number", "id"),
        FakeSchemaField("policy_number", "id"),
        FakeSchemaField("insured_party", "name"),
        FakeSchemaField("date_of_loss", "date"),
        FakeSchemaField("claimed_amount", "money"),
    ),
)

EXPECTED = {
    "claim_number": "CLM-1",
    "policy_number": "POL-9",
    "insured_party": "Acme Corp",
    "date_of_loss": "2024-03-01",
    "claimed_amount": "$1,000.00",
    "adjuster": "Adjuster One",
    "damages_description": "water damage in the kitchen",
}


def test_the_stand_in_is_a_scoring_schema():
    assert isinstance(INSURANCE_CORE, ScoringSchema)


def test_a_field_outside_the_schema_is_not_requested_and_changes_no_average(mailroom_profile):
    """adjuster and damages_description are labelled but outside the schema: listed, never scored."""
    predicted = dict(EXPECTED, adjuster="Someone Else", damages_description="fire")
    result = score_extraction(
        mailroom_profile, "insurance_claim", predicted, EXPECTED, schema=INSURANCE_CORE, subclass="property"
    )
    assert set(result.field_scores) == {f.name for f in INSURANCE_CORE.fields}
    assert result.not_requested_fields == ("adjuster", "damages_description")
    assert result.overall_score == 1.0
    without = score_extraction(mailroom_profile, "insurance_claim", predicted, EXPECTED)
    assert without.overall_score < 1.0 and "adjuster" in without.field_scores
    assert result.to_dict()["schema"] == {"id": INSURANCE_CORE.id, "hash": INSURANCE_CORE.hash}
    assert result.to_dict()["not_requested_fields"] == ["adjuster", "damages_description"]


def test_without_a_schema_the_result_serializes_as_before(mailroom_profile):
    """No schema and no tiers: no new key in to_dict, so the old Dojo's output shape holds."""
    result = score_extraction(mailroom_profile, "insurance_claim", EXPECTED, EXPECTED)
    assert set(result.to_dict()) == {
        "doc_class",
        "field_scores",
        "overall_score",
        "ambiguous_fields",
        "entity_list_scores",
        "entity_list_audit",
        "trace",
    }
    assert result.schema_id is None and result.not_requested_fields == () and result.field_tiers is None


def test_a_misrouted_document_is_scored_on_its_true_schema_as_zeros(mailroom_profile):
    """The sorter sent a claim down the correspondence path, so the prediction holds correspondence
    fields. Scored on the claim's true schema, every requested field is a zero, not an unscored row."""
    predicted = {"sender": "Acme Corp", "recipient": "Insurer", "communication_date": "2024-03-01"}
    result = score_extraction(
        mailroom_profile, "insurance_claim", predicted, EXPECTED, schema=INSURANCE_CORE, subclass="property"
    )
    assert result.field_scores == {f.name: 0.0 for f in INSURANCE_CORE.fields}
    assert result.overall_score == 0.0


def test_the_audit_skips_fields_outside_the_schema(mailroom_profile):
    """A prediction outside the schema is not audited either: nothing about it is reported."""
    predicted = dict(EXPECTED, adjuster="Adjuster One")
    text = "Claim CLM-1 on policy POL-9 for Acme Corp, adjuster Adjuster One."
    result = score_extraction(
        mailroom_profile,
        "insurance_claim",
        predicted,
        EXPECTED,
        doc_text=text,
        schema=INSURANCE_CORE,
        subclass="property",
    )
    assert "adjuster" not in result.entity_list_audit
    assert "claim_number" in result.entity_list_audit


@pytest.mark.parametrize(
    ("schema", "error", "match"),
    [
        (replace(INSURANCE_CORE, selection_status="placeholder"), PlaceholderSchemaError, "placeholder"),
        (replace(INSURANCE_CORE, doc_class="correspondence"), SchemaMismatchError, "not 'insurance_claim'"),
        (
            replace(INSURANCE_CORE, fields=(FakeSchemaField("vin", "id"),)),
            SchemaMismatchError,
            "requests 'vin'",
        ),
        (
            replace(INSURANCE_CORE, fields=(FakeSchemaField("claim_number", "name"),)),
            SchemaMismatchError,
            "types 'claim_number' as 'name'; the profile types it 'id'",
        ),
    ],
    ids=["placeholder", "other class", "undeclared field", "type differs"],
)
def test_a_schema_the_profile_cannot_score_is_refused(mailroom_profile, schema, error, match):
    with pytest.raises(error, match=match):
        score_extraction(
            mailroom_profile, "insurance_claim", EXPECTED, EXPECTED, schema=schema, subclass="property"
        )


def test_every_committed_selected_schema_checks_clean_against_the_profile(mailroom_profile):
    """Each class core and subclass schema on disk that is selected names only fields the scoring
    profile declares, with the same type; placeholder classes are refused, never scored."""
    extraction_schema = pytest.importorskip("mailroom_labels.extraction_schema")
    lineages = extraction_schema.load_lineages(SCHEMA_DIR)
    checked = placeholders = 0
    for doc_class, subclasses in lineages.applicability().items():
        for subclass in (None, *subclasses):
            schema = lineages.effective_schema(doc_class, subclass)
            if schema.selection_status != "selected":
                with pytest.raises(PlaceholderSchemaError):
                    check_scoring_schema(mailroom_profile, doc_class, schema, subclass=subclass)
                placeholders += 1
                continue
            assert check_scoring_schema(mailroom_profile, doc_class, schema, subclass=subclass) == set(
                schema.field_names
            )
            checked += 1
    assert checked > 0 and placeholders > 0


# Label tiers on extraction scores


def test_scores_are_reported_per_tier_and_silver_stays_apart(mailroom_profile):
    """Ground-truth and silver fields each get their own mean; overall_score still pools them as before."""
    expected = {k: EXPECTED[k] for k in ("claim_number", "policy_number", "claimed_amount")}
    predicted = dict(expected, claimed_amount="$5.00")
    tiers = {"claim_number": "ground_truth", "policy_number": "ground_truth", "claimed_amount": "silver"}
    result = score_extraction(mailroom_profile, "insurance_claim", predicted, expected, expected_tiers=tiers)
    assert result.field_tiers == tiers
    assert result.overall_by_tier == {"ground_truth": 1.0, "silver": 0.0}
    assert result.to_dict()["overall_by_tier"] == {"ground_truth": 1.0, "silver": 0.0}


def test_a_scored_field_without_a_tier_is_refused(mailroom_profile):
    with pytest.raises(MissingTierError, match="'policy_number'"):
        score_extraction(
            mailroom_profile,
            "insurance_claim",
            EXPECTED,
            EXPECTED,
            expected_tiers={"claim_number": "gold"},
            schema=INSURANCE_CORE,
            subclass="property",
        )
    with pytest.raises(MissingTierError, match="outside"):
        score_extraction(
            mailroom_profile,
            "insurance_claim",
            EXPECTED,
            EXPECTED,
            expected_tiers={"claim_number": "near_gold"},
        )


def test_a_not_requested_field_needs_no_tier(mailroom_profile):
    """Tiers are asked only of scored fields: a label outside the schema may come without one."""
    tiers = {f.name: "gold" for f in INSURANCE_CORE.fields}
    result = score_extraction(
        mailroom_profile,
        "insurance_claim",
        EXPECTED,
        EXPECTED,
        schema=INSURANCE_CORE,
        subclass="property",
        expected_tiers=tiers,
    )
    assert result.overall_by_tier == {"gold": 1.0}


# Row variants inside the schema (the CMS DE-SynPUF variant of insurance_claim)

CMS_EXPECTED = {"claim_number": "C-1", "cms_source_table": "carrier"}


def test_a_variant_field_the_schema_does_not_request_is_not_requested(mailroom_profile):
    """On the core schema, the variant's documented-absent adjuster and its marker are not scored:
    the variant rules apply inside the schema only."""
    predicted = {"claim_number": "C-1", "adjuster": "Someone", "claim_type": "carrier"}
    result = score_extraction(
        mailroom_profile,
        "insurance_claim",
        predicted,
        CMS_EXPECTED,
        schema=INSURANCE_CORE,
        subclass="property",
    )
    assert result.field_scores == {"claim_number": 1.0}
    # adjuster exists only because the prediction states it, so it is not listed as a labelled field.
    assert result.not_requested_fields == ("cms_source_table",)


def test_a_schema_that_requests_variant_fields_scores_them_by_the_variant_rules(mailroom_profile):
    """A variant-added field (cms_source_table) is a declared field for the schema check, and a
    documented-absent field the schema requests scores 0.0 when the prediction states it."""
    schema = replace(
        INSURANCE_CORE,
        fields=(
            FakeSchemaField("claim_number", "id"),
            FakeSchemaField("adjuster", "name"),
            FakeSchemaField("cms_source_table", "label"),
        ),
    )
    assert check_scoring_schema(mailroom_profile, "insurance_claim", schema, subclass="property") == {
        "claim_number",
        "adjuster",
        "cms_source_table",
    }
    predicted = {"claim_number": "C-1", "adjuster": "Someone", "cms_source_table": "carrier"}
    result = score_extraction(
        mailroom_profile, "insurance_claim", predicted, CMS_EXPECTED, schema=schema, subclass="property"
    )
    assert result.field_scores == {"claim_number": 1.0, "adjuster": 0.0, "cms_source_table": 1.0}


def test_a_documented_absent_addition_takes_the_tier_of_the_variant_marker(mailroom_profile):
    """adjuster is not in the expected labels; the variant adds it because the prediction states it,
    so its score rests on the marker's label and takes the marker's tier."""
    predicted = {"claim_number": "C-1", "adjuster": "Someone", "cms_source_table": "carrier"}
    tiers = {"claim_number": "ground_truth", "cms_source_table": "silver"}
    result = score_extraction(
        mailroom_profile, "insurance_claim", predicted, CMS_EXPECTED, expected_tiers=tiers
    )
    assert result.field_scores["adjuster"] == 0.0
    assert result.field_tiers["adjuster"] == "silver"
    with pytest.raises(MissingTierError, match="has no label tier"):
        score_extraction(
            mailroom_profile,
            "insurance_claim",
            predicted,
            CMS_EXPECTED,
            expected_tiers={"claim_number": "gold"},
        )


# Hardening after the adversarial review


def test_a_schema_resolved_for_another_subclass_is_refused(mailroom_profile):
    """Regression: a document labelled bylaws scored on the subsidiary_list schema scored 1.0 instead of
    zeros, because its own fields became not requested. The schema must be its labelled subclass's."""
    with pytest.raises(SchemaMismatchError, match="another subclass"):
        score_extraction(
            mailroom_profile, "insurance_claim", EXPECTED, EXPECTED, schema=INSURANCE_CORE, subclass="auto"
        )
    with pytest.raises(SchemaMismatchError, match="another subclass"):
        score_extraction(
            mailroom_profile, "insurance_claim", EXPECTED, EXPECTED, schema=INSURANCE_CORE, subclass=None
        )
    result = score_extraction(
        mailroom_profile, "insurance_claim", EXPECTED, EXPECTED, schema=INSURANCE_CORE, subclass=" Property "
    )
    assert result.overall_score == 1.0


def test_a_schema_needs_the_documents_labelled_subclass(mailroom_profile):
    with pytest.raises(TypeError, match="needs subclass="):
        score_extraction(mailroom_profile, "insurance_claim", EXPECTED, EXPECTED, schema=INSURANCE_CORE)


def test_a_core_fallback_carries_its_warning(mailroom_profile):
    """A subclass with no lineage of its own is scored on the class core, and the result says so."""
    fallback = replace(
        INSURANCE_CORE, id="insurance_claim/core@v1", subclass="flood", warnings=("no lineage",)
    )
    result = score_extraction(
        mailroom_profile, "insurance_claim", EXPECTED, EXPECTED, schema=fallback, subclass="flood"
    )
    assert result.schema_warnings == ("no lineage",)
    assert result.to_dict()["schema_warnings"] == ["no lineage"]


@pytest.mark.parametrize(
    ("schema", "match"),
    [
        (replace(INSURANCE_CORE, fields=()), "requests no field"),
        (
            replace(INSURANCE_CORE, fields=(FakeSchemaField("claim_number", "id"),) * 2),
            "names 'claim_number' twice",
        ),
        (replace(INSURANCE_CORE, doc_class=" INSURANCE_CLAIM "), "is for class"),
    ],
    ids=["empty", "duplicate field", "class not written as the profile key"],
)
def test_a_malformed_schema_is_refused(mailroom_profile, schema, match):
    with pytest.raises(SchemaMismatchError, match=match):
        check_scoring_schema(mailroom_profile, "insurance_claim", schema, subclass="property")


def test_a_prediction_outside_the_schema_does_not_steer_documented_absence(mailroom_profile):
    """Regression: a predicted field outside the schema counted as 'a prediction', which turned a requested
    documented-absent field from unscored into 1.0."""
    schema = replace(
        INSURANCE_CORE, fields=(FakeSchemaField("claim_number", "id"), FakeSchemaField("adjuster", "name"))
    )
    expected = {"claim_number": "C-1", "cms_source_table": "carrier", "adjuster": ""}
    result = score_extraction(
        mailroom_profile,
        "insurance_claim",
        {"damages_description": "fire"},
        expected,
        schema=schema,
        subclass="property",
    )
    assert "adjuster" not in result.field_scores
    assert result.field_scores == {"claim_number": 0.0}


def test_a_labelled_field_without_a_tier_is_refused_under_a_variant(mailroom_profile):
    """Only a variant addition (absent from the labels) borrows the marker's tier; a labelled field
    with no tier is refused even when a variant is active."""
    expected = dict(CMS_EXPECTED, claimed_amount="$1")
    with pytest.raises(MissingTierError, match="'claimed_amount'"):
        score_extraction(
            mailroom_profile,
            "insurance_claim",
            expected,
            expected,
            expected_tiers={"claim_number": "gold", "cms_source_table": "silver"},
        )


def test_a_result_states_the_tiers_a_measure_built_on_it_rests_on(mailroom_profile):
    tiers = {"claim_number": "ground_truth", "claimed_amount": "silver"}
    expected = {k: EXPECTED[k] for k in tiers}
    result = score_extraction(mailroom_profile, "insurance_claim", expected, expected, expected_tiers=tiers)
    assert result.label_tiers == {"ground_truth", "silver"}
    assert (
        score_extraction(mailroom_profile, "insurance_claim", expected, expected).label_tiers == frozenset()
    )


def test_an_explicit_field_type_must_agree_with_the_schema(mailroom_profile):
    """Regression (#53 review): field_types cannot retype a requested field against the schema."""
    types = dict(mailroom_profile.field_types("insurance_claim"), claimed_amount="name")
    with pytest.raises(SchemaMismatchError, match="claimed_amount"):
        score_extraction(
            mailroom_profile,
            "insurance_claim",
            EXPECTED,
            EXPECTED,
            schema=INSURANCE_CORE,
            subclass="property",
            field_types=types,
        )
