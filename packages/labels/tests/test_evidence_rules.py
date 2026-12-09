"""Evidence rules (core extraction schema plan, step 2, and the owner's rulings of 2026-12-03):
every bar at, just below and just above its threshold, scaled bars clamped to their floor and
cap, tier weights, the confirming-truth rule, the contract rule, the closed set of failing rules,
the loader's refusals, a changed number in a copy of the rules file moving a verdict, the
provisional status reaching the report header, and the committed report judged by the committed
rules."""

from __future__ import annotations

import ast
import copy
import dataclasses
import json
import shutil
from fractions import Fraction
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st

import mailroom_labels.evidence_rules as evidence_rules_module
from mailroom_labels.errors import ConfigError
from mailroom_labels.evidence import render_evidence_markdown
from mailroom_labels.evidence_rules import (
    RULE_NAMES,
    EvidenceRules,
    ScaledBar,
    failing_rules,
    judge_report,
    judged_evidence_from_files,
    load_contract_scales,
    load_evidence_rules,
    parse_evidence_rules,
    pooled_documents,
    scope_measures,
)

ROOT = Path(__file__).resolve().parents[3]
CLIENT = ROOT / "config/clients/mailroom-dataset"
RULES_FILE = CLIENT / "extraction-schema/evidence-rules.yaml"
REPORT_JSON = ROOT / "docs/reports/labels/field-evidence-2026-12-09.json"


def scaled(share: float, floor: int, cap: int) -> dict[str, Any]:
    return {"share_of_documents": share, "floor": floor, "cap": cap}


#: Synthetic rules, so the boundary cases below do not move when the committed (provisional)
#: file is changed. Class bars: 10% of the documents, at least 10, at most 30 (dev: 10%, 4 to
#: 10); subclass bars: 30%, 6 to 15 (dev: 30%, 3 to 8); confirming: 2%, 10 to 20 (subclass:
#: 10%, 5 to 10).
RAW: dict[str, Any] = {
    "schema": "mailroom-labels/evidence-rules/v2",
    "version": "test",
    "status": "provisional",
    "source": "test",
    "threshold_method": "test",
    "count_tiers": ["gold", "ground_truth", "silver"],
    "pooled_exclude_sets": [],
    "tier_weights": {"gold": 1.0, "ground_truth": 1.0, "silver": 0.5},
    "contracts": "contracts.yaml",
    "rules": {
        "free_text": {
            "description": "d",
            "applies_to": ["class", "subclass"],
            "simple_types": ["name", "date", "money", "id", "label", "entity_list:name"],
        },
        "descriptive": {"description": "d", "applies_to": ["class", "subclass"], "fields": ["intent"]},
        "needs_contract": {
            "description": "d",
            "applies_to": ["class", "subclass"],
            "requires_contract": ["letter.urgency", "letter.intent"],
        },
        "no_truth": {
            "description": "d",
            "applies_to": ["class", "subclass"],
            "valued": {"fail_at_or_below": 0},
        },
        "too_little_truth": {
            "description": "d",
            "applies_to": ["class", "subclass"],
            "class": {"valued": scaled(0.1, 10, 30), "valued_in_set": {"dev": scaled(0.1, 4, 10)}},
            "subclass": {"valued": scaled(0.3, 6, 15), "valued_in_set": {"dev": scaled(0.3, 3, 8)}},
        },
        "unconfirmed_by_truth": {
            "description": "d",
            "applies_to": ["class", "subclass"],
            "confirming_tiers": ["gold", "ground_truth"],
            "class": scaled(0.02, 10, 20),
            "subclass": scaled(0.1, 5, 10),
        },
        "near_constant": {
            "description": "d",
            "applies_to": ["class", "subclass"],
            "dominant_share": {"fail_at_or_above": 0.90},
        },
        "fixed_by_subclass": {
            "description": "d",
            "applies_to": ["class"],
            "within_subclass_dominant_share": {"fail_at_or_above": 0.90},
        },
    },
}


def rules_from(raw: dict[str, Any] = RAW) -> EvidenceRules:
    return parse_evidence_rules(copy.deepcopy(raw), name="rules.yaml", digest="0" * 64)


RULES = rules_from()


def measures(
    weighted: float = 100,
    dev: float = 50,
    confirming: int = 100,
    *,
    valued: int | None = None,
    share: float | None = 0.5,
    within: float | None = 0.5,
    bars: tuple[int, int, int] = (30, 10, 10),
) -> dict[str, Any]:
    """What ``failing_rules`` reads, with the bars already scaled (``valued_min``, ``dev_min``,
    ``confirming_min``)."""
    return {
        "valued": int(weighted) if valued is None else valued,
        "valued_weighted": weighted,
        "valued_in_set_weighted": {"dev": dev},
        "confirming": confirming,
        "bars": {"valued_min": bars[0], "dev_min": bars[1], "confirming_min": bars[2]},
        "dominant_share": share,
        "within_subclass_dominant_share": within,
    }


def failing(
    m: dict[str, Any],
    scope: str = "class",
    field: str = "f",
    field_type: str | None = "name",
    contracts: frozenset[str] = frozenset(),
) -> list[str]:
    return failing_rules(
        m,
        field=field,
        doc_class="letter",
        field_type=field_type,
        scope=scope,
        rules=RULES,
        contracts=contracts,
    )


# --- scaled bars: clamp(ceil(share * documents), floor, cap) -------------------------------------


@pytest.mark.parametrize(
    ("documents", "minimum"),
    [
        (0, 10),  # the floor
        (99, 10),
        (100, 10),  # share * documents meets the floor
        (101, 11),  # ceil(10.1)
        (290, 29),
        (299, 30),
        (300, 30),  # share * documents meets the cap
        (301, 30),  # the cap
        (5000, 30),
    ],
)
def test_a_scaled_bar_is_clamped_to_its_floor_and_cap(documents: int, minimum: int) -> None:
    assert RULES.truth["class"].valued.minimum(documents) == minimum


def test_a_scaled_bar_uses_the_share_as_written_not_a_binary_float() -> None:
    """0.07 * 100 is 7.000000000000001 in binary floating point; the bar is 7, not 8."""
    assert ScaledBar(Fraction("0.07"), 0, 100).minimum(100) == 7
    assert (
        rules_from(_mutate("rules.too_little_truth.class.valued", scaled(0.07, 0, 100)))
        .truth["class"]
        .valued.minimum(100)
        == 7
    )


@settings(max_examples=200, deadline=None)
@given(
    share=st.integers(0, 100),
    floor=st.integers(0, 50),
    span=st.integers(0, 50),
    documents=st.integers(0, 5000),
    more=st.integers(0, 500),
)
def test_a_scaled_bar_is_bounded_and_never_falls_as_documents_grow(
    share: int, floor: int, span: int, documents: int, more: int
) -> None:
    bar = ScaledBar(Fraction(share, 100), floor, floor + span)
    assert floor <= bar.minimum(documents) <= floor + span
    assert bar.minimum(documents) <= bar.minimum(documents + more)


def test_the_bars_of_a_scope_are_scaled_to_its_own_documents() -> None:
    row = {
        "valued": 0,
        "valued_by_tier": {"gold": 0, "ground_truth": 0, "silver": 0},
        "valued_by_set_by_tier": {},
    }
    big = scope_measures(row, 1000, {"dev": 200}, "class", RULES)["bars"]
    small = scope_measures(row, 150, {"dev": 60}, "class", RULES)["bars"]
    sub = scope_measures(row, 30, {"dev": 9}, "subclass", RULES)["bars"]
    assert big == {"valued_min": 30, "dev_min": 10, "confirming_min": 20}
    assert small == {"valued_min": 15, "dev_min": 6, "confirming_min": 10}
    assert sub == {"valued_min": 9, "dev_min": 3, "confirming_min": 5}


@settings(max_examples=80, deadline=None)
@given(
    pooled=st.integers(0, 1200),
    dev_share=st.integers(0, 100),
    heldout=st.integers(1, 600),
    scope=st.sampled_from(["class", "subclass"]),
)
def test_heldout_documents_never_raise_a_scopes_bars(
    pooled: int, dev_share: int, heldout: int, scope: str
) -> None:
    """Regression (owner's ruling of 2026-12-05): the bars are scaled to the documents of the
    pooled sets only, as the valued counts they are compared with are; a document in an
    excluded set neither raises a bar nor counts in the ``documents`` a verdict shows."""
    rules = rules_from(_mutate("pooled_exclude_sets", ["heldout"]))
    row = {
        "valued": 0,
        "valued_by_tier": {"gold": 0, "ground_truth": 0, "silver": 0},
        "valued_by_set_by_tier": {},
    }
    dev = pooled * dev_share // 100
    without = scope_measures(row, pooled, {"dev": dev, "heldout": 0}, scope, rules)
    with_heldout = scope_measures(row, pooled + heldout, {"dev": dev, "heldout": heldout}, scope, rules)
    assert with_heldout == without
    assert with_heldout["documents"] == pooled
    # Control: rules that pool every set do scale the bars to the held-out documents too.
    pooled_all = scope_measures(row, pooled + heldout, {"dev": dev, "heldout": heldout}, scope, RULES)
    assert pooled_all["documents"] == pooled + heldout


def test_a_subclass_with_heldout_documents_is_judged_on_its_pooled_documents() -> None:
    """Regression (owner's ruling of 2026-12-05): 20 pooled documents and 10 held-out ones, 7
    ground-truth values in dev. The bar on the 20 pooled documents is 6 (30%), so the field
    passes; on all 30 it would be 9, and held-out documents, which never add a value to the
    pooled count, would fail it."""
    rules = rules_from(_mutate("pooled_exclude_sets", ["heldout"]))
    s = {**sub_row(gt=7, dev=7, documents=30), "documents_by_set": {"dev": 20, "heldout": 10}}
    scoped = field("subclass", offered_by=["memo"], by_subclass={"memo": s})
    rep = {**tiny_report({"stamp": scoped}), "pooled_exclude_sets": ["heldout"]}
    memo = judge_report(rep, rules)["classes"]["letter"]["fields"]["stamp"]["by_subclass"]["memo"]
    assert memo["evidence"]["failing"] == []
    assert memo["evidence"]["measures"]["documents"] == 20
    assert memo["evidence"]["measures"]["bars"] == {"valued_min": 6, "dev_min": 6, "confirming_min": 5}
    assert memo["documents"] == 30  # the report's own row still counts every set


@pytest.mark.parametrize(
    ("documents_by_set", "message"),
    [
        pytest.param({"heldout": 101}, "more than the scope", id="more-than-the-scope"),
        pytest.param({"heldout": -50}, "not a count", id="negative"),
        pytest.param({"heldout": 2.5}, "not a count", id="float"),
        pytest.param({"heldout": "50"}, "not a count", id="text"),
        pytest.param({"heldout": True}, "not a count", id="bool"),
    ],
)
def test_pooled_documents_refuses_an_impossible_excluded_count(
    documents_by_set: dict[str, Any], message: str
) -> None:
    """``pooled_documents`` refuses excluded sets holding more documents than the scope, and an
    excluded set's count that is not a whole number of at least 0: a negative one would raise
    the bar silently (review of the pooled-bars branch: 100 documents less -50 gave 150)."""
    with pytest.raises(ValueError, match=message):
        pooled_documents(100, {"dev": 50, **documents_by_set}, ["heldout"])
    # A set the rules do not exclude is never read.
    assert pooled_documents(100, {"dev": 50, **documents_by_set}, ["calibration"]) == 100


# --- tier weights -------------------------------------------------------------------------------


def _row(
    gold: int = 0, gt: int = 0, silver: int = 0, dev: tuple[int, int, int] = (0, 0, 0)
) -> dict[str, Any]:
    return {
        "valued": gold + gt + silver,
        "valued_by_tier": {"gold": gold, "ground_truth": gt, "silver": silver},
        "valued_by_set_by_tier": {"dev": dict(zip(("gold", "ground_truth", "silver"), dev, strict=True))},
    }


@pytest.mark.parametrize(
    ("row", "weighted", "confirming"),
    [
        (_row(silver=59), 29.5, 0),
        (_row(silver=60), 30, 0),
        (_row(silver=61), 30.5, 0),
        (_row(gold=2, gt=27, silver=3), 30.5, 29),
    ],
)
def test_tier_weights_apply_to_the_valued_count_and_not_to_confirming(
    row: dict[str, Any], weighted: float, confirming: int
) -> None:
    m = scope_measures(row, 1000, {"dev": 200}, "class", RULES)
    assert (m["valued"], m["valued_weighted"], m["confirming"]) == (row["valued"], weighted, confirming)


def test_silver_counts_half_against_the_bar() -> None:
    def verdict(row: dict[str, Any]) -> list[str]:
        m = scope_measures(row, 1000, {"dev": 200}, "class", RULES)
        m.update(dominant_share=0.5, within_subclass_dominant_share=0.5)
        return failing(m)

    assert verdict(_row(gt=20, silver=19, dev=(0, 10, 0))) == ["too_little_truth"]  # 29.5
    assert verdict(_row(gt=20, silver=20, dev=(0, 10, 0))) == []  # 30
    assert verdict(_row(gt=20, silver=21, dev=(0, 10, 0))) == []  # 30.5
    assert verdict(_row(gt=20, silver=20, dev=(0, 9, 1))) == ["too_little_truth"]  # dev 9.5


# --- boundaries: at, just below and just above each bar ----------------------------------------


@pytest.mark.parametrize(("weighted", "expected"), [(29.5, ["too_little_truth"]), (30, []), (30.5, [])])
def test_valued_bar_boundaries(weighted: float, expected: list[str]) -> None:
    assert failing(measures(weighted=weighted)) == expected
    assert failing(measures(weighted=weighted / 2, bars=(15, 10, 10)), "subclass") == expected


@pytest.mark.parametrize(("dev", "expected"), [(9.5, ["too_little_truth"]), (10, []), (10.5, [])])
def test_dev_bar_boundaries(dev: float, expected: list[str]) -> None:
    assert failing(measures(dev=dev)) == expected
    assert failing(measures(dev=dev - 2, bars=(30, 8, 10)), "subclass") == expected


@pytest.mark.parametrize(("confirming", "expected"), [(9, ["unconfirmed_by_truth"]), (10, []), (11, [])])
def test_confirming_bar_boundaries(confirming: int, expected: list[str]) -> None:
    assert failing(measures(confirming=confirming)) == expected
    assert failing(measures(confirming=confirming - 5, bars=(30, 10, 5)), "subclass") == expected


def test_silver_alone_never_confirms_a_field_however_much_there_is() -> None:
    m = scope_measures(_row(silver=100_000, dev=(0, 0, 50_000)), 1000, {"dev": 200}, "class", RULES)
    m.update(dominant_share=0.5, within_subclass_dominant_share=0.5)
    assert failing(m) == ["unconfirmed_by_truth"]


@pytest.mark.parametrize(
    ("scope", "share", "expected"),
    [
        ("class", 0.899999, []),
        ("class", 0.90, ["near_constant"]),
        ("class", 0.900001, ["near_constant"]),
        ("subclass", 0.899999, []),
        ("subclass", 0.90, ["near_constant"]),
        ("subclass", 0.900001, ["near_constant"]),
    ],
)
def test_near_constant_boundaries(scope: str, share: float, expected: list[str]) -> None:
    assert failing(measures(share=share), scope) == expected


@pytest.mark.parametrize(
    ("within", "expected"),
    [(0.899999, []), (0.90, ["fixed_by_subclass"]), (0.900001, ["fixed_by_subclass"])],
)
def test_fixed_by_subclass_boundaries(within: float, expected: list[str]) -> None:
    assert failing(measures(within=within)) == expected


def test_fixed_by_subclass_does_not_apply_to_a_subclass_field() -> None:
    assert failing(measures(within=1.0), "subclass") == []


@pytest.mark.parametrize(
    ("valued", "expected"),
    [(0, ["no_truth", "too_little_truth", "unconfirmed_by_truth"]), (1, ["too_little_truth"])],
)
def test_no_truth_boundary(valued: int, expected: list[str]) -> None:
    confirming = 10 if valued else 0
    assert failing(measures(weighted=valued, confirming=confirming, valued=valued)) == expected


@pytest.mark.parametrize(
    ("field_type", "expected"),
    [
        *((t, []) for t in ("name", "date", "money", "id", "label", "entity_list:name")),
        ("free_text", ["free_text"]),
        ("entity_list:free_text", ["free_text"]),
        ("entity_list", ["free_text"]),
        (None, ["free_text"]),  # not declared in the scoring profile: no Dojo type
    ],
)
def test_only_simple_types_pass(field_type: str | None, expected: list[str]) -> None:
    assert failing(measures(), field_type=field_type) == expected


def test_a_descriptive_field_fails_by_name() -> None:
    assert failing(measures(), field="intent", contracts=frozenset({"letter.intent"})) == ["descriptive"]
    assert failing(measures(), field="intent_of_party") == []


# --- needs_contract -----------------------------------------------------------------------------


def test_a_field_that_requires_a_contract_fails_until_one_defines_its_scale() -> None:
    assert failing(measures(), field="urgency") == ["needs_contract"]
    assert failing(measures(), field="urgency", contracts=frozenset({"letter.urgency"})) == []
    assert failing(measures(), field="urgency", contracts=frozenset({"memo.urgency"})) == ["needs_contract"]
    other_class = failing_rules(
        measures(), field="urgency", doc_class="memo", field_type="name", scope="class", rules=RULES
    )
    assert other_class == []  # the rule names <class>.<field>, not a field name everywhere


@pytest.mark.parametrize(
    ("scale", "has_scale"),
    [
        (["only"], False),  # just under: one level is no scale
        (["low", "high"], True),  # at: two distinct levels
        (["low", "medium", "high"], True),  # just over
        (["low", "low"], False),
        (["low", " "], False),
        ("low < high", False),
        (None, False),
    ],
)
def test_a_contract_defines_a_scale_with_at_least_two_distinct_levels(
    tmp_path: Path, scale: Any, has_scale: bool
) -> None:
    path = tmp_path / "contracts.yaml"
    path.write_text(yaml.safe_dump({"contracts": {"letter.urgency": {"scale": scale}}}), encoding="utf-8")
    scales, ref = load_contract_scales(path)
    assert ("letter.urgency" in scales) is has_scale
    assert ref == {"name": "contracts.yaml", "sha256": sha256(path.read_bytes()).hexdigest()}


def test_an_absent_contracts_file_defines_no_scale(tmp_path: Path) -> None:
    assert load_contract_scales(tmp_path / "contracts.yaml") == (
        frozenset(),
        {"name": "contracts.yaml", "sha256": None},
    )


@pytest.mark.parametrize("text", ["contracts: [a]\n", "- 1\n", "contracts: {a: 1}\ncontracts: {}\n", "[\n"])
def test_an_unreadable_contracts_file_is_a_config_error(tmp_path: Path, text: str) -> None:
    path = tmp_path / "contracts.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match="contracts.yaml"):
        load_contract_scales(path)


# --- the closed set and monotonicity -------------------------------------------------------------


def test_no_labels_fail_no_share_rule() -> None:
    assert failing(measures(weighted=0, dev=0, confirming=0, share=None, within=None)) == [
        "no_truth",
        "too_little_truth",
        "unconfirmed_by_truth",
    ]


def test_every_failing_rule_is_named_in_the_closed_set_order() -> None:
    worst = measures(weighted=0, dev=0, confirming=0, share=1.0, within=1.0)
    assert failing(worst, field="intent", field_type="free_text") == list(RULE_NAMES)


@settings(max_examples=200, deadline=None)
@given(
    weighted=st.integers(0, 120).map(lambda x: x / 2),
    dev=st.integers(0, 60).map(lambda x: x / 2),
    confirming=st.integers(0, 40),
    more=st.integers(0, 40),
    share=st.floats(0, 1),
    less=st.floats(0, 1),
    scope=st.sampled_from(["class", "subclass"]),
)
def test_more_truth_or_more_variety_never_adds_a_failing_rule(
    weighted: float, dev: float, confirming: int, more: int, share: float, less: float, scope: str
) -> None:
    before = set(failing(measures(weighted, dev, confirming, share=share, within=share), scope))
    after = set(
        failing(
            measures(weighted + more, dev + more, confirming + more, share=share * less, within=share * less),
            scope,
        )
    )
    assert after <= before


# --- judging a report -------------------------------------------------------------------------


def field(scope: str = "class", **kw: Any) -> dict[str, Any]:
    f = {
        "type": "name",
        "scoring_type": "name",
        "scope": scope,
        "offered_by": None,
        **_row(gt=100, dev=(0, 50, 0)),
        "dominant_share": 0.5,
        "within_subclass_dominant_share": 0.5,
        "by_subclass": {},
    }
    f.update(kw)
    return f


def sub_row(gt: int, dev: int, documents: int = 50, share: float = 0.5, silver: int = 0) -> dict[str, Any]:
    return {
        **_row(gt=gt, silver=silver, dev=(0, dev, 0)),
        "documents": documents,
        "documents_by_set": {"dev": documents // 2, "heldout": 0},
        "dominant_share": share,
    }


def tiny_report(
    fields: dict[str, Any], tiers: tuple[str, ...] = ("gold", "ground_truth", "silver")
) -> dict[str, Any]:
    return {
        "counted_tiers": list(tiers),
        "sets": ["dev", "heldout"],
        "classes": {
            "letter": {
                "verified_documents": 1000,
                "verified_documents_by_set": {"dev": 200, "heldout": 0},
                "fields": fields,
            }
        },
    }


def test_a_subclass_field_passes_when_one_offering_subclass_passes() -> None:
    good, thin = sub_row(gt=20, dev=9), sub_row(gt=14, dev=9)  # bars 15 and 8, confirming 5
    scoped = field("subclass", offered_by=["memo", "notice"], by_subclass={"memo": good, "notice": thin})
    judged = judge_report(tiny_report({"stamp": scoped}), RULES)["classes"]["letter"]
    stamp = judged["fields"]["stamp"]
    assert stamp["evidence"] == {"verdict": "pass", "failing": []}
    assert stamp["by_subclass"]["memo"]["evidence"]["failing"] == []
    notice = stamp["by_subclass"]["notice"]["evidence"]
    assert (notice["verdict"], notice["failing"]) == ("fail", ["too_little_truth"])
    assert notice["measures"]["bars"] == {"valued_min": 15, "dev_min": 8, "confirming_min": 5}
    assert judged["passing_fields"] == ["stamp"]


def test_a_subclass_field_failing_everywhere_names_the_union_in_order() -> None:
    constant, thin = sub_row(gt=20, dev=9, share=0.95), sub_row(gt=3, dev=3)
    scoped = field("subclass", offered_by=["memo", "notice"], by_subclass={"memo": constant, "notice": thin})
    judged = judge_report(tiny_report({"stamp": scoped, "sender": field()}), RULES)["classes"]["letter"]
    assert judged["fields"]["stamp"]["evidence"] == {
        "verdict": "fail",
        "failing": ["too_little_truth", "unconfirmed_by_truth", "near_constant"],
    }
    assert judged["passing_fields"] == ["sender"]


def test_a_field_failing_only_confirmation_is_listed_apart() -> None:
    silver_only = field(**_row(silver=200, dev=(0, 0, 100)))
    thin_silver = field(**_row(silver=20, dev=(0, 0, 10)))
    report = tiny_report({"sender": field(), "recipient": silver_only, "cc": thin_silver})
    judged = judge_report(report, RULES)["classes"]["letter"]
    assert judged["passing_fields"] == ["sender"]
    assert judged["unconfirmed_only_fields"] == ["recipient"]
    evidence = judged["fields"]["recipient"]["evidence"]
    assert evidence["measures"] == {
        "documents": 1000,
        "valued": 200,
        "valued_weighted": 100,
        "valued_in_set_weighted": {"dev": 50},
        "confirming": 0,
        "bars": {"valued_min": 30, "dev_min": 10, "confirming_min": 20},
    }


def test_the_header_names_the_contracts_file() -> None:
    judged = judge_report(tiny_report({"sender": field()}), RULES)
    assert judged["evidence_rules"]["contracts"] == {"name": "contracts.yaml", "sha256": None}
    ref = {"name": "contracts.yaml", "sha256": "a" * 64}
    urgency = judge_report(
        tiny_report({"urgency": field()}), RULES, contracts=frozenset({"letter.urgency"}), contracts_ref=ref
    )
    assert urgency["evidence_rules"]["contracts"] == ref
    assert urgency["classes"]["letter"]["passing_fields"] == ["urgency"]


def test_judging_does_not_change_the_input_report() -> None:
    report = tiny_report({"sender": field()})
    before = json.dumps(report, sort_keys=True)
    judge_report(report, RULES)
    assert json.dumps(report, sort_keys=True) == before


def test_a_report_counted_on_other_tiers_is_refused() -> None:
    with pytest.raises(ConfigError, match="counts tiers"):
        judge_report(tiny_report({"sender": field()}, tiers=("gold",)), RULES)


def test_rules_naming_a_set_the_report_lacks_are_refused() -> None:
    raw = copy.deepcopy(RAW)
    raw["rules"]["too_little_truth"]["class"]["valued_in_set"] = {"devv": scaled(0.1, 4, 10)}
    with pytest.raises(ConfigError, match="devv"):
        judge_report(tiny_report({"sender": field()}), rules_from(raw))


# --- the loader --------------------------------------------------------------------------------


def _mutate(path: str, value: Any) -> dict[str, Any]:
    raw = copy.deepcopy(RAW)
    *parents, last = path.split(".")
    node = raw
    for key in parents:
        node = node[key]
    if value is _DELETE:
        del node[last]
    else:
        node[last] = value
    return raw


_DELETE = object()


@pytest.mark.parametrize(
    ("path", "value", "message"),
    [
        ("schema", "mailroom-labels/evidence-rules/v1", "schema must be"),
        ("status", "final", "status: must be one of"),
        ("version", "", "version: must be"),
        ("count_tiers", ["gold", "platinum"], "count_tiers"),
        ("count_tiers", [], "count_tiers"),
        ("pooled_exclude_sets", ["heldout", "heldout"], "pooled_exclude_sets"),
        ("pooled_exclude_sets", "heldout", "pooled_exclude_sets"),
        ("pooled_exclude_sets", [""], "pooled_exclude_sets"),
        ("pooled_exclude_sets", ["dev"], "valued_in_set names excluded sets"),
        ("tier_weights", {"gold": 1.0, "ground_truth": 1.0}, "tier_weights"),
        ("tier_weights.silver", 0, "tier_weights"),
        ("tier_weights.silver", 1.5, "tier_weights"),
        ("tier_weights.silver", True, "tier_weights"),
        ("tier_weights", [1, 1, 0.5], "tier_weights"),
        ("contracts", "../contracts.yaml", "contracts: must be a file name"),
        ("contracts", "", "contracts: must be a file name"),
        ("contracts", 1, "contracts: must be a file name"),
        ("rules.near_constant", _DELETE, "must define exactly"),
        ("rules.extra_rule", {"description": "d", "applies_to": ["class"]}, "must define exactly"),
        ("rules.near_constant.dominant_share", {"fail_above": 0.9}, "unknown operator"),
        ("rules.near_constant.dominant_share", {"fail_at_or_above": 1.5}, "share in"),
        ("rules.near_constant.dominant_share", {"fail_at_or_above": True}, "share in"),
        ("rules.no_truth.valued", {"fail_at_or_below": -1}, "integer >= 0"),
        ("rules.too_little_truth.class.valued", {"fail_below": 30}, "keys must be"),
        ("rules.too_little_truth.class.valued", scaled(1.5, 1, 2), "share_of_documents"),
        ("rules.too_little_truth.class.valued", scaled(0.1, 31, 30), "floor 31 is above cap 30"),
        ("rules.too_little_truth.class.valued", scaled(0.1, -1, 30), "integers >= 0"),
        ("rules.too_little_truth.class.valued", scaled(0.1, 2.5, 30), "integers >= 0"),
        ("rules.too_little_truth.subclass", _DELETE, "keys must be"),
        ("rules.too_little_truth.class.valued_in_set", ["dev"], "map a set name"),
        ("rules.unconfirmed_by_truth.class", _DELETE, "keys must be"),
        ("rules.unconfirmed_by_truth.class", scaled(0.1, 9, 8), "above cap"),
        ("rules.unconfirmed_by_truth.confirming_tiers", ["gold", "bronze"], "confirming_tiers"),
        ("rules.needs_contract.requires_contract", ["urgency"], "<class>.<field>"),
        ("rules.needs_contract.requires_contract", ["a.b.c"], "<class>.<field>"),
        ("rules.needs_contract.requires_contract", [], "non-empty list"),
        ("rules.fixed_by_subclass.applies_to", ["class", "subclass"], "no within-subclass share"),
        ("rules.free_text.applies_to", ["document"], "distinct scopes"),
        ("rules.free_text.simple_types", [], "non-empty list"),
        ("rules.descriptive.fields", ["intent", "intent"], "distinct names"),
        ("rules.descriptive.description", " ", "description"),
        ("rules.descriptive.extra", 1, "keys must be"),
    ],
)
def test_the_loader_refuses_each_problem(path: str, value: Any, message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        rules_from(_mutate(path, value))


def test_a_report_pooled_on_other_sets_than_the_rules_name_is_refused() -> None:
    """A verdict must rest on the pooled counts the rules define: a report that pooled held-out
    is not judged by rules that leave it out."""
    rules = rules_from(_mutate("pooled_exclude_sets", ["heldout"]))
    with pytest.raises(ConfigError, match="leave out"):
        judge_report(tiny_report({}), rules)
    assert judge_report({**tiny_report({}), "pooled_exclude_sets": ["heldout"]}, rules)["classes"]


def test_confirming_tiers_must_be_counted() -> None:
    raw = _mutate("count_tiers", ["gold", "silver"])
    raw["tier_weights"] = {"gold": 1.0, "silver": 0.5}
    with pytest.raises(ConfigError, match="must be counted tiers"):
        rules_from(raw)


def test_the_loader_refuses_a_duplicate_key_and_names_the_file(tmp_path: Path) -> None:
    path = tmp_path / "evidence-rules.yaml"
    path.write_text(RULES_FILE.read_text(encoding="utf-8") + "status: approved\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="evidence-rules.yaml"):
        load_evidence_rules(path)


def test_no_threshold_type_or_field_name_appears_in_the_code() -> None:
    """Every number other than 0 and 1, every simple type, descriptive field name, weight and
    field that needs a contract comes from the rules file; none is a literal in the module (a
    dict key, such as the header's ``name`` for the file name, is not a value the rules compare
    against)."""
    tree = ast.parse(Path(evidence_rules_module.__file__).read_text(encoding="utf-8"))
    dict_keys = {id(k) for n in ast.walk(tree) if isinstance(n, ast.Dict) for k in n.keys if k is not None}
    constants = [n for n in ast.walk(tree) if isinstance(n, ast.Constant) and id(n) not in dict_keys]
    numbers = {
        n.value for n in constants if isinstance(n.value, int | float) and not isinstance(n.value, bool)
    }
    assert numbers <= {0, 1}
    strings = {n.value for n in constants if isinstance(n.value, str)}
    committed = load_evidence_rules(RULES_FILE)
    named = set(committed.simple_types) | set(committed.descriptive_fields) | set(committed.requires_contract)
    named |= {part for key in committed.requires_contract for part in key.split(".")}
    assert not named & strings
    assert committed.contracts not in strings


# --- the committed rules and report ------------------------------------------------------------


def test_the_committed_rules_are_the_chosen_numbers() -> None:
    r = load_evidence_rules(RULES_FILE)
    assert (r.name, r.status, r.version) == ("evidence-rules.yaml", "provisional", "2026-12-05.2")
    assert r.sha256 == sha256(RULES_FILE.read_bytes()).hexdigest()
    assert r.count_tiers == ("gold", "ground_truth", "silver")
    assert r.pooled_exclude_sets == ("heldout", "heldout-retired")
    assert dict(r.tier_weights) == {"gold": 1, "ground_truth": 1, "silver": Fraction(1, 2)}
    assert r.contracts == "contracts.yaml" and r.requires_contract == {"correspondence.urgency"}
    assert r.simple_types == {"name", "date", "money", "id", "label", "entity_list:name"}
    assert r.descriptive_fields == {"intent", "keywords", "subject_matter"}
    bars = {
        scope: (r.truth[scope].valued, r.truth[scope].valued_in_set["dev"], r.confirming[scope])
        for scope in ("class", "subclass")
    }
    assert bars == {
        "class": (
            ScaledBar(Fraction("0.07"), 10, 30),
            ScaledBar(Fraction("0.07"), 4, 10),
            ScaledBar(Fraction("0.02"), 10, 20),
        ),
        "subclass": (
            ScaledBar(Fraction("0.3"), 6, 15),
            ScaledBar(Fraction("0.3"), 3, 8),
            ScaledBar(Fraction("0.1"), 5, 10),
        ),
    }
    assert r.confirming_tiers == ("gold", "ground_truth")
    assert (r.near_constant.value, r.fixed_by_subclass.value) == (0.90, 0.90)
    assert r.applies_to["fixed_by_subclass"] == {"class"}


#: The class bars on the pooled sets' documents (held-out and heldout-retired left out; rules
#: 2026-12-05.2), which the owner accepted on 2026-12-05. On every set's documents they were 30
#: and 12 for contract, 30 valued for corporate_record, 20 confirming for correspondence and
#: insurance_claim, and 11 valued for merger_agreement.
POOLED_CLASS_BARS = {
    "contract": {"valued_min": 25, "dev_min": 10, "confirming_min": 10},
    "corporate_record": {"valued_min": 20, "dev_min": 10, "confirming_min": 10},
    "correspondence": {"valued_min": 30, "dev_min": 10, "confirming_min": 16},
    "insurance_claim": {"valued_min": 30, "dev_min": 10, "confirming_min": 17},
    "merger_agreement": {"valued_min": 10, "dev_min": 5, "confirming_min": 10},
}


def test_class_bars_are_sized_on_the_pooled_documents_not_every_set() -> None:
    """Regression (rules 2026-12-05.2): every class's bars, in the committed report and as the
    rules compute them from its counts, are the pooled-document bars; the bars sized on every
    set's documents, held-out included, differ for every class."""
    rules = load_evidence_rules(RULES_FILE)
    every_set_rules = dataclasses.replace(rules, pooled_exclude_sets=())
    classes = committed_report()["classes"]
    assert set(classes) == set(POOLED_CLASS_BARS)
    for cls, c in classes.items():
        field = next(f for f in c["fields"].values() if f["scope"] == "class")
        counts = (field, c["verified_documents"], c["verified_documents_by_set"], "class")
        assert field["evidence"]["measures"]["bars"] == POOLED_CLASS_BARS[cls], cls
        assert scope_measures(*counts, rules)["bars"] == POOLED_CLASS_BARS[cls], cls
        assert scope_measures(*counts, every_set_rules)["bars"] != POOLED_CLASS_BARS[cls], cls


def committed_inputs(rules: Path) -> dict[str, Any]:
    return judged_evidence_from_files(
        rules=rules,
        profile=CLIENT / "profile.yaml",
        label_sets=CLIENT / "label-sets.yaml",
        label_set="current",
        labels_root=ROOT / "labels",
        splits=CLIENT / "splits/runbook-v2",
        scoring=CLIENT / "scoring.yaml",
    )


@lru_cache(maxsize=1)
def committed_report() -> dict[str, Any]:
    return dict(json.loads(REPORT_JSON.read_text(encoding="utf-8")))


def test_the_committed_report_carries_the_rules_hash_and_status() -> None:
    header = committed_report()["evidence_rules"]
    rules = load_evidence_rules(RULES_FILE)
    assert header["sha256"] == rules.sha256
    assert header["status"] == rules.status == "provisional"


def test_the_design_worked_cases_get_their_failing_rules() -> None:
    c = committed_report()["classes"]
    expected = {
        # 7.5 weighted < 11 once its 8 held-out values leave the pooled count (was 11.5 >= 11)
        ("merger_agreement", "effective_date"): ["too_little_truth", "unconfirmed_by_truth"],
        ("merger_agreement", "per_share_cash_amount"): ["unconfirmed_by_truth"],
        ("correspondence", "urgency"): ["unconfirmed_by_truth"],  # its contract defines the scale
        ("insurance_claim", "claim_type"): ["fixed_by_subclass"],
        ("insurance_claim", "coverage_determination"): ["fixed_by_subclass"],
        ("correspondence", "communication_type"): ["unconfirmed_by_truth", "fixed_by_subclass"],
        ("corporate_record", "record_type"): ["fixed_by_subclass"],
        ("contract", "governing_law"): ["too_little_truth", "unconfirmed_by_truth"],
        ("insurance_claim", "intent"): ["descriptive"],
        ("correspondence", "content_topic"): ["free_text"],
        ("insurance_claim", "claim_number"): [],
        ("corporate_record", "entity_name"): [],
    }
    got = {key: c[key[0]]["fields"][key[1]]["evidence"]["failing"] for key in expected}
    assert got == expected
    assert "per_share_cash_amount" in c["merger_agreement"]["unconfirmed_only_fields"]
    assert "urgency" in c["correspondence"]["unconfirmed_only_fields"]


def test_status_in_the_header_follows_the_file(tmp_path: Path) -> None:
    """While the file says provisional, the report header and its Markdown say so; a copy
    marked approved says approved and drops the provisional sentence."""
    provisional = committed_report()
    assert provisional["evidence_rules"]["status"] == "provisional"
    assert "status provisional" in render_evidence_markdown(provisional)
    approved_file = tmp_path / "evidence-rules.yaml"
    approved_file.write_text(
        RULES_FILE.read_text(encoding="utf-8").replace("status: provisional", "status: approved"),
        encoding="utf-8",
    )
    approved = judge_report(provisional, load_evidence_rules(approved_file))
    assert approved["evidence_rules"]["status"] == "approved"
    md = render_evidence_markdown(approved)
    assert "status approved" in md and "provisional until" not in md


def test_changing_one_number_in_a_copy_moves_the_verdict(tmp_path: Path) -> None:
    """Contract effective_date has 37 silver values (18.5 weighted, under the bar of 25 on its
    352 pooled documents; 18 of 36 in dev): a copy weighting silver at 1.0 lifts it to 37 and
    36, and only unconfirmed_by_truth is left."""
    text = RULES_FILE.read_text(encoding="utf-8")
    assert text.count("silver: 0.5") == 1
    copy_file = tmp_path / "evidence-rules.yaml"
    copy_file.write_text(text.replace("silver: 0.5", "silver: 1.0"), encoding="utf-8")
    before = committed_report()
    after = judge_report(before, load_evidence_rules(copy_file))
    cls, name = "contract", "effective_date"
    assert before["classes"][cls]["fields"][name]["evidence"]["failing"] == [
        "too_little_truth",
        "unconfirmed_by_truth",
    ]
    assert after["classes"][cls]["fields"][name]["evidence"]["failing"] == ["unconfirmed_by_truth"]
    assert name in after["classes"][cls]["unconfirmed_only_fields"]
    assert after["evidence_rules"]["sha256"] != before["evidence_rules"]["sha256"]


def test_a_contract_with_a_scale_in_a_copy_clears_needs_contract(tmp_path: Path) -> None:
    rules_copy = tmp_path / "evidence-rules.yaml"
    shutil.copyfile(RULES_FILE, rules_copy)
    contracts = tmp_path / "contracts.yaml"
    contracts.write_text(
        yaml.safe_dump({"contracts": {"correspondence.urgency": {"scale": ["low", "high"]}}}),
        encoding="utf-8",
    )
    scales, ref = load_contract_scales(contracts)
    after = judge_report(
        committed_report(), load_evidence_rules(rules_copy), contracts=scales, contracts_ref=ref
    )
    urgency = after["classes"]["correspondence"]["fields"]["urgency"]["evidence"]["failing"]
    assert urgency == ["unconfirmed_by_truth"]
    assert after["evidence_rules"]["contracts"]["sha256"] == sha256(contracts.read_bytes()).hexdigest()


def test_count_tiers_in_a_copy_change_what_the_counts_rest_on(tmp_path: Path) -> None:
    """Counting gold and ground truth only, merger agreement_date (silver labels only) has no
    truth at all; with silver counted it has some."""
    copy_file = tmp_path / "evidence-rules.yaml"
    text = RULES_FILE.read_text(encoding="utf-8")
    copy_file.write_text(
        text.replace(
            "count_tiers: [gold, ground_truth, silver]", "count_tiers: [gold, ground_truth]"
        ).replace("  silver: 0.5\n", ""),
        encoding="utf-8",
    )
    strict = committed_inputs(copy_file)
    assert strict["counted_tiers"] == ["gold", "ground_truth"]
    date = strict["classes"]["merger_agreement"]["fields"]["agreement_date"]
    assert date["valued"] == 0 and date["valued_by_tier"]["silver"] > 0
    assert date["evidence"]["failing"][:3] == ["no_truth", "too_little_truth", "unconfirmed_by_truth"]
    counted = committed_report()["classes"]["merger_agreement"]["fields"]["agreement_date"]["evidence"]
    assert counted["failing"] == ["unconfirmed_by_truth"]
