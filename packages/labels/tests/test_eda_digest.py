"""mailroom_labels.eda.config and .digest, and packages/labels/scripts/label_eda_report.py.

Guards: the EDA settings refuse a malformed file; the committed digest equals a fresh build of
its own inputs; the schema view lists only the selected families; subclass profiles read the
derivation rules' thresholds; the digest counts no held-out document and reproduces the
cross-checked numbers of the 2026-12-05 schema EDA (306 CUAD contracts without held-out,
channel's Post-Termination Services failing on lift 1.445, shown as 1.45, 93 mergers, demand
action_items 24 of 43 at lift 1.44); the script's ``--check`` fails on a missing or stale
digest and writes nothing.
"""

from __future__ import annotations

import dataclasses
import importlib.util
import json
import re
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

from mailroom_labels.eda.config import load_eda_config, parse_eda_config
from mailroom_labels.eda.data import client_paths, schema_subclasses
from mailroom_labels.eda.digest import EdaInputs, build_digest, eda_inputs, render_digest_markdown
from mailroom_labels.errors import ConfigError
from mailroom_labels.evidence import report_json

ROOT = Path(__file__).resolve().parents[3]
PATHS = client_paths(ROOT)
SUBCLASSES = schema_subclasses(PATHS)
DATE = "2026-12-08"
DIGEST_JSON = PATHS.reports / f"label-eda-{DATE}.json"
DIGEST_MD = PATHS.reports / f"label-eda-{DATE}.md"


def _raw() -> dict[str, Any]:
    return dict(yaml.safe_load(PATHS.eda_config.read_text(encoding="utf-8")))


def _hypothesis(raw: dict[str, Any], **change: Any) -> dict[str, Any]:
    """The settings with contract's licensing_ip members or its subclass adds replaced."""
    contract = dict(raw["family_hypotheses"]["contract"])
    if "members" in change:
        families = dict(contract["families"])
        families["licensing_ip"] = families["licensing_ip"] | {"members": change["members"]}
        contract["families"] = families
    if "subclass_adds" in change:
        contract["subclass_adds"] = change["subclass_adds"]
    return raw | {"family_hypotheses": raw["family_hypotheses"] | {"contract": contract}}


def _without(key: str) -> dict[str, Any]:
    raw = _raw()
    del raw[key]
    return raw


@pytest.mark.parametrize(
    ("edit", "problem"),
    [
        (lambda r: r | {"schema": "other/v1"}, "schema must be"),
        (lambda r: r | {"completeness_bands": [0.8, 0.95, 0.99]}, "highest first"),
        (lambda r: r | {"surprise": 1}, "unknown keys"),
        (lambda r: r | {"format_types": "date"}, "format_types: must be a list of names"),
        (lambda r: _without("maud"), "missing keys"),
        (lambda r: r | {"cooccurrence": r["cooccurrence"] | {"min_share": 0.99}}, "below max_share"),
        (
            lambda r: (
                r
                | {
                    "family_hypotheses": {
                        "contract": r["family_hypotheses"]["contract"]
                        | {
                            "families": {
                                "one": {"members": ["ip"], "adds": []},
                                "two": {"members": ["ip"], "adds": []},
                            }
                        }
                    }
                }
            ),
            "in two families",
        ),
        (lambda r: r | {"clause_fields": {"contract": {"field": "x", "kind": "ledger"}}}, "kind one of"),
        # the share gap and lift are the derivation rules' family thresholds, never a copy here
        (lambda r: r | {"subclass_profile": r["subclass_profile"] | {"min_lift": 1.5}}, "subclass_profile"),
        (
            lambda r: _hypothesis(r, members=["ip", "licence"]),
            "'licence' is not a schema subclass of contract",
        ),
        (lambda r: _hypothesis(r, subclass_adds={"distribution": "Warranty Duration"}), "'distribution'"),
        (
            lambda r: r | {"family_hypotheses": {"contracts": _raw()["family_hypotheses"]["contract"]}},
            "not a class",
        ),
    ],
    ids=[
        "schema",
        "bands-order",
        "unknown-key",
        "format-types-not-a-list",
        "missing-key",
        "share-band",
        "two-families",
        "clause-kind",
        "copied-derivation-threshold",
        "member-typo",
        "subclass-add-typo",
        "class-typo",
    ],
)
def test_the_eda_settings_refuse_a_malformed_file(edit: Any, problem: str) -> None:
    with pytest.raises(ConfigError) as caught:
        parse_eda_config(edit(_raw()), name="label-eda.yaml", digest="0" * 64, subclasses=SUBCLASSES)
    assert problem in str(caught.value)


def test_the_committed_settings_load() -> None:
    config = load_eda_config(PATHS.eda_config, subclasses=SUBCLASSES)
    assert set(config.clause_fields) == {"contract", "merger_agreement"}
    assert set(config.family_hypotheses) == {"contract", "merger_agreement"}


@lru_cache(maxsize=1)
def committed() -> dict[str, Any]:
    return dict(json.loads(DIGEST_JSON.read_text(encoding="utf-8")))


@lru_cache(maxsize=1)
def inputs() -> EdaInputs:
    report = PATHS.reports / committed()["field_evidence_report"]["name"]
    return eda_inputs(ROOT, committed()["revision"]["name"], evidence_report=report)


@lru_cache(maxsize=1)
def fresh() -> dict[str, Any]:
    return build_digest(inputs(), DATE)


@pytest.mark.parametrize("raised_field", ["min_lift", "min_share_gap"])
def test_subclass_profiles_read_the_derivation_rules_family_thresholds(raised_field: str) -> None:
    """The share gap and lift a subclass profile needs are derivation-rules.yaml's
    family_min_share_gap and family_min_lift: raising the lift there leaves only items with no
    lift (absent outside the subclass), and raising the gap to 1 (which only an item in every
    document of a subclass and none outside it could reach) empties every profile."""
    base = inputs()
    listed = [
        i for p in fresh()["classes"]["contract"]["clauses"]["subclass_profiles"].values() for i in p["items"]
    ]
    assert listed  # positive control: the committed thresholds list items
    raised_to = Fraction(1000) if raised_field == "min_lift" else Fraction(1)
    policy = dataclasses.replace(base.derivation.policy, **{raised_field: raised_to})
    raised = dataclasses.replace(base, derivation=dataclasses.replace(base.derivation, policy=policy))
    profiles = build_digest(raised, DATE)["classes"]["contract"]["clauses"]["subclass_profiles"]
    items = [i for p in profiles.values() for i in p["items"]]
    if raised_field == "min_lift":
        assert all(i["lift"] is None for i in items)
    else:
        assert items == []


def test_the_committed_digest_matches_a_fresh_build() -> None:
    digest = fresh()
    assert DIGEST_JSON.read_text(encoding="utf-8") == report_json(digest)
    assert DIGEST_MD.read_text(encoding="utf-8") == render_digest_markdown(digest)


def test_the_digest_counts_no_held_out_document() -> None:
    d = committed()
    assert d["excluded_sets"] == d["evidence_rules"]["pooled_exclude_sets"] == ["heldout", "heldout-retired"]
    assert not set(d["counted_sets"]) & set(d["excluded_sets"])
    for cls, c in d["classes"].items():
        assert set(c["overview"]["documents_by_set"]) == set(d["counted_sets"]), cls
        for sub in c["segments"].values():
            assert set(sub["by_set"]) == set(d["counted_sets"]), cls


def test_the_digest_reproduces_the_cross_checked_schema_eda_numbers() -> None:
    c = committed()["classes"]
    assert c["contract"]["clauses"]["annotated"] == 306
    channel = {a["item"]: a for a in c["contract"]["families"]["channel"]["named_adds"]}
    pts = channel["Post-Termination Services"]
    assert (pts["lift"], pts["passes"]) == (1.445, False) and "family_lift" in pts["failing"]
    assert c["merger_agreement"]["overview"]["documents"] == 93
    demand = next(a for a in c["correspondence"]["subclass_adds"] if a["subclass"] == "demand")
    assert (demand["valued"], demand["labelled"], round(demand["lift"], 2)) == (24, 43, 1.44)


def test_the_schema_view_lists_only_the_families_the_selection_names() -> None:
    """Regression: every ``families/*`` lineage file was listed, so a family the selection
    dropped (corporate_record's certified_records) showed as current with no members."""
    from mailroom_labels.extraction_schema import load_selection
    from mailroom_labels.profile import load_profile

    selection = load_selection(PATHS.selection, load_profile(PATHS.profile))
    for cls, c in fresh()["classes"].items():
        if not c["schema"]["lineages"]:
            continue
        families = c["schema"]["families"]
        selected = selection.classes[cls].families
        assert set(families) == set(selected), cls
        for fam, body in families.items():
            assert body["members"] == sorted(selected[fam].members), (cls, fam)


def test_the_committed_digest_holds_no_machine_path() -> None:
    pattern = re.compile(r"/(home|Users|tmp|private|var/folders|mnt)/|[A-Z]:\\\\")
    for path in (DIGEST_JSON, DIGEST_MD):
        assert not pattern.search(path.read_text(encoding="utf-8")), path.name


def _script() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "label_eda_report_under_test", ROOT / "packages/labels/scripts/label_eda_report.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_check_fails_on_a_missing_or_stale_digest_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    script = _script()
    monkeypatch.setattr(script, "build", lambda args: ('{"x": 1}\n', "# x\n"))
    argv = ["--date", DATE, "--out-dir", str(tmp_path)]
    assert script.main([*argv, "--check"]) == 1 and list(tmp_path.iterdir()) == []
    assert script.main(argv) == 0
    assert script.main([*argv, "--check"]) == 0
    (tmp_path / f"label-eda-{DATE}.md").write_text("# edited\n", encoding="utf-8")
    assert script.main([*argv, "--check"]) == 1
    assert "DIFFERS" in capsys.readouterr().out
