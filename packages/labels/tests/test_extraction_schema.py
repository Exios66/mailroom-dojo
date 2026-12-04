"""Extraction schema lineages (gold gate plan, step G2): the derivation is deterministic and
byte-identical; a core change without re-derived subclass files fails the check; an exclude
without evidence fails; a subclass add without every owner-ruled check stays proposed; a second add
fails under the cap; families, their rules, the bootstrap and the calibration sweep behave as the
merger and contract design, section 2, says; planted evidence just under
and just over the exclude share gives exclude and keep; a subclass with no lineage file gets the
class core with a warning (review focus 1); the log's chain verifies and an edited, dropped or
reordered line fails; a refreshed report re-derives to a logged next version, never an edit; the
committed lineages are current."""

from __future__ import annotations

import copy
import shutil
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
    "family_min_members_reaching": 2,
    "family_max_adds": 3,
    "heldout_set": "heldout",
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
            "family_min_members_reaching": [2],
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
        "sets": SETS,
        "evidence_rules": {"sha256": RULES.sha256, "contracts": {"name": "contracts.yaml", "sha256": None}},
        "classes": {"letter": {"fields": letter_fields()}, "filing": {"fields": filing_fields()}},
    }
    out.update(over)
    return out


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
    prof: Any = None,
    **rules_over: Any,
) -> DerivationInputs:
    prof = prof or synthetic_profile()
    sel = parse_selection(
        copy.deepcopy(selection or SELECTION_RAW), name="schema-selection.yaml", digest="s" * 64, profile=prof
    )
    rep = rep or report()
    if contracts_sha is not None:
        rep["evidence_rules"]["contracts"]["sha256"] = contracts_sha
    return DerivationInputs(
        report=rep,
        report_ref={"name": "field-evidence-test.json", "sha256": "r" * 64},
        evidence_rules=RULES,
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


def _script() -> Any:
    import importlib.util

    spec = importlib.util.spec_from_file_location("derive_schemas_script", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_committed_lineages_are_current(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _script()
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
    rep["classes"]["filing"]["fields"]["signers"]["by_subclass"]["amendment"] = sub_row(40, 40, gt=40)
    derive_into(
        tmp_path, inputs(rep=rep, selection=with_add("signers"), contracts=frozenset({"filing.signers"}))
    )
    assert proposed(tmp_path, "filing", "amendment") == {
        "signers": ["heldout_share_gap", "heldout_lift", "unstable"]
    }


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
    assert [(c["field"], c["blocked_by"]) for c in email["candidates"]] == [
        (
            "action_items",
            ["free_text", "unconfirmed_by_truth", "heldout_share_gap", "heldout_lift", "no_contract"],
        )
    ]
    assert "action_items" not in load_lineages(tmp_path).effective_schema("letter", "email").field_names


# --- inputs that do not agree ---------------------------------------------------------------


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


@pytest.mark.parametrize("edit", ["edit", "drop", "swap", "renumber"])
def test_the_log_chain_detects_an_edited_dropped_or_reordered_line(tmp_path: Path, edit: str) -> None:
    """``renumber`` gives line 3 the wrong seq and re-chains every prev, so only seq can tell."""
    import json as _json
    from hashlib import sha256 as _sha256

    from mailroom_labels.extraction_schema import canonical_json

    derive_into(tmp_path)
    log = tmp_path / LOG_NAME
    lines = log.read_text().splitlines()
    assert read_log(log)[1] == []
    if edit == "edit":
        lines[2] = lines[2].replace('"date":"2026-12-04"', '"date":"2026-12-03"')
    elif edit == "drop":
        del lines[2]
    elif edit == "swap":
        lines[1], lines[2] = lines[2], lines[1]
    else:
        prev = None
        for i, line in enumerate(lines):
            entry = {**_json.loads(line), "prev": prev}
            if i == 2:
                entry["seq"] = 9
            lines[i] = canonical_json(entry)
            prev = _sha256(lines[i].encode()).hexdigest()
    log.write_text("\n".join(lines) + "\n")
    assert read_log(log)[1], "the chain must break"
    assert check_lineages(plan_lineages(inputs(), tmp_path), tmp_path)
    with pytest.raises(ConfigError):
        write_lineages([], tmp_path, date="2026-12-05")


@pytest.mark.parametrize("cut", [10, 1], ids=["mid_line", "at_the_newline"])
def test_a_torn_last_log_line_is_refused_and_never_appended_to(tmp_path: Path, cut: int) -> None:
    """Regression (G2 review, finding 1): a log torn exactly at its final newline read as intact,
    and the next write appended onto that line, corrupting a committed entry."""
    derive_into(tmp_path)
    log = tmp_path / LOG_NAME
    torn = log.read_bytes()[:-cut]
    log.write_bytes(torn)
    assert any("torn" in p for p in read_log(log)[1])
    sel = copy.deepcopy(SELECTION_RAW)
    sel["classes"]["letter"]["core"] = sel["classes"]["letter"]["core"][:2]
    with pytest.raises(ConfigError, match="torn"):
        write_lineages(plan_lineages(inputs(selection=sel), tmp_path), tmp_path, date="2026-12-05")
    assert log.read_bytes() == torn


def test_a_stray_file_above_the_next_version_is_refused_not_adopted(tmp_path: Path) -> None:
    """Regression (G2 review, finding 2): an unlogged email.v5 beside a logged v1 was taken for a
    crashed run's output and replaced at v5; versions must run from v1 without a gap."""
    derive_into(tmp_path)
    (tmp_path / "letter/email.v5.yaml").write_text("stray\n")
    sel = copy.deepcopy(SELECTION_RAW)
    sel["classes"]["letter"]["core"] = sel["classes"]["letter"]["core"][:2]
    with pytest.raises(ConfigError, match="not the next version"):
        plan_lineages(inputs(selection=sel), tmp_path)
    assert (tmp_path / "letter/email.v5.yaml").read_text() == "stray\n"
    gap = "letter/email: versions must run from v1 without a gap; missing v2, v3, v4"
    assert gap in check_lineages([], tmp_path)
    with pytest.raises(ConfigError, match="without a gap"):
        load_lineages(tmp_path)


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


@pytest.mark.parametrize("bad", ["4 Dec 2026", "2026-12-04\n", "../../2026-12-04"])
def test_a_bad_date_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bad: str) -> None:
    """Regression (G2 review, finding 9): a date with a trailing newline passed the ``$`` match,
    and ``--calibrate --date`` went unchecked into the report's file name."""
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        write_lineages(plan_lineages(inputs(), tmp_path), tmp_path, date=bad)
    module = _script()
    monkeypatch.setattr(module, "run_calibration", lambda _args: 0)  # never reached
    with pytest.raises(SystemExit) as exit_info:
        module.main(["--calibrate", "--date", bad, "--reports", str(tmp_path)])
    assert exit_info.value.code == 2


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


@pytest.mark.parametrize("edit", ["not_a_field_entry", "duplicate_key"])
def test_a_malformed_previous_version_is_named_when_a_change_is_logged(tmp_path: Path, edit: str) -> None:
    """Regression (G2 review, finding 14): the log's ``change`` read the previous version with a
    loader that takes the last of two equal keys and reported a bad entry as a malformed report."""
    derive_into(tmp_path)
    path = tmp_path / "letter/email.v1.yaml"
    if edit == "not_a_field_entry":
        _rewrite(path, lambda raw: raw.update(effective=[5]))
    else:
        path.write_text(path.read_text() + "effective: []\n")
    rep = report()
    rep["classes"]["letter"]["fields"]["sent_on"]["by_subclass"]["email"] = sub_row(0, 40)
    with pytest.raises(ConfigError, match="letter/email.v1.yaml"):
        plan_lineages(inputs(rep=rep), tmp_path)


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


def _hostile(case: str) -> Any:
    """Parse or plan one hostile input; each must end in ``ConfigError``, never a raw error."""
    rules = copy.deepcopy(DERIVATION_RAW)
    sel = copy.deepcopy(SELECTION_RAW)
    if case == "unhashable_grid_value":
        rules["calibration"]["grid"]["family_member_quorum"] = [0.5, [1]]
    elif case == "infinite_lift":
        rules["family_min_lift"] = float("inf")
        rules["calibration"]["grid"]["family_min_lift"] = [float("inf")]
    elif case == "rulings_not_a_list":
        sel = with_family(rulings=5)
    elif case == "mixed_key_types":
        sel["classes"]["letter"][1] = "x"
    if case in ("unhashable_grid_value", "infinite_lift"):
        return parse_derivation_rules(rules, name="d", digest="d")
    if case != "nan_dominant_share":
        return parse_selection(sel, name="s", digest="s", profile=synthetic_profile())
    rep = report()
    rep["classes"]["filing"]["fields"]["signers"]["by_subclass"]["amendment"]["dominant_share"] = float("nan")
    return plan_lineages(inputs(rep=rep, selection=with_family()), Path("unused-never-written"))


@pytest.mark.parametrize(
    "case",
    ["unhashable_grid_value", "infinite_lift", "rulings_not_a_list", "mixed_key_types", "nan_dominant_share"],
)
def test_hostile_config_and_report_values_are_config_errors(case: str) -> None:
    """The CLI catches only ``LabelsError``, ``OSError`` and ``ValueError`` (G2 review, finding 8)."""
    with pytest.raises(ConfigError):
        _hostile(case)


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
#
# The family cases run on a three-subclass filing class (annual, amendment, restated): a family
# needs two members and a family field must reach two of them.


def family_profile() -> Any:
    prof = synthetic_profile()
    filing = prof.classes["filing"].model_copy(update={"subclasses": ("annual", "amendment", "restated")})
    return prof.model_copy(update={"classes": {**prof.classes, "filing": filing}})


def family_report() -> dict[str, Any]:
    """filing on three subclasses: entity everywhere; fee (a core field) only on annual filings;
    signers offered by amendment and restated and valued on both; filing_id valued on both and
    no annual filing, silver only; notes_ref likewise on ground truth."""
    rep = report()
    gt = {
        "annual": sub_row(50, 50, gt=50),
        "amendment": sub_row(50, 50, gt=50),
        "restated": sub_row(50, 50, gt=50),
    }
    both = {"heldout": (20, 20)}
    rep["classes"]["filing"]["fields"] = {
        "entity": field_row("name", [], gt),
        "fee": field_row(
            "money",
            [],
            {"annual": sub_row(40, 40, gt=40), "amendment": sub_row(0, 40), "restated": sub_row(0, 40)},
        ),
        "kind": field_row(
            "label", [], {s: sub_row(40, 40, gt=40) for s in ("annual", "amendment", "restated")}
        ),
        "signers": field_row(
            "entity_list:name",
            [],
            {"amendment": sub_row(40, 40, gt=40, **both), "restated": sub_row(40, 40, gt=40, **both)},
            scope="subclass",
            offered_by=["amendment", "restated"],
        ),
        "filing_id": field_row(
            "id",
            ["unconfirmed_by_truth"],
            {
                "annual": sub_row(0, 40),
                "amendment": sub_row(40, 40, **both),
                "restated": sub_row(40, 40, **both),
            },
        ),
        "notes_ref": field_row(
            "id",
            [],
            {
                "annual": sub_row(0, 40),
                "amendment": sub_row(40, 40, gt=40, **both),
                "restated": sub_row(30, 40, gt=30, heldout=(20, 15)),
            },
        ),
    }
    return rep


def with_family(
    members: tuple[str, ...] = ("amendment", "restated"), name: str = "amended", **extra: Any
) -> dict[str, Any]:
    sel = copy.deepcopy(SELECTION_RAW)
    sel["classes"]["filing"]["core"] = [{"field": "entity", "reason": "r"}, {"field": "fee", "reason": "r"}]
    sel["classes"]["filing"]["subclasses"] = {}
    sel["classes"]["filing"]["families"] = {name: {"members": list(members), "reason": "r", **extra}}
    return sel


def family_inputs(selection: dict[str, Any] | None = None, **kw: Any) -> DerivationInputs:
    return inputs(
        selection=selection or with_family(),
        rep=kw.pop("rep", None) or family_report(),
        prof=family_profile(),
        **kw,
    )


def family_file(directory: Path, name: str = "amended") -> dict[str, Any]:
    out: dict[str, Any] = yaml.safe_load((directory / f"filing/families/{name}.v1.yaml").read_text())
    return out


def test_the_script_picks_a_family_add_and_members_derive_from_the_family(tmp_path: Path) -> None:
    contracts = frozenset({"filing.signers"})
    derive_into(tmp_path, family_inputs(contracts=contracts))
    fam = family_file(tmp_path)
    assert fam["base"]["id"] == "filing/core@v1" and fam["members"] == ["amendment", "restated"]
    assert [(a["name"], a["status"], a["contract"]) for a in fam["add"]] == [
        ("signers", "confirmed", "filing.signers")
    ]
    assert fam["add"][0]["family_measures"]["lift"] is None  # nothing outside is valued
    assert fam["add"][0]["stability"] == 1.0
    assert "reaching 0.3 in 2 of 2 members" in fam["add"][0]["reason"]  # a decimal, never "3/10"
    lineages = load_lineages(tmp_path)
    eff = lineages.effective_schema("filing", "amendment")
    assert eff.family == "amended"
    assert [(f.name, f.origin) for f in eff.fields] == [("entity", "core"), ("signers", "family")]
    sub = yaml.safe_load((tmp_path / "filing/amendment.v1.yaml").read_text())
    assert sub["base"]["id"] == "filing/families/amended@v1" and sub["family"] == "amended"
    # a subclass outside every family still derives from the core
    assert lineages.effective_schema("filing", "annual").field_names == ("entity", "fee")
    assert check_lineages(plan_lineages(family_inputs(contracts=contracts), tmp_path), tmp_path) == []
    entries, _ = read_log(tmp_path / LOG_NAME)
    assert [e["added"] for e in entries if e["lineage"] == "filing/families/amended"] == [["signers"]]


def test_a_uniting_field_without_a_contract_is_a_family_candidate(tmp_path: Path) -> None:
    derive_into(tmp_path, family_inputs())
    fam = family_file(tmp_path)
    assert fam["add"] == []
    assert ("signers", ["no_contract"]) in [(c["field"], c["blocked_by"]) for c in fam["candidates"]]


def test_a_family_add_must_pass_every_evidence_rule_unless_the_owner_ruled_it_in(tmp_path: Path) -> None:
    contracts = frozenset({"filing.filing_id"})
    derive_into(tmp_path / "plain", family_inputs(contracts=contracts))
    fam = family_file(tmp_path / "plain")
    assert fam["add"] == []
    assert ("filing_id", ["unconfirmed_by_truth"]) in [
        (c["field"], c["blocked_by"]) for c in fam["candidates"]
    ]
    ruling = {"field": "filing_id", "date": "2026-12-04", "ruling": "provisional until a gold gate round"}
    derive_into(tmp_path / "ruled", family_inputs(with_family(rulings=[ruling]), contracts=contracts))
    fam = family_file(tmp_path / "ruled")
    assert [(a["name"], a["status"]) for a in fam["add"]] == [("filing_id", "provisional")]
    assert fam["add"][0]["owner_ruling"] == {
        "date": "2026-12-04",
        "text": "provisional until a gold gate round",
    }
    eff = load_lineages(tmp_path / "ruled").effective_schema("filing", "amendment")
    assert eff.provisional_fields == ("filing_id",)


def test_family_adds_are_capped_in_rank_order(tmp_path: Path) -> None:
    contracts = frozenset({"filing.signers", "filing.notes_ref"})
    derive_into(tmp_path, family_inputs(contracts=contracts, family_max_adds=1))
    fam = family_file(tmp_path)
    # both reach both members with nothing valued outside; signers has the higher share
    assert [a["name"] for a in fam["add"]] == ["signers"]
    assert ("notes_ref", ["family_max_adds"]) in [(c["field"], c["blocked_by"]) for c in fam["candidates"]]


def test_a_field_one_member_has_does_not_unite_the_family(tmp_path: Path) -> None:
    rep = family_report()
    rep["classes"]["filing"]["fields"]["notes_ref"]["by_subclass"]["restated"] = sub_row(0, 40)
    derive_into(tmp_path, family_inputs(rep=rep, contracts=frozenset({"filing.notes_ref"})))
    blocked = {c["field"]: c["blocked_by"] for c in family_file(tmp_path)["candidates"]}
    assert "notes_ref" not in [a["name"] for a in family_file(tmp_path)["add"]]
    assert "notes_ref" not in blocked  # it does not unite, so it is not even a candidate


def test_an_unstable_family_add_stays_a_candidate(tmp_path: Path) -> None:
    rep = family_report()
    # at the very edge of the gap: 16 of 40 per member (0.4) against 10 of 40 outside (0.25)
    by_sub = rep["classes"]["filing"]["fields"]["notes_ref"]["by_subclass"]
    by_sub["annual"] = sub_row(10, 40, gt=10)
    for sub in ("amendment", "restated"):
        by_sub[sub] = sub_row(16, 40, gt=16, heldout=(20, 8))
    derive_into(tmp_path, family_inputs(rep=rep, contracts=frozenset({"filing.notes_ref"})))
    fam = family_file(tmp_path)
    cand = {c["field"]: c for c in fam["candidates"]}
    assert fam["add"] == [] and cand["notes_ref"]["blocked_by"] == ["unstable"]
    assert cand["notes_ref"]["stability"] < 0.8


def test_a_family_excludes_a_core_field_every_member_lacks(tmp_path: Path) -> None:
    derive_into(tmp_path, family_inputs())
    fam = family_file(tmp_path)
    assert [e["field"] for e in fam["exclude"]] == ["fee"]
    sub = yaml.safe_load((tmp_path / "filing/amendment.v1.yaml").read_text())
    assert sub["exclude"] == []  # excluded once, at the family
    lineages = load_lineages(tmp_path)
    assert lineages.effective_schema("filing", "amendment").field_names == ("entity",)
    assert lineages.effective_schema("filing", "annual").field_names == ("entity", "fee")


def test_a_member_that_is_not_offered_a_family_field_excludes_it(tmp_path: Path) -> None:
    sel = with_family(("annual", "amendment", "restated"), "all")
    derive_into(tmp_path, family_inputs(sel, contracts=frozenset({"filing.signers"})))
    assert [a["name"] for a in family_file(tmp_path, "all")["add"]] == ["signers"]
    annual = yaml.safe_load((tmp_path / "filing/annual.v1.yaml").read_text())
    assert [(e["field"], e["rule"]) for e in annual["exclude"]] == [("signers", "not_offered")]
    assert "signers" not in load_lineages(tmp_path).effective_schema("filing", "annual").field_names


def test_a_subclass_add_that_unites_its_family_is_proposed(tmp_path: Path) -> None:
    sel = with_family()
    sel["classes"]["filing"]["subclasses"] = {
        "amendment": {"add": [{"field": "signers", "reason": "r", **SIGNED}]}
    }
    contracts = frozenset({"filing.signers"})
    # with a contract the script makes signers a family add, so the subclass add is refused
    with pytest.raises(ConfigError, match="its base already has"):
        plan_lineages(family_inputs(sel, contracts=contracts), tmp_path)
    # held out of the family by the cap, the subclass add still belongs in the family
    derive_into(tmp_path, family_inputs(sel, contracts=contracts, family_max_adds=0))
    assert "unites_family" in proposed(tmp_path, "filing", "amendment")["signers"]


@pytest.mark.parametrize(
    ("families", "message"),
    [
        (
            {
                "a": {"members": ["amendment", "annual"], "reason": "r"},
                "b": {"members": ["amendment", "x"], "reason": "r"},
            },
            "already a member",
        ),
        ({"a": {"members": ["memo", "annual"], "reason": "r"}}, "not a subclass"),
        ({"core": {"members": ["annual", "amendment"], "reason": "r"}}, "not core"),
        ({"a": {"members": ["annual"], "reason": "r"}}, "at least two members"),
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
    import hashlib

    derive_into(tmp_path, family_inputs(contracts=frozenset({"filing.signers"})))
    core_sha = hashlib.sha256((tmp_path / "filing/core.v1.yaml").read_bytes()).hexdigest()
    _rewrite(
        tmp_path / "filing/amendment.v1.yaml",
        lambda r: r["base"].update(id="filing/core@v1", sha256=core_sha),
    )
    with pytest.raises(ConfigError, match="base must be the family"):
        load_lineages(tmp_path)


def test_a_subclass_naming_a_family_it_is_not_in_fails_the_load(tmp_path: Path) -> None:
    import hashlib

    derive_into(tmp_path, family_inputs())
    fam_path = tmp_path / "filing/families/amended.v1.yaml"
    _rewrite(fam_path, lambda r: r.update(members=["restated", "annual"]))
    fam_sha = hashlib.sha256(fam_path.read_bytes()).hexdigest()
    _rewrite(tmp_path / "filing/amendment.v1.yaml", lambda r: r["base"].update(sha256=fam_sha))
    with pytest.raises(ConfigError, match="is not a member of family"):
        load_lineages(tmp_path)


def test_a_hand_edited_family_file_fails_the_load(tmp_path: Path) -> None:
    contracts = frozenset({"filing.signers"})
    derive_into(tmp_path, family_inputs(contracts=contracts))
    path = tmp_path / "filing/families/amended.v1.yaml"

    def edit(raw: dict[str, Any]) -> None:
        raw["effective"].append({"name": "kind", "type": "label", "status": "confirmed", "origin": "family"})
        raw["hash"] = schema_hash((f["name"], f["type"]) for f in raw["effective"])

    _rewrite(path, edit)
    with pytest.raises(ConfigError, match="base minus exclude plus add"):
        load_lineages(tmp_path)
    problems = check_lineages(plan_lineages(family_inputs(contracts=contracts), tmp_path), tmp_path)
    assert any("families/amended.v1.yaml" in p for p in problems)


def test_a_family_with_a_stray_file_name_fails_the_load(tmp_path: Path) -> None:
    derive_into(tmp_path, family_inputs())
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

    policy = derivation_rules(family_min_members_reaching=1).policy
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
    # whatever the quorum, a family field must reach two members by default
    floor = derivation_rules().policy
    assert uniting_failing(_numbers("0.5", "0", [(10, "0.5"), (10, None)]), floor) == [
        "family_members_reaching"
    ]
    assert uniting_failing(_numbers("0.5", "0", [(10, "0.5"), (10, "0.4")]), floor) == []


def _entry(name: str, share: str, *, failing: tuple[str, ...] = (), ruled: bool = False) -> Any:
    from mailroom_labels.schema_families import FamilyEntry, field_meta

    meta = field_meta("filing", name, field_row("name", [], {"amendment": sub_row(10, 10)}))
    return FamilyEntry(meta, _numbers(share, "0", [(10, share), (10, share)]), failing, True, ruled)


@pytest.mark.parametrize(
    ("entries", "max_adds", "adds", "candidates"),
    [
        pytest.param(
            [_entry("a", "0.9", failing=("free_text",), ruled=True)],
            3,
            [],
            [("a", ("free_text",))],
            id="a_ruling_never_covers_a_rule_outside_family_ruling_rules",
        ),
        pytest.param(
            [_entry("a", "0.9"), _entry("b", "0.5", ruled=True)],
            1,
            [("b", "confirmed")],
            [("a", ("family_max_adds",))],
            id="ruled_adds_rank_first_under_the_cap",
        ),
    ],
)
def test_family_add_choice(entries: list[Any], max_adds: int, adds: list[Any], candidates: list[Any]) -> None:
    from mailroom_labels.schema_families import choose_family_adds

    policy = derivation_rules(family_max_adds=max_adds).policy
    ruling_rules = frozenset(DERIVATION_RAW["family_ruling_rules"])
    choice = choose_family_adds(entries, policy, ruling_rules)
    assert [(e.meta.name, status) for e, status in choice.adds] == adds
    assert [(e.meta.name, blocked) for e, blocked in choice.candidates] == candidates


def test_family_evidence_says_not_offered_when_no_member_offers_the_field() -> None:
    """Not ``no_truth``: the field cannot be asked of these members at all."""
    from mailroom_labels.schema_families import family_evidence, field_meta

    row = filing_fields()["signers"]  # offered by amendment only
    meta = field_meta("filing", "signers", row)
    assert family_evidence(meta, row["by_subclass"], ["annual"], RULES, frozenset()) == ["not_offered"]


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
    inp = family_inputs(contracts=frozenset({"filing.signers"}), calibration=cal)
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

    # with a member share of 0.30 signers is a family add (two schemas in filing); 1.0 is out of
    # reach at 39 of 40, so that setting has one schema fewer and wins
    grid = {**DERIVATION_RAW["calibration"]["grid"], "family_member_min_share": [0.30, 1.0]}
    rep = family_report()
    for sub in ("amendment", "restated"):
        rep["classes"]["filing"]["fields"]["signers"]["by_subclass"][sub] = sub_row(
            39, 40, gt=39, heldout=(20, 19)
        )
    sel = with_family()
    sel["classes"]["filing"]["core"] = [{"field": "entity", "reason": "r"}]
    cal = {**DERIVATION_RAW["calibration"], "grid": grid}
    inp = family_inputs(sel, rep=rep, contracts=frozenset({"filing.signers"}), calibration=cal)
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
    with pytest.raises(ConfigError, match="family_min_lift must be a finite number of at least 1"):
        derivation_rules(family_min_lift=0.5)


def test_unlabelled_documents_do_not_dilute_a_family_share() -> None:
    from mailroom_labels.schema_families import family_numbers, field_meta

    # 12 valued of 20 labelled in a 58-document member; 0 of 40 labelled outside
    row = field_row(
        "money", [], {"cash": sub_row(12, 20, documents=58), "stock": sub_row(0, 40, documents=40)}
    )
    numbers = family_numbers(field_meta("m", "p", row), row["by_subclass"], ["cash"], ["stock"])
    assert numbers.share == Fraction(12, 20) and numbers.outside == 0
    assert numbers.members == ((58, Fraction(12, 20)),)  # eligible by documents, share by labelled


def test_unlabelled_documents_do_not_dilute_a_heldout_share() -> None:
    from mailroom_labels.schema_families import field_meta, heldout_failing

    policy = derivation_rules().policy
    # 10 of 40 documents labelled; 2 valued among the 20 held-out documents, none elsewhere in
    # the class: over the estimated 5 labelled held-out documents the share is 0.4 (passes),
    # over all 20 held-out documents it would be 0.1 (fails the 0.15 gap)
    row = field_row(
        "name",
        [],
        {
            "sparse": sub_row(10, 10, documents=40, heldout=(20, 2)),
            "rest": sub_row(0, 40, documents=40, heldout=(20, 0)),
        },
    )
    meta = field_meta("c", "f", row)
    assert heldout_failing(meta, row["by_subclass"], "sparse", ["rest"], "heldout", policy) == []
    # a report that counts labelled documents per set for a subclass row is used as it is: 4
    # valued, 2 of them held out, over 18 labelled held-out documents is 0.11 (fails)
    exact = copy.deepcopy(row["by_subclass"])
    exact["sparse"] = sub_row(4, 20, documents=40, heldout=(20, 2))
    assert heldout_failing(meta, exact, "sparse", ["rest"], "heldout", policy) == []  # estimate: 2 of 10
    exact["sparse"]["labelled_by_set"] = {"calibration": 0, "dev": 2, "heldout": 18}
    assert "heldout_share_gap" in heldout_failing(meta, exact, "sparse", ["rest"], "heldout", policy)


def test_a_family_exclude_keeps_a_field_one_member_has() -> None:
    from mailroom_labels.schema_families import family_excludes, field_meta

    # pooled 2 of 110 is under 0.1, but b alone has it on 2 of 10 (at the 10-document minimum)
    row = field_row("date", [], {"a": sub_row(0, 100, documents=100), "b": sub_row(2, 10)})
    assert (
        family_excludes(field_meta("x", "d", row), row["by_subclass"], ["a", "b"], Fraction("0.1"), 10)
        is None
    )


def test_family_adds_rank_by_members_reached_first() -> None:
    from mailroom_labels.schema_families import FamilyEntry, choose_family_adds, field_meta

    policy = derivation_rules(family_max_adds=1).policy
    row = field_row("name", [], {"a": sub_row(1, 1)})
    wide = FamilyEntry(
        field_meta("c", "wide", row), _numbers("0.5", "0", [(10, "0.4"), (10, "0.4"), (10, "0.4")]), (), True
    )
    high = FamilyEntry(
        field_meta("c", "high", row), _numbers("0.9", "0", [(10, "0.9"), (10, "0.9"), (10, "0")]), (), True
    )
    chosen = choose_family_adds([high, wide], policy, frozenset())
    assert [e.meta.name for e, _ in chosen.adds] == ["wide"]  # three members beat two, share aside


def test_different_seeds_draw_different_resamples() -> None:
    from mailroom_labels.schema_families import resamples

    by_sub = {"s": sub_row(30, 60, documents=60)}
    assert resamples("c", "f", by_sub, 20, 1) != resamples("c", "f", by_sub, 20, 2)
    assert resamples("c", "f", by_sub, 20, 1) == resamples("c", "f", by_sub, 20, 1)


def test_a_resample_never_draws_an_uncounted_tier() -> None:
    from mailroom_labels.schema_families import resample_row, rng_for

    row = sub_row(0, 1, documents=40)
    row["valued_by_tier"]["silver"] = 10  # counted elsewhere as not counted: valued stays 0
    row["valued_by_set_by_tier"]["dev"]["silver"] = 10
    out = resample_row(row, rng_for(1, "c", "f", "s"), ["gold", "ground_truth"])
    assert out["valued"] == 0 and out["labelled"] <= 40


@pytest.mark.parametrize(
    ("over", "message"),
    [
        ({"family_min_lift": float("inf")}, "finite"),
        ({"family_member_min_share": float("nan")}, "finite"),
    ],
)
def test_non_finite_policy_numbers_are_config_errors(over: dict[str, Any], message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        derivation_rules(**over)


def test_a_grid_with_unhashable_or_infinite_values_is_a_config_error() -> None:
    for bad in ([1.5, [2]], [1.5, float("inf")]):
        cal = copy.deepcopy(DERIVATION_RAW["calibration"])
        cal["grid"]["family_min_lift"] = bad
        with pytest.raises(ConfigError, match="invalid values"):
            parse_derivation_rules({**DERIVATION_RAW, "calibration": cal}, name="d", digest="d")


def test_a_selection_with_mixed_key_types_is_a_config_error() -> None:
    sel = copy.deepcopy(SELECTION_RAW)
    sel["classes"]["filing"]["subclasses"][5] = {"add": []}
    sel["classes"]["filing"][7] = "x"
    with pytest.raises(ConfigError):
        parse_selection(sel, name="s", digest="s", profile=synthetic_profile())


def test_calibrate_refuses_a_date_that_is_not_a_date(tmp_path: Path) -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("derive_schemas_script_date", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with pytest.raises(SystemExit):
        module.main(["--calibrate", "--date", "x/../../esc", "--reports", str(tmp_path / "r")])
    assert not list(tmp_path.rglob("*.json"))


def test_the_calibration_never_chooses_a_setting_with_an_unstable_add() -> None:
    """At a member share of 0.30 signers (92 of 300 in each member) must reach the share in both
    members, which it does in well under 0.80 of the resamples; the setting at 0.05 keeps it in
    all of them. Both give the same number of schemas, so without the stability rule the current
    (nearer) setting would win."""
    from mailroom_labels.schema_calibration import calibrate

    grid = {**DERIVATION_RAW["calibration"]["grid"], "family_member_min_share": [0.30, 0.05]}
    rep = family_report()
    for member in ("amendment", "restated"):
        rep["classes"]["filing"]["fields"]["signers"]["by_subclass"][member] = sub_row(
            92, 300, documents=300, gt=92, heldout=(150, 46)
        )
    cal = {**DERIVATION_RAW["calibration"], "grid": grid}
    inp = family_inputs(rep=rep, contracts=frozenset({"filing.signers"}), calibration=cal)
    out = calibrate(inp, date="2026-12-04")
    by_value = {r["values"]["family_member_min_share"]: r for r in out["settings"]}
    assert by_value[0.30]["distinct_schemas"] == by_value[0.05]["distinct_schemas"]
    assert by_value[0.30]["stable"] is False and by_value[0.05]["stable"] is True
    assert out["chosen"]["values"]["family_member_min_share"] == 0.05


def test_the_calibration_counts_at_most_subclass_max_adds_per_subclass() -> None:
    from mailroom_labels.schema_calibration import calibrate

    rep = report()
    fields = rep["classes"]["filing"]["fields"]
    fields["seal"] = copy.deepcopy(fields["signers"])  # a second add that passes every check
    inp = inputs(rep=rep, selection=with_add("signers", "amendment", "filing", "seal"))
    out = calibrate(inp, date="2026-12-04")
    assert [r["subclass_adds"] for r in out["settings"]] == [1]
