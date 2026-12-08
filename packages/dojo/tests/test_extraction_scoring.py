"""score_extraction: profile-driven rules, row variants, reported fallbacks, faults, threads and hostile
input."""

from __future__ import annotations

import dataclasses
import math
import socket
import threading
import time
from functools import cache

import pytest
from hypothesis import given
from hypothesis import strategies as st

from dojo_testkit import (
    MAILROOM_PROFILE_PATH,
    FakeSimilarity,
    canonical,
    mailroom_profile_mapping,
    minimal_profile_mapping,
)
from mailroom_dojo.field_scoring import (
    ExtractionScoreResult,
    FieldScorerRegistry,
    ScorerResultError,
    UnknownFieldTypeError,
    UnmappedFieldError,
    is_accepted_unscored_field,
    score_extraction,
)
from mailroom_dojo.field_scoring.row_variants import active_row_variant, marker_from_fallback
from mailroom_dojo.profile import ProfileError, load_scoring_profile

SAMPLE_VALUES = {
    "id": "C-1001",
    "date": "August 18, 2014",
    "money": "$1,000.00",
    "name": "Acme Corporation",
    "free_text": "The Seller shall deliver the goods within thirty days.",
    "containment": "the laws of the State of Delaware",
    "label": "other",
}
OLD_RESULT_KEYS = {
    "doc_class",
    "field_scores",
    "overall_score",
    "ambiguous_fields",
    "entity_list_scores",
    "entity_list_audit",
    "trace",
}


@cache
def _mailroom():
    """The mailroom profile, loaded once (hypothesis examples cannot take function-scoped fixtures)."""
    return load_scoring_profile(MAILROOM_PROFILE_PATH)


def _mailroom_with(**sections: dict):
    """The mailroom profile with some top-level sections updated."""
    mapping = mailroom_profile_mapping()
    for name, values in sections.items():
        if isinstance(values, dict):
            mapping.setdefault(name, {}).update(values)
        else:
            mapping[name] = values
    return load_scoring_profile(mapping)


def _sample(field_type: str) -> object:
    """A plausible value for a field type."""
    if field_type.startswith("entity_list"):
        return ["Acme Corporation", "Beta LLC"]
    return SAMPLE_VALUES[field_type]


@cache
def _fleet_profile():
    """A synthetic client whose class has a row variant: no Python names any of it."""
    mapping = minimal_profile_mapping()
    fields = mapping["classes"][0]["fields"]
    fields["garaging_address"] = "name"
    fields["vehicles"] = "entity_list:name"
    mapping["classes"][0]["variants"] = [
        {
            "name": "commercial_fleet",
            "marker": {
                "field": "fleet_kind",
                "values": ["fleet"],
                "fallback_fields": ["coverage_tier"],
                "skip_when_unstated": True,
            },
            "guard": {"field": "coverage_tier", "allowed": ["premium"], "allow_empty": True},
            "documented_absent_fields": ["garaging_address"],
            "field_type_overrides": {"vehicles": "entity_list:id"},
            "added_fields": {
                "fleet_kind": {"type": "label", "vocabulary": {"tokens": ["fleet"], "fold": "exact"}}
            },
        }
    ]
    return load_scoring_profile(mapping)


FLEET = "auto_policy_declaration"


# --- field types: the profile's, an explicit map, unknown and unmapped ----------------------------


@pytest.mark.parametrize(
    "class_key",
    [
        "contract",
        "corporate_record",
        "due_diligence",
        "correspondence",
        "compliance_filing",
        "court_opinion",
        "insurance_claim",
        "merger_agreement",
    ],
)
def test_no_field_type_map_means_the_profiles_map(mailroom_profile, class_key):
    """``field_types=None`` scores exactly like passing the class's map from the profile."""
    types = mailroom_profile.field_types(class_key)
    expected = {name: _sample(field_type) for name, field_type in types.items()}
    predicted = {name: value for index, (name, value) in enumerate(expected.items()) if index % 3}
    text = "Acme Corporation signed on 08/18/2014 for $1,000.00."
    from_profile = score_extraction(mailroom_profile, class_key, predicted, expected, doc_text=text)
    explicit = score_extraction(
        mailroom_profile, class_key, predicted, expected, field_types=types, doc_text=text
    )
    assert canonical(from_profile.to_dict()) == canonical(explicit.to_dict())
    assert from_profile.field_scores and from_profile.entity_list_audit


def test_an_unknown_class_needs_an_explicit_map(mailroom_profile):
    """Without a map an unknown class is a KeyError naming the known classes; with one it scores."""
    with pytest.raises(KeyError, match="unknown document class 'audit'"):
        score_extraction(mailroom_profile, "audit", {"finding": "ok"}, {"finding": "ok"})
    result = score_extraction(
        mailroom_profile, "audit", {"finding": "ok"}, {"finding": "ok"}, field_types={"finding": "free_text"}
    )
    assert result.field_scores == {"finding": 1.0}


def test_unregistered_types_fail_unless_scoring_them_as_name_is_asked(mailroom_profile):
    """An unknown type in a caller's map is refused, or scored as name and reported."""
    with pytest.raises(UnknownFieldTypeError, match="'severity': 'severity_scale'"):
        score_extraction(
            mailroom_profile,
            "audit",
            {"severity": "high"},
            {"severity": "High"},
            field_types={"severity": "severity_scale"},
        )
    result = score_extraction(
        mailroom_profile,
        "audit",
        {"severity": "high"},
        {"severity": "High"},
        field_types={"severity": "severity_scale"},
        unknown_field_types="score_as_name",
    )
    as_name = score_extraction(
        mailroom_profile,
        "audit",
        {"severity": "high"},
        {"severity": "High"},
        field_types={"severity": "name"},
    )
    assert result.field_type_fallbacks == {"severity": "severity_scale"}
    assert result.field_scores == as_name.field_scores
    with pytest.raises(ValueError, match="unknown_field_types must be"):
        score_extraction(mailroom_profile, "audit", {}, {}, field_types={}, unknown_field_types="guess")


@pytest.mark.parametrize(
    "arguments, message",
    [
        ({"field_types": {"finding": None}}, "not text"),
        ({"field_types": ["finding"]}, "field_types must be a mapping"),
        ({"predicted": [("finding", "x")]}, "predicted must be a mapping"),
        ({"expected": "finding=x"}, "expected must be a mapping"),
        ({"audit_predicted": ["x"]}, "audit_predicted must be a mapping"),
    ],
)
def test_malformed_arguments_are_type_errors(mailroom_profile, arguments, message):
    """Malformed maps fail at once with a TypeError naming the argument, never deep inside a scorer."""
    call = {"predicted": {"finding": "x"}, "expected": {"finding": "x"}, "field_types": {"finding": "name"}}
    call.update(arguments)
    with pytest.raises(TypeError, match=message):
        score_extraction(
            mailroom_profile,
            "audit",
            call["predicted"],
            call["expected"],
            field_types=call["field_types"],
            doc_text="x",
            audit_predicted=call.get("audit_predicted"),
        )


def test_unmapped_expected_keys_follow_the_profile_policy():
    """heuristic types a key by its name, skip leaves it out, error refuses it."""
    expected = {"policy_number": "P-1", "renewal_date": "2014-08-18"}
    predicted = {"policy_number": "P-1", "renewal_date": "August 18, 2014"}
    for policy, outcome in (
        ("heuristic", {"policy_number": 1.0, "renewal_date": 1.0}),
        ("skip", {"policy_number": 1.0}),
    ):
        profile = load_scoring_profile(minimal_profile_mapping(unmapped_fields=policy))
        assert score_extraction(profile, FLEET, predicted, expected).field_scores == outcome
    strict = load_scoring_profile(minimal_profile_mapping(unmapped_fields="error"))
    with pytest.raises(UnmappedFieldError, match="'renewal_date'"):
        score_extraction(strict, FLEET, predicted, expected)


def test_trace_retired_and_accepted_unscored_keys(mailroom_profile):
    """Trace and annotation keys are never scored; retired and accepted-unscored keys only when the map names
    them."""
    expected = {
        "parties": ["Acme"],
        "confidence": 0.9,
        "reasoning": "x",
        "gt_presence": "{}",
        "key_obligations": ["pay"],
        "merger_consideration": "all_cash",
    }
    predicted = {
        "parties": ["Acme"],
        "key_obligations": ["pay"],
        "merger_consideration": "all_cash",
        "confidence": 0.9,
    }
    default = score_extraction(mailroom_profile, "contract", predicted, expected)
    assert set(default.field_scores) == {"parties"}
    opted_in = score_extraction(
        mailroom_profile,
        "contract",
        predicted,
        expected,
        field_types={
            "parties": "entity_list:name",
            "key_obligations": "entity_list:free_text",
            "merger_consideration": "label",
            "confidence": "money",
        },
    )
    assert set(opted_in.field_scores) == {"parties", "key_obligations", "merger_consideration"}
    merger = score_extraction(mailroom_profile, "merger_agreement", predicted, expected)
    assert "merger_consideration" in merger.field_scores
    assert is_accepted_unscored_field(mailroom_profile, " CONTRACT ", "maud_clauses")
    assert not is_accepted_unscored_field(
        mailroom_profile, "contract", "maud_clauses", {"maud_clauses": "name"}
    )


# --- row variants ----------------------------------------------------------------------------------


def test_a_variant_row_scores_documented_absent_fields_both_ways():
    """Silence on a documented-absent field earns 1.0, a stated value 0.0, no prediction at all nothing."""
    profile = _fleet_profile()
    expected = {"fleet_kind": "fleet", "garaging_address": "", "policy_number": "P-1"}
    silent = score_extraction(profile, FLEET, {"policy_number": "P-1", "fleet_kind": "fleet"}, expected)
    assert silent.field_scores == {"fleet_kind": 1.0, "garaging_address": 1.0, "policy_number": 1.0}
    stated = score_extraction(
        profile, FLEET, {"fleet_kind": "fleet", "garaging_address": ["  ", "Depot 9"]}, expected
    )
    assert stated.field_scores["garaging_address"] == 0.0
    blank_items = score_extraction(
        profile, FLEET, {"fleet_kind": "fleet", "garaging_address": [None, ""]}, expected
    )
    assert blank_items.field_scores["garaging_address"] == 1.0
    nothing = score_extraction(profile, FLEET, None, expected)
    assert nothing.field_scores == {"policy_number": 0.0}  # no documented-absent credit, marker unstated


def test_an_omitted_documented_absent_field_is_added_only_when_the_prediction_states_it():
    """A stated value for a field the label omits is a false positive; silence on it is not scored."""
    profile = _fleet_profile()
    expected = {"fleet_kind": "fleet"}
    assert (
        "garaging_address"
        not in score_extraction(profile, FLEET, {"fleet_kind": "fleet"}, expected).field_scores
    )
    stated = score_extraction(
        profile, FLEET, {"fleet_kind": "fleet", "garaging_address": "Depot 9"}, expected
    )
    assert stated.field_scores["garaging_address"] == 0.0
    narrowed = score_extraction(
        profile,
        FLEET,
        {"fleet_kind": "fleet", "garaging_address": "Depot 9"},
        expected,
        field_types={"policy_number": "id"},
    )
    assert "garaging_address" not in narrowed.field_scores


def test_variant_type_overrides_marker_skip_and_fallback():
    """Overrides apply on variant rows only; an unstated marker is skipped; a blank marker reads its fallback
    field."""
    profile = _fleet_profile()
    expected = {"fleet_kind": "fleet", "vehicles": ["VIN-1"], "coverage_tier": ""}
    near_miss = {"vehicles": ["VIN 1x"]}
    variant = score_extraction(profile, FLEET, near_miss, expected)
    assert variant.field_scores == {"vehicles": 0.0}  # id elements, and the unstated marker is not scored
    plain = score_extraction(profile, FLEET, near_miss, expected, apply_variants=False)
    assert plain.field_scores["vehicles"] == 1.0 and plain.field_scores["fleet_kind"] == 0.0
    from_fallback = score_extraction(profile, FLEET, {"coverage_tier": "FLEET"}, expected)
    assert from_fallback.field_scores["fleet_kind"] == 1.0
    guarded = score_extraction(profile, FLEET, near_miss, {**expected, "coverage_tier": "basic"})
    assert guarded.field_scores["vehicles"] == 1.0  # the guard rejects the row, so no override


def _variant_rules_profile():
    """A synthetic client whose variant adds a containment free-text field and a recall-scored list."""
    mapping = minimal_profile_mapping()
    mapping["classes"][0]["variants"] = [
        {
            "name": "commercial_fleet",
            "marker": {"field": "fleet_kind", "values": ["fleet"]},
            "added_fields": {
                "fleet_kind": {"type": "label", "vocabulary": {"tokens": ["fleet"], "fold": "exact"}},
                "venue_clause": {"type": "free_text", "compare": "containment"},
                "contacts": {"type": "entity_list:name", "coverage": "recall"},
            },
        }
    ]
    return load_scoring_profile(mapping)


def test_a_variant_added_field_is_compared_and_covered_by_its_own_spec():
    """A variant-only field's ``compare: containment`` and ``coverage: recall`` apply (no name default
    names these fields)."""
    profile = _variant_rules_profile()
    expected = {"fleet_kind": "fleet", "venue_clause": "Delaware", "contacts": ["Acme Corporation"]}
    predicted = {
        "fleet_kind": "fleet",
        "venue_clause": "Delaware courts",
        "contacts": ["Acme Corporation", "Beta LLC"],
    }
    scores = score_extraction(profile, FLEET, predicted, expected).field_scores
    assert scores == {"fleet_kind": 1.0, "venue_clause": 1.0, "contacts": 1.0}


def _numeric_marker_profile():
    """A synthetic client whose row variant is marked by the number 0 on a label field ("plan tier 0")."""
    mapping = minimal_profile_mapping()
    fields = mapping["classes"][0]["fields"]
    fields["plan_tier"] = {"type": "label", "vocabulary": {"tokens": ["0", "1", "2"], "fold": "exact"}}
    fields["tier_note"] = "free_text"
    mapping["classes"][0]["variants"] = [
        {
            "name": "tier_zero",
            "marker": {"field": "plan_tier", "values": ["0"], "fallback_fields": ["tier_note"]},
            "field_type_overrides": {"policy_number": "name"},
        }
    ]
    return load_scoring_profile(mapping)


@pytest.mark.parametrize("marker", [0, "0", " 0 ", "[0]"], ids=["json_number", "text", "padded", "json_list"])
def test_a_numeric_marker_value_zero_marks_its_variant(marker):
    """A profile marker "0" matches an expected JSON number 0 as it matches the text "0" (0 is a value, not a
    blank). A JSON list is not a marker value."""
    spec = _numeric_marker_profile().require_class(FLEET)
    active = active_row_variant(spec, {"plan_tier": marker})
    if marker == "[0]":
        assert active is None
    else:
        assert active is not None and active.marker_value == "0"


@pytest.mark.parametrize("blank", ["nan", "null", "none", "n/a", "[]"])
def test_a_blank_marker_value_is_refused_by_the_loader(blank):
    """A marker value the scorer reads as blank never marks a row, so a profile listing one is refused."""
    mapping = minimal_profile_mapping()
    fields = mapping["classes"][0]["fields"]
    fields["plan_tier"] = "free_text"
    marker = {"field": "plan_tier", "values": [blank]}
    mapping["classes"][0]["variants"] = [{"name": "blank_tier", "marker": marker}]
    with pytest.raises(ProfileError, match="a blank or null token never marks a row"):
        load_scoring_profile(mapping)


@pytest.mark.parametrize("expected", [math.nan, "NaN", " null ", None, []], ids=repr)
def test_a_blank_expected_marker_never_marks_a_variant(expected):
    """A missing expected marker (float NaN, a null token) stays blank, even under a marker built in code."""
    spec = _numeric_marker_profile().require_class(FLEET)
    variant = spec.variants[0]
    blank_marker = dataclasses.replace(variant.marker, values=("nan", "null", "none", ""))
    blank_spec = dataclasses.replace(spec, variants=(dataclasses.replace(variant, marker=blank_marker),))
    assert active_row_variant(blank_spec, {"plan_tier": expected}) is None
    assert marker_from_fallback(blank_spec, "plan_tier", None, {"tier_note": expected}) == (True, None)


def test_a_numeric_fallback_marker_value_zero_is_read():
    """A blank predicted marker reads a fallback field holding the number 0."""
    spec = _numeric_marker_profile().require_class(FLEET)
    assert marker_from_fallback(spec, "plan_tier", None, {"tier_note": 0}) == (True, "0")
    assert marker_from_fallback(spec, "plan_tier", None, {"tier_note": None}) == (True, None)
    assert marker_from_fallback(spec, "plan_tier", None, {"tier_note": []}) == (True, None)


def _two_variant_marker_profile():
    """A synthetic client with two variants on one marker field, each accepting its own marker value."""
    mapping = minimal_profile_mapping()
    fields = mapping["classes"][0]["fields"]
    fields["filing_kind"] = {
        "type": "label",
        "vocabulary": {"tokens": ["amendment", "restatement", "original"], "fold": "exact"},
    }
    fields["filing_note"] = "free_text"
    mapping["classes"][0]["variants"] = [
        {
            "name": "amended",
            "marker": {"field": "filing_kind", "values": ["amendment"], "fallback_fields": ["filing_note"]},
            "field_type_overrides": {"policy_number": "name"},
        },
        {
            "name": "restated",
            "marker": {"field": "filing_kind", "values": ["restatement"], "fallback_fields": ["filing_note"]},
            "field_type_overrides": {"policy_number": "name"},
        },
    ]
    return load_scoring_profile(mapping)


def test_a_blank_marker_reads_the_fallback_of_any_variant_sharing_the_marker_field():
    """When two variants share a marker field, a fallback value accepted only by the second is still read."""
    profile = _two_variant_marker_profile()
    spec = profile.require_class(FLEET)
    assert marker_from_fallback(spec, "filing_kind", None, {"filing_note": "restatement"}) == (
        True,
        "restatement",
    )
    assert marker_from_fallback(spec, "filing_kind", None, {"filing_note": "amendment"}) == (
        True,
        "amendment",
    )
    assert marker_from_fallback(spec, "filing_kind", None, {"filing_note": "original"}) == (True, None)
    expected = {"filing_kind": "restatement"}
    scored = score_extraction(profile, FLEET, {"filing_note": "Restatement"}, expected)
    assert scored.field_scores["filing_kind"] == 1.0


def test_the_numeric_marker_drives_scoring():
    """On a row marked by the number 0 the variant's type override applies (a near-miss id is scored as
    a name)."""
    profile = _numeric_marker_profile()
    predicted, expected = {"policy_number": "Jon Smith"}, {"policy_number": "John Smith", "plan_tier": 0}
    marked = score_extraction(profile, FLEET, predicted, expected).field_scores["policy_number"]
    unmarked = score_extraction(profile, FLEET, predicted, {**expected, "plan_tier": 1}).field_scores[
        "policy_number"
    ]
    assert unmarked == 0.0  # an id must match exactly
    assert marked > 0.0  # scored as a name


def test_a_cms_table_token_on_claim_type_scores_as_an_exact_label(mailroom_profile):
    """On any insurance row, a predicted table token is never fuzzy-matched to the product line."""
    expected = {"claim_type": "health"}
    assert score_extraction(
        mailroom_profile, "insurance_claim", {"claim_type": "pde"}, expected
    ).field_scores == {"claim_type": 0.0}
    cms_row = {"claim_type": "health", "cms_source_table": "pde"}
    result = score_extraction(mailroom_profile, "insurance_claim", {"claim_type": "pde"}, cms_row)
    assert result.field_scores == {"claim_type": 0.0, "cms_source_table": 1.0}


# --- embeddings, trace options, serialization ----------------------------------------------------


def test_a_backend_needs_a_profile_that_enables_embeddings(mailroom_profile):
    """Passing a backend to a profile that disables embeddings is refused, not ignored."""
    with pytest.raises(ValueError, match="disables embedding rescue"):
        score_extraction(
            mailroom_profile, "contract", {}, {}, similarity=FakeSimilarity({"kind": "constant", "value": 1})
        )


@pytest.mark.parametrize(
    "spec, reason",
    [
        ({"kind": "raises"}, "backend_raised"),
        ({"kind": "nan"}, "not_a_number"),
        ({"kind": "value", "value": 1.5}, "out_of_range"),
    ],
)
def test_a_failing_backend_keeps_string_scores_and_is_reported(spec, reason):
    """Every backend failure keeps the string score and lands on the result, outside to_dict."""
    profile = _mailroom_with(embedding={"enabled": True})
    expected = {
        "parties": ["Acme Corporation", "Zeta Ventures"],
        "document_name": "Master Services Agreement",
        "governing_law": "Delaware",
    }
    predicted = {
        "parties": ["Omega Partners"],
        "document_name": "Supply contract",
        "governing_law": "New York",
    }
    plain = score_extraction(profile, "contract", predicted, expected)
    broken = score_extraction(profile, "contract", predicted, expected, similarity=FakeSimilarity(spec))
    assert broken.to_dict() == plain.to_dict()
    assert broken.similarity_fallbacks and {fallback.reason for fallback in broken.similarity_fallbacks} == {
        reason
    }
    assert plain.similarity_fallbacks == ()


def test_trace_options_come_from_the_profile():
    """The confidence gate and calibration follow the profile's trace_capture section."""
    gated = _mailroom_with(trace_capture={"confidence_min": 0.9, "compute_calibration_error": False})
    trace = score_extraction(
        gated, "contract", {"governing_law": "Delaware", "confidence": "80"}, {"governing_law": "Delaware"}
    ).trace
    assert trace == {
        "confidence": 0.8,
        "reasoning": None,
        "confidence_gate": "below_min",
        "calibration_error": None,
        "n_reasoning_entries": None,
    }
    default = score_extraction(
        _mailroom(),
        "contract",
        {"governing_law": "Delaware", "confidence": "80"},
        {"governing_law": "Delaware"},
    ).trace
    assert default["confidence_gate"] == "pass" and default["calibration_error"] == 0.2


def test_the_result_serializes_exactly_the_old_keys(mailroom_profile):
    """to_dict has the old shape; reports and summaries are attributes and properties."""
    result = score_extraction(
        mailroom_profile,
        "contract",
        {"parties": ["Acme", "Ghost Co"]},
        {"parties": ["Acme"]},
        doc_text="Acme signs.",
    )
    assert set(result.to_dict()) == OLD_RESULT_KEYS and isinstance(result, ExtractionScoreResult)
    assert result.entity_list_audit["parties"]["hallucinated"] == 1
    assert result.audit_support == {"n_audited": 1, "verified_precision": 0.5, "hallucination_rate": 0.5}
    assert result.overall_verified_precision == 0.5 and result.matcher_fallbacks == {}
    with pytest.raises(AttributeError):
        result.overall_score = 1.0  # type: ignore[misc]


# --- isolation, network, hostile input, invariants ------------------------------------------------


def test_two_profiles_in_threads_never_see_each_others_rules():
    """Eight threads alternate two profiles; each always gets the answer its own profile gives serially."""
    lenient, strict = (
        _mailroom(),
        _mailroom_with(thresholds={"list_match_threshold": 1.0, "ambiguous_band": [0.0, 1.0]}),
    )
    predicted = {"parties": ["Acme Corp", "Jon Smith"], "governing_law": "laws of Delaware"}
    expected = {
        "parties": ["ACME Corporation", "John Smith"],
        "governing_law": "the laws of the State of Delaware",
    }
    answers = {
        id(profile): canonical(score_extraction(profile, "contract", predicted, expected).to_dict())
        for profile in (lenient, strict)
    }
    assert len(set(answers.values())) == 2
    failures: list[str] = []
    errors: list[str] = []
    finished: list[int] = []

    def work(profile):
        """Score repeatedly; record any answer that is not this profile's and any exception raised."""
        try:
            for _ in range(150):
                if (
                    canonical(score_extraction(profile, "contract", predicted, expected).to_dict())
                    != answers[id(profile)]
                ):
                    failures.append(profile.client)
        except BaseException as error:  # join() does not re-raise a worker's exception
            errors.append(f"{type(error).__name__}: {error}")
            return
        finished.append(1)

    threads = [threading.Thread(target=work, args=((lenient, strict)[index % 2],)) for index in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert failures == []
    assert len(finished) == len(threads)


def test_scoring_the_extraction_corpus_opens_no_socket(monkeypatch):
    """Every third corpus case is replayed with socket creation, connection and name lookup forbidden."""
    from test_differential_extraction_parity import extraction_corpus, new_outcome

    def forbidden(*args, **kwargs):
        """Fail any network use."""
        raise AssertionError("network access during scoring")

    _, cases = extraction_corpus()
    sample = cases[::3]
    for case in sample[:20]:
        new_outcome(case)  # warm the per-settings profile cache before the network is cut
    monkeypatch.setattr(socket, "socket", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    outcomes = [new_outcome(case) for case in sample]
    assert not [outcome for outcome in outcomes if outcome.get("raises") == "AssertionError"]
    assert len(outcomes) > 2000


HOSTILE_VALUES = [
    None,
    "",
    "null",
    "[]",
    {},
    [],
    0,
    False,
    math.nan,
    math.inf,
    "日本 Ünïcödé",
    [[["deep"]]],
    {"nested": {"dict": [1, 2]}},
    "x" * 1_000_000,
    [f"Party {index}" for index in range(10_000)],
]


@pytest.mark.parametrize(
    "value", HOSTILE_VALUES, ids=lambda value: type(value).__name__ + str(len(str(value)))[:6]
)
def test_hostile_values_score_in_bounds_and_in_time(mailroom_profile, value):
    """Any value in any field type completes within the budget with every score in [0, 1]."""
    expected = {
        name: _sample(field_type) for name, field_type in mailroom_profile.field_types("contract").items()
    }
    predicted = {name: value for name in expected}
    # CPU time, not wall time: other processes' work (xdist workers) does not count against it
    started = time.process_time()
    result = score_extraction(
        mailroom_profile, "contract", predicted, expected, doc_text="Acme on 08/18/2014"
    )
    reversed_result = score_extraction(
        mailroom_profile, "contract", expected, predicted, doc_text=str(value)[:2000]
    )
    assert time.process_time() - started < 60.0
    for scored in (result, reversed_result):
        assert all(0.0 <= score <= 1.0 for score in scored.field_scores.values())


field_names = st.sampled_from(
    sorted(_mailroom().field_types("insurance_claim"))
    + ["confidence", "gt_presence", "cms_source_table", "notes"]
)
values = st.one_of(
    st.none(),
    st.text(max_size=20),
    st.sampled_from(list(SAMPLE_VALUES.values()) + ["pde", "health"]),
    st.lists(st.sampled_from(["Acme", "NPI 5040521237", "", "Seller"]), max_size=4),
    st.floats(allow_nan=True),
    st.integers(),
)


@given(
    st.dictionaries(field_names, values, max_size=8),
    st.dictionaries(field_names, values, max_size=8),
    st.booleans(),
)
def test_extraction_invariants(predicted, expected, apply_variants):
    """Scores are bounded, the overall score is their mean, and only expected or variant fields are scored."""
    profile = _mailroom()
    result = score_extraction(
        profile,
        "insurance_claim",
        predicted,
        expected,
        apply_variants=apply_variants,
        doc_text="Acme filed claim C-1001 on 08/18/2014.",
    )
    scores = result.field_scores
    assert all(0.0 <= score <= 1.0 for score in scores.values())
    assert result.overall_score == (round(sum(scores.values()) / len(scores), 4) if scores else None)
    assert set(result.ambiguous_fields) <= set(scores)
    assert not {"confidence", "gt_presence"} & set(scores)
    assert set(scores) <= set(expected) | {"adjuster", "denial_reasons"}
    assert set(result.entity_list_scores) <= set(scores)
    for audit in result.entity_list_audit.values():
        assert audit["true_items"] + audit["hallucinated"] == audit["n_predicted"]


def test_a_guard_that_refuses_empty_values_rejects_unlabelled_rows():
    """With ``allow_empty: false`` a row whose guard field is empty is not the variant."""
    mapping = minimal_profile_mapping()
    mapping["classes"][0]["fields"]["vehicles"] = "entity_list:name"
    mapping["classes"][0]["variants"] = [
        {
            "name": "commercial_fleet",
            "marker": {"field": "fleet_kind", "values": ["fleet"]},
            "guard": {"field": "coverage_tier", "allowed": ["premium"], "allow_empty": False},
            "field_type_overrides": {"vehicles": "entity_list:id"},
            "added_fields": {
                "fleet_kind": {"type": "label", "vocabulary": {"tokens": ["fleet"], "fold": "exact"}}
            },
        }
    ]
    profile = load_scoring_profile(mapping)
    predicted = {"vehicles": ["VIN 1x"], "fleet_kind": "fleet"}
    unlabelled = score_extraction(profile, FLEET, predicted, {"fleet_kind": "fleet", "vehicles": ["VIN-1"]})
    labelled = score_extraction(
        profile, FLEET, predicted, {"fleet_kind": "fleet", "vehicles": ["VIN-1"], "coverage_tier": "premium"}
    )
    assert unlabelled.field_scores["vehicles"] == 1.0 and labelled.field_scores["vehicles"] == 0.0


def test_judge_review_uses_the_declared_type_not_the_containment_switch():
    """A name field scored by containment is reviewed under the name type's band."""
    profile = _mailroom_with(thresholds={"type_bands": {"name": "never", "containment": "always"}})
    result = score_extraction(
        profile,
        "contract",
        {"governing_law": "Delaware corporate law"},
        {"governing_law": "the laws of the State of Delaware"},
    )
    assert 0.0 < result.field_scores["governing_law"] < 1.0
    assert result.ambiguous_fields == []


@pytest.mark.parametrize("bad", [2.0, -0.1, float("nan"), float("inf"), None, "0.5", True])
@pytest.mark.parametrize("shape", ["scalar", "list_element"])
def test_a_plugin_scorer_result_outside_zero_to_one_is_refused(mailroom_profile, bad, shape):
    """A plug-in (the extension point for new document types) must return a finite number in [0, 1].

    A result of 2.0, NaN or None would otherwise flow into the field scores and the overall score.
    """
    registry = FieldScorerRegistry.builtin().with_plugin("vin", lambda predicted, expected, rescue=None: bad)
    field_type = "vin" if shape == "scalar" else "entity_list:vin"
    predicted = {"vin": "1HGCM82633A004352"} if shape == "scalar" else {"vin": ["1HGCM82633A004352"]}
    expected = {"vin": "1HGCM82633A004352"} if shape == "scalar" else {"vin": ["1HGCM82633A004352"]}
    with pytest.raises(ScorerResultError, match="'vin' returned"):
        score_extraction(
            mailroom_profile, "audit", predicted, expected, field_types={"vin": field_type}, registry=registry
        )


@pytest.mark.parametrize("good", [0, 1, 0.0, 0.5, 1.0])
def test_a_plugin_scorer_result_inside_zero_to_one_passes_through_as_a_float(mailroom_profile, good):
    registry = FieldScorerRegistry.builtin().with_plugin("vin", lambda predicted, expected, rescue=None: good)
    result = score_extraction(
        mailroom_profile, "audit", {"vin": "x"}, {"vin": "y"}, field_types={"vin": "vin"}, registry=registry
    )
    assert result.field_scores == {"vin": float(good)}
    assert isinstance(result.field_scores["vin"], float)


def _merger_profile(*, audit: bool = False):
    """A one-class profile with the two MAUD and CUAD plug-in fields (Task 2) and one plain field."""
    mapping = minimal_profile_mapping(
        scorer_plugins=["ratio", "matching_right_period_ordinal"],
        classes=[
            {
                "key": "merger_agreement",
                "status": "live",
                "fields": {
                    "target": "name",
                    "exchange_ratio": "ratio",
                    "matching_right_period": {
                        "type": "matching_right_period_ordinal",
                        "vocabulary": {
                            "tokens": [
                                "le_2_business_days",
                                "3_business_days",
                                "4_business_days",
                                "5_business_days",
                                "continuous",
                                "no_matching_right",
                            ],
                            "fold": "exact",
                        },
                    },
                },
            }
        ],
    )
    if audit:
        mapping["audit"] = {"enabled": True, "token_coverage": 0.7}
    return load_scoring_profile(mapping)


def test_an_unparsable_expected_ratio_is_unscored_not_zero():
    """A collar label ("0.40 to 0.45") cannot be scored: the field is listed in ``unscorable_label_fields``,
    left out of ``field_scores`` and the mean, and serialised only because it is non-empty."""
    profile = _merger_profile()
    predicted = {"target": "Acme Corporation", "exchange_ratio": "0.4"}
    result = score_extraction(
        profile,
        "merger_agreement",
        predicted,
        {"target": "Acme Corporation", "exchange_ratio": "0.40 to 0.45"},
    )
    assert result.unscorable_label_fields == ("exchange_ratio",)
    assert result.field_scores == {"target": 1.0} and result.overall_score == 1.0
    assert result.to_dict()["unscorable_label_fields"] == ["exchange_ratio"]
    scorable = score_extraction(
        profile, "merger_agreement", predicted, {"target": "Acme Corporation", "exchange_ratio": "0.4"}
    )
    assert scorable.field_scores["exchange_ratio"] == 1.0 and scorable.unscorable_label_fields == ()
    assert "unscorable_label_fields" not in scorable.to_dict()
    audited = score_extraction(
        _merger_profile(audit=True),
        "merger_agreement",
        predicted,
        {"target": "Acme Corporation", "exchange_ratio": "0.40 to 0.45"},
        doc_text="Acme Corporation; each share converts into 0.4 shares",
    )
    assert audited.unscorable_label_fields == ("exchange_ratio",)
    assert audited.entity_list_audit["exchange_ratio"]["matched_gt"] == 0
    assert audited.entity_list_audit["exchange_ratio"]["true_items"] == 1


def test_a_closed_plugin_field_folds_onto_its_vocabulary_before_scoring():
    """Both sides of a ``matching_right_period_ordinal`` field fold onto vocabulary tokens first, as a
    ``label`` field's do, so "4 Business Days" earns the one-step credit against ``5_business_days``."""
    result = score_extraction(
        _merger_profile(),
        "merger_agreement",
        {"matching_right_period": "4 Business Days"},
        {"matching_right_period": "5 business days"},
    )
    assert result.field_scores == {"matching_right_period": 0.667}


def test_a_closed_plugin_field_audit_is_retried_on_folded_labels():
    """Pre-PR review finding 4: the audit's folded-label retry covers every closed type, not only
    ``label``. An unfolded "4 Business Days" is no scale term, so the first audit fails; folded onto
    ``4_business_days`` it matches the label. The document does not ground it, so only the retry
    can make it matched."""
    result = score_extraction(
        _merger_profile(audit=True),
        "merger_agreement",
        {"matching_right_period": "4 Business Days"},
        {"matching_right_period": "4_business_days"},
        doc_text="the board may change its recommendation",
    )
    audit = result.entity_list_audit["matching_right_period"]
    assert (audit["matched_gt"], audit["verified_in_doc"], audit["true_items"]) == (1, 0, 1)


def test_an_unscorable_label_is_unscored_even_with_no_prediction():
    """Regression (Task 2 pre-PR review, finding 1): a missing prediction on a collar label scored
    0.0, because the scorer was never asked about the label; it is unscorable, as it is when a
    prediction exists. A readable label with no prediction still scores 0.0."""
    result = score_extraction(
        _merger_profile(),
        "merger_agreement",
        {"target": "Acme Corporation"},
        {"target": "Acme Corporation", "exchange_ratio": "0.40 to 0.45"},
    )
    assert result.unscorable_label_fields == ("exchange_ratio",)
    assert result.field_scores == {"target": 1.0} and result.overall_score == 1.0
    readable = score_extraction(_merger_profile(), "merger_agreement", {}, {"exchange_ratio": "0.40"})
    assert readable.field_scores == {"exchange_ratio": 0.0} and readable.unscorable_label_fields == ()


@pytest.mark.parametrize("predicted", [None, [], ["0.4"]], ids=["missing", "empty list", "one item"])
def test_a_list_with_one_unreadable_label_is_unscorable_whatever_the_prediction(predicted):
    """A code-supplied plug-in that refuses a label, used as a list element type (the loader refuses
    ``entity_list:ratio`` in a profile): one collar item leaves the whole list unscorable, a missing
    or empty prediction does not turn it into 0.0, and the list audit does not raise."""
    from mailroom_dojo.field_scoring.plugins.ratio import score_ratio

    result = score_extraction(
        _merger_profile(audit=True),
        "merger_agreement",
        {} if predicted is None else {"ratios": predicted},
        {"ratios": ["0.40 to 0.45", "0.4"]},
        field_types={"ratios": "entity_list:ratio"},
        registry=FieldScorerRegistry.builtin().with_plugin("ratio", score_ratio),
        doc_text="each share converts into cash",
    )
    assert result.unscorable_label_fields == ("ratios",) and result.field_scores == {}
    # The audit beside it does not raise (pre-PR review finding 2): the readable item still matches.
    if predicted:
        assert result.entity_list_audit["ratios"]["matched_gt"] == 1


def test_unscorable_label_fields_are_sorted_whatever_the_label_order():
    """Pre-PR review finding 6: the list is sorted, so the serialised result does not depend on the
    order the label's keys arrived in."""
    types = {"b_ratio": "ratio", "a_ratio": "ratio"}
    labels = {"b_ratio": "1 to 2", "a_ratio": "3 to 4"}
    for expected in (labels, dict(reversed(labels.items()))):
        result = score_extraction(_merger_profile(), "merger_agreement", {}, expected, field_types=types)
        assert result.unscorable_label_fields == ("a_ratio", "b_ratio")


@pytest.mark.parametrize("shape", ["scalar", "list_element"])
def test_a_text_only_plugin_survives_the_label_probe(mailroom_profile, shape):
    """Regression (Task 2 final review, finding 1): the label probe calls every plug-in with
    ``NO_PREDICTION``; a plug-in written for text (``predicted.strip()``) raised AttributeError there
    and crashed ``score_extraction``. Any error other than ``UnscorableExpected`` from the probe now
    means "label readable", so the field is scored as before: 1.0 on a match, 0.0 when missing."""

    def text_only(predicted, expected, rescue=None):
        return float(predicted.strip() == expected.strip())

    registry = FieldScorerRegistry.builtin().with_plugin("vin", text_only)
    field_type = "vin" if shape == "scalar" else "entity_list:vin"

    def shaped(value):
        return value if shape == "scalar" else [value]

    result = score_extraction(
        mailroom_profile,
        "audit",
        {"vin": shaped(" 1HGCM82633A004352 ")},
        {"vin": shaped("1HGCM82633A004352")},
        field_types={"vin": field_type},
        registry=registry,
    )
    assert result.field_scores == {"vin": 1.0} and result.unscorable_label_fields == ()
    missing = score_extraction(
        mailroom_profile,
        "audit",
        {},
        {"vin": shaped("1HGCM82633A004352")},
        field_types={"vin": field_type},
        registry=registry,
    )
    assert missing.field_scores == {"vin": 0.0} and missing.unscorable_label_fields == ()


@pytest.mark.parametrize(
    ("predicted", "score"),
    [("no_matching_right", 1.0), ("5_business_days", 0.0)],
    ids=["itself", "a scale term"],
)
def test_the_no_matching_right_term_is_scored_end_to_end(predicted, score):
    """Owner ruling 2026-12-08 (Task 2 final review, finding 2): the exact term was ``none``, a null
    word, so its label was skipped as empty before any scorer ran. Renamed ``no_matching_right``, it
    scores 1.0 against itself and 0.0 against a scale term through ``score_extraction``."""
    result = score_extraction(
        _merger_profile(),
        "merger_agreement",
        {"matching_right_period": predicted},
        {"matching_right_period": "no_matching_right"},
    )
    assert result.field_scores == {"matching_right_period": score}
    assert result.unscorable_label_fields == ()


def _override_to_ratio_profile_mapping():
    """The mapping of a profile whose ``name`` field a prediction of "n/a" switches to ``ratio``."""
    return minimal_profile_mapping(
        scorer_plugins=["ratio"],
        classes=[
            {
                "key": "merger_agreement",
                "status": "live",
                "fields": {
                    "target": "name",
                    "consideration": {
                        "type": "name",
                        "predicted_value_type_override": {"tokens": ["n/a"], "type": "ratio"},
                    },
                },
            }
        ],
    )


def _override_to_ratio_profile():
    """A ``name`` field that a prediction of "n/a" switches to the ``ratio`` scorer."""
    return load_scoring_profile(_override_to_ratio_profile_mapping())


@pytest.mark.parametrize("predicted", [{}, {"consideration": "n/a"}, {"consideration": "0.4"}], ids=repr)
def test_whether_a_label_is_unscorable_does_not_depend_on_the_prediction(predicted):
    """Regression (Task 2 final review, finding 4): a ``predicted_value_type_override`` switched the
    field to ``ratio`` only when the prediction was "n/a", so the same collar label was unscorable for
    one prediction and scored 0.0 for another. The label is judged on every type the field can be
    scored as, so a collar label is unscorable whatever the prediction."""
    result = score_extraction(
        _override_to_ratio_profile(),
        "merger_agreement",
        {"target": "Acme Corporation", **predicted},
        {"target": "Acme Corporation", "consideration": "0.40 to 0.45"},
    )
    assert result.unscorable_label_fields == ("consideration",)
    assert result.field_scores == {"target": 1.0}


def test_the_audit_matches_nothing_against_a_label_the_scoring_found_unscorable():
    """Regression (PR #123 review): a ``name`` field with a ``ratio`` override has a collar label
    unscorable, yet the audit compared under ``name`` alone and marked the same collar text matched.
    The audit now reads an unscorable label as matching nothing, so only grounding can make the
    prediction true; a readable label still matches."""
    mapping = _override_to_ratio_profile_mapping()
    mapping["audit"] = {"enabled": True, "token_coverage": 0.7}
    profile = load_scoring_profile(mapping)
    collar = "0.40 to 0.45"
    result = score_extraction(
        profile,
        "merger_agreement",
        {"consideration": collar},
        {"consideration": collar},
        doc_text="the board may change its recommendation",
    )
    assert result.unscorable_label_fields == ("consideration",)
    audit = result.entity_list_audit["consideration"]
    assert (audit["matched_gt"], audit["verified_in_doc"], audit["true_items"]) == (0, 0, 0)
    readable = score_extraction(
        profile,
        "merger_agreement",
        {"consideration": "0.4"},
        {"consideration": "0.4"},
        doc_text="the board may change its recommendation",
    )
    assert readable.entity_list_audit["consideration"]["matched_gt"] == 1


def test_an_override_type_still_scores_a_label_it_reads():
    """The override still applies to scoring when every type reads the label: "n/a" is scored by the
    ratio scorer (0.0 against 0.4), a matching name by the name scorer."""
    profile = _override_to_ratio_profile()
    switched = score_extraction(
        profile, "merger_agreement", {"consideration": "n/a"}, {"consideration": "0.4"}
    )
    assert switched.field_scores == {"consideration": 0.0} and switched.unscorable_label_fields == ()
    plain = score_extraction(profile, "merger_agreement", {"consideration": "0.4"}, {"consideration": "0.4"})
    assert plain.field_scores == {"consideration": 1.0}


def test_transformed_exact_reports_as_ground_truth(mailroom_profile):
    """Approval condition A (MAUD and CUAD plan, Task 1; ADR-0017): on the committed client
    profile, a ``transformed_exact`` label is ground truth and a ``transformed_heuristic`` one
    silver; through ``expected_values`` and ``score_extraction`` each field lands in its own tier
    of ``overall_by_tier``, never pooled (the exact field is right, the heuristic one wrong)."""
    from pathlib import Path
    from types import SimpleNamespace

    from mailroom_dojo.labels_interface import expected_values

    labels_profile = pytest.importorskip("mailroom_labels.profile")
    root = Path(__file__).resolve().parents[3]
    client = labels_profile.load_profile(root / "config/clients/mailroom-dataset/profile.yaml")

    def label(value: str, status: str) -> SimpleNamespace:
        return SimpleNamespace(
            value=value, status=status, tier=client.tier_of(status), source="transformed:test", reviewer=None
        )

    document = SimpleNamespace(
        document_id="DOC-transformed-1",
        doc_class="contract",
        subclass="license",
        fields={
            "agreement_date": label("2010-01-01", "transformed_exact"),
            "governing_law": label("Ontario", "transformed_heuristic"),
        },
        scorable_fields=frozenset({"agreement_date", "governing_law"}),
        verified=True,
        unverified_reasons=(),
    )
    values = expected_values(document, mailroom_profile)
    assert dict(values.field_tier) == {"agreement_date": "ground_truth", "governing_law": "silver"}
    predicted = {"agreement_date": "January 1, 2010", "governing_law": "Delaware"}
    result = score_extraction(
        mailroom_profile, values.class_key, predicted, values.fields, expected_tiers=values.field_tier
    )
    assert result.overall_by_tier["ground_truth"] == 1.0
    assert result.overall_by_tier["silver"] < 1.0
    assert set(result.overall_by_tier) == {"ground_truth", "silver"}
