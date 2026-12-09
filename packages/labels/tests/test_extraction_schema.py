"""Extraction schema lineages (gold gate plan, step G2): the derivation is deterministic and
byte-identical; a core change without re-derived subclass files fails the check; an exclude or add
without evidence or a contract fails; a second add fails under the cap; planted evidence just under
and just over the exclude share gives exclude and keep; a subclass with no lineage file gets the
class core with a warning (review focus 1); the log's chain verifies and an edited, dropped or
reordered line fails; a refreshed report re-derives to a logged next version, never an edit; the
committed lineages are current."""

from __future__ import annotations

import copy
import shutil
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
import yaml
from hypothesis import given
from hypothesis import strategies as st

from labels_testkit import profile as synthetic_profile
from mailroom_labels.errors import ConfigError
from mailroom_labels.evidence_rules import load_evidence_rules
from mailroom_labels.extraction_schema import (
    LOG_NAME,
    NO_LINEAGE_WARNING,
    DerivationInputs,
    _exclude_entry,
    check_lineages,
    load_contract_keys,
    load_lineages,
    parse_derivation_rules,
    parse_selection,
    plan_lineages,
    read_log,
    schema_hash,
    slug,
    write_lineages,
)

ROOT = Path(__file__).resolve().parents[3]
CLIENT = ROOT / "config/clients/mailroom-dataset"
SCHEMA_DIR = CLIENT / "extraction-schema"
SCRIPT = ROOT / "packages/labels/scripts/derive_schemas.py"
RULES = load_evidence_rules(SCHEMA_DIR / "evidence-rules.yaml")
SETS = ["calibration", "dev", "heldout"]
TIER_NAMES = ["gold", "ground_truth", "silver"]

DERIVATION_RAW: dict[str, Any] = {
    "schema": "mailroom-labels/schema-derivation/v1",
    "version": "test",
    "status": "provisional",
    "source": "test",
    "threshold_method": "test",
    "subclass_exclude_valued_share": 0.10,
    "subclass_min_docs": 10,
    "subclass_max_adds": 1,
    "provisional_rules": ["unconfirmed_by_truth"],
    "family_ruling_rules": ["too_little_truth", "unconfirmed_by_truth"],
    "family_min_share_gap": 0.15,
    "family_min_lift": 1.5,
    "family_member_min_share": 0.30,
    "family_member_quorum": 0.5,
    "family_member_min_docs": 3,
    "family_max_adds": 3,
    "heldout_set": "heldout",
    "heldout_min_labelled": 1,
    "calibration": {
        "resamples": 20,
        "min_stability": 0.80,
        "seed": 7,
        "grid": {
            "family_min_share_gap": [0.15],
            "family_min_lift": [1.5],
            "family_member_min_share": [0.30],
            "family_member_quorum": [0.5],
            "family_member_min_docs": [3],
            "family_max_adds": [3],
            "subclass_max_adds": [1],
        },
    },
}


def derivation_rules(**over: Any) -> Any:
    raw = copy.deepcopy({**DERIVATION_RAW, **over})
    for key, value in over.items():  # an overridden policy value is the grid's only value
        if key in raw["calibration"]["grid"]:
            raw["calibration"]["grid"][key] = [value]
    return parse_derivation_rules(raw, name="derivation-rules.yaml", digest="d" * 64)


def tiers(silver: int, gt: int = 0, gold: int = 0) -> dict[str, int]:
    return {"gold": gold, "ground_truth": gt, "silver": silver}


def sub_row(
    valued: int,
    labelled: int,
    *,
    documents: int = 60,
    gt: int = 0,
    dominant: float = 0.2,
    heldout: tuple[int, int] = (0, 0),
) -> dict[str, Any]:
    """One subclass row of a field evidence report: ``gt`` of the values ground truth and the
    rest silver; ``heldout`` is (documents, valued) in the held-out set (ground truth first),
    every other document and value in dev."""
    h_docs, h_valued = heldout
    by_tier = tiers(valued - gt, gt)
    h_gt = min(h_valued, gt)
    h_tier = tiers(h_valued - h_gt, h_gt)
    dev_tier = {t: by_tier[t] - h_tier[t] for t in TIER_NAMES}
    return {
        "documents": documents,
        "documents_by_set": {"calibration": 0, "dev": documents - h_docs, "heldout": h_docs},
        "labelled": labelled,
        "valued": valued,
        "valued_by_tier": by_tier,
        "valued_by_set": {"calibration": 0, "dev": valued - h_valued, "heldout": h_valued},
        "valued_by_set_by_tier": {"calibration": tiers(0), "dev": dev_tier, "heldout": h_tier},
        "dominant_share": dominant,
    }


def field_row(
    ftype: str,
    failing: list[str],
    subs: dict[str, dict[str, Any]],
    *,
    scope: str = "class",
    offered_by: list[str] | None = None,
) -> dict[str, Any]:
    valued = sum(s["valued"] for s in subs.values())
    labelled = sum(s["labelled"] for s in subs.values())
    by_tier = {t: sum(s["valued_by_tier"][t] for s in subs.values()) for t in TIER_NAMES}
    return {
        "type": ftype,
        "scoring_type": ftype,
        "scope": scope,
        "offered_by": offered_by,
        "labelled": labelled,
        "valued": valued,
        "valued_by_tier": by_tier,
        "valued_by_set": {"calibration": 0, "dev": valued, "heldout": 0},
        "evidence": {"verdict": "fail" if failing else "pass", "failing": failing},
        "by_subclass": subs,
    }


def letter_fields() -> dict[str, Any]:
    """Class ``letter`` (subclasses email and memo): sender passes; recipient fails only
    unconfirmed_by_truth (silver only); sent_on is valued on 0 of 12 memos; amount fails
    too_little_truth; action_items is free text."""
    return {
        "sender": field_row("name", [], {"email": sub_row(40, 40, gt=40), "memo": sub_row(30, 30, gt=30)}),
        "recipient": field_row(
            "name", ["unconfirmed_by_truth"], {"email": sub_row(40, 40), "memo": sub_row(30, 30)}
        ),
        "sent_on": field_row(
            "date", ["unconfirmed_by_truth"], {"email": sub_row(40, 40), "memo": sub_row(0, 12)}
        ),
        "amount": field_row(
            "money",
            ["too_little_truth", "unconfirmed_by_truth"],
            {"email": sub_row(3, 20), "memo": sub_row(1, 20)},
        ),
        "action_items": field_row(
            "entity_list:free_text",
            ["free_text", "unconfirmed_by_truth"],
            {"email": sub_row(30, 40), "memo": sub_row(30, 40)},
        ),
    }


def filing_fields() -> dict[str, Any]:
    """Class ``filing`` (annual, amendment): entity passes; signers is offered by amendment only
    and passes there on ground truth."""
    return {
        "entity": field_row(
            "name", [], {"annual": sub_row(50, 50, gt=50), "amendment": sub_row(50, 50, gt=50)}
        ),
        "filing_id": field_row(
            "id", ["unconfirmed_by_truth"], {"annual": sub_row(40, 40), "amendment": sub_row(40, 40)}
        ),
        "kind": field_row(
            "label", [], {"annual": sub_row(40, 40, gt=40), "amendment": sub_row(40, 40, gt=40)}
        ),
        "signers": field_row(
            "entity_list:name",
            [],
            {"amendment": sub_row(40, 40, gt=40, heldout=(20, 20))},
            scope="subclass",
            offered_by=["amendment"],
        ),
    }


def report(**over: Any) -> dict[str, Any]:
    out: dict[str, Any] = {
        "counted_tiers": TIER_NAMES,
        "pooled_exclude_sets": sorted(RULES.pooled_exclude_sets),
        "sets": SETS,
        "evidence_rules": {"sha256": RULES.sha256, "contracts": {"name": "contracts.yaml", "sha256": None}},
        "classes": {"letter": {"fields": letter_fields()}, "filing": {"fields": filing_fields()}},
    }
    out.update(over)
    return out


#: A family needs two members, so selections with families run on a profile where each class
#: has a twin subclass whose report rows copy its sibling's: filing restated (of amendment),
#: letter note (of memo).
TWINS = {"filing": ("amendment", "restated"), "letter": ("memo", "note")}


def twin_profile() -> Any:
    prof = synthetic_profile()
    classes = dict(prof.classes)
    for cls, (_, twin) in TWINS.items():
        classes[cls] = classes[cls].model_copy(update={"subclasses": (*classes[cls].subclasses, twin)})
    return prof.model_copy(update={"classes": classes})


def with_twins(rep: dict[str, Any], selection: dict[str, Any]) -> dict[str, Any]:
    """The report with each twin that is a family member given its sibling's rows where a test
    set none, the field totals counting them; a twin outside every family stays unvalued, so it
    never shifts a family's outside share."""
    rep = copy.deepcopy(rep)
    for cls, (sib, twin) in TWINS.items():
        families = selection["classes"].get(cls, {}).get("families") or {}
        if not any(twin in f.get("members", []) for f in families.values()):
            continue
        for row in rep["classes"].get(cls, {}).get("fields", {}).values():
            if sib in row["by_subclass"] and twin not in row["by_subclass"]:
                copied = copy.deepcopy(row["by_subclass"][sib])
                row["by_subclass"][twin] = copied
                row["labelled"] += copied["labelled"]
                row["valued"] += copied["valued"]
                for t, v in copied["valued_by_tier"].items():
                    row["valued_by_tier"][t] = row["valued_by_tier"].get(t, 0) + v
                for k, v in copied["valued_by_set"].items():
                    row["valued_by_set"][k] = row["valued_by_set"].get(k, 0) + v
            offered = row.get("offered_by")
            if isinstance(offered, list) and sib in offered and twin not in offered:
                offered.append(twin)
    return rep


SELECTION_RAW: dict[str, Any] = {
    "schema": "mailroom-labels/schema-selection/v1",
    "version": "test",
    "classes": {
        "letter": {
            "core": [
                {"field": "sender", "reason": "who wrote it"},
                {"field": "recipient", "reason": "who it is for"},
                {"field": "sent_on", "reason": "when"},
                {"field": "amount", "reason": "how much"},
            ],
            "subclasses": {"email": {"candidates": [{"field": "action_items", "reason": "a list"}]}},
        },
        "filing": {
            "core": [{"field": "entity", "reason": "the entity"}],
            "subclasses": {"amendment": {"candidates": [{"field": "signers", "reason": "who signed"}]}},
        },
    },
}


def inputs(
    *,
    selection: dict[str, Any] | None = None,
    rep: dict[str, Any] | None = None,
    contracts: frozenset[str] = frozenset(),
    contracts_sha: str | None = None,
    evidence_rules: Any = None,
    **rules_over: Any,
) -> DerivationInputs:
    has_families = any("families" in c for c in (selection or SELECTION_RAW)["classes"].values())
    prof = twin_profile() if has_families else synthetic_profile()
    sel = parse_selection(
        copy.deepcopy(selection or SELECTION_RAW), name="schema-selection.yaml", digest="s" * 64, profile=prof
    )
    rep = rep or report()
    if has_families:
        rep = with_twins(rep, selection or SELECTION_RAW)
    if contracts_sha is not None:
        rep["evidence_rules"]["contracts"]["sha256"] = contracts_sha
    return DerivationInputs(
        report=rep,
        report_ref={"name": "field-evidence-test.json", "sha256": "r" * 64},
        evidence_rules=RULES if evidence_rules is None else evidence_rules,
        contracts=contracts,
        contracts_ref={"name": "contracts.yaml", "sha256": contracts_sha},
        derivation_rules=derivation_rules(**rules_over),
        selection=sel,
        profile=prof,
    )


def derive_into(directory: Path, inp: DerivationInputs | None = None, date: str = "2026-12-04") -> None:
    directory.mkdir(parents=True, exist_ok=True)
    write_lineages(plan_lineages(inp or inputs(), directory), directory, date=date)


def tree(directory: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(directory)): p.read_bytes() for p in sorted(directory.rglob("*")) if p.is_file()
    }


SIGNED = {"rationale": "Only amendments are signed by the filer.", "signed_off": "2026-12-04"}


def with_add(
    field: str, sub: str = "amendment", cls: str = "filing", *extra: str, signed: bool = True
) -> dict[str, Any]:
    sel = copy.deepcopy(SELECTION_RAW)
    sel["classes"][cls]["subclasses"][sub] = {
        "add": [{"field": f, "reason": "r", **(SIGNED if signed else {})} for f in (field, *extra)]
    }
    return sel


def proposed(directory: Path, cls: str, sub: str) -> dict[str, list[str]]:
    raw = yaml.safe_load((directory / f"{cls}/{slug(sub)}.v1.yaml").read_text())
    return {c["field"]: c["blocked_by"] for c in raw["candidates"] if c.get("status") == "proposed"}


# --- determinism and the committed lineages -------------------------------------------------


def test_derivation_is_byte_identical_across_runs(tmp_path: Path) -> None:
    derive_into(tmp_path / "a")
    derive_into(tmp_path / "b")
    a, b = tree(tmp_path / "a"), tree(tmp_path / "b")
    assert a == b
    # every subclass of the profile has a file, with neither list too
    assert {"letter/core.v1.yaml", "letter/email.v1.yaml", "letter/memo.v1.yaml", LOG_NAME} <= set(a)
    assert check_lineages(plan_lineages(inputs(), tmp_path / "a"), tmp_path / "a") == []
    # a second run writes nothing
    assert write_lineages(plan_lineages(inputs(), tmp_path / "a"), tmp_path / "a", date="2026-12-05") == []
    assert tree(tmp_path / "a") == a


def test_committed_lineages_are_current(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("derive_schemas_script", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.chdir(ROOT)
    assert module.main(["--check"]) == 0, capsys.readouterr().out
    lineages = load_lineages(SCHEMA_DIR)
    # the design's two worked examples (gold gate design, section 1)
    assert (
        "per_share_cash_amount" not in lineages.effective_schema("merger_agreement", "all_stock").field_names
    )
    assert (
        "effective_date" not in lineages.effective_schema("corporate_record", "subsidiary_list").field_names
    )
    assert "per_share_cash_amount" in lineages.effective_schema("merger_agreement", "all_cash").field_names


def test_a_released_report_with_the_scoring_file_hash_still_passes_the_input_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reports dated before the owner ruling of 2026-12-09 carry the scoring profile's whole-file
    sha256 (``scoring_profile``), not the hash of its field types (``scoring_fields``), and are
    never rewritten: a report in that old header shape still passes the derivation's input check,
    and the lineages still derive from it. The old shape is built in memory from the current
    committed report, so a later config edit cannot turn this red for an unrelated reason."""
    import importlib.util

    from mailroom_labels.extraction_schema import check_inputs_agree

    spec = importlib.util.spec_from_file_location("derive_schemas_released", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.chdir(ROOT)
    current = module.load_inputs(module.parser().parse_args(["--check"]))
    old_shape = copy.deepcopy(dict(current.report))
    scoring = old_shape.pop("scoring_fields")
    old_shape["scoring_profile"] = {"name": scoring["name"], "sha256": "0" * 64}
    released = replace(current, report=old_shape)
    check_inputs_agree(released)
    assert plan_lineages(released, SCHEMA_DIR)


# --- provisional, confirmed and dropped core fields ------------------------------------------


def test_core_fields_are_confirmed_provisional_or_dropped(tmp_path: Path) -> None:
    derive_into(tmp_path)
    core = yaml.safe_load((tmp_path / "letter/core.v1.yaml").read_text())
    assert [(f["name"], f["status"]) for f in core["fields"]] == [
        ("sender", "confirmed"),
        ("recipient", "provisional"),
        ("sent_on", "provisional"),
    ]
    assert [(d["field"], d["evidence"]["failing"]) for d in core["dropped"]] == [
        ("amount", ["too_little_truth", "unconfirmed_by_truth"])
    ]
    assert core["hash"] == schema_hash([("sender", "name"), ("recipient", "name"), ("sent_on", "date")])


def test_no_provisional_rules_drops_every_failing_field(tmp_path: Path) -> None:
    derive_into(tmp_path, inputs(provisional_rules=[]))
    core = yaml.safe_load((tmp_path / "letter/core.v1.yaml").read_text())
    assert [f["name"] for f in core["fields"]] == ["sender"]
    assert [d["field"] for d in core["dropped"]] == ["recipient", "sent_on", "amount"]


def test_a_class_with_no_passing_field_has_an_empty_core(tmp_path: Path) -> None:
    sel = copy.deepcopy(SELECTION_RAW)
    sel["classes"]["letter"]["core"] = [{"field": "amount", "reason": "r"}]
    derive_into(tmp_path, inputs(selection=sel))
    core = yaml.safe_load((tmp_path / "letter/core.v1.yaml").read_text())
    assert core["fields"] == [] and "no_core" in core
    assert load_lineages(tmp_path).effective_schema("letter", "email").fields == ()


# --- excludes: the share rule at its boundary -----------------------------------------------


@pytest.mark.parametrize(
    ("valued", "labelled", "excluded"),
    [
        (0, 10, True),  # 0 of 10: under the share, at the minimum documents
        (9, 100, True),  # 0.09: just under 0.10
        (10, 100, False),  # 0.10: at the share, kept
        (11, 100, False),  # just over
        (0, 9, False),  # under the minimum documents: never excluded
        (1, 11, True),  # 0.0909
    ],
)
def test_exclude_share_boundary(valued: int, labelled: int, excluded: bool) -> None:
    entry = _exclude_entry("f", sub_row(valued, labelled), derivation_rules())
    assert (entry is not None) == excluded
    if entry is not None:
        assert entry["evidence"]["labelled"] == labelled and entry["evidence"]["valued"] == valued


@given(
    valued=st.integers(0, 60),
    extra=st.integers(0, 60),
    share=st.sampled_from([0.05, 0.1, 0.25]),
    min_docs=st.integers(1, 30),
)
def test_exclude_property(valued: int, extra: int, share: float, min_docs: int) -> None:
    labelled = valued + extra
    rules = derivation_rules(subclass_exclude_valued_share=share, subclass_min_docs=min_docs)
    entry = _exclude_entry("f", sub_row(valued, labelled), rules)
    want = labelled >= min_docs and labelled > 0 and Fraction(valued, labelled) < Fraction(str(share))
    assert (entry is not None) == want


def test_planted_excludes_reach_the_effective_schema(tmp_path: Path) -> None:
    derive_into(tmp_path)
    memo = yaml.safe_load((tmp_path / "letter/memo.v1.yaml").read_text())
    assert [e["field"] for e in memo["exclude"]] == ["sent_on"]
    lineages = load_lineages(tmp_path)
    assert lineages.effective_schema("letter", "memo").field_names == ("sender", "recipient")
    assert lineages.effective_schema("letter", "email").field_names == ("sender", "recipient", "sent_on")


# --- adds: evidence, contract and the cap ---------------------------------------------------


def test_an_add_with_evidence_and_a_contract_enters_after_the_core(tmp_path: Path) -> None:
    derive_into(tmp_path, inputs(selection=with_add("signers"), contracts=frozenset({"filing.signers"})))
    eff = load_lineages(tmp_path).effective_schema("filing", "amendment")
    assert [(f.name, f.origin, f.status) for f in eff.fields] == [
        ("entity", "core", "confirmed"),
        ("signers", "add", "confirmed"),
    ]
    assert load_lineages(tmp_path).effective_schema("filing", "annual").field_names == ("entity",)
    add = yaml.safe_load((tmp_path / "filing/amendment.v1.yaml").read_text())["add"][0]
    assert add["signed_off"] == "2026-12-04" and add["stability"] >= 0.8


def test_an_add_without_a_contract_is_proposed(tmp_path: Path) -> None:
    derive_into(tmp_path, inputs(selection=with_add("signers")))
    assert proposed(tmp_path, "filing", "amendment") == {"signers": ["no_contract"]}
    assert load_lineages(tmp_path).effective_schema("filing", "amendment").field_names == ("entity",)


def test_an_add_without_a_signed_off_rationale_is_proposed(tmp_path: Path) -> None:
    derive_into(
        tmp_path, inputs(selection=with_add("signers", signed=False), contracts=frozenset({"filing.signers"}))
    )
    assert proposed(tmp_path, "filing", "amendment") == {"signers": ["no_rationale", "not_signed_off"]}


def test_an_add_without_evidence_is_proposed(tmp_path: Path) -> None:
    sel = copy.deepcopy(SELECTION_RAW)
    sel["classes"]["letter"]["subclasses"]["email"] = {
        "add": [{"field": "action_items", "reason": "r", **SIGNED}]
    }
    derive_into(tmp_path, inputs(selection=sel, contracts=frozenset({"letter.action_items"})))
    blocked = proposed(tmp_path, "letter", "email")["action_items"]
    assert {"free_text", "unconfirmed_by_truth", "unstable"} <= set(blocked)


def test_an_add_not_offered_by_the_subclass_is_proposed(tmp_path: Path) -> None:
    derive_into(
        tmp_path, inputs(selection=with_add("signers", "annual"), contracts=frozenset({"filing.signers"}))
    )
    assert proposed(tmp_path, "filing", "annual") == {"signers": ["not_offered", "unstable"]}


def test_an_add_that_does_not_replicate_on_the_heldout_set_is_proposed(tmp_path: Path) -> None:
    rep = report()
    # labelled held-out documents, none valued: the share does not replicate there
    rep["classes"]["filing"]["fields"]["signers"]["by_subclass"]["amendment"] = sub_row(
        40, 40, gt=40, heldout=(20, 0)
    )
    derive_into(
        tmp_path, inputs(rep=rep, selection=with_add("signers"), contracts=frozenset({"filing.signers"}))
    )
    assert proposed(tmp_path, "filing", "amendment") == {
        "signers": ["heldout_share_gap", "heldout_lift", "unstable"]
    }


def test_an_add_with_no_heldout_documents_has_nothing_to_replicate_on(tmp_path: Path) -> None:
    rep = report()
    rep["classes"]["filing"]["fields"]["signers"]["by_subclass"]["amendment"] = sub_row(40, 40, gt=40)
    derive_into(
        tmp_path, inputs(rep=rep, selection=with_add("signers"), contracts=frozenset({"filing.signers"}))
    )
    assert proposed(tmp_path, "filing", "amendment") == {"signers": ["heldout_too_few", "unstable"]}


def test_a_second_add_is_refused_under_the_cap(tmp_path: Path) -> None:
    sel = with_add("signers", "amendment", "filing", "kind")
    both = frozenset({"filing.signers", "filing.kind"})
    with pytest.raises(ConfigError, match="over subclass_max_adds 1"):
        plan_lineages(inputs(selection=sel, contracts=both), tmp_path)
    # the cap is policy: raised, signers enters; kind is valued alike in every subclass, so it
    # does not set amendments apart on the held-out set and stays proposed
    derive_into(tmp_path, inputs(selection=sel, contracts=both, subclass_max_adds=2))
    eff = load_lineages(tmp_path).effective_schema("filing", "amendment")
    assert eff.field_names == ("entity", "signers")
    assert set(proposed(tmp_path, "filing", "amendment")) == {"kind"}


def test_an_add_failing_only_confirmation_is_proposed(tmp_path: Path) -> None:
    # the provisional route is for core fields only: a silver-only add never enters
    derive_into(tmp_path, inputs(selection=with_add("filing_id"), contracts=frozenset({"filing.filing_id"})))
    assert "unconfirmed_by_truth" in proposed(tmp_path, "filing", "amendment")["filing_id"]


def test_candidates_are_recorded_with_what_blocks_them(tmp_path: Path) -> None:
    derive_into(tmp_path)
    email = yaml.safe_load((tmp_path / "letter/email.v1.yaml").read_text())
    # a candidate carries every check of the subclass-add bar it fails, as an add does
    assert [(c["field"], c["blocked_by"]) for c in email["candidates"]] == [
        (
            "action_items",
            [
                "free_text",
                "unconfirmed_by_truth",
                "heldout_too_few",
                "no_contract",
                "unstable",
                "no_rationale",
                "not_signed_off",
            ],
        )
    ]
    assert email["candidates"][0]["stability"] == 0
    assert "action_items" not in load_lineages(tmp_path).effective_schema("letter", "email").field_names


# --- inputs that do not agree ---------------------------------------------------------------


def test_a_report_that_omits_or_changes_pooled_exclude_sets_is_refused(tmp_path: Path) -> None:
    """The rules hash can match while the report never says which sets it left out of the pool."""
    missing = report()
    del missing["pooled_exclude_sets"]
    changed = report(pooled_exclude_sets=[])
    with pytest.raises(ConfigError, match="omits pooled_exclude_sets"):
        plan_lineages(inputs(rep=missing), tmp_path)
    with pytest.raises(ConfigError, match="leave out"):
        plan_lineages(inputs(rep=changed), tmp_path)


def test_rules_that_exclude_nothing_accept_a_report_without_the_key(tmp_path: Path) -> None:
    """An older report pooled every set, and that is what rules with an empty list still mean."""
    rep = report()
    del rep["pooled_exclude_sets"]
    open_rules = replace(RULES, pooled_exclude_sets=())
    plan_lineages(inputs(rep=rep, evidence_rules=open_rules), tmp_path)


def test_a_report_judged_by_other_rules_is_refused(tmp_path: Path) -> None:
    rep = report()
    rep["evidence_rules"]["sha256"] = "0" * 64
    with pytest.raises(ConfigError, match="rewrite the report"):
        plan_lineages(inputs(rep=rep), tmp_path)


def test_a_report_that_read_other_contracts_is_refused(tmp_path: Path) -> None:
    inp = inputs()
    stale = DerivationInputs(
        **{**inp.__dict__, "contracts_ref": {"name": "contracts.yaml", "sha256": "c" * 64}}
    )
    with pytest.raises(ConfigError, match="contracts"):
        plan_lineages(stale, tmp_path)


def test_selection_refuses_unknown_names_and_doubles() -> None:
    sel = copy.deepcopy(SELECTION_RAW)
    sel["classes"]["letter"]["subclasses"]["fax"] = {"add": []}
    sel["classes"]["letter"]["core"].append({"field": "sender", "reason": "again"})
    sel["classes"]["nope"] = {"core": []}
    with pytest.raises(ConfigError) as err:
        parse_selection(sel, name="s", digest="s", profile=synthetic_profile())
    text = "; ".join(err.value.problems)
    assert "fax" in text and "listed twice" in text and "nope" in text


# --- review focus 1: a subclass with no lineage file ----------------------------------------


def test_a_subclass_with_no_lineage_gets_the_core_with_a_warning(tmp_path: Path) -> None:
    derive_into(tmp_path)
    lineages = load_lineages(tmp_path)
    for sub in ("newsletter", None):
        eff = lineages.effective_schema("letter", sub)
        assert eff.id == "letter/core@v1"
        assert eff.field_names == ("sender", "recipient", "sent_on")
        assert len(eff.warnings) == 1 and eff.warnings[0].startswith(NO_LINEAGE_WARNING)
    # the full profile schema is never the fallback
    assert "amount" not in lineages.effective_schema("letter", "newsletter").field_names
    assert lineages.effective_schema("letter", "memo").warnings == ()
    # the warning names an unknown subclass by our own token, never by its text
    text = "Dear Sir, please wire funds"
    (warning,) = lineages.effective_schema("letter", text).warnings
    assert text not in warning and "sha256:" in warning and f"({len(text)} chars)" in warning
    with pytest.raises(KeyError):
        lineages.effective_schema("nope", "memo")


def test_slug_names_files_and_refuses_unusable_names() -> None:
    assert slug("Joint Venture _ Filing") == "joint_venture_filing"
    assert slug("Agency Agreements") == "agency_agreements"
    for bad in ("", "--", "core", "Core"):
        with pytest.raises(ValueError):
            slug(bad)


# --- re-derivation: a core change and a refreshed report -------------------------------------


def test_a_core_change_without_rederived_subclasses_fails_check(tmp_path: Path) -> None:
    derive_into(tmp_path)
    sel = copy.deepcopy(SELECTION_RAW)
    sel["classes"]["letter"]["core"] = sel["classes"]["letter"]["core"][:2]
    planned = plan_lineages(inputs(selection=sel), tmp_path)
    # only the core is written: the subclass files still derive from core v1
    write_lineages(
        [p for p in planned if p.lineage == "core" and p.doc_class == "letter"], tmp_path, date="2026-12-05"
    )
    problems = check_lineages(plan_lineages(inputs(selection=sel), tmp_path), tmp_path)
    assert any("letter/email" in p and "stale" in p for p in problems)
    assert any("letter/memo" in p and "stale" in p for p in problems)
    # re-deriving the rest makes it current again
    derive_into(tmp_path, inputs(selection=sel), date="2026-12-05")
    assert check_lineages(plan_lineages(inputs(selection=sel), tmp_path), tmp_path) == []
    assert load_lineages(tmp_path).effective_schema("letter", "email").id == "letter/email@v2"


def test_a_refreshed_report_rederives_to_a_logged_next_version(tmp_path: Path) -> None:
    derive_into(tmp_path)
    v1 = tree(tmp_path)
    rep = report()
    rep["classes"]["letter"]["fields"]["recipient"]["evidence"] = {"verdict": "pass", "failing": []}
    rep["classes"]["letter"]["fields"]["sent_on"]["evidence"] = {
        "verdict": "fail",
        "failing": ["near_constant", "unconfirmed_by_truth"],
    }
    assert any(p for p in check_lineages(plan_lineages(inputs(rep=rep), tmp_path), tmp_path))
    derive_into(tmp_path, inputs(rep=rep), date="2026-12-06")
    after = tree(tmp_path)
    for rel, data in v1.items():  # every committed version is unchanged
        if rel != LOG_NAME:
            assert after[rel] == data
    entries, problems = read_log(tmp_path / LOG_NAME)
    assert problems == []
    core_v2 = [e for e in entries if e["id"] == "letter/core@v2"]
    assert core_v2 and core_v2[0]["change"] == {
        "added": [],
        "removed": ["sent_on"],
        "status_changed": ["recipient"],
    }
    assert core_v2[0]["dropped"]["sent_on"] == ["near_constant", "unconfirmed_by_truth"]
    assert check_lineages(plan_lineages(inputs(rep=rep), tmp_path), tmp_path) == []


def test_a_committed_version_is_never_overwritten(tmp_path: Path) -> None:
    derive_into(tmp_path)
    sel = copy.deepcopy(SELECTION_RAW)
    sel["classes"]["filing"]["core"] = []
    planned = plan_lineages(inputs(selection=sel), tmp_path)
    (tmp_path / "filing/core.v2.yaml").write_text("planted\n")
    with pytest.raises(ConfigError, match="never overwritten"):
        write_lineages(planned, tmp_path, date="2026-12-05")
    assert (tmp_path / "filing/core.v2.yaml").read_text() == "planted\n"


# --- hand edits and the admission log ------------------------------------------------------


def test_an_exclude_without_evidence_fails_the_load_and_the_check(tmp_path: Path) -> None:
    derive_into(tmp_path)
    path = tmp_path / "letter/memo.v1.yaml"
    raw = yaml.safe_load(path.read_text())
    del raw["exclude"][0]["evidence"]
    path.write_text(yaml.safe_dump(raw, sort_keys=False))
    with pytest.raises(ConfigError, match="has no evidence"):
        load_lineages(tmp_path)
    problems = check_lineages(plan_lineages(inputs(), tmp_path), tmp_path)
    assert any("letter/memo.v1.yaml" in p and "admission log" in p for p in problems)


def test_a_hand_added_field_fails_the_load(tmp_path: Path) -> None:
    derive_into(tmp_path)
    path = tmp_path / "letter/email.v1.yaml"
    raw = yaml.safe_load(path.read_text())
    raw["effective"].append({"name": "amount", "type": "money", "status": "provisional", "origin": "core"})
    raw["hash"] = schema_hash((f["name"], f["type"]) for f in raw["effective"])
    path.write_text(yaml.safe_dump(raw, sort_keys=False))
    with pytest.raises(ConfigError, match="base minus exclude plus add"):
        load_lineages(tmp_path)


def test_a_hand_edited_hash_fails_the_load(tmp_path: Path) -> None:
    derive_into(tmp_path)
    path = tmp_path / "letter/core.v1.yaml"
    path.write_text(path.read_text().replace("name: sent_on", "name: sent_at"))
    with pytest.raises(ConfigError, match="hash does not match"):
        load_lineages(tmp_path)


@pytest.mark.parametrize("edit", ["edit", "drop", "swap"])
def test_the_log_chain_detects_an_edited_dropped_or_reordered_line(tmp_path: Path, edit: str) -> None:
    derive_into(tmp_path)
    log = tmp_path / LOG_NAME
    lines = log.read_text().splitlines()
    assert read_log(log)[1] == []
    if edit == "edit":
        lines[2] = lines[2].replace('"date":"2026-12-04"', '"date":"2026-12-03"')
    elif edit == "drop":
        del lines[2]
    else:
        lines[1], lines[2] = lines[2], lines[1]
    log.write_text("\n".join(lines) + "\n")
    assert read_log(log)[1], "the chain must break"
    assert check_lineages(plan_lineages(inputs(), tmp_path), tmp_path)
    with pytest.raises(ConfigError):
        write_lineages([], tmp_path, date="2026-12-05")


def test_a_lineage_file_with_no_log_entry_fails_the_check(tmp_path: Path) -> None:
    derive_into(tmp_path)
    shutil.copy(tmp_path / "letter/email.v1.yaml", tmp_path / "letter/email.v2.yaml")
    problems = check_lineages(plan_lineages(inputs(), tmp_path), tmp_path)
    assert any("letter/email.v2.yaml: has no admission log entry" in p for p in problems)


# --- placeholder classes -------------------------------------------------------------------


def test_a_placeholder_class_says_so_in_every_lineage_file(tmp_path: Path) -> None:
    sel = copy.deepcopy(SELECTION_RAW)
    sel["classes"]["filing"].update(status="placeholder", note="replaced by another design")
    derive_into(tmp_path, inputs(selection=sel))
    lineages = load_lineages(tmp_path)
    for sub in ("annual", "amendment", "unknown"):
        eff = lineages.effective_schema("filing", sub)
        assert eff.selection_status == "placeholder"
    assert lineages.effective_schema("letter", "memo").selection_status == "selected"
    raw = yaml.safe_load((tmp_path / "filing/annual.v1.yaml").read_text())
    assert raw["selection_note"] == "replaced by another design"


def test_a_placeholder_without_a_note_is_refused() -> None:
    sel = copy.deepcopy(SELECTION_RAW)
    sel["classes"]["filing"]["status"] = "placeholder"
    with pytest.raises(ConfigError, match="needs a note"):
        parse_selection(sel, name="s", digest="s", profile=synthetic_profile())


def test_a_subclass_file_whose_status_differs_from_its_core_fails_the_load(tmp_path: Path) -> None:
    derive_into(tmp_path)
    path = tmp_path / "filing/annual.v1.yaml"
    path.write_text(path.read_text().replace("selection_status: selected", "selection_status: placeholder"))
    with pytest.raises(ConfigError, match="selection_status differs"):
        load_lineages(tmp_path)


def test_the_committed_merger_and_contract_selections_are_placeholders() -> None:
    lineages = load_lineages(SCHEMA_DIR)
    assert lineages.effective_schema("merger_agreement", "all_cash").selection_status == "placeholder"
    assert lineages.effective_schema("contract", "IP").selection_status == "placeholder"
    assert lineages.effective_schema("insurance_claim", "auto").selection_status == "selected"


# --- checks found missing in review --------------------------------------------------------


def test_applicability_lists_every_subclass_with_its_fields(tmp_path: Path) -> None:
    derive_into(tmp_path)
    assert load_lineages(tmp_path).applicability() == {
        "filing": {"amendment": ("entity",), "annual": ("entity",)},
        "letter": {"email": ("sender", "recipient", "sent_on"), "memo": ("sender", "recipient")},
    }


def test_a_subclass_name_that_only_shares_a_slug_falls_back_to_the_core(tmp_path: Path) -> None:
    derive_into(tmp_path)
    eff = load_lineages(tmp_path).effective_schema("letter", "Memo")
    assert (
        eff.id == "letter/core@v1" and eff.warnings and eff.field_names == ("sender", "recipient", "sent_on")
    )


def _rewrite(path: Path, edit: Any) -> None:
    raw = yaml.safe_load(path.read_text())
    edit(raw)
    path.write_text(yaml.safe_dump(raw, sort_keys=False))


def test_a_subclass_whose_base_sha_differs_fails_the_load(tmp_path: Path) -> None:
    derive_into(tmp_path)
    _rewrite(tmp_path / "letter/email.v1.yaml", lambda r: r["base"].update(sha256="0" * 64))
    with pytest.raises(ConfigError, match="does not match letter/core.v1.yaml"):
        load_lineages(tmp_path)


def test_an_exclude_outside_the_core_fails_the_load(tmp_path: Path) -> None:
    derive_into(tmp_path)

    def edit(raw: dict[str, Any]) -> None:
        raw["exclude"].append({**raw["exclude"][0], "field": "amount"})

    _rewrite(tmp_path / "letter/memo.v1.yaml", edit)
    with pytest.raises(ConfigError, match="exclude names fields outside the base"):
        load_lineages(tmp_path)


def test_an_add_entry_without_a_reason_or_evidence_fails_the_load(tmp_path: Path) -> None:
    derive_into(tmp_path, inputs(selection=with_add("signers"), contracts=frozenset({"filing.signers"})))
    path = tmp_path / "filing/amendment.v1.yaml"
    _rewrite(path, lambda r: (r["add"][0].pop("reason"), r["add"][0].pop("evidence")))
    with pytest.raises(ConfigError) as err:
        load_lineages(tmp_path)
    assert any("has no reason" in p for p in err.value.problems)
    assert any("has no evidence" in p for p in err.value.problems)


@pytest.mark.parametrize("edit", ["exclude_not_a_list", "add_not_a_list", "unusable_subclass"])
def test_a_malformed_lineage_file_is_a_config_error(tmp_path: Path, edit: str) -> None:
    derive_into(tmp_path)
    path = tmp_path / "letter/memo.v1.yaml"
    if edit == "exclude_not_a_list":
        _rewrite(path, lambda r: r.update(exclude=5))
    elif edit == "add_not_a_list":
        _rewrite(path, lambda r: r.update(add=5))
    else:
        _rewrite(path, lambda r: r.update(subclass="--"))
    with pytest.raises(ConfigError):
        load_lineages(tmp_path)


@pytest.mark.parametrize("bad", [[], {"classes": 5}, {"classes": {"letter": {}}}])
def test_a_malformed_report_is_a_config_error(tmp_path: Path, bad: Any) -> None:
    inp = inputs()
    broken = DerivationInputs(**{**inp.__dict__, "report": bad})
    with pytest.raises(ConfigError, match="malformed"):
        plan_lineages(broken, tmp_path)


def test_a_report_built_on_another_profile_is_refused(tmp_path: Path) -> None:
    rep = report(profile={"name": "profile.yaml", "sha256": "a" * 64})
    inp = inputs(rep=rep)
    with pytest.raises(ConfigError, match="built on profile"):
        plan_lineages(DerivationInputs(**{**inp.__dict__, "profile_sha256": "b" * 64}), tmp_path)
    plan_lineages(DerivationInputs(**{**inp.__dict__, "profile_sha256": "a" * 64}), tmp_path)


def test_a_core_field_offered_by_subclasses_only_is_refused(tmp_path: Path) -> None:
    sel = copy.deepcopy(SELECTION_RAW)
    sel["classes"]["filing"]["core"].append({"field": "signers", "reason": "r"})
    with pytest.raises(ConfigError, match="offered by named subclasses only"):
        plan_lineages(inputs(selection=sel), tmp_path)


def test_a_field_whose_types_disagree_is_refused(tmp_path: Path) -> None:
    rep = report()
    rep["classes"]["letter"]["fields"]["sender"]["scoring_type"] = "free_text"
    with pytest.raises(ConfigError, match="has type name in the profile, free_text in scoring"):
        plan_lineages(inputs(rep=rep), tmp_path)


def test_subclasses_sharing_a_file_name_are_refused(tmp_path: Path) -> None:
    prof = synthetic_profile()
    letter = prof.classes["letter"].model_copy(update={"subclasses": ("email", "E-mail ", "e_mail")})
    clashing = prof.model_copy(update={"classes": {**prof.classes, "letter": letter}})
    inp = inputs()
    with pytest.raises(ConfigError, match="share a file name"):
        plan_lineages(DerivationInputs(**{**inp.__dict__, "profile": clashing}), tmp_path)


def test_a_bad_date_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        write_lineages(plan_lineages(inputs(), tmp_path), tmp_path, date="4 Dec 2026")


def test_a_logged_but_missing_file_and_a_double_entry_fail_the_check(tmp_path: Path) -> None:
    derive_into(tmp_path)
    (tmp_path / "letter/memo.v1.yaml").unlink()
    problems = check_lineages(plan_lineages(inputs(), tmp_path), tmp_path)
    assert any(p == "letter/memo.v1.yaml: logged but missing" for p in problems)
    derive_into(tmp_path / "b")
    log = tmp_path / "b" / LOG_NAME
    entries, _ = read_log(log)
    log.unlink()
    import mailroom_labels.extraction_schema as module

    module._append_log(log, [*entries, entries[0]])
    problems = check_lineages(plan_lineages(inputs(), tmp_path / "b"), tmp_path / "b")
    assert any("is logged twice" in p for p in problems)


def test_a_subclass_rederivation_logs_its_change(tmp_path: Path) -> None:
    derive_into(tmp_path)
    rep = report()
    rep["classes"]["letter"]["fields"]["sent_on"]["by_subclass"]["email"] = sub_row(0, 40)
    derive_into(tmp_path, inputs(rep=rep), date="2026-12-05")
    entries, _ = read_log(tmp_path / LOG_NAME)
    email_v2 = [e for e in entries if e["id"] == "letter/email@v2"]
    assert email_v2 and email_v2[0]["change"] == {"added": [], "removed": ["sent_on"], "status_changed": []}
    assert email_v2[0]["excluded"] == ["sent_on"]


def test_an_interrupted_write_is_adopted_by_the_next_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import mailroom_labels.extraction_schema as module

    def crash(*_: Any) -> None:
        raise OSError("injected")

    monkeypatch.setattr(module, "_append_log", crash)
    with pytest.raises(OSError, match="injected"):
        derive_into(tmp_path)
    assert not (tmp_path / LOG_NAME).exists() and (tmp_path / "letter/core.v1.yaml").exists()
    assert not list(tmp_path.rglob("*.partial"))
    monkeypatch.undo()
    assert check_lineages(plan_lineages(inputs(), tmp_path), tmp_path)  # unlogged files fail the check
    written = write_lineages(plan_lineages(inputs(), tmp_path), tmp_path, date="2026-12-04")
    assert len(written) == 6  # every file adopted and logged, none rewritten
    assert check_lineages(plan_lineages(inputs(), tmp_path), tmp_path) == []
    clean = tmp_path / "clean"
    derive_into(clean)
    assert (tmp_path / LOG_NAME).read_bytes() == (clean / LOG_NAME).read_bytes()


# --- checks found missing in the second review ---------------------------------------------


def test_a_missing_older_version_is_listed_not_raised(tmp_path: Path) -> None:
    derive_into(tmp_path)
    rep = report()
    rep["classes"]["letter"]["fields"]["sent_on"]["by_subclass"]["email"] = sub_row(0, 40)
    derive_into(tmp_path, inputs(rep=rep), date="2026-12-05")
    (tmp_path / "letter/email.v1.yaml").unlink()
    problems = check_lineages(plan_lineages(inputs(rep=rep), tmp_path), tmp_path)
    assert "letter/email.v1.yaml: logged but missing" in problems


@pytest.mark.parametrize("block", ["evidence_rules", "contracts", "profile"])
def test_a_report_header_that_is_not_a_mapping_is_a_config_error(tmp_path: Path, block: str) -> None:
    rep = report(profile={"name": "profile.yaml", "sha256": "a" * 64})
    if block == "contracts":
        rep["evidence_rules"]["contracts"] = "x"
    else:
        rep[block] = "x"
    inp = inputs(rep=rep)
    with pytest.raises(ConfigError, match="malformed"):
        plan_lineages(DerivationInputs(**{**inp.__dict__, "profile_sha256": "a" * 64}), tmp_path)


def test_a_report_row_missing_a_key_is_a_config_error(tmp_path: Path) -> None:
    rep = report()
    del rep["classes"]["letter"]["fields"]["sender"]["by_subclass"]
    with pytest.raises(ConfigError, match="malformed"):
        plan_lineages(inputs(rep=rep), tmp_path)


@pytest.mark.parametrize("failing", ["unconfirmed_by_truth", ["no_such_rule"], [1]])
def test_a_failing_list_outside_the_rule_names_is_refused(tmp_path: Path, failing: Any) -> None:
    rep = report()
    rep["classes"]["letter"]["fields"]["recipient"]["evidence"]["failing"] = failing
    with pytest.raises(ConfigError, match="failing"):
        plan_lineages(inputs(rep=rep), tmp_path)


def test_an_unhashable_exclude_field_is_a_config_error(tmp_path: Path) -> None:
    derive_into(tmp_path)

    def edit(raw: dict[str, Any]) -> None:
        raw["exclude"][0]["field"] = ["sent_on"]

    _rewrite(tmp_path / "letter/memo.v1.yaml", edit)
    with pytest.raises(ConfigError, match="malformed"):
        load_lineages(tmp_path)


def test_a_write_that_fails_leaves_no_lineage_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import mailroom_labels.extraction_schema as module

    def crash(*_: Any) -> None:
        raise OSError("injected")

    monkeypatch.setattr(module.os, "replace", crash)
    with pytest.raises(OSError, match="injected"):
        derive_into(tmp_path)
    assert not list(tmp_path.rglob("*.yaml"))
    monkeypatch.undo()
    stray = tmp_path / "letter/other.v9.yaml.partial"  # a name the run never writes
    stray.parent.mkdir(parents=True, exist_ok=True)
    stray.write_text("stray\n")
    derive_into(tmp_path)  # every stale partial file is cleared, and the run completes
    assert not list(tmp_path.rglob("*.partial"))
    assert check_lineages(plan_lineages(inputs(), tmp_path), tmp_path) == []


def _crash_log(monkeypatch: pytest.MonkeyPatch) -> None:
    import mailroom_labels.extraction_schema as module

    def crash(*_: Any) -> None:
        raise OSError("injected")

    monkeypatch.setattr(module, "_append_log", crash)


def test_an_interrupted_rederivation_logs_the_same_change_as_a_clean_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rep = report()
    rep["classes"]["letter"]["fields"]["sent_on"]["by_subclass"]["email"] = sub_row(0, 40)
    for name in ("clean", "crashed"):
        derive_into(tmp_path / name)
    derive_into(tmp_path / "clean", inputs(rep=rep), date="2026-12-05")
    _crash_log(monkeypatch)
    with pytest.raises(OSError):
        derive_into(tmp_path / "crashed", inputs(rep=rep), date="2026-12-05")
    monkeypatch.undo()
    derive_into(tmp_path / "crashed", inputs(rep=rep), date="2026-12-05")
    assert tree(tmp_path / "crashed") == tree(tmp_path / "clean")


def test_an_interrupted_write_resumes_after_its_inputs_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    derive_into(tmp_path)
    first = report()
    first["classes"]["letter"]["fields"]["sent_on"]["by_subclass"]["email"] = sub_row(0, 40)
    _crash_log(monkeypatch)
    with pytest.raises(OSError):
        derive_into(tmp_path, inputs(rep=first), date="2026-12-05")
    monkeypatch.undo()
    # the inputs change before the re-run: the unlogged v2 is replaced, never left behind
    second = report()
    second["classes"]["letter"]["fields"]["recipient"]["by_subclass"]["email"] = sub_row(0, 40)
    derive_into(tmp_path, inputs(rep=second), date="2026-12-05")
    assert check_lineages(plan_lineages(inputs(rep=second), tmp_path), tmp_path) == []
    assert not (tmp_path / "letter/email.v3.yaml").exists()
    eff = load_lineages(tmp_path).effective_schema("letter", "email")
    assert eff.id == "letter/email@v2" and "recipient" not in eff.field_names


# --- the family layer ----------------------------------------------------------------------


def with_family(
    cls: str = "filing",
    name: str = "amended",
    members: tuple[str, ...] = ("amendment", "restated"),
    **extra: Any,
) -> dict[str, Any]:
    sel = copy.deepcopy(SELECTION_RAW)
    sel["classes"][cls]["families"] = {name: {"members": list(members), "reason": "r", **extra}}
    return sel


def family_file(directory: Path, cls: str, name: str) -> dict[str, Any]:
    out: dict[str, Any] = yaml.safe_load((directory / f"{cls}/families/{name}.v1.yaml").read_text())
    return out


def uniting_report() -> dict[str, Any]:
    """filing_id valued on every amendment and no annual filing, silver only; notes likewise
    but on ground truth."""
    rep = report()
    fields = rep["classes"]["filing"]["fields"]
    fields["filing_id"] = field_row(
        "id",
        ["unconfirmed_by_truth"],
        {"annual": sub_row(0, 40), "amendment": sub_row(40, 40, heldout=(20, 20))},
    )
    fields["notes_ref"] = field_row(
        "id", [], {"annual": sub_row(0, 40), "amendment": sub_row(40, 40, gt=40, heldout=(20, 20))}
    )
    return rep


def test_the_script_picks_a_family_add_and_members_derive_from_the_family(tmp_path: Path) -> None:
    contracts = frozenset({"filing.signers"})
    derive_into(tmp_path, inputs(selection=with_family(), contracts=contracts))
    fam = family_file(tmp_path, "filing", "amended")
    assert fam["base"]["id"] == "filing/core@v1" and fam["members"] == ["amendment", "restated"]
    assert [(a["name"], a["status"], a["contract"]) for a in fam["add"]] == [
        ("signers", "confirmed", "filing.signers")
    ]
    assert fam["add"][0]["family_measures"]["lift"] is None  # nothing outside is valued
    lineages = load_lineages(tmp_path)
    eff = lineages.effective_schema("filing", "amendment")
    assert eff.family == "amended"
    assert [(f.name, f.origin) for f in eff.fields] == [("entity", "core"), ("signers", "family")]
    sub = yaml.safe_load((tmp_path / "filing/amendment.v1.yaml").read_text())
    assert sub["base"]["id"] == "filing/families/amended@v1" and sub["family"] == "amended"
    # a subclass outside every family still derives from the core
    assert lineages.effective_schema("filing", "annual").field_names == ("entity",)
    assert (
        check_lineages(
            plan_lineages(inputs(selection=with_family(), contracts=contracts), tmp_path), tmp_path
        )
        == []
    )
    entries, _ = read_log(tmp_path / LOG_NAME)
    assert [e["added"] for e in entries if e["lineage"] == "filing/families/amended"] == [["signers"]]


def test_a_uniting_field_without_a_contract_is_a_family_candidate(tmp_path: Path) -> None:
    derive_into(tmp_path, inputs(selection=with_family()))
    fam = family_file(tmp_path, "filing", "amended")
    assert fam["add"] == []
    assert [(c["field"], c["blocked_by"]) for c in fam["candidates"]] == [("signers", ["no_contract"])]


def test_a_family_add_must_pass_every_evidence_rule_unless_the_owner_ruled_it_in(tmp_path: Path) -> None:
    contracts = frozenset({"filing.filing_id"})
    derive_into(
        tmp_path / "plain", inputs(rep=uniting_report(), selection=with_family(), contracts=contracts)
    )
    fam = family_file(tmp_path / "plain", "filing", "amended")
    assert [a["name"] for a in fam["add"]] == []
    assert ("filing_id", ["unconfirmed_by_truth"]) in [
        (c["field"], c["blocked_by"]) for c in fam["candidates"]
    ]
    ruling = {"field": "filing_id", "date": "2026-12-04", "ruling": "provisional until a gold gate round"}
    sel = with_family(rulings=[ruling])
    derive_into(tmp_path / "ruled", inputs(rep=uniting_report(), selection=sel, contracts=contracts))
    fam = family_file(tmp_path / "ruled", "filing", "amended")
    assert [(a["name"], a["status"]) for a in fam["add"]] == [("filing_id", "provisional")]
    assert fam["add"][0]["owner_ruling"] == {
        "date": "2026-12-04",
        "text": "provisional until a gold gate round",
    }
    eff = load_lineages(tmp_path / "ruled").effective_schema("filing", "amendment")
    assert eff.provisional_fields == ("filing_id",)


def test_family_adds_are_capped_in_rank_order(tmp_path: Path) -> None:
    contracts = frozenset({"filing.signers", "filing.notes_ref"})
    derive_into(
        tmp_path,
        inputs(rep=uniting_report(), selection=with_family(), contracts=contracts, family_max_adds=1),
    )
    fam = family_file(tmp_path, "filing", "amended")
    # both unite both members fully; notes_ref ranks first (unbounded lift, then by name)
    assert [a["name"] for a in fam["add"]] == ["notes_ref"]
    assert ("signers", ["family_max_adds"]) in [(c["field"], c["blocked_by"]) for c in fam["candidates"]]


def test_a_family_excludes_a_core_field_every_member_lacks(tmp_path: Path) -> None:
    derive_into(tmp_path, inputs(selection=with_family("letter", "internal", ("memo", "note"))))
    fam = family_file(tmp_path, "letter", "internal")
    assert [e["field"] for e in fam["exclude"]] == ["sent_on"]
    memo = yaml.safe_load((tmp_path / "letter/memo.v1.yaml").read_text())
    assert memo["exclude"] == []  # excluded once, at the family
    assert load_lineages(tmp_path).effective_schema("letter", "memo").field_names == ("sender", "recipient")


def test_a_subclass_add_that_unites_its_family_is_proposed(tmp_path: Path) -> None:
    sel = with_family("filing", "all", ("annual", "amendment", "restated"))
    sel["classes"]["filing"]["subclasses"]["amendment"] = {
        "add": [{"field": "kind", "reason": "r", **SIGNED}]
    }
    contracts = frozenset({"filing.kind"})
    # with a contract the script makes kind a family add, so the subclass add is refused
    with pytest.raises(ConfigError, match="its base already has"):
        plan_lineages(inputs(selection=sel, contracts=contracts), tmp_path)
    # held out of the family by the cap, the subclass add still belongs in the family
    derive_into(tmp_path, inputs(selection=sel, contracts=contracts, family_max_adds=0))
    assert "unites_family" in proposed(tmp_path, "filing", "amendment")["kind"]


@pytest.mark.parametrize(
    ("families", "message"),
    [
        (
            {"a": {"members": ["amendment"], "reason": "r"}, "b": {"members": ["amendment"], "reason": "r"}},
            "already a member",
        ),
        ({"a": {"members": ["memo"], "reason": "r"}}, "not a subclass"),
        ({"core": {"members": ["annual"], "reason": "r"}}, "not core"),
        ({"a": {"members": [], "reason": "r"}}, "non-empty list"),
        # a one-member family would carry a field past the subclass-add bar (no held-out
        # replication, stability or sign-off), since one member always meets the quorum
        ({"a": {"members": ["annual"], "reason": "r"}}, "at least two members"),
        ({"a": {"members": ["annual", "amendment"], "reason": "r", "rulings": 5}}, "rulings: must be a list"),
        # regression: a falsy non-list (YAML false or 0) was read as no rulings
        (
            {"a": {"members": ["annual", "amendment"], "reason": "r", "rulings": False}},
            "rulings: must be a list",
        ),
        (
            {
                "a": {
                    "members": ["annual", "amendment"],
                    "reason": "r",
                    "rulings": [{"field": "entity", "date": "2026-12-04", "ruling": "x"}],
                }
            },
            "is a core field",
        ),
        (
            {
                "a": {
                    "members": ["annual", "amendment"],
                    "reason": "r",
                    "rulings": [{"field": "kind", "date": "soon", "ruling": "x"}],
                }
            },
            "ruling's date",
        ),
    ],
)
def test_bad_families_are_refused(families: dict[str, Any], message: str) -> None:
    sel = copy.deepcopy(SELECTION_RAW)
    sel["classes"]["filing"]["families"] = families
    with pytest.raises(ConfigError, match=message):
        parse_selection(sel, name="s", digest="s", profile=synthetic_profile())


def test_a_member_that_bypasses_its_family_fails_the_load(tmp_path: Path) -> None:
    derive_into(tmp_path, inputs(selection=with_family(), contracts=frozenset({"filing.signers"})))
    core = yaml.safe_load((tmp_path / "filing/core.v1.yaml").read_text())
    core_sha = __import__("hashlib").sha256((tmp_path / "filing/core.v1.yaml").read_bytes()).hexdigest()
    assert core["id"] == "filing/core@v1"
    _rewrite(
        tmp_path / "filing/amendment.v1.yaml",
        lambda r: r["base"].update(id="filing/core@v1", sha256=core_sha),
    )
    with pytest.raises(ConfigError, match="base must be the family"):
        load_lineages(tmp_path)


def test_a_hand_edited_family_file_fails_the_load(tmp_path: Path) -> None:
    derive_into(tmp_path, inputs(selection=with_family(), contracts=frozenset({"filing.signers"})))
    path = tmp_path / "filing/families/amended.v1.yaml"

    def edit(raw: dict[str, Any]) -> None:
        raw["effective"].append({"name": "kind", "type": "label", "status": "confirmed", "origin": "family"})
        raw["hash"] = schema_hash((f["name"], f["type"]) for f in raw["effective"])

    _rewrite(path, edit)
    with pytest.raises(ConfigError, match="base minus exclude plus add"):
        load_lineages(tmp_path)
    problems = check_lineages(
        plan_lineages(inputs(selection=with_family(), contracts=frozenset({"filing.signers"})), tmp_path),
        tmp_path,
    )
    assert any("families/amended.v1.yaml" in p for p in problems)


def test_a_family_with_a_stray_file_name_fails_the_load(tmp_path: Path) -> None:
    derive_into(tmp_path, inputs(selection=with_family()))
    (tmp_path / "filing/families/notes.txt").write_text("x\n")
    with pytest.raises(ConfigError, match="not a family lineage file name"):
        load_lineages(tmp_path)


# --- the family rules, unit by unit ----------------------------------------------------------


def _numbers(share: str, outside: str, members: list[tuple[int, str | None]]) -> Any:
    from mailroom_labels.schema_families import FamilyNumbers

    return FamilyNumbers(
        Fraction(share), Fraction(outside), tuple((n, None if s is None else Fraction(s)) for n, s in members)
    )


def test_uniting_rules_at_and_around_each_threshold() -> None:
    from mailroom_labels.schema_families import uniting_failing

    policy = derivation_rules().policy
    assert uniting_failing(_numbers("0.40", "0.25", [(10, "0.40")]), policy) == []  # gap exactly 0.15
    assert "family_share_gap" in uniting_failing(_numbers("0.39", "0.25", [(10, "0.39")]), policy)
    assert "family_lift" in uniting_failing(_numbers("0.60", "0.41", [(10, "0.60")]), policy)
    assert uniting_failing(_numbers("0.60", "0.40", [(10, "0.60")]), policy) == []  # lift exactly 1.5
    # quorum: half of the members with 3 or more documents; a member the field is not offered
    # for still counts, at share zero
    assert uniting_failing(_numbers("0.5", "0", [(10, "0.5"), (10, None)]), policy) == []
    assert "family_member_quorum" in uniting_failing(
        _numbers("0.5", "0", [(10, "0.5"), (10, None), (10, "0.1")]), policy
    )
    assert uniting_failing(_numbers("0.5", "0", [(10, "0.5"), (2, None), (2, None)]), policy) == []
    assert "family_member_quorum" in uniting_failing(_numbers("0.5", "0", [(2, "0.5")]), policy)
    assert "family_member_quorum" in uniting_failing(
        _numbers("0.5", "0", [(10, "0.29"), (10, "0.29")]), policy
    )


def test_a_family_exclude_needs_every_member_to_lack_the_field() -> None:
    from mailroom_labels.schema_families import family_excludes, field_meta

    row = field_row("date", [], {"a": sub_row(0, 20), "b": sub_row(5, 20), "c": sub_row(0, 20)})
    meta = field_meta("x", "d", row)
    by_sub = row["by_subclass"]
    assert family_excludes(meta, by_sub, ["a", "c"], Fraction("0.1"), 10) is not None
    assert family_excludes(meta, by_sub, ["a", "b"], Fraction("0.1"), 10) is None  # b has it (0.25)
    assert family_excludes(meta, by_sub, ["a"], Fraction("0.1"), 30) is None  # too few documents


@given(
    valued=st.integers(0, 30),
    extra_labelled=st.integers(0, 20),
    extra_docs=st.integers(0, 20),
    heldout_docs=st.integers(0, 10),
    seed=st.integers(0, 2**32),
)
def test_a_resample_keeps_the_documents_and_its_counts_consistent(
    valued: int, extra_labelled: int, extra_docs: int, heldout_docs: int, seed: int
) -> None:
    from mailroom_labels.schema_families import resample_row, rng_for

    labelled = valued + extra_labelled
    documents = labelled + extra_docs + heldout_docs
    row = sub_row(valued, labelled, documents=documents, gt=valued // 2, heldout=(heldout_docs, 0))
    a = resample_row(row, rng_for(seed, "c", "f", "s"))
    b = resample_row(row, rng_for(seed, "c", "f", "s"))
    assert a == b  # seeded: the same draw every time
    assert a["documents"] == documents == sum(a["documents_by_set"].values())
    assert 0 <= a["valued"] <= a["labelled"] <= documents
    assert a["valued"] == sum(a["valued_by_set"].values()) == sum(a["valued_by_tier"].values())
    if valued == 0:
        assert a["valued"] == 0  # a value never appears from nothing
    if valued == documents:
        assert a["valued"] == documents
    assert a["valued_by_set"]["heldout"] == 0  # nothing valued there to draw


def test_resamples_spread_around_the_observed_share() -> None:
    from mailroom_labels.schema_families import resamples

    by_sub = {"s": sub_row(30, 60, documents=60)}
    draws = resamples("c", "f", by_sub, 200, 1)
    shares = [d["s"]["valued"] / d["s"]["labelled"] for d in draws]
    mean = sum(shares) / len(shares)
    assert 0.45 < mean < 0.55
    assert min(shares) < 0.45 and max(shares) > 0.55  # it does move


def _stability_at(site: str, rep: dict[str, Any]) -> float:
    """The amendment add ``signers``'s bootstrap stability on ``rep``, as ``site`` computes it:
    the derivation's subclass-add bar or the calibration sweep."""
    from mailroom_labels.extraction_schema import subclass_add_stability
    from mailroom_labels.schema_calibration import calibrate

    cal = {**DERIVATION_RAW["calibration"], "resamples": 100}
    # The report's exclude list is the one this case is testing, so the rules agree with it.
    # A dropped argument at the call site then pools sets the report left out.
    excluded = tuple(rep.get("pooled_exclude_sets", ()))
    inp = inputs(
        rep=rep,
        selection=with_add("signers"),
        contracts=frozenset({"filing.signers"}),
        calibration=cal,
        evidence_rules=replace(RULES, pooled_exclude_sets=excluded),
    )
    if site == "derivation":
        return float(subclass_add_stability(inp, "filing", "amendment", "signers"))
    (row,) = calibrate(inp, date="2026-12-05")["settings"]
    assert row["subclass_adds"] == 1  # the add passes on the observed counts
    return float(row["min_stability"])


@pytest.mark.parametrize("site", ["derivation", "calibration"])
@pytest.mark.parametrize(
    "control",
    [
        pytest.param({"pooled_exclude_sets": []}, id="excluded-set"),
        pytest.param({"counted_tiers": TIER_NAMES}, id="uncounted-tier"),
    ],
)
def test_resamples_count_as_the_report_counts(site: str, control: dict[str, Any]) -> None:
    """Both callers of ``resamples`` (the subclass-add bar and the calibration sweep) pass the
    report's ``pooled_exclude_sets`` and ``counted_tiers``. The report leaves held-out out of
    its pooled counts and counts no silver; held-out holds only valued documents and dev 20
    silver values, so the observed pooled count sits on the bar and the add is unstable, while
    the same report pooling held-out (or counting silver) calls it stable. Regression (MAUD/CUAD plan, Task 0
    review): dropping either argument at either call site left every test green, and the
    subclass-add bar drew silver that the report did not count."""

    def amendment(count_silver: bool) -> dict[str, Any]:
        # Dev holds 20 silver and 15 ground truth. A report that does not count silver leaves
        # those 20 out of ``valued`` and ``valued_by_set`` (they are labelled, not valued).
        # Counting them puts the same 20 into both, so the row's weights match its totals.
        dev_valued = 35 if count_silver else 15
        return {
            "documents": 80,
            "documents_by_set": {"calibration": 0, "dev": 60, "heldout": 20},
            "labelled": 40,
            "labelled_by_set": {"calibration": 0, "dev": 40, "heldout": 20},
            "valued": dev_valued,
            "valued_by_tier": tiers(20 if count_silver else 0, 15),
            "valued_by_set": {"calibration": 0, "dev": dev_valued, "heldout": 20},
            "valued_by_set_by_tier": {
                "calibration": tiers(0),
                "dev": tiers(20, 15),
                "heldout": tiers(0, 20),
            },
            "dominant_share": 0.2,
        }

    def with_amendment(**over: Any) -> dict[str, Any]:
        rep = report(**over)
        counted = rep["counted_tiers"]
        rep["classes"]["filing"]["fields"]["signers"]["by_subclass"]["amendment"] = amendment(
            "silver" in counted
        )
        return rep

    restricted = {"pooled_exclude_sets": ["heldout"], "counted_tiers": ["gold", "ground_truth"]}
    bar = float(DERIVATION_RAW["calibration"]["min_stability"])
    stable = _stability_at(site, with_amendment(**{**restricted, **control}))
    assert _stability_at(site, with_amendment(**restricted)) < bar <= stable


# --- the calibration sweep -------------------------------------------------------------------


def test_the_calibration_sweeps_every_setting_and_keeps_a_policy_it_cannot_improve() -> None:
    import json as _json

    from mailroom_labels.schema_calibration import calibrate, to_json, to_markdown

    grid = {
        **DERIVATION_RAW["calibration"]["grid"],
        "family_min_lift": [1.25, 1.5],
        "family_max_adds": [1, 3],
    }
    cal = {**DERIVATION_RAW["calibration"], "grid": grid}
    inp = inputs(selection=with_family(), contracts=frozenset({"filing.signers"}), calibration=cal)
    out = calibrate(inp, date="2026-12-04")
    assert len(out["settings"]) == 4
    assert out["chosen"]["values"] == inp.derivation_rules.policy.values()
    assert out["current_matches_chosen"] is True
    detail = out["chosen_detail"]["filing"]["families"]["amended"]
    assert detail["adds"] == [{"field": "signers", "stability": 1.0}]
    parsed = _json.loads(to_json(out))
    assert len(parsed["settings"]["rows"]) == 4 and parsed["chosen"] == out["chosen"]
    assert "Schema calibration, 2026-12-04" in to_markdown(out)


def test_the_calibration_prefers_fewer_schemas_with_stable_adds() -> None:
    from mailroom_labels.schema_calibration import calibrate

    # with a gap of 0.15 signers is a family add (two schemas in filing); a grid value of 1.0
    # for the member share is unreachable, so that setting has one schema fewer and wins
    grid = {**DERIVATION_RAW["calibration"]["grid"], "family_member_min_share": [0.30, 1.0]}
    rep = report()
    rep["classes"]["filing"]["fields"]["signers"]["by_subclass"]["amendment"] = sub_row(
        39, 40, gt=39, heldout=(20, 19)
    )
    cal = {**DERIVATION_RAW["calibration"], "grid": grid}
    inp = inputs(rep=rep, selection=with_family(), contracts=frozenset({"filing.signers"}), calibration=cal)
    out = calibrate(inp, date="2026-12-04")
    by_value = {r["values"]["family_member_min_share"]: r for r in out["settings"]}
    assert by_value[0.30]["by_class"]["filing"] == 2 and by_value[1.0]["by_class"]["filing"] == 1
    assert out["chosen"]["values"]["family_member_min_share"] == 1.0
    assert out["current_matches_chosen"] is False


def test_the_committed_policy_matches_the_committed_calibration() -> None:
    import json as _json

    from mailroom_labels.extraction_schema import load_derivation_rules

    reports = sorted((ROOT / "docs/reports/labels").glob("schema-calibration-*.json"))
    assert reports, "no committed calibration report"
    chosen = _json.loads(reports[-1].read_text())["chosen"]
    assert chosen is not None
    assert load_derivation_rules(SCHEMA_DIR / "derivation-rules.yaml").policy.values() == chosen["values"]


def test_derivation_rules_refuse_a_grid_without_the_current_value() -> None:
    cal = copy.deepcopy(DERIVATION_RAW["calibration"])
    cal["grid"]["family_min_lift"] = [2.0]
    with pytest.raises(ConfigError, match="must include the current value"):
        parse_derivation_rules({**DERIVATION_RAW, "calibration": cal}, name="d", digest="d")
    with pytest.raises(ConfigError, match="family_min_lift must be a number of at least 1"):
        derivation_rules(family_min_lift=0.5)


def test_unlabelled_documents_do_not_dilute_a_family_share() -> None:
    from mailroom_labels.schema_families import family_numbers, field_meta

    # 12 valued of 20 labelled in a 58-document member; 0 of 40 labelled outside
    row = field_row(
        "money", [], {"cash": sub_row(12, 20, documents=58), "stock": sub_row(0, 40, documents=40)}
    )
    numbers = family_numbers(
        field_meta("m", "p", row), row["by_subclass"], ["cash"], ["stock"], pooled_exclude_sets=()
    )
    assert numbers.share == Fraction(12, 20) and numbers.outside == 0
    assert numbers.members == ((58, Fraction(12, 20)),)  # eligible by documents, share by labelled


def test_family_member_eligibility_counts_only_pooled_documents() -> None:
    """Regression (owner's ruling of 2026-12-05): a member is eligible for the quorum on its
    documents in the pooled sets, as its share is measured on them; held-out documents alone
    never make it eligible. ``thin`` has 2 dev documents and 40 held-out ones, under the
    ``family_member_min_docs`` of 3."""
    from mailroom_labels.schema_families import family_numbers, field_meta, reaching

    subs = {
        "thin": sub_row(0, 2, documents=42, heldout=(40, 0)),
        "full": sub_row(6, 10, documents=10),
        "rest": sub_row(0, 10, documents=10),
    }
    row = field_row("name", [], subs)
    meta = field_meta("m", "p", row)
    policy = derivation_rules(family_member_min_docs=3).policy
    numbers = family_numbers(
        meta, row["by_subclass"], ["thin", "full"], ["rest"], pooled_exclude_sets=RULES.pooled_exclude_sets
    )
    assert numbers.members == ((2, Fraction(0)), (10, Fraction(6, 10)))
    assert reaching(numbers, policy) == (1, 1)  # only full is eligible, and it reaches the share
    # Control: pooling every set makes thin eligible on its held-out documents alone.
    every_set = family_numbers(meta, row["by_subclass"], ["thin", "full"], ["rest"], pooled_exclude_sets=())
    assert reaching(every_set, policy) == (1, 2)


def _heldout_member_report(excluded: list[str]) -> dict[str, Any]:
    """Family ``all`` of filing (annual and amendment), on a report that leaves ``excluded`` out
    of its pooled counts. ``ref_no`` is valued on all 40 labelled amendments (ground truth) and
    on none of annual's 2 labelled dev documents; annual's other 40 documents are held-out. On
    the pooled sets annual has 2 documents, under ``family_member_min_docs`` of 3, so only the
    amendment is eligible and ``ref_no`` reaches the quorum of 0.6 (1 of 1). Counting held-out
    makes annual eligible on held-out documents alone, and 1 of 2 misses the quorum."""
    rep = report(pooled_exclude_sets=excluded)
    rep["classes"]["filing"]["fields"]["ref_no"] = field_row(
        "id",
        [],
        {
            "annual": sub_row(0, 2, documents=42, heldout=(40, 0)),
            "amendment": sub_row(40, 40, gt=40, heldout=(20, 20)),
        },
    )
    return rep


def _unites_at(site: str, excluded: list[str], tmp_path: Path) -> bool:
    """Whether ``ref_no`` unites family ``all`` as ``site`` reports it: the derivation's family
    add, the calibration sweep's count of family adds, or ``unites_family`` on a subclass add
    of ``ref_no`` to amendment (with the family's adds capped at 0, so the add stays open)."""
    from mailroom_labels.schema_calibration import calibrate

    sel = with_family("filing", "all", ("annual", "amendment"))
    over: dict[str, Any] = {"family_member_quorum": 0.6}
    if site == "subclass-add":
        sel["classes"]["filing"]["subclasses"]["amendment"] = {
            "add": [{"field": "ref_no", "reason": "r", **SIGNED}]
        }
        over["family_max_adds"] = 0
    inp = inputs(
        rep=_heldout_member_report(excluded),
        selection=sel,
        contracts=frozenset({"filing.ref_no"}),
        evidence_rules=replace(RULES, pooled_exclude_sets=tuple(excluded)),
        **over,
    )
    if site == "derivation":
        derive_into(tmp_path, inp)
        return [a["name"] for a in family_file(tmp_path, "filing", "all")["add"]] == ["ref_no"]
    if site == "calibration":
        (row,) = calibrate(inp, date="2026-12-05")["settings"]
        adds: int = row["family_adds"]
        assert adds in (0, 1)
        return adds == 1
    derive_into(tmp_path, inp)
    return "unites_family" in proposed(tmp_path, "filing", "amendment").get("ref_no", [])


@pytest.mark.parametrize("site", ["derivation", "calibration", "subclass-add"])
def test_family_member_eligibility_leaves_heldout_out_at_every_caller(site: str, tmp_path: Path) -> None:
    """Every caller of ``family_numbers`` (the derivation's family adds, the calibration sweep
    and the subclass add's ``unites_family`` check) passes the excluded sets, so a member never
    reaches ``family_member_min_docs`` on held-out documents alone (owner's ruling of
    2026-12-05). Regression (pre-PR review of the pooled-bars branch): passing
    ``pooled_exclude_sets=()`` at any one call site left every test green."""
    assert _unites_at(site, ["heldout"], tmp_path / "pooled")
    # Control: the same counts on a report that pools held-out do not unite the family.
    assert not _unites_at(site, [], tmp_path / "every-set")


def test_unlabelled_documents_do_not_dilute_a_heldout_share() -> None:
    from mailroom_labels.schema_families import heldout_failing

    policy = derivation_rules().policy
    # 10 of 40 documents labelled, all valued, 5 of them in the 20 held-out documents: valued on
    # every labelled held-out document, never on the 40 labelled ones elsewhere
    row = field_row(
        "name",
        [],
        {
            "sparse": sub_row(10, 10, documents=40, heldout=(20, 5)),
            "rest": sub_row(0, 40, documents=40, heldout=(20, 0)),
        },
    )
    meta = __import__("mailroom_labels.schema_families", fromlist=["field_meta"]).field_meta("c", "f", row)
    assert heldout_failing(meta, row["by_subclass"], "sparse", ["rest"], "heldout", policy) == []
    exact = copy.deepcopy(row["by_subclass"])
    exact["sparse"]["labelled_by_set"] = {"heldout": 50}  # a report that counts them per set wins
    assert "heldout_share_gap" in heldout_failing(meta, exact, "sparse", ["rest"], "heldout", policy)


# --- the held-out minimum, resampled per-set labels and schema subclass names ---------------


def _heldout_row(h_labelled: int, h_valued: int) -> dict[str, Any]:
    """A subclass valued on every labelled document, ``h_labelled`` of them in the 20 held-out
    documents (the report counts labelled documents per set), against a rest of the class that
    never has the value."""
    sparse = sub_row(20 + h_valued, 20 + h_labelled, documents=40, heldout=(20, h_valued))
    sparse["labelled_by_set"] = {"calibration": 0, "dev": 20, "heldout": h_labelled}
    return field_row("name", [], {"sparse": sparse, "rest": sub_row(0, 40, documents=40, heldout=(20, 0))})


@pytest.mark.parametrize(
    ("h_labelled", "expected"), [(0, ["heldout_too_few"]), (9, ["heldout_too_few"]), (10, [])]
)
def test_heldout_replication_needs_its_minimum_of_labelled_documents(
    h_labelled: int, expected: list[str]
) -> None:
    from mailroom_labels.schema_families import field_meta, heldout_failing

    row = _heldout_row(h_labelled, h_labelled)
    meta = field_meta("c", "f", row)
    policy = derivation_rules().policy
    assert heldout_failing(meta, row["by_subclass"], "sparse", ["rest"], "heldout", policy, 10) == expected


def test_heldout_min_labelled_must_be_a_positive_count() -> None:
    for bad in (0, -1, 2.5, "10", True):
        with pytest.raises(ConfigError, match="heldout_min_labelled"):
            derivation_rules(heldout_min_labelled=bad)
    raw = copy.deepcopy(DERIVATION_RAW)
    del raw["heldout_min_labelled"]
    with pytest.raises(ConfigError, match="missing key 'heldout_min_labelled'"):
        parse_derivation_rules(raw, name="derivation-rules.yaml", digest="d" * 64)


@given(
    valued=st.integers(0, 15),
    extra_labelled=st.integers(0, 15),
    unlabelled_heldout=st.integers(0, 20),
    seed=st.integers(0, 2**16),
)
def test_a_resample_counts_labelled_documents_per_set_when_the_report_does(
    valued: int, extra_labelled: int, unlabelled_heldout: int, seed: int
) -> None:
    """With ``labelled_by_set`` in the row, a resample draws labelled and unlabelled documents
    per set from it and counts its own, so the held-out check sees no dilution in resamples
    either; a set with no labelled document never gains one."""
    from mailroom_labels.schema_families import resample_row, rng_for

    labelled = valued + extra_labelled
    documents = labelled + unlabelled_heldout
    row = sub_row(valued, labelled, documents=documents, heldout=(unlabelled_heldout, 0))
    row["labelled_by_set"] = {"calibration": 0, "dev": labelled, "heldout": 0}
    a = resample_row(row, rng_for(seed, "c", "f", "s"))
    assert a["labelled"] == sum(a["labelled_by_set"].values())
    assert a["labelled_by_set"]["heldout"] == 0  # nothing labelled there to draw
    assert all(a["labelled_by_set"][s] <= a["documents_by_set"][s] for s in a["documents_by_set"])
    assert a["valued"] <= a["labelled"]


def test_a_resample_draws_values_from_the_counted_tiers_only() -> None:
    """A value in an uncounted tier is in ``valued_by_set_by_tier`` but not in
    ``valued_by_set``: the resample must not draw it as a valued cell as well as count its
    document among the set's not-valued ones (weighting it twice)."""
    from mailroom_labels.schema_families import resamples

    # 20 dev documents: 10 valued in ground truth (counted), 10 valued in silver (not counted).
    row = {
        "documents": 20,
        "documents_by_set": {"calibration": 0, "dev": 20, "heldout": 0},
        "labelled": 10,
        "valued": 10,
        "labelled_by_set": {"calibration": 0, "dev": 10, "heldout": 0},
        "valued_by_tier": tiers(10, 10),
        "valued_by_set": {"calibration": 0, "dev": 10, "heldout": 0},
        "valued_by_set_by_tier": {"calibration": tiers(0), "dev": tiers(10, 10), "heldout": tiers(0)},
        "dominant_share": 0.2,
    }
    draws = [d["s"] for d in resamples("c", "f", {"s": row}, 400, 7, ("ground_truth",))]
    assert all(d["valued_by_tier"]["silver"] == 0 for d in draws)
    assert all(d["valued"] == sum(d["valued_by_set"].values()) <= d["labelled"] for d in draws)
    mean = sum(d["valued"] for d in draws) / len(draws)
    assert 9.0 < mean < 11.0  # 10 of 20 valued, not 20 of 30 weights (about 13.3)


def test_a_resample_keeps_excluded_sets_out_of_its_pooled_counts() -> None:
    """Regression (MAUD/CUAD plan, Task 0): the report leaves held-out out of its pooled counts,
    so a resample drawing a held-out document counts it in that set's columns only; else every
    calibration view would pool held-out again while the observed view does not."""
    from mailroom_labels.schema_families import resamples

    # 20 documents: dev 10 (5 valued, 5 labelled absent), heldout 10 (all valued); pooled is dev.
    row = {
        "documents": 20,
        "documents_by_set": {"dev": 10, "heldout": 10},
        "labelled": 10,
        "valued": 5,
        "labelled_by_set": {"dev": 10, "heldout": 10},
        "valued_by_tier": tiers(5),
        "valued_by_set": {"dev": 5, "heldout": 10},
        "valued_by_set_by_tier": {"dev": tiers(5), "heldout": tiers(10)},
        "dominant_share": 0.5,
    }
    draws = [d["s"] for d in resamples("c", "f", {"s": row}, 200, 3, pooled_exclude_sets=("heldout",))]
    assert all(d["valued"] == d["valued_by_set"]["dev"] == sum(d["valued_by_tier"].values()) for d in draws)
    assert all(d["labelled"] == d["labelled_by_set"]["dev"] for d in draws)
    assert any(d["valued_by_set"]["heldout"] for d in draws)  # held-out is still drawn, per set
    shares = [d["valued"] / d["labelled"] for d in draws if d["labelled"]]
    assert 0.4 < sum(shares) / len(shares) < 0.6  # dev's 5 of 10, not 15 of 20


def test_a_report_counted_by_other_subclass_names_is_refused(tmp_path: Path) -> None:
    from mailroom_labels.subclass_names import SubclassNames

    inp = inputs()
    renamed = DerivationInputs(
        **{
            **inp.__dict__,
            "subclass_names": SubclassNames(ref={"name": "subclass-names.yaml", "sha256": "n" * 64}),
        }
    )
    with pytest.raises(ConfigError, match="subclass names"):
        plan_lineages(renamed, tmp_path)
    rep = report(subclass_names={"name": "subclass-names.yaml", "sha256": "n" * 64})
    agreeing = DerivationInputs(**{**renamed.__dict__, "report": rep})
    plan_lineages(agreeing, tmp_path)  # the same file on both sides is accepted
    with pytest.raises(ConfigError, match="subclass_names is not a mapping"):
        plan_lineages(DerivationInputs(**{**inp.__dict__, "report": report(subclass_names="x")}), tmp_path)


def test_an_effective_schema_accepts_the_dataset_spelling(tmp_path: Path) -> None:
    """``subclass-names.yaml`` beside the lineages lets a caller name a subclass as the dataset
    files it: a dataset spelling reads as its schema name; an unknown spelling still falls back
    to the core."""
    derive_into(tmp_path)
    (tmp_path / "subclass-names.yaml").write_text(
        "schema: mailroom-labels/subclass-names/v1\nclasses:\n  letter:\n    E-Mail: email\n",
        encoding="utf-8",
    )
    lineages = load_lineages(tmp_path)
    eff = lineages.effective_schema("letter", "E-Mail")
    assert eff.id == "letter/email@v1" and not eff.warnings
    assert eff == lineages.effective_schema("letter", "email")
    assert lineages.effective_schema("letter", "Email").warnings


def test_the_committed_corporate_add_ons_show_every_check_they_fail() -> None:
    """The four-check bar (merger and contract design, section 2), re-checked on the committed
    corporate record add-ons: none has a signed-off rationale or stability, each subclass holds
    too few labelled held-out documents to replicate on (0 to 8 against 10), and every one but
    instrument_kind now has a field contract (PR #24)."""
    folder = ROOT / "config/clients/mailroom-dataset/extraction-schema/corporate_record"
    no_contract = []
    seen = 0
    for path in sorted(folder.glob("*.v1.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        for cand in raw.get("candidates") or []:
            seen += 1
            assert {"heldout_too_few", "unstable", "no_rationale", "not_signed_off"} <= set(
                cand["blocked_by"]
            ), (path.name, cand["field"])
            assert cand["stability"] == 0
            assert cand["evidence"]["labelled_heldout"] < 10
            if "no_contract" in cand["blocked_by"]:
                no_contract.append(cand["field"])
    assert seen == 8
    assert no_contract == ["instrument_kind"]


def test_contract_keys_read_with_the_profile_go_through_the_validating_loader() -> None:
    """With the profile, the committed contracts file is read by the field contracts loader
    (PR #24): its keys and sha256 are the loader's, and a contract for a field the profile lacks
    fails instead of counting."""
    from mailroom_labels.contracts import load_contracts
    from mailroom_labels.profile import load_profile

    client = ROOT / "config/clients/mailroom-dataset"
    profile = load_profile(client / "profile.yaml")
    path = client / "extraction-schema/contracts.yaml"
    keys, ref = load_contract_keys(path, profile)
    loaded = load_contracts(path, profile)
    assert keys == frozenset(loaded.keys()) and ref == {"name": "contracts.yaml", "sha256": loaded.sha256}
    assert "corporate_record.trustee" in keys


def test_a_contract_for_a_field_the_profile_lacks_fails_with_the_profile(tmp_path: Path) -> None:
    from mailroom_labels.profile import load_profile

    client = ROOT / "config/clients/mailroom-dataset"
    raw = yaml.safe_load((client / "extraction-schema/contracts.yaml").read_text(encoding="utf-8"))
    raw["contracts"]["corporate_record.no_such_field"] = raw["contracts"]["corporate_record.trustee"]
    path = tmp_path / "contracts.yaml"
    path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    assert "corporate_record.no_such_field" in load_contract_keys(path)[0]  # the key-only reader counts it
    with pytest.raises(ConfigError, match="no_such_field"):
        load_contract_keys(path, load_profile(client / "profile.yaml"))


def test_derive_schemas_refuses_a_date_that_is_not_a_date(capsys: pytest.CaptureFixture[str]) -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "derive_schemas_date", ROOT / "packages/labels/scripts/derive_schemas.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with pytest.raises(SystemExit) as exc:
        module.main(["--calibrate", "--date", "not a date"])
    assert exc.value.code == 2 and "YYYY-MM-DD" in capsys.readouterr().err
