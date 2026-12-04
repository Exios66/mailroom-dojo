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
}


def derivation_rules(**over: Any) -> Any:
    return parse_derivation_rules({**DERIVATION_RAW, **over}, name="derivation-rules.yaml", digest="d" * 64)


def tiers(silver: int, gt: int = 0, gold: int = 0) -> dict[str, int]:
    return {"gold": gold, "ground_truth": gt, "silver": silver}


def sub_row(
    valued: int, labelled: int, *, documents: int = 60, gt: int = 0, dominant: float = 0.2
) -> dict[str, Any]:
    """One subclass row of a field evidence report: every value in dev, ``gt`` of them ground
    truth and the rest silver."""
    by_tier = tiers(valued - gt, gt)
    return {
        "documents": documents,
        "documents_by_set": {"calibration": 0, "dev": documents, "heldout": 0},
        "labelled": labelled,
        "valued": valued,
        "valued_by_tier": by_tier,
        "valued_by_set": {"calibration": 0, "dev": valued, "heldout": 0},
        "valued_by_set_by_tier": {"calibration": tiers(0), "dev": by_tier, "heldout": tiers(0)},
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
            {"amendment": sub_row(40, 40, gt=40)},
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
    **rules_over: Any,
) -> DerivationInputs:
    prof = synthetic_profile()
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


def with_add(field: str, sub: str = "amendment", cls: str = "filing", *extra: str) -> dict[str, Any]:
    sel = copy.deepcopy(SELECTION_RAW)
    sel["classes"][cls]["subclasses"][sub] = {"add": [{"field": f, "reason": "r"} for f in (field, *extra)]}
    return sel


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


def test_an_add_without_a_contract_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="no field contract"):
        plan_lineages(inputs(selection=with_add("signers")), tmp_path)


def test_an_add_without_evidence_is_refused(tmp_path: Path) -> None:
    sel = copy.deepcopy(SELECTION_RAW)
    sel["classes"]["letter"]["subclasses"]["email"] = {"add": [{"field": "action_items", "reason": "r"}]}
    with pytest.raises(ConfigError, match="fails the evidence rules"):
        plan_lineages(inputs(selection=sel, contracts=frozenset({"letter.action_items"})), tmp_path)


def test_an_add_not_offered_by_the_subclass_is_refused(tmp_path: Path) -> None:
    sel = with_add("signers", "annual")
    with pytest.raises(ConfigError, match="fails the evidence rules"):
        plan_lineages(inputs(selection=sel, contracts=frozenset({"filing.signers"})), tmp_path)


def test_a_second_add_is_refused_under_the_cap(tmp_path: Path) -> None:
    sel = with_add("signers", "amendment", "filing", "kind")
    both = frozenset({"filing.signers", "filing.kind"})
    with pytest.raises(ConfigError, match="over subclass_max_adds 1"):
        plan_lineages(inputs(selection=sel, contracts=both), tmp_path)
    # the cap is policy: raised, both enter
    derive_into(tmp_path, inputs(selection=sel, contracts=both, subclass_max_adds=2))
    eff = load_lineages(tmp_path).effective_schema("filing", "amendment")
    assert eff.field_names == ("entity", "signers", "kind")
    assert eff.provisional_fields == ()


def test_an_add_failing_only_confirmation_is_refused(tmp_path: Path) -> None:
    # the provisional route is for core fields only: a silver-only add never enters
    sel = with_add("filing_id")
    with pytest.raises(ConfigError, match=r"fails the evidence rules \['unconfirmed_by_truth'\]"):
        plan_lineages(inputs(selection=sel, contracts=frozenset({"filing.filing_id"})), tmp_path)


def test_candidates_are_recorded_with_what_blocks_them(tmp_path: Path) -> None:
    derive_into(tmp_path)
    email = yaml.safe_load((tmp_path / "letter/email.v1.yaml").read_text())
    assert [(c["field"], c["blocked_by"]) for c in email["candidates"]] == [
        ("action_items", ["free_text", "unconfirmed_by_truth", "no_contract"])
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
    with pytest.raises(ConfigError, match="core minus exclude plus add"):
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
    with pytest.raises(ConfigError, match="exclude names fields outside the core"):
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
