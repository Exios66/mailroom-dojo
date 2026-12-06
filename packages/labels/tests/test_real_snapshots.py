"""Golden checks on the committed real snapshots (no network): they verify, they resist
tampering, their counts are pinned, and the resolver behaves on real positive controls.

A failing count here means the committed data or the resolver changed: re-run the importers
with ``--check`` and the report script, and update the numbers only for an intended change.
"""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path

import pytest
from typer.testing import CliRunner

from mailroom_labels import label_set_directories, load_label_set, load_profile
from mailroom_labels.cli import app
from mailroom_labels.errors import ManifestMismatch
from mailroom_labels.layers import read_layers
from mailroom_labels.quality import check_dirs, verify
from mailroom_labels.snapshot import MANIFEST_NAME, load_snapshot, load_snapshot_set

ROOT = Path(__file__).resolve().parents[3]
PROFILE = ROOT / "config/clients/mailroom-dataset/profile.yaml"
LABEL_SETS = ROOT / "config/clients/mailroom-dataset/label-sets.yaml"
#: Every committed snapshot and its kind.
SNAPSHOTS = {
    "hub-ccd040f6": "hub",
    "interim-2026-11-01": "interim",
    "near-gold-2026-11-17": "near_gold",
    "near-gold-2026-11-30-r4": "near_gold",
    "gold-review-2026-11-18-r2": "review",
    "subclass-corrections-df4dfd1": "subclass_correction",
}
#: The set behind the committed 2026-11-18 reports (label-sets.yaml ``2026-11-18``); the tests
#: below that pin counts read it unless they say ``current``.
DIRS = label_set_directories(LABEL_SETS, "2026-11-18", ROOT / "labels")
#: The set field evidence reads (label-sets.yaml ``current``): the 2026-11-30 near-gold import
#: (``-r2``) in place of the 2026-11-17 one, and the reviewed subclass corrections.
CURRENT = label_set_directories(LABEL_SETS, "current", ROOT / "labels")
REPORTS = ROOT / "docs/reports/labels"


@lru_cache(maxsize=1)
def label_set():
    return load_label_set(DIRS, load_profile(PROFILE))


@lru_cache(maxsize=1)
def current_set():
    return load_label_set(CURRENT, load_profile(PROFILE))


@lru_cache(maxsize=1)
def records():
    return read_layers(load_snapshot_set(DIRS))


def doc(doc_id: str):
    return label_set().document(doc_id)


# --- integrity --------------------------------------------------------------------------


@pytest.mark.parametrize("name", SNAPSHOTS)
def test_committed_snapshot_verifies(name: str) -> None:
    snap = load_snapshot(ROOT / "labels" / name)
    assert (snap.snapshot_id, snap.kind) == (name, SNAPSHOTS[name])


@pytest.mark.parametrize("name", SNAPSHOTS)
def test_flipping_a_byte_in_every_file_is_caught(tmp_path: Path, name: str) -> None:
    src = ROOT / "labels" / name
    targets = [p.relative_to(src).as_posix() for p in sorted(src.rglob("*")) if p.is_file()]
    assert MANIFEST_NAME in targets and len(targets) >= 2
    for rel in targets:
        copy = tmp_path / rel.replace("/", "_") / name
        shutil.copytree(src, copy)
        path = copy / rel
        data = bytearray(path.read_bytes())
        i = len(data) // 2
        data[i] = ord("x") if data[i] != ord("x") else ord("y")
        path.write_bytes(bytes(data))
        with pytest.raises(ManifestMismatch) as info:
            load_snapshot(copy)
        assert info.value.kind in ("changed", "manifest_hash", "manifest_invalid"), rel


def test_zero_errors_and_every_warning_known_with_a_reason() -> None:
    report, loaded = check_dirs(DIRS, load_profile(PROFILE))
    assert report.errors == ()
    assert Counter(f.kind for f in report.warnings) == {"orphan_decision": 7, "subclass_mismatch": 6}
    assert all(f.known for f in report.warnings)
    reasons = [w.get("reason") for s in loaded for w in s.manifest.known_warnings]
    assert len(reasons) == 13 and all(isinstance(r, str) and len(r) > 40 for r in reasons)
    # each warning is accepted by the snapshot that raised it, and the strict gate passes
    owners = Counter((f.kind, f.location.split("/")[0]) for f in report.warnings)
    assert owners == {
        ("orphan_decision", "gold-review-2026-11-18-r2"): 7,
        ("subclass_mismatch", "interim-2026-11-01"): 6,
    }
    assert verify(report, strict=True) == 0
    result = CliRunner().invoke(app, ["verify", "--strict", "--profile", str(PROFILE), *map(str, DIRS)])
    assert result.exit_code == 0, result.output
    assert result.output.strip().splitlines()[-1] == "0 error(s), 13 warning(s)"


# --- pinned counts ----------------------------------------------------------------------

LAYER_COUNTS = {  # (snapshot, class): (documents, labels)
    ("gold-review-2026-11-18-r2", "corporate_record"): (6, 8),
    ("gold-review-2026-11-18-r2", "correspondence"): (255, 1042),
    ("hub-ccd040f6", "contract"): (509, 509),
    ("hub-ccd040f6", "corporate_record"): (450, 2632),
    ("hub-ccd040f6", "correspondence"): (1000, 5000),
    ("hub-ccd040f6", "insurance_claim"): (1100, 17600),
    ("hub-ccd040f6", "merger_agreement"): (152, 608),
    ("interim-2026-11-01", "contract"): (45, 57),
    ("interim-2026-11-01", "corporate_record"): (200, 1006),
    ("interim-2026-11-01", "correspondence"): (300, 1074),
    ("interim-2026-11-01", "insurance_claim"): (536, 536),
    ("interim-2026-11-01", "merger_agreement"): (30, 94),
    ("near-gold-2026-11-17", "contract"): (110, 900),
    ("near-gold-2026-11-17", "corporate_record"): (63, 111),
    ("near-gold-2026-11-17", "correspondence"): (780, 4835),
}


def test_documents_and_labels_per_layer_and_class() -> None:
    read = records()
    index = {e.document_id: e for e in read.corpus}
    docs, labels = Counter(), Counter()
    seen = set()
    for r in read.records:
        key = (r.snapshot_id, index[r.document_id].doc_class)
        labels[key] += 1
        if (key, r.document_id) not in seen:
            seen.add((key, r.document_id))
            docs[key] += 1
    assert {k: (docs[k], labels[k]) for k in labels} == LAYER_COUNTS
    assert Counter(e.doc_class for e in read.corpus) == {
        "contract": 600,
        "corporate_record": 450,
        "correspondence": 1000,
        "insurance_claim": 1100,
        "merger_agreement": 152,
    }


SCORABLE = {  # class: (documents, verified, scorable documents, {status: scorable labels})
    "contract": (600, 600, 539, {"gold": 0, "hub": 509, "interim": 45, "near_gold": 900}),
    "corporate_record": (450, 444, 444, {"gold": 8, "hub": 2188, "interim": 617, "near_gold": 74}),
    "correspondence": (1000, 1000, 1000, {"gold": 0, "hub": 5000, "interim": 933, "near_gold": 4328}),
    "insurance_claim": (1100, 1100, 1100, {"gold": 0, "hub": 17600, "interim": 536, "near_gold": 0}),
    "merger_agreement": (152, 152, 152, {"gold": 0, "hub": 152, "interim": 93, "near_gold": 0}),
}


def test_resolved_scorable_counts_per_class_and_status() -> None:
    got: dict[str, list] = {}
    for d in label_set().documents():
        row = got.setdefault(d.doc_class, [0, 0, 0, Counter()])
        row[0] += 1
        row[1] += d.verified
        row[2] += bool(d.scorable_fields)
        row[3].update(d.fields[f].status for f in d.scorable_fields)
    assert {
        c: (a, b, s, {k: st[k] for k in ("gold", "hub", "interim", "near_gold")})
        for c, (a, b, s, st) in got.items()
    } == SCORABLE


# --- behaviour on real positive controls --------------------------------------------------


def test_every_human_desk_decision_resolves_to_gold() -> None:
    gold = [
        (d.document_id, f)
        for d in label_set().documents()
        for f, lab in d.fields.items()
        if lab.status == "gold"
    ]
    assert len(gold) == 8
    assert doc("DOC-b0801e4d4bb58191").fields["signatories"].value == [
        "Melanie Figueroa",
        "Anthony C. Pintsopoulos",
        "Jawahar Tandon",
        "Vivek Tandon",
        "David H. Clarke",
    ]
    absent = doc("DOC-bda69bc956881bab").fields["jurisdiction"]
    assert (absent.status, absent.value, absent.presence) == ("gold", None, "schema_documented_absence")


def test_audit_decision_that_differs_from_the_catalog_wins_over_near_gold() -> None:
    lab = doc("DOC-672cec2c85c83c39").fields["action_items"]
    assert (lab.rank, lab.status, lab.source) == ("review:near_gold", "near_gold", "review:claude-opus-audit")
    assert lab.value == ["please continue to spread the word", "Check it out!"]
    assert [(f.rank, f.value) for f in lab.layers_seen] == [
        ("review:near_gold", ["please continue to spread the word", "Check it out!"]),
        ("near_gold", []),
    ]


def test_populated_hub_is_never_replaced_by_a_fill_or_near_gold() -> None:
    checked = 0
    for d in label_set().documents():
        for lab in d.fields.values():
            fresh = {f.rank for f in lab.layers_seen if not f.stale}
            if "hub" in fresh and fresh & {
                "interim:gap_fill",
                "interim:derived",
                "near_gold",
                "review:near_gold",
            }:
                checked += 1
            if "hub" in fresh:
                assert lab.rank in ("hub", "review:gold", "interim:correction")
    assert checked > 0  # the rule is exercised, not vacuous
    lab = doc("DOC-01054efd0980066b").fields["entity_name"]
    assert (lab.rank, lab.value) == ("hub", "Bravo Brio Restaurant Group, Inc.")
    assert [f.rank for f in lab.layers_seen] == ["hub", "interim:gap_fill"]


def test_interim_fills_replace_a_hub_absence_like_the_sandbox() -> None:
    fills = Counter()
    for d in label_set().documents():
        for name, lab in d.fields.items():
            if "hub:absent" in {f.rank for f in lab.layers_seen} and lab.rank.startswith("interim:"):
                fills[(name, lab.rank)] += 1
    assert fills == {
        ("filing_number", "interim:gap_fill"): 136,
        ("jurisdiction", "interim:gap_fill"): 14,
        ("signatories", "interim:gap_fill"): 21,
    }
    lab = doc("DOC-02e5b3d7ea700ab0").fields["filing_number"]
    assert [f.rank for f in lab.layers_seen] == [
        "interim:gap_fill",
        "hub:absent",
    ] and lab.rank == "interim:gap_fill"


def test_disputed_interim_labels_are_never_truth() -> None:
    disputed = [
        (d.document_id, n)
        for d in label_set().documents()
        for n, facts in d.untrusted.items()
        if any(f.rank == "interim:disputed" for f in facts)
    ]
    in_fields = [
        (d.document_id, n)
        for d in label_set().documents()
        for n, lab in d.fields.items()
        if lab.rank == "interim:disputed"
    ]
    assert in_fields == []
    assert ("DOC-0a29136832720e65", "merger_consideration") in disputed


def test_no_audit_decision_meets_a_hub_value_or_a_correction_on_the_real_data() -> None:
    # On the committed data no Claude audit decision is aimed at a label that a populated
    # Hub value or an interim correction holds, so the precedence between them is never
    # exercised here: this pins that fact (0 cases). The rule itself is tested on synthetic
    # data by test_resolve.py::test_an_audit_decision_never_beats_a_hub_value_or_a_correction.
    meets = Counter()
    for d in label_set().documents():
        for lab in d.fields.values():
            ranks = {f.rank for f in lab.layers_seen}
            if "review:near_gold" in ranks:
                meets[tuple(sorted(ranks & {"hub", "interim:correction"}))] += 1
    assert meets == {(): 1042}


def test_subclass_stale_documents_are_unverified_and_not_scored() -> None:
    stale = sorted(d.document_id for d in label_set().documents() if not d.verified)
    assert stale == [
        "DOC-033adce2fbdff0ec",
        "DOC-4a8f1db0546e42be",
        "DOC-5c087a08edcb4a91",
        "DOC-691191d21d96b75d",
        "DOC-e00ef4799dbd6b37",
        "DOC-ea4b0e70dc4677d1",
    ]
    assert all(
        doc(x).scorable_fields == frozenset() and doc(x).unverified_reasons == ("stale_label",) for x in stale
    )


def test_every_label_document_is_in_the_hub_index() -> None:
    read = records()
    index = {e.document_id for e in read.corpus}
    assert {r.document_id for r in read.records} <= index
    assert len(index) == 3302


def test_profile_covers_every_field_of_every_snapshot() -> None:
    profile = load_profile(PROFILE)
    read = records()
    classes = {e.document_id: e.doc_class for e in read.corpus}
    missing = {
        (classes[r.document_id], r.field)
        for r in read.records
        if profile.field_spec(classes[r.document_id], r.field) is None
    }
    assert missing == set()
    assert set(profile.classes) == {
        "contract",
        "corporate_record",
        "correspondence",
        "insurance_claim",
        "merger_agreement",
    }
    assert all(spec.subclasses for spec in profile.classes.values())


def test_label_set_identity_is_stable() -> None:
    ls = label_set()
    assert ls.snapshot_id == "gold-review-2026-11-18-r2+hub-ccd040f6+interim-2026-11-01+near-gold-2026-11-17"
    assert [r["snapshot_id"] for r in ls.snapshot_refs()] == sorted(d.name for d in DIRS)


def test_review_snapshot_is_the_import_with_only_the_reviewer_initials_replaced() -> None:
    # derive_review_snapshot.py wrote it from the imported gold-review-2026-11-18 (not in the
    # tree); its manifest pins that import, and no note keeps an initials-and-date token.
    snap = load_snapshot(ROOT / "labels" / "gold-review-2026-11-18-r2")
    derived = snap.manifest.source["derived_from"]
    assert isinstance(derived, dict)
    assert derived["snapshot_id"] == "gold-review-2026-11-18"
    assert derived["manifest_hash"] == "cf19afd1b077056bc64d2d666bafb23f2bfe301d1c3f19b64121f7e50895c6bf"
    assert derived["files"] == [
        {
            "path": "decisions.jsonl",
            "rows": 1050,
            "sha256": "72489b5aa69ec904e178330489e9d96e1410146ed1e0de909622651ea8472247",
        }
    ]
    assert derived["notes_changed"] == 1031
    assert snap.manifest_hash == "4e8266d64f0d95259bfe42d4134937bbdb90e510331474657ff7ccdfd8be52f2"
    notes = [r.data.get("note") or "" for r in snap.rows()]
    assert len(notes) == 1050
    assert not any(re.search(r"\b[A-Z]{2,4} \d{4}-\d{2}-\d{2}\b", n) for n in notes)
    assert sum(n.startswith("top-reply rule (review desk 2026-11-17)") for n in notes) == 1031


def test_the_profile_pins_exactly_the_committed_pre_gate_review_snapshot() -> None:
    """Only the committed pre-gate desk decisions are legacy gold (ADR-0011): the pin names
    the committed review snapshot by its manifest hash, and nothing else."""
    snap = load_snapshot(ROOT / "labels" / "gold-review-2026-11-18-r2")
    assert dict(load_profile(PROFILE).legacy_gold_reviews) == {snap.snapshot_id: snap.manifest_hash}


def test_real_labels_by_tier() -> None:
    """G1 (ADR-0011): the 8 v1 human decisions upgrade to gold (``legacy_human``); every Hub
    label is ground truth; everything else is silver, and silver stays scorable."""
    tiers, scorable = Counter(), Counter()
    for document in label_set().documents():
        for name, label in document.fields.items():
            tiers[(label.tier, label.rank)] += 1
            scorable[label.tier] += name in document.scorable_fields
    assert dict(tiers) == {
        ("gold", "review:gold"): 8,
        ("ground_truth", "hub"): 23453,
        ("ground_truth", "hub:absent"): 2725,
        ("silver", "interim:correction"): 45,
        ("silver", "interim:derived"): 836,
        ("silver", "interim:gap_fill"): 1343,
        ("silver", "near_gold"): 4264,
        ("silver", "review:near_gold"): 1042,
    }
    assert dict(scorable) == {"gold": 8, "ground_truth": 25449, "silver": 7526}


# --- the committed reports are current ------------------------------------------------------


def test_committed_reports_match_a_fresh_build(tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location(
        "labels_report_under_test", ROOT / "packages/labels/scripts/labels_report.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    crosscheck = json.loads((REPORTS / "sandbox-crosscheck-2026-11-18.json").read_text(encoding="utf-8"))
    assert module.scrub_crosscheck(crosscheck) == crosscheck, "commit the cross-check scrubbed"
    quality_md, cov, cov_md = module.build(
        DIRS, PROFILE, crosscheck, [("DOC-672cec2c85c83c39", "action_items")], "2026-11-18"
    )
    assert quality_md == (REPORTS / "data-quality-2026-11-18.md").read_text(encoding="utf-8")
    assert cov_md == (REPORTS / "coverage-2026-11-18.md").read_text(encoding="utf-8")
    assert json.dumps(cov, indent=2, sort_keys=True) + "\n" == (
        REPORTS / "coverage-2026-11-18.json"
    ).read_text(encoding="utf-8")


# --- the layout map names what this package added ---------------------------------------------


def test_layout_map_names_the_label_folders() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    block = readme.split("## Layout", 1)[1].split("```")[1]
    for line_start in ("├── labels/", "│   │   └── mailroom-dataset/", "│       └── labels/"):
        assert any(line.startswith(line_start) for line in block.splitlines()), line_start
    entries = sorted(p.name for p in (ROOT / "labels").iterdir())
    assert entries == sorted([*SNAPSHOTS, "README.md"])
    assert all((ROOT / "labels" / name / MANIFEST_NAME).is_file() for name in SNAPSHOTS)
    assert sorted(p.name for p in (ROOT / "config/clients/mailroom-dataset").iterdir()) == [
        "document-roles.yaml",
        "extraction-schema",
        "hub-revisions.yaml",
        "known-warnings.yaml",
        "label-eda.yaml",
        "label-sets.yaml",
        "overlay-import.yaml",
        "profile-extensions.yaml",
        "profile.yaml",
        "scoring.yaml",
        "splits",
    ]


def test_the_committed_set_with_a_stale_legacy_pin_fails_verify() -> None:
    """The pinned pre-gate review snapshot is frozen: a profile pin that no longer matches its
    manifest hash (a rebuild) is an error, never 8 gold labels silently read as near_gold."""
    prof = load_profile(PROFILE)
    report, _ = check_dirs(DIRS, prof)
    assert "legacy_pin_mismatch" not in report.kinds()
    stale = prof.model_copy(update={"legacy_gold_reviews": {"gold-review-2026-11-18-r2": "0" * 64}})
    report, _ = check_dirs(DIRS, stale)
    assert [(f.kind, f.location) for f in report.errors] == [
        ("legacy_pin_mismatch", "gold-review-2026-11-18-r2")
    ]
    assert verify(report) == 1


# --- the current set: the 2026-11-30 near-gold import (core extraction schema plan, step 0.1) ---


def test_the_current_set_verifies_strictly_with_every_warning_known() -> None:
    report, _ = check_dirs(CURRENT, load_profile(PROFILE))
    assert report.errors == ()
    owners = Counter((f.kind, f.location.split("/")[0]) for f in report.warnings)
    assert owners == {
        ("orphan_decision", "gold-review-2026-11-18-r2"): 1,
        ("subclass_mismatch", "interim-2026-11-01"): 6,
        ("subclass_mismatch", "near-gold-2026-11-30-r4"): 31,
    }
    assert all(f.known for f in report.warnings) and verify(report, strict=True) == 0
    result = CliRunner().invoke(app, ["verify", "--strict", "--profile", str(PROFILE), *map(str, CURRENT)])
    assert result.exit_code == 0, result.output
    assert result.output.strip().splitlines()[-1] == "0 error(s), 38 warning(s)"


def test_the_new_near_gold_snapshot_names_its_source_commit_and_hashes() -> None:
    snap = load_snapshot(ROOT / "labels" / "near-gold-2026-11-30-r4")
    source = snap.manifest.source
    assert (source["repository"], source["commit"], source["path"]) == (
        "Exios66/local-mailroom-sandbox",
        "df4dfd1abdf40df875454a04371a83ac3d35a831",
        "data/labels/gold-overlay",
    )
    assert source["source_manifest"] == {
        "path": "data/labels/gold-overlay/MANIFEST.json",
        "sha256": "e5ebdb7b90b4115448bbb979d5deff54eac67a13b0b527738e9d20ee9ae72c69",
    }
    assert [(f["path"].rsplit("/", 1)[1], f["rows"], f["sha256"][:12]) for f in source["files"]] == [
        ("contract.jsonl", 413, "43f78e042486"),
        ("corporate_record.jsonl", 447, "ea1808f56ba5"),
        ("correspondence.jsonl", 1000, "55dc2afac2dd"),
        ("merger_agreement.jsonl", 62, "8f038ff111bf"),
    ]
    assert snap.manifest_hash == "e13f04d2bb86b1b924502eb8a04b0a10b1e19a278df738cbc1e424b99dda2e18"
    assert len(snap.manifest.known_warnings) == 31
    # each accepted warning says what is true: the Hub subclass is wrong and a reviewed
    # correction exists, so the row is not stale (core schema review, finding 1)
    assert all(
        "reviewed subclass correction" in w["reason"] and "not stale" in w["reason"]
        for w in snap.manifest.known_warnings
    )


def test_the_subclass_corrections_snapshot_holds_decisions_only() -> None:
    snap = load_snapshot(ROOT / "labels" / "subclass-corrections-df4dfd1")
    source = snap.manifest.source
    assert (source["repository"], source["commit"]) == (
        "Exios66/local-mailroom-sandbox",
        "df4dfd1abdf40df875454a04371a83ac3d35a831",
    )
    assert source["file"]["path"] == "data/labels/review/subclass_corrections.jsonl"
    assert list(source["dropped_keys"]) == ["evidence", "review.note", "review.source"]
    corrections = read_layers([snap]).subclass_corrections
    assert Counter(c.verdict for c in corrections) == {"correct": 66, "rejected": 1}
    assert snap.manifest_hash == "842e432b6d1c8305563710ff04b06793f6e804bf55462e2de2f175d65d1ed01e"


def test_the_new_near_gold_snapshot_documents_per_class() -> None:
    """Imported documents and labels per class, and how many of its documents verify. The 31
    rows whose subclass differs from the Hub index carry a reviewed subclass correction, so
    they verify (core schema review, finding 1); the 6 corporate documents a stale interim
    label marks are unverified, never scored."""
    profile = load_profile(PROFILE)
    read = read_layers(load_snapshot_set(CURRENT), legacy_gold_reviews=profile.legacy_gold_reviews)
    index = {e.document_id: e.doc_class for e in read.corpus}
    docs: dict[str, set[str]] = {}
    labels: Counter[str] = Counter()
    for r in read.records:
        if r.snapshot_id == "near-gold-2026-11-30-r4":
            docs.setdefault(index[r.document_id], set()).add(r.document_id)
            labels[index[r.document_id]] += 1
    assert {c: (len(ids), labels[c]) for c, ids in docs.items()} == {
        "contract": (413, 3548),
        "corporate_record": (447, 2317),
        "correspondence": (1000, 6999),
        "merger_agreement": (62, 709),
    }
    verified: Counter[tuple[str, bool]] = Counter()
    for cls, ids in docs.items():
        for doc_id in ids:
            document = current_set().document(doc_id)
            assert document is not None
            verified[(cls, document.verified)] += 1
    assert verified == {
        ("contract", True): 413,
        ("corporate_record", True): 441,
        ("corporate_record", False): 6,
        ("correspondence", True): 1000,
        ("merger_agreement", True): 62,
    }


def test_the_current_set_scorable_counts_and_tiers() -> None:
    got: dict[str, list] = {}
    tiers: Counter[tuple[str, str]] = Counter()
    for d in current_set().documents():
        row = got.setdefault(d.doc_class, [0, 0, 0, Counter()])
        row[0] += 1
        row[1] += d.verified
        row[2] += bool(d.scorable_fields)
        row[3].update(d.fields[f].status for f in d.scorable_fields)
        tiers.update((label.tier, label.rank) for label in d.fields.values())
    assert {
        c: (a, b, s, {k: st[k] for k in ("gold", "hub", "interim", "near_gold")})
        for c, (a, b, s, st) in got.items()
    } == {
        "contract": (600, 600, 600, {"gold": 0, "hub": 509, "interim": 45, "near_gold": 3548}),
        "corporate_record": (450, 444, 444, {"gold": 8, "hub": 2188, "interim": 617, "near_gold": 1893}),
        "correspondence": (1000, 1000, 1000, {"gold": 0, "hub": 5000, "interim": 933, "near_gold": 6367}),
        "insurance_claim": (1100, 1100, 1100, {"gold": 0, "hub": 17600, "interim": 536, "near_gold": 0}),
        "merger_agreement": (152, 152, 152, {"gold": 0, "hub": 152, "interim": 93, "near_gold": 694}),
    }
    assert dict(tiers) == {
        ("gold", "review:gold"): 8,
        ("ground_truth", "hub"): 23453,
        ("ground_truth", "hub:absent"): 2725,
        ("silver", "interim:correction"): 45,
        ("silver", "interim:derived"): 836,
        ("silver", "interim:gap_fill"): 1343,
        ("silver", "near_gold"): 11499,
        ("silver", "review:near_gold"): 1042,
    }


def test_the_merger_agreement_date_labels_are_scorable_with_the_profile_extension() -> None:
    """Step 0.1's reason for the profile extension: without merger agreement_date in the
    profile the new snapshot fails the gate (``unknown_field``); with it, the labels score."""
    profile = load_profile(PROFILE)
    assert profile.field_spec("merger_agreement", "agreement_date") is not None
    scorable = sum("agreement_date" in d.scorable_fields for d in current_set().documents())
    assert scorable > 0
    classes = dict(profile.classes)
    merger = classes["merger_agreement"]
    fields = {k: v for k, v in merger.fields.items() if k != "agreement_date"}
    stripped = profile.model_copy(
        update={"classes": {**classes, "merger_agreement": merger.model_copy(update={"fields": fields})}}
    )
    report, _ = check_dirs(CURRENT, stripped)
    assert {(f.kind, f.field) for f in report.errors} == {("unknown_field", "agreement_date")}
