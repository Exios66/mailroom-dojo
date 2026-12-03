"""Evidence rules (core extraction schema plan, step 2): every bar at, just below and just above
its threshold, the closed set of failing rules, the loader's refusals, a changed number in a copy
of the rules file moving a verdict, the provisional status reaching the report header, and the
committed report judged by the committed rules."""

from __future__ import annotations

import ast
import copy
import json
import shutil
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import mailroom_labels.evidence_rules as evidence_rules_module
from mailroom_labels.errors import ConfigError
from mailroom_labels.evidence import render_evidence_markdown
from mailroom_labels.evidence_rules import (
    RULE_NAMES,
    EvidenceRules,
    failing_rules,
    judge_report,
    judged_evidence_from_files,
    load_evidence_rules,
    parse_evidence_rules,
)

ROOT = Path(__file__).resolve().parents[3]
CLIENT = ROOT / "config/clients/mailroom-dataset"
RULES_FILE = CLIENT / "extraction-schema/evidence-rules.yaml"
REPORT_JSON = ROOT / "docs/reports/labels/field-evidence-2026-12-03.json"

#: Synthetic rules with the design's table as numbers, so the boundary cases below do not move
#: when the committed (provisional) file is changed.
RAW: dict[str, Any] = {
    "schema": "mailroom-labels/evidence-rules/v1",
    "version": "test",
    "status": "provisional",
    "source": "test",
    "threshold_method": "test",
    "count_tiers": ["gold", "ground_truth", "silver"],
    "rules": {
        "free_text": {
            "description": "d",
            "applies_to": ["class", "subclass"],
            "simple_types": ["name", "date", "money", "id", "label", "entity_list:name"],
        },
        "descriptive": {"description": "d", "applies_to": ["class", "subclass"], "fields": ["intent"]},
        "no_truth": {
            "description": "d",
            "applies_to": ["class", "subclass"],
            "valued": {"fail_at_or_below": 0},
        },
        "too_little_truth": {
            "description": "d",
            "applies_to": ["class", "subclass"],
            "class": {"valued": {"fail_below": 30}, "valued_in_set": {"dev": {"fail_below": 10}}},
            "subclass": {"valued": {"fail_below": 15}, "valued_in_set": {"dev": {"fail_below": 8}}},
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
    valued: int = 100, dev: int = 50, share: float | None = 0.5, within: float | None = 0.5
) -> dict[str, Any]:
    return {
        "valued": valued,
        "valued_by_set": {"dev": dev, "heldout": 0},
        "dominant_share": share,
        "within_subclass_dominant_share": within,
    }


def failing(
    m: dict[str, Any], scope: str = "class", field: str = "f", field_type: str | None = "name"
) -> list[str]:
    return failing_rules(m, field=field, field_type=field_type, scope=scope, rules=RULES)


# --- boundaries: at, just below and just above each bar ----------------------------------------


@pytest.mark.parametrize(
    ("scope", "valued", "expected"),
    [
        ("class", 29, ["too_little_truth"]),
        ("class", 30, []),
        ("class", 31, []),
        ("subclass", 14, ["too_little_truth"]),
        ("subclass", 15, []),
        ("subclass", 16, []),
    ],
)
def test_valued_bar_boundaries(scope: str, valued: int, expected: list[str]) -> None:
    assert failing(measures(valued=valued, dev=valued), scope) == expected


@pytest.mark.parametrize(
    ("scope", "dev", "expected"),
    [
        ("class", 9, ["too_little_truth"]),
        ("class", 10, []),
        ("class", 11, []),
        ("subclass", 7, ["too_little_truth"]),
        ("subclass", 8, []),
        ("subclass", 9, []),
    ],
)
def test_dev_bar_boundaries(scope: str, dev: int, expected: list[str]) -> None:
    assert failing(measures(dev=dev), scope) == expected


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
    ("valued", "expected"), [(0, ["no_truth", "too_little_truth"]), (1, ["too_little_truth"])]
)
def test_no_truth_boundary(valued: int, expected: list[str]) -> None:
    assert failing(measures(valued=valued, dev=50)) == expected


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
    assert failing(measures(), field="intent") == ["descriptive"]
    assert failing(measures(), field="intent_of_party") == []


def test_no_labels_fail_no_share_rule() -> None:
    assert failing(measures(valued=0, dev=0, share=None, within=None)) == ["no_truth", "too_little_truth"]


def test_every_failing_rule_is_named_in_the_closed_set_order() -> None:
    worst = measures(valued=0, dev=0, share=1.0, within=1.0)
    assert failing(worst, field="intent", field_type="free_text") == list(RULE_NAMES)


@settings(max_examples=200, deadline=None)
@given(
    valued=st.integers(0, 60),
    dev=st.integers(0, 30),
    more=st.integers(0, 40),
    share=st.floats(0, 1),
    less=st.floats(0, 1),
    scope=st.sampled_from(["class", "subclass"]),
)
def test_more_truth_or_more_variety_never_adds_a_failing_rule(
    valued: int, dev: int, more: int, share: float, less: float, scope: str
) -> None:
    before = set(failing(measures(valued=valued, dev=dev, share=share, within=share), scope))
    after = set(
        failing(
            measures(valued=valued + more, dev=dev + more, share=share * less, within=share * less), scope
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
        **measures(),
        "by_subclass": {},
    }
    f.update(kw)
    return f


def tiny_report(
    fields: dict[str, Any], tiers: tuple[str, ...] = ("gold", "ground_truth", "silver")
) -> dict[str, Any]:
    return {
        "counted_tiers": list(tiers),
        "sets": ["dev", "heldout"],
        "classes": {"letter": {"fields": fields}},
    }


def test_a_subclass_field_passes_when_one_offering_subclass_passes() -> None:
    good, thin = measures(valued=20, dev=9), measures(valued=14, dev=9)
    scoped = field("subclass", offered_by=["memo", "notice"], by_subclass={"memo": good, "notice": thin})
    judged = judge_report(tiny_report({"stamp": scoped}), RULES)["classes"]["letter"]
    stamp = judged["fields"]["stamp"]
    assert stamp["evidence"] == {"verdict": "pass", "failing": []}
    assert stamp["by_subclass"]["memo"]["evidence"] == {"verdict": "pass", "failing": []}
    assert stamp["by_subclass"]["notice"]["evidence"] == {"verdict": "fail", "failing": ["too_little_truth"]}
    assert judged["passing_fields"] == ["stamp"]


def test_a_subclass_field_failing_everywhere_names_the_union_in_order() -> None:
    constant, thin = measures(share=0.95), measures(valued=3, dev=3)
    scoped = field("subclass", offered_by=["memo", "notice"], by_subclass={"memo": constant, "notice": thin})
    judged = judge_report(tiny_report({"stamp": scoped, "sender": field()}), RULES)["classes"]["letter"]
    assert judged["fields"]["stamp"]["evidence"] == {
        "verdict": "fail",
        "failing": ["too_little_truth", "near_constant"],
    }
    assert judged["passing_fields"] == ["sender"]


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
    raw["rules"]["too_little_truth"]["class"]["valued_in_set"] = {"devv": {"fail_below": 10}}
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
        ("schema", "other/v1", "schema must be"),
        ("status", "final", "status: must be one of"),
        ("version", "", "version: must be"),
        ("count_tiers", ["gold", "platinum"], "count_tiers"),
        ("count_tiers", [], "count_tiers"),
        ("rules.near_constant", _DELETE, "must define exactly"),
        ("rules.extra_rule", {"description": "d", "applies_to": ["class"]}, "must define exactly"),
        ("rules.near_constant.dominant_share", {"fail_above": 0.9}, "unknown operator"),
        ("rules.near_constant.dominant_share", {"fail_at_or_above": 1.5}, "share in"),
        ("rules.near_constant.dominant_share", {"fail_at_or_above": True}, "share in"),
        ("rules.too_little_truth.class.valued", {"fail_below": -1}, "integer >= 0"),
        ("rules.too_little_truth.class.valued", {"fail_below": 2.5}, "integer >= 0"),
        ("rules.too_little_truth.subclass", _DELETE, "keys must be"),
        ("rules.too_little_truth.class.valued_in_set", ["dev"], "map a set name"),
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


def test_the_loader_refuses_a_duplicate_key_and_names_the_file(tmp_path: Path) -> None:
    path = tmp_path / "evidence-rules.yaml"
    path.write_text(RULES_FILE.read_text(encoding="utf-8") + "status: approved\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="evidence-rules.yaml"):
        load_evidence_rules(path)


def test_no_threshold_type_or_field_name_appears_in_the_code() -> None:
    """Every number other than 0 and 1, every simple type and every descriptive field name comes
    from the rules file; none is a literal in the module (a dict key, such as the header's
    ``name`` for the file name, is not a value the rules compare against)."""
    tree = ast.parse(Path(evidence_rules_module.__file__).read_text(encoding="utf-8"))
    dict_keys = {id(k) for n in ast.walk(tree) if isinstance(n, ast.Dict) for k in n.keys if k is not None}
    constants = [n for n in ast.walk(tree) if isinstance(n, ast.Constant) and id(n) not in dict_keys]
    numbers = {
        n.value for n in constants if isinstance(n.value, int | float) and not isinstance(n.value, bool)
    }
    assert numbers <= {0, 1}
    strings = {n.value for n in constants if isinstance(n.value, str)}
    committed = load_evidence_rules(RULES_FILE)
    assert not (set(committed.simple_types) | set(committed.descriptive_fields)) & strings


# --- the committed rules and report ------------------------------------------------------------


def test_the_committed_rules_are_the_design_table() -> None:
    r = load_evidence_rules(RULES_FILE)
    assert (r.name, r.status, r.version) == ("evidence-rules.yaml", "provisional", "2026-12-03")
    assert r.sha256 == sha256(RULES_FILE.read_bytes()).hexdigest()
    assert r.count_tiers == ("gold", "ground_truth", "silver")
    assert r.simple_types == {"name", "date", "money", "id", "label", "entity_list:name"}
    assert r.descriptive_fields == {"intent", "keywords", "subject_matter"}
    assert (r.truth["class"].valued.value, r.truth["class"].valued_in_set["dev"].value) == (30, 10)
    assert (r.truth["subclass"].valued.value, r.truth["subclass"].valued_in_set["dev"].value) == (15, 8)
    assert (r.near_constant.value, r.fixed_by_subclass.value) == (0.90, 0.90)
    assert r.applies_to["fixed_by_subclass"] == {"class"}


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
        ("merger_agreement", "effective_date"): ["too_little_truth"],
        ("insurance_claim", "claim_type"): ["fixed_by_subclass"],
        ("insurance_claim", "coverage_determination"): ["fixed_by_subclass"],
        ("correspondence", "communication_type"): ["fixed_by_subclass"],
        ("corporate_record", "record_type"): ["fixed_by_subclass"],
        ("contract", "governing_law"): ["too_little_truth"],
        ("insurance_claim", "intent"): ["descriptive"],
        ("correspondence", "content_topic"): ["free_text"],
        ("insurance_claim", "claim_number"): [],
    }
    got = {key: c[key[0]]["fields"][key[1]]["evidence"]["failing"] for key in expected}
    assert got == expected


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
    """Merger effective_date has 23 values (12 in dev): it fails the class bar of 30 and passes
    once the copy lowers that bar to 20. Nothing else in the copy changes."""
    text = RULES_FILE.read_text(encoding="utf-8")
    assert text.count("fail_below: 30") == 1
    copy_file = tmp_path / "evidence-rules.yaml"
    copy_file.write_text(text.replace("fail_below: 30", "fail_below: 20"), encoding="utf-8")
    before = committed_report()
    after = judge_report(before, load_evidence_rules(copy_file))
    eff = "merger_agreement", "effective_date"
    assert before["classes"][eff[0]]["fields"][eff[1]]["evidence"]["verdict"] == "fail"
    assert after["classes"][eff[0]]["fields"][eff[1]]["evidence"] == {"verdict": "pass", "failing": []}
    assert after["evidence_rules"]["sha256"] != before["evidence_rules"]["sha256"]


def test_count_tiers_in_a_copy_change_what_the_counts_rest_on(tmp_path: Path) -> None:
    """Counting gold and ground truth only, merger agreement_date (silver labels only) has no
    truth at all; with silver counted it passes."""
    copy_file = tmp_path / "evidence-rules.yaml"
    shutil.copyfile(RULES_FILE, copy_file)
    text = copy_file.read_text(encoding="utf-8")
    copy_file.write_text(
        text.replace("count_tiers: [gold, ground_truth, silver]", "count_tiers: [gold, ground_truth]"),
        encoding="utf-8",
    )
    strict = committed_inputs(copy_file)
    assert strict["counted_tiers"] == ["gold", "ground_truth"]
    date = strict["classes"]["merger_agreement"]["fields"]["agreement_date"]
    assert date["valued"] == 0 and date["valued_by_tier"]["silver"] > 0
    assert date["evidence"]["failing"][:2] == ["no_truth", "too_little_truth"]
    assert committed_report()["classes"]["merger_agreement"]["fields"]["agreement_date"]["evidence"][
        "verdict"
    ] == ("pass")
