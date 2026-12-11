"""Field contracts (plan step G5): the committed file, what it must cover, and every refusal of
the loader. The planted files are small copies, so a refusal test never depends on the wording
of the committed contracts."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from hypothesis import given
from hypothesis import strategies as st

from mailroom_labels.contracts import load_contracts, missing_contracts, parse_contracts, uncovered_fields
from mailroom_labels.errors import ConfigError
from mailroom_labels.evidence_rules import load_contract_scales, load_evidence_rules
from mailroom_labels.profile import ClientProfile, load_profile

ROOT = Path(__file__).resolve().parents[3]
CLIENT = ROOT / "config/clients/mailroom-dataset"
CONTRACTS_FILE = CLIENT / "extraction-schema/contracts.yaml"
RULES_FILE = CLIENT / "extraction-schema/evidence-rules.yaml"
REPORT_JSON = ROOT / "docs/reports/labels/field-evidence-2026-12-09.json"

#: The fields the approved designs propose for each class core, and the add-on candidates they
#: name (core extraction schema design, section 3; gold gate design, section 6), less
#: rights_instrument `instrument_kind`, which the owner removed on 2026-12-04 (both 2026-12-03
#: designs carry the amendment).
PROPOSED = {
    "insurance_claim": {
        "claim_number", "policy_number", "insured_party", "date_of_loss", "claimed_amount",
        "adjuster", "insurer", "date_filed",
    },
    "correspondence": {"sender", "recipient", "communication_date", "urgency", "action_items"},
    "contract": {"parties", "document_name", "agreement_date", "signatories"},
    "corporate_record": {
        "entity_name", "jurisdiction", "effective_date", "subsidiaries", "subsidiary_jurisdictions",
        "trustee", "securities_series", "certifying_officer", "registered_agent",
        "principal",
    },
    "merger_agreement": {
        "parties", "agreement_date", "per_share_cash_amount", "target_termination_fee", "outside_date",
    },
}  # fmt: skip

#: Words a contract's prompt-facing text must never hold: providers and model families (a
#: workspace hard rule), stored reversed so this file does not trip a guard or a spell check.
FORBIDDEN_WORDS = [
    word[::-1]
    for word in (
        "ianepo", "ciporhtna", "edualc", "tpg", "newq", "inimeg", "amall", "lartsim", "tennos",
        "supo", "ukiah", "retuornepo", "ladom", "amallo",
    )
]  # fmt: skip
PATH_LIKE = re.compile(r"[\w.-]+/[\w./-]+\.(?:md|ya?ml|json|jsonl|py)\b|\bdocs/|\bconfig/|\blabels/")


@pytest.fixture(scope="module")
def committed_profile() -> ClientProfile:
    return load_profile(CLIENT / "profile.yaml")


def committed_raw() -> dict[str, Any]:
    return dict(yaml.safe_load(CONTRACTS_FILE.read_text(encoding="utf-8")))


def minimal(**contract: Any) -> dict[str, Any]:
    """A one-contract file for a profile field, with any part overridden."""
    body: dict[str, Any] = {
        "type": "name",
        "what": "Who sent it.",
        "source": "The From line.",
        "empty": "When no sender is named.",
        "normalisation": "First-last.",
        "lessons": [{"lesson": "Not the recipient.", "source": "guide"}],
    }
    body.update(contract)
    return {
        "schema": "mailroom-labels/field-contracts/v1",
        "version": "test",
        "status": "provisional",
        "design": "test",
        "sources": {"guide": {"repository": "example/repo", "path": "guide.md"}},
        "type_rules": {"name": "As written.", "label": "One token.", "date": "ISO."},
        "contracts": {"correspondence.sender": body},
    }


def urgency(**override: Any) -> dict[str, Any]:
    """A valid urgency contract (a scaled label field) with any part overridden."""
    levels = ["routine", "time-sensitive", "urgent", "critical"]
    body: dict[str, Any] = {
        "type": "label",
        "what": "Time pressure.",
        "source": "The whole document.",
        "empty": "Never empty.",
        "normalisation": "One token.",
        "lessons": [{"lesson": "Bulk mail is routine.", "source": "guide"}],
        "scale": levels,
        "levels": {name: {"definition": f"{name} level.", "flags": [f"a {name} flag"]} for name in levels},
        "rating_method": "Take the highest level any statement reaches.",
        "scoring": {
            "method": "ordinal",
            "credit_by_steps": [1.0, 0.667, 0.333, 0.0],
            "status": "provisional",
            "calibration": "Equal steps until gold labels calibrate them.",
        },
    }
    body.update(override)
    raw = minimal()
    raw["contracts"] = {"correspondence.urgency": body}
    return raw


def problems_of(raw: Any, profile: ClientProfile) -> list[str]:
    with pytest.raises(ConfigError) as info:
        parse_contracts(raw, profile, digest="0" * 64)
    return info.value.problems


# --- the committed file ----------------------------------------------------------------------


def test_the_committed_contracts_load_against_the_profile(committed_profile: ClientProfile) -> None:
    contracts = load_contracts(CONTRACTS_FILE, committed_profile)
    assert contracts.status == "provisional"
    assert len(contracts.contracts) == 46
    assert "corporate_record.instrument_kind" not in contracts.contracts
    assert set(contracts.withheld) == {"corporate_record.instrument_kind"}  # owner ruling 4, 2026-12-04
    for c in contracts.contracts.values():
        assert c.type == committed_profile.classes[c.doc_class].fields[c.field].type, c.key
        assert c.lessons, c.key


def test_every_proposed_core_and_add_on_field_has_a_contract(committed_profile: ClientProfile) -> None:
    contracts = load_contracts(CONTRACTS_FILE, committed_profile)
    wanted = {f"{cls}.{f}" for cls, fields in PROPOSED.items() for f in fields}
    assert missing_contracts(contracts, wanted) == []  # a withheld entry does not stand in here


def test_every_field_the_evidence_report_passes_or_leaves_to_the_gate_has_a_contract(
    committed_profile: ClientProfile,
) -> None:
    """A field that passes every rule, or fails only unconfirmed_by_truth (a gold gate
    candidate), can enter a schema, so it needs a contract first, unless the file records the
    owner's ruling that withholds it."""
    contracts = load_contracts(CONTRACTS_FILE, committed_profile)
    report = json.loads(REPORT_JSON.read_text(encoding="utf-8"))
    candidates = {
        f"{cls}.{f}"
        for cls, c in report["classes"].items()
        for f in [*c["passing_fields"], *c["unconfirmed_only_fields"]]
    }
    assert "correspondence.urgency" in candidates  # its contract moved it into the candidates
    assert uncovered_fields(contracts, candidates) == []


def test_every_field_the_rules_say_needs_a_contract_has_its_scale(committed_profile: ClientProfile) -> None:
    rules = load_evidence_rules(RULES_FILE)
    scales, ref = load_contract_scales(CONTRACTS_FILE)
    assert rules.requires_contract <= scales
    contracts = load_contracts(CONTRACTS_FILE, committed_profile)
    assert ref["sha256"] == contracts.sha256
    for key in rules.requires_contract:
        contract = contracts.contracts[key]
        assert contract.scale is not None and contract.scale.rating_method, key


def test_the_urgency_scale_is_the_profile_vocabulary_in_order(committed_profile: ClientProfile) -> None:
    contract = load_contracts(CONTRACTS_FILE, committed_profile).get("correspondence", "urgency")
    assert contract is not None and contract.scale is not None
    assert contract.scale.names == committed_profile.vocabularies["urgency"]
    assert all(level.definition and level.flags for level in contract.scale.levels)
    scoring = contract.scale.scoring
    assert (scoring.method, scoring.status) == ("ordinal", "provisional")
    assert scoring.credit_by_steps[0] == 1.0 and scoring.calibration


@st.composite
def credit_lists(draw: st.DrawFn) -> list[float]:
    """A valid credit list for four levels: 1 first, then never rising, within 0 to 1."""
    rest = sorted(draw(st.lists(st.floats(0.0, 1.0), min_size=3, max_size=3)), reverse=True)
    return [1.0, *rest]


@given(credit_lists(), st.permutations(range(4)))
def test_ordinal_credit_is_the_credit_for_the_distance(credits: list[float], order: list[int]) -> None:
    """The credit is the scale's own number for the distance in levels, so a near miss never
    scores below a far miss and the same level scores 1."""
    scoring = dict(urgency()["contracts"]["correspondence.urgency"]["scoring"], credit_by_steps=credits)
    contract = parse_contracts(
        urgency(scoring=scoring), load_profile(CLIENT / "profile.yaml"), digest="0" * 64
    ).get("correspondence", "urgency")
    assert contract is not None and contract.scale is not None
    names = contract.scale.names
    expected = order[0]
    for i in order:
        assert contract.scale.credit(names[expected], names[i]) == credits[abs(expected - i)]
    by_distance = [contract.scale.credit(names[0], names[i]) for i in range(4)]
    assert by_distance[0] == 1.0
    assert by_distance == sorted(by_distance, reverse=True)


@pytest.mark.parametrize(
    ("credits", "problem"),
    [
        ([1.0, 0.5, 0.0], "must hold 4 credits, one per distance 0 to 3"),
        ([0.9, 0.5, 0.2, 0.0], "must start at 1, stay within 0 to 1 and never rise"),
        ([1.0, 0.2, 0.5, 0.0], "must start at 1, stay within 0 to 1 and never rise"),
        ([1.0, 0.5, 0.0, -0.5], "must start at 1, stay within 0 to 1 and never rise"),
        ([1.0, "half", 0.0, 0.0], "must list one number per distance in levels"),
    ],
)
def test_a_bad_credit_list_is_refused(committed_profile: ClientProfile, credits: Any, problem: str) -> None:
    scoring = dict(urgency()["contracts"]["correspondence.urgency"]["scoring"], credit_by_steps=credits)
    assert problems_of(urgency(scoring=scoring), committed_profile) == [
        f"contracts.correspondence.urgency.scoring.credit_by_steps: {problem}"
    ]


def test_scoring_needs_a_known_method_a_status_and_a_calibration(committed_profile: ClientProfile) -> None:
    scoring = {
        "method": "exact",
        "credit_by_steps": [1.0, 0.5, 0.25, 0.0],
        "status": "final",
        "calibration": " ",
    }
    assert problems_of(urgency(scoring=scoring), committed_profile) == [
        "contracts.correspondence.urgency.scoring.method: must be one of ['ordinal']",
        "contracts.correspondence.urgency.scoring.status: must be one of ['provisional', 'approved']",
        "contracts.correspondence.urgency.scoring.calibration: must be non-blank text",
    ]


def test_prompt_facing_text_names_no_provider_model_or_path(committed_profile: ClientProfile) -> None:
    """What the prompts are generated from holds no provider or model name and no repository
    path; a lesson's source id points to a path, the lesson text never does."""
    texts = contract_texts(load_contracts(CONTRACTS_FILE, committed_profile))
    found = [
        (word, text)
        for text in texts
        for word in FORBIDDEN_WORDS
        if re.search(rf"\b{word}\b", text, re.IGNORECASE)
    ]
    assert found == []
    assert [t for t in texts if PATH_LIKE.search(t)] == []


def test_every_money_contract_defers_to_the_money_rule(committed_profile: ClientProfile) -> None:
    """A prompt gets one money normalisation: each money field's own text points to the shared
    rule instead of restating it in another form."""
    contracts = load_contracts(CONTRACTS_FILE, committed_profile)
    money = [c for c in contracts.contracts.values() if c.type == "money"]
    assert money
    assert [c.key for c in money if "as the money rule says" not in c.normalisation] == []


def test_the_word_check_sees_a_planted_name() -> None:
    """Positive control: the forbidden-word and path patterns match what they are for."""
    planted = "Ask " + FORBIDDEN_WORDS[2].capitalize() + " to read docs/x.md"
    assert any(re.search(rf"\b{w}\b", planted, re.IGNORECASE) for w in FORBIDDEN_WORDS)
    assert PATH_LIKE.search(planted)


# --- refusals ----------------------------------------------------------------------------------


def test_a_minimal_file_loads(committed_profile: ClientProfile) -> None:
    contracts = parse_contracts(minimal(), committed_profile, digest="0" * 64)
    assert contracts.keys() == ("correspondence.sender",)


def test_a_field_the_profile_does_not_define_is_refused(committed_profile: ClientProfile) -> None:
    raw = minimal()
    raw["contracts"]["correspondence.not_a_field"] = raw["contracts"].pop("correspondence.sender")
    assert problems_of(raw, committed_profile) == [
        "contracts.correspondence.not_a_field: the profile has no such class and field"
    ]


def test_a_type_other_than_the_profiles_is_refused(committed_profile: ClientProfile) -> None:
    assert problems_of(minimal(type="date"), committed_profile) == [
        "contracts.correspondence.sender.type: 'date' differs from the profile's 'name'"
    ]


def test_an_unknown_subclass_is_refused(committed_profile: ClientProfile) -> None:
    raw = minimal(by_subclass={"email": "The From line.", "fax": "The cover sheet."})
    assert problems_of(raw, committed_profile) == [
        "contracts.correspondence.sender.by_subclass: 'fax' is not a subclass of correspondence"
    ]


def test_a_lesson_without_a_declared_source_is_refused(committed_profile: ClientProfile) -> None:
    raw = minimal(lessons=[{"lesson": "Not the recipient.", "source": "hearsay"}])
    assert problems_of(raw, committed_profile) == [
        "contracts.correspondence.sender.lessons[0].source: 'hearsay' is not a declared source"
    ]


def test_a_contract_with_no_lesson_is_refused(committed_profile: ClientProfile) -> None:
    assert problems_of(minimal(lessons=[]), committed_profile) == [
        "contracts.correspondence.sender.lessons: must list at least one lesson"
    ]


@pytest.mark.parametrize("part", ["what", "source", "empty", "normalisation"])
def test_a_blank_or_missing_part_is_refused(committed_profile: ClientProfile, part: str) -> None:
    assert problems_of(minimal(**{part: "  "}), committed_profile) == [
        f"contracts.correspondence.sender.{part}: must be non-blank text"
    ]
    raw = minimal()
    del raw["contracts"]["correspondence.sender"][part]
    assert f"contracts.correspondence.sender: missing {part}" in problems_of(raw, committed_profile)


def test_an_unknown_key_is_refused(committed_profile: ClientProfile) -> None:
    assert problems_of(minimal(guide="extra"), committed_profile) == [
        "contracts.correspondence.sender: unknown key 'guide'"
    ]


def test_a_withheld_field_is_read_and_left_out_of_uncovered_fields(committed_profile: ClientProfile) -> None:
    """A withheld field is read with its ruling; it still has no contract (``missing_contracts``
    names it), but ``uncovered_fields`` counts it as accounted for."""
    raw = minimal()
    raw["withheld"] = {"correspondence.recipient": "Owner ruling of a date; returns through an admission."}
    loaded = parse_contracts(raw, committed_profile, digest="0" * 64)
    assert dict(loaded.withheld) == {
        "correspondence.recipient": "Owner ruling of a date; returns through an admission."
    }
    keys = {"correspondence.sender", "correspondence.recipient"}
    assert missing_contracts(loaded, keys) == ["correspondence.recipient"]
    assert uncovered_fields(loaded, keys) == []


def test_a_candidate_with_neither_a_contract_nor_a_withheld_entry_is_missing(
    committed_profile: ClientProfile,
) -> None:
    """The coverage check (``uncovered_fields``) honours only the fields the file withholds by
    name: any other field without a contract is still uncovered."""
    raw = minimal()
    raw["withheld"] = {"correspondence.recipient": "Owner ruling."}
    loaded = parse_contracts(raw, committed_profile, digest="0" * 64)
    candidates = {"correspondence.sender", "correspondence.recipient", "correspondence.urgency"}
    assert uncovered_fields(loaded, candidates) == ["correspondence.urgency"]


@pytest.mark.parametrize(
    ("withheld", "problem"),
    [
        (
            {"correspondence.sender": "Owner ruling."},
            "withheld.correspondence.sender: a withheld field has no contract; remove one of the two",
        ),
        (
            {"correspondence.no_such_field": "Owner ruling."},
            "withheld.correspondence.no_such_field: the profile has no such class and field",
        ),
        ({"correspondence": "Owner ruling."}, "withheld: key 'correspondence' must be <class>.<field>"),
        ({"correspondence.recipient": " "}, "withheld.correspondence.recipient: must be non-blank text"),
        (
            {"correspondence.recipient": "Owner ruling.\nA second line."},
            "withheld.correspondence.recipient: the reason must be one line",
        ),
        (
            {"correspondence.recipient": "Owner ruling.\rA second line."},
            "withheld.correspondence.recipient: the reason must be one line",
        ),
        (
            ["correspondence.recipient"],
            "withheld: must map <class>.<field> to the owner's ruling that withholds it",
        ),
    ],
    ids=[
        "also-contracted",
        "unknown-field",
        "not-class-dot-field",
        "blank-reason",
        "multi-line-reason",
        "carriage-return-reason",
        "not-a-mapping",
    ],
)
def test_a_bad_withheld_entry_is_refused(
    committed_profile: ClientProfile, withheld: Any, problem: str
) -> None:
    raw = minimal()
    raw["withheld"] = withheld
    assert problems_of(raw, committed_profile) == [problem]


def test_a_type_without_a_type_rule_is_refused(committed_profile: ClientProfile) -> None:
    raw = minimal()
    del raw["type_rules"]["name"]
    assert problems_of(raw, committed_profile) == [
        "contracts.correspondence.sender.type: no type_rules entry for 'name'"
    ]


def test_a_valid_scale_loads(committed_profile: ClientProfile) -> None:
    contract = parse_contracts(urgency(), committed_profile, digest="0" * 64).get("correspondence", "urgency")
    assert contract is not None and contract.scale is not None
    assert contract.scale.names == ("routine", "time-sensitive", "urgent", "critical")


@pytest.mark.parametrize("part", ["levels", "rating_method", "scoring"])
def test_a_partial_scale_is_refused(committed_profile: ClientProfile, part: str) -> None:
    raw = urgency()
    del raw["contracts"]["correspondence.urgency"][part]
    assert f"contracts.correspondence.urgency: a scale needs {part} as well" in problems_of(
        raw, committed_profile
    )


def test_a_scale_that_is_not_the_vocabulary_is_refused(committed_profile: ClientProfile) -> None:
    raw = urgency(scale=["routine", "urgent", "critical", "panic"])
    raw["contracts"]["correspondence.urgency"]["levels"] = {
        n: {"definition": "d", "flags": ["f"]} for n in ["routine", "urgent", "critical", "panic"]
    }
    problems = problems_of(raw, committed_profile)
    assert problems == [
        "contracts.correspondence.urgency.scale: must be exactly the field's vocabulary in its order "
        "['routine', 'time-sensitive', 'urgent', 'critical']"
    ]


def test_levels_that_do_not_match_the_scale_are_refused(committed_profile: ClientProfile) -> None:
    raw = urgency()
    levels = raw["contracts"]["correspondence.urgency"]["levels"]
    del levels["critical"]
    assert problems_of(raw, committed_profile) == [
        "contracts.correspondence.urgency.levels: must define exactly the scale's levels"
    ]


def test_a_level_without_flags_and_an_unknown_scoring_are_both_listed(
    committed_profile: ClientProfile,
) -> None:
    raw = urgency(scoring="exact")
    raw["contracts"]["correspondence.urgency"]["levels"]["urgent"]["flags"] = []
    assert problems_of(raw, committed_profile) == [
        "contracts.correspondence.urgency.levels.urgent.flags: must list at least one non-blank flag",
        "contracts.correspondence.urgency.scoring: must map method, credit_by_steps, status and calibration",
    ]


def test_the_top_level_is_checked(committed_profile: ClientProfile) -> None:
    raw = minimal()
    raw["schema"] = "mailroom-labels/field-contracts/v0"
    raw["status"] = "final"
    raw["sources"]["guide"]["commit"] = "abc"
    raw["notes"] = "x"
    assert problems_of(raw, committed_profile) == [
        "top level: unknown key 'notes'",
        "schema: must be mailroom-labels/field-contracts/v1",
        "status: must be one of ['provisional', 'approved']",
        "sources.guide.commit: must be a 40-character commit or absent",
    ]


def test_a_duplicate_key_or_unreadable_file_is_a_config_error(
    tmp_path: Path, committed_profile: ClientProfile
) -> None:
    path = tmp_path / "contracts.yaml"
    text = yaml.safe_dump(minimal(), sort_keys=False)
    path.write_text(text + "status: approved\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="contracts.yaml"):
        load_contracts(path, committed_profile)
    path.write_bytes(b"\xff\xfe")
    with pytest.raises(ConfigError, match="cannot read"):
        load_contracts(path, committed_profile)


def test_an_edit_to_the_committed_file_changes_its_hash(
    tmp_path: Path, committed_profile: ClientProfile
) -> None:
    raw = copy.deepcopy(committed_raw())
    raw["contracts"]["correspondence.sender"]["what"] += " Edited."
    path = tmp_path / "contracts.yaml"
    path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    edited = load_contracts(path, committed_profile)
    assert edited.sha256 != load_contracts(CONTRACTS_FILE, committed_profile).sha256


# --- review findings: every refusal has a test ------------------------------------------------


def test_a_level_whose_body_is_not_a_mapping_is_refused(committed_profile: ClientProfile) -> None:
    """A level left empty in YAML (null) must not drop out of the scale and shift the distances."""
    raw = urgency()
    raw["contracts"]["correspondence.urgency"]["levels"]["urgent"] = None
    assert problems_of(raw, committed_profile) == [
        "contracts.correspondence.urgency.levels.urgent: must map definition and flags"
    ]


def test_a_scale_in_another_order_is_refused(committed_profile: ClientProfile) -> None:
    raw = urgency(scale=["critical", "urgent", "time-sensitive", "routine"])
    assert problems_of(raw, committed_profile) == [
        "contracts.correspondence.urgency.scale: must be exactly the field's vocabulary in its order "
        "['routine', 'time-sensitive', 'urgent', 'critical']"
    ]


def test_a_scale_on_a_field_without_a_vocabulary_is_refused(committed_profile: ClientProfile) -> None:
    body = dict(urgency()["contracts"]["correspondence.urgency"], type="name")
    raw = minimal()
    raw["contracts"] = {"correspondence.sender": body}
    assert problems_of(raw, committed_profile) == [
        "contracts.correspondence.sender.scale: only a field with a closed vocabulary can have a scale"
    ]


@pytest.mark.parametrize(
    ("source", "shown"),
    [
        (["guide"], "<list>"),
        ({"guide": 1}, "<dict>"),
        (None, "<NoneType>"),
        (3, "<int>"),
        (10**5000, "<int>"),
    ],
    ids=["list", "dict", "none", "int", "huge-int"],
)
def test_a_lesson_source_that_is_not_a_name_is_refused(
    committed_profile: ClientProfile, source: Any, shown: str
) -> None:
    raw = minimal(lessons=[{"lesson": "Not the recipient.", "source": source}])
    assert problems_of(raw, committed_profile) == [
        f"contracts.correspondence.sender.lessons[0].source: {shown} is not a declared source"
    ]


def test_a_huge_integer_anywhere_is_reported_not_raised(committed_profile: ClientProfile) -> None:
    """A huge integer cannot be printed (Python refuses its repr), so the message names its type."""
    raw = minimal(type=10**5000)
    raw["contracts"]["correspondence.sender"][10**5000] = "x"
    assert problems_of(raw, committed_profile) == [
        "contracts.correspondence.sender: unknown key <int>",
        "contracts.correspondence.sender.type: <int> differs from the profile's 'name'",
    ]


def test_a_huge_integer_contract_key_is_reported_not_raised(committed_profile: ClientProfile) -> None:
    raw = minimal()
    raw["contracts"][10**5000] = raw["contracts"]["correspondence.sender"]
    assert problems_of(raw, committed_profile) == ["contracts: key <int> must be <class>.<field>"]


@pytest.mark.parametrize("part", ["method", "status"])
def test_a_huge_integer_scoring_method_or_status_is_reported_not_raised(
    committed_profile: ClientProfile, part: str
) -> None:
    scoring = dict(urgency()["contracts"]["correspondence.urgency"]["scoring"], **{part: 10**5000})
    expected = {
        "method": "must be one of ['ordinal']",
        "status": "must be one of ['provisional', 'approved']",
    }
    assert problems_of(urgency(scoring=scoring), committed_profile) == [
        f"contracts.correspondence.urgency.scoring.{part}: {expected[part]}"
    ]


def test_a_yaml_file_with_a_huge_integer_is_a_config_error(
    tmp_path: Path, committed_profile: ClientProfile
) -> None:
    path = tmp_path / "contracts.yaml"
    path.write_text(
        yaml.safe_dump(minimal(), sort_keys=False) + "extra: " + "9" * 5000 + "\n", encoding="utf-8"
    )
    with pytest.raises(ConfigError, match="cannot read: ValueError"):
        load_contracts(path, committed_profile)


def test_names_that_are_not_text_are_refused(committed_profile: ClientProfile) -> None:
    raw = urgency()
    raw["sources"][7] = dict(raw["sources"]["guide"])
    raw["type_rules"][8] = "Digits only."
    levels = raw["contracts"]["correspondence.urgency"]["levels"]
    levels[9] = levels["urgent"]
    problems = problems_of(raw, committed_profile)
    assert "sources: id <int> must be text" in problems
    assert "type_rules: type <int> must be text" in problems
    assert "contracts.correspondence.urgency.levels: every level name must be text" in problems


@pytest.mark.parametrize("credit", [10**400, 2, True])
def test_a_credit_that_is_not_a_number_within_range_is_refused(
    committed_profile: ClientProfile, credit: Any
) -> None:
    scoring = dict(
        urgency()["contracts"]["correspondence.urgency"]["scoring"], credit_by_steps=[1.0, credit, 0.0, 0.0]
    )
    assert problems_of(urgency(scoring=scoring), committed_profile) == [
        "contracts.correspondence.urgency.scoring.credit_by_steps: "
        "must list one number per distance in levels"
    ]


def _set(raw: dict[str, Any], path: tuple[Any, ...], value: Any) -> dict[str, Any]:
    node: Any = raw
    for part in path[:-1]:
        node = node[part]
    node[path[-1]] = value
    return raw


U = ("contracts", "correspondence.urgency")


@pytest.mark.parametrize(
    ("path", "value", "problem"),
    [
        (
            (*U, "levels", "urgent", "colour"),
            "red",
            "contracts.correspondence.urgency.levels.urgent: unknown key 'colour'",
        ),
        ((*U, "scoring", "weights"), [1], "contracts.correspondence.urgency.scoring: unknown key 'weights'"),
        ((*U, "lessons", 0, "why"), "x", "contracts.correspondence.urgency.lessons[0]: unknown key 'why'"),
        (("sources", "guide", "url"), "x", "sources.guide: unknown key 'url'"),
        (("sources", "guide", "repository"), " ", "sources.guide.repository: must be non-blank text"),
        (("sources", "guide", "path"), None, "sources.guide.path: must be non-blank text"),
        (("sources", "guide", "note"), {"a": 1}, "sources.guide.note: must be non-blank text"),
        (
            ("sources", "guide", "commit"),
            "g" * 40,
            "sources.guide.commit: must be a 40-character commit or absent",
        ),
        (
            ("sources", "guide", "commit"),
            None,
            "sources.guide.commit: must be a 40-character commit or absent",
        ),
        (("design",), "", "design: must be non-blank text"),
        (("version",), None, "version: must be non-blank text"),
        (
            (*U, "open_questions"),
            ["Fine.", " "],
            "contracts.correspondence.urgency.open_questions[1]: must be non-blank text",
        ),
        (
            (*U, "by_subclass"),
            {"email": ""},
            "contracts.correspondence.urgency.by_subclass.email: must be non-blank text",
        ),
        (
            (*U, "what"),
            "bad \ud800 text",
            "contracts.correspondence.urgency.what: must be valid Unicode text",
        ),
        (
            (*U, "levels", "urgent", "flags"),
            ["fine", "bad \ud800 flag"],
            "contracts.correspondence.urgency.levels.urgent.flags[1]: must be valid Unicode text",
        ),
        (
            (*U, "levels", "urgent", "flags"),
            ["fine", 4],
            "contracts.correspondence.urgency.levels.urgent.flags[1]: must be non-blank text",
        ),
    ],
)
def test_each_nested_part_is_checked(
    committed_profile: ClientProfile, path: tuple[Any, ...], value: Any, problem: str
) -> None:
    assert problems_of(_set(urgency(), path, value), committed_profile) == [problem]


def test_duplicate_scale_names_and_empty_sources_are_refused(committed_profile: ClientProfile) -> None:
    raw = urgency(scale=["routine", "urgent", "urgent", "critical"])
    assert (
        "contracts.correspondence.urgency.scale: must list at least two distinct level names, lowest first"
        in problems_of(raw, committed_profile)
    )
    raw = minimal()
    raw["sources"] = {}
    assert problems_of(raw, committed_profile) == [
        "sources: must map a source id to its repository, commit and path",
        "contracts.correspondence.sender.lessons[0].source: 'guide' is not a declared source",
    ]


def test_a_prediction_off_the_scale_earns_nothing(committed_profile: ClientProfile) -> None:
    contract = parse_contracts(urgency(), committed_profile, digest="0" * 64).get("correspondence", "urgency")
    assert contract is not None and contract.scale is not None
    assert contract.scale.credit("routine", "panic") == 0.0
    with pytest.raises(ValueError, match="not on the scale"):
        contract.scale.credit("panic", "routine")


def test_the_loaded_mappings_are_read_only(committed_profile: ClientProfile) -> None:
    contracts = load_contracts(CONTRACTS_FILE, committed_profile)
    date_of_loss = contracts.contracts["insurance_claim.date_of_loss"]
    for mapping in (
        contracts.contracts,
        contracts.sources,
        contracts.sources["guide"],
        contracts.type_rules,
        contracts.withheld,
        date_of_loss.by_subclass,
    ):
        with pytest.raises(TypeError):
            mapping["x"] = "y"  # type: ignore[index]


#: Legal anchor phrases the contracts name on purpose as places to look; they are generic
#: drafting formulas, not text that identifies a document.
ANCHORS = (
    "made and entered into as of",
    "a corporation, organized under the laws of",
    "the undersigned hereby constitutes and appoints",
)


def contract_texts(contracts: Any) -> list[str]:
    """Everything the prompts are built from."""
    texts = list(contracts.type_rules.values())
    for c in contracts.contracts.values():
        texts += [c.what, c.source, c.empty, c.normalisation, *c.by_subclass.values(), *c.open_questions]
        texts += [lesson.text for lesson in c.lessons]
        if c.scale:
            texts += [c.scale.rating_method, c.scale.scoring.calibration]
            texts += [part for level in c.scale.levels for part in (level.definition, *level.flags)]
    return texts


#: A word for the copy check: letters, digits and the marks inside amounts; other punctuation
#: separates words, so "Inc., a" and "Inc. a" compare equal.
WORD = re.compile(r"[a-z0-9$%]+(?:[.,'][a-z0-9$%]+)*")


def _runs(text: str, n: int = 6) -> set[str]:
    words = WORD.findall(text.lower())
    return {" ".join(words[i : i + n]) for i in range(len(words) - n + 1)}


def copied_runs(texts: list[str], spans: list[str]) -> set[str]:
    """The six-word runs of `texts` that also occur in a span, less those inside a named anchor."""
    corpus: set[str] = set()
    for span in spans:
        corpus |= _runs(span)
    anchored = set().union(*(_runs(a, n) for a in ANCHORS for n in range(1, 7)))
    found: set[str] = set()
    for text in texts:
        found |= {run for run in _runs(text) & corpus if run not in anchored}
    return found


def near_gold_spans() -> list[str]:
    spans = []
    for path in sorted((ROOT / "labels/near-gold-2026-11-30-r4").glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            for label in json.loads(line)["labels"].values():
                spans += [e["text"] for e in label.get("evidence") or []]
    return spans


def test_the_copy_check_finds_a_punctuated_copy() -> None:
    """Positive control: the check finds a planted copy across case, spacing and punctuation."""
    spans = ["The Buyer shall pay, within ten (10) business days, the Fee."]
    planted = ["Watch for: the buyer shall pay within ten 10 business days."]
    assert copied_runs(planted, spans) == {
        "the buyer shall pay within ten",
        "buyer shall pay within ten 10",
        "shall pay within ten 10 business",
        "pay within ten 10 business days",
    }
    assert copied_runs(["made and entered into as of the date"], ["made and entered into as of"]) == set()


def test_no_contract_text_copies_a_document(committed_profile: ClientProfile) -> None:
    """No run of six words in what the prompts are built from appears verbatim in a near-gold
    evidence span (document text), apart from the named legal anchors."""
    spans = near_gold_spans()
    assert len(spans) > 10000
    assert copied_runs(contract_texts(load_contracts(CONTRACTS_FILE, committed_profile)), spans) == set()
