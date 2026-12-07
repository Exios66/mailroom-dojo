"""Issue #48: ``score_run`` scores a whole sealed run from the record into a frozen ``Scorecard``.

Every run here is synthetic and built under ``tmp_path`` through the record package's own
public writer (``EventLog.create_run``, ``open_writer().append``, ``BlobStore.put``,
``seal_run``), in the shape the record importer gives a sandbox run, so the legacy stage
contract (``config/contracts/stages/legacy/v2.yaml``) applies. No model call, no network.

The base run has three documents of one class, scored on three exact-match fields (two
``id`` fields and a closed ``label`` field, each scoring 0 or 1), each field labelled with
its own tier. The numbers in ``test_scorecard_reproduces_hand_computed_numbers`` are worked by
hand in its docstring.
"""

from __future__ import annotations

import hashlib
import json
import pickle
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import pytest
import yaml

from dojo_testkit import REPOSITORY_ROOT, SOURCE_ROOT
from mailroom_common.contracts import load_contract
from mailroom_common.hashing import hash_obj
from mailroom_dojo.field_scoring import PlaceholderSchemaError
from mailroom_dojo.labels_interface import UnverifiedDocumentError
from mailroom_dojo.measures import load_metric_table
from mailroom_dojo.profile import load_scoring_profile
from mailroom_dojo.runs import (
    DOCUMENT_BUCKETS,
    LEGACY_SELECTORS,
    ContractRunRefused,
    DocumentCounts,
    EvidenceCheckUnavailable,
    PinMismatchError,
    RunDamagedError,
    RunPins,
    RunPrunedError,
    ScoreRunRefused,
    UnsealedRunError,
    open_sealed_run,
    score_run,
)
from mailroom_record import BlobStore, EventLog, Run, pack_run, prune_run, seal_run
from mailroom_record.hashing import canonical_json as record_canonical_json
from mailroom_record.models import event_hash as record_event_hash

CONTRACT_PATH = REPOSITORY_ROOT / "config" / "contracts" / "stages" / "legacy" / "v2.yaml"
VOCABULARIES = {"review_causes": ["low_confidence"]}
RUN_ID = "synthetic-run-1"
TS = "2026-12-01T00:00:00Z"
CLASS = "auto_policy_declaration"
SNAPSHOT = "synthetic-snapshot-1"
MANIFEST = "a" * 64

PROFILE_MAPPING: dict[str, Any] = {
    "profile_format": 1,
    "client": "synthetic",
    "version": "1",
    "classes": [
        {
            "key": CLASS,
            "status": "live",
            "fields": {
                "policy_number": "id",
                "claim_ref": "id",
                "coverage_tier": {
                    "type": "label",
                    "vocabulary": {"tokens": ["basic", "standard", "premium"], "fold": "exact"},
                },
            },
        },
        {"key": "letter", "status": "live", "fields": {"reference": "id"}},
    ],
}
STATUS = {"gold": "gold", "ground_truth": "hub", "silver": "interim"}


# --- labels and schemas: stand-ins with the labels package's attributes -----------------------


@dataclass(frozen=True)
class Label:
    value: Any
    tier: str
    source: str = "synthetic"
    reviewer: str | None = None

    @property
    def status(self) -> str:
        return STATUS[self.tier]


@dataclass(frozen=True)
class Doc:
    document_id: str
    content_sha256: str
    fields: dict[str, Label]
    doc_class: str = CLASS
    subclass: str | None = None
    verified: bool = True
    unverified_reasons: tuple[str, ...] = ()

    @property
    def scorable_fields(self) -> frozenset[str]:
        return frozenset(self.fields) if self.verified else frozenset()


@dataclass(frozen=True)
class Labels:
    docs: tuple[Doc, ...]
    snapshot_id: str = SNAPSHOT
    manifest_hash: str = MANIFEST

    def documents(self) -> tuple[Doc, ...]:
        return self.docs


@dataclass(frozen=True)
class SchemaField:
    name: str
    type: str


@dataclass(frozen=True)
class Schema:
    id: str
    hash: str
    doc_class: str
    subclass: str | None
    fields: tuple[SchemaField, ...]
    selection_status: str = "selected"
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class Schemas:
    selection_status: str = "selected"

    def effective_schema(self, doc_class: str, subclass: str | None) -> Schema:
        return Schema(
            id=f"{doc_class}/core@v1",
            hash="c" * 64,
            doc_class=doc_class,
            subclass=subclass,
            fields=(
                SchemaField("policy_number", "id"),
                SchemaField("claim_ref", "id"),
                SchemaField("coverage_tier", "label"),
            ),
            selection_status=self.selection_status,
        )


# --- runs: built only through the record package's public writer ------------------------------


@dataclass
class DocSpec:
    """One document of a synthetic run: what the record holds for it."""

    text: str
    extraction: Any = None  # a dict, or raw bytes for a broken blob
    doc_type: str = CLASS
    intake: bool = True
    item_kind: str | None = "output"  # None: no item event
    class_confidence: float = 0.9
    error_cause: str | None = "parse_error"  # the cause of an error item event

    @property
    def doc_id(self) -> str:
        return hashlib.sha256(self.text.encode()).hexdigest()


@dataclass
class Store:
    root: Path
    log: EventLog
    blobs: BlobStore
    specs: list[DocSpec] = field(default_factory=list)


def build_run(root: Path, specs: list[DocSpec], *, seal: bool = True) -> Store:
    """Write a full-pipeline imported-sandbox run with these documents, sealed unless told not to."""
    blobs = BlobStore(root)
    log = EventLog(root, blobs)
    log.create_run(
        Run(
            run_id=RUN_ID,
            kind="full_pipeline",
            backend="synthetic-backend",
            origin="imported_sandbox",
            policy_name=None,
            policy_hash=None,
            prompt_set="deploy_v1",
            prompt_hashes={"extractor": "e" * 64},
            agent_models={"extractor": "synthetic-model"},
            code_version="0000000",
            label_snapshot_ids=[SNAPSHOT],
            document_ids=sorted(spec.doc_id for spec in specs),
            caps={},
            signed_by="XX",
            created_at=TS,
            source={"spec_hash": "f" * 64},
        )
    )
    with log.open_writer(RUN_ID, "w0") as writer:
        for spec in specs:
            if spec.intake:
                original = blobs.put(spec.text.encode(), "original")
                writer.append(
                    doc_id=spec.doc_id,
                    node="dataset",
                    kind="handoff",
                    outputs=[original],
                    payload={"floor": "draw", "split": "dev"},
                    ts=TS,
                )
            if spec.item_kind is not None:
                outputs = []
                if spec.extraction is not None:
                    body = (
                        spec.extraction
                        if isinstance(spec.extraction, bytes)
                        else json.dumps(spec.extraction).encode()
                    )
                    outputs.append(blobs.put(body, "extraction"))
                writer.append(
                    doc_id=spec.doc_id,
                    node="item",
                    kind=spec.item_kind,
                    outputs=outputs,
                    cause=spec.error_cause if spec.item_kind == "error" else None,
                    decision={
                        "doc_type": spec.doc_type,
                        "stage": "archived",
                        "review_causes": [],
                        "classification_confidence": spec.class_confidence,
                        "extraction_confidence": 0.8,
                    },
                    payload={"floor": "item", "ok": spec.item_kind == "output"},
                    ts=TS,
                )
    if seal:
        seal_run(log, RUN_ID, sealed_at=TS)
    return Store(root, log, blobs, specs)


#: The base run: three documents. Predictions next to labels (tier in brackets):
#:   A  policy P-1 = P-1 [gold] 1 | claim_ref C-9 vs C-1 [ground_truth] 0 | tier basic = basic [silver] 1
#:   B  policy P-2 = P-2 [ground_truth] 1 | claim_ref C-2 = C-2 [gold] 1 | tier basic vs premium [silver] 0
#:   C  policy X vs P-3 [gold] 0 | claim_ref unlabelled | tier standard = standard [silver] 1
#: (policy is policy_number, tier is coverage_tier.)
A = DocSpec("synthetic document A", {"policy_number": "P-1", "claim_ref": "C-9", "coverage_tier": "basic"})
B = DocSpec("synthetic document B", {"policy_number": "P-2", "claim_ref": "C-2", "coverage_tier": "basic"})
C = DocSpec("synthetic document C", {"policy_number": "X", "coverage_tier": "standard"})


def base_labels(*extra: Doc) -> Labels:
    return Labels(
        (
            Doc(
                "doc-a",
                A.doc_id,
                {
                    "policy_number": Label("P-1", "gold"),
                    "claim_ref": Label("C-1", "ground_truth"),
                    "coverage_tier": Label("basic", "silver"),
                },
            ),
            Doc(
                "doc-b",
                B.doc_id,
                {
                    "policy_number": Label("P-2", "ground_truth"),
                    "claim_ref": Label("C-2", "gold"),
                    "coverage_tier": Label("premium", "silver"),
                },
            ),
            Doc(
                "doc-c",
                C.doc_id,
                {
                    "policy_number": Label("P-3", "gold"),
                    "coverage_tier": Label("standard", "silver"),
                },
            ),
            *extra,
        )
    )


def score(store: Store, labels: Labels | None = None, **overrides: Any):
    """Open the store's run read only and score it with the legacy contract (overridable)."""
    kwargs: dict[str, Any] = {
        "pins": RunPins(
            snapshot_id=SNAPSHOT, manifest_hash=MANIFEST, contract_lineage="legacy", contract_version=2
        ),
        "contract": load_contract(CONTRACT_PATH),
        "vocabularies": VOCABULARIES,
    }
    profile = overrides.pop("profile", load_scoring_profile(PROFILE_MAPPING))
    table = overrides.pop("table", load_metric_table())
    schemas = overrides.pop("schemas", Schemas())
    kwargs.update(overrides)
    run = open_sealed_run(store.log, store.blobs, RUN_ID)
    return score_run(run, labels or base_labels(), profile, schemas, table, **kwargs)


def value(card, metric, slice_, doc_class=None, field_=None):
    return card.row(metric, slice_, doc_class=doc_class, field_=field_).measure.value


# --- (a) hand-computed numbers ------------------------------------------------------------------


def test_scorecard_reproduces_hand_computed_numbers(tmp_path):
    """Closing test (a): the scorecard's numbers are the hand-worked ones, per slice, never pooled.

    Field scores (exact match, 0 or 1), from the table above ``A``:
      trusted (gold, ground_truth): A {1, 0} -> 0.5;  B {1, 1} -> 1.0;  C {0} -> 0.0
      silver:                        A {1} -> 1.0;     B {0} -> 0.0;     C {1} -> 1.0
    Run value = mean of the document values over documents with a field on the slice:
      extraction_overall_score trusted = (0.5 + 1.0 + 0.0) / 3 = 0.5,     n = 3
      extraction_overall_score silver  = (1.0 + 0.0 + 1.0) / 3 = 0.6667,  n = 3
    per_field_scores (per class and field):
      policy_number trusted = (1 + 1 + 0) / 3 = 0.6667, n = 3;  silver: missing (no silver label)
      claim_ref     trusted = (0 + 1) / 2     = 0.5,    n = 2;  silver: missing
      coverage_tier silver  = (1 + 0 + 1) / 3 = 0.6667, n = 3;  trusted: missing
    A pooled reading would have given (1+0+1 + 1+1+0 + 0+1) / 8 = 0.625: no row holds it.
    """
    card = score(build_run(tmp_path, [A, B, C]))

    assert value(card, "extraction_overall_score", "trusted") == 0.5
    assert value(card, "extraction_overall_score", "silver") == 0.6667
    assert value(card, "extraction_overall_score", "trusted", CLASS) == 0.5
    assert value(card, "per_field_scores", "trusted", CLASS, "policy_number") == 0.6667
    assert value(card, "per_field_scores", "trusted", CLASS, "claim_ref") == 0.5
    assert value(card, "per_field_scores", "silver", CLASS, "coverage_tier") == 0.6667
    assert value(card, "per_field_scores", "trusted", CLASS, "coverage_tier") is None
    assert value(card, "per_field_scores", "silver", CLASS, "policy_number") is None
    trusted = card.row("extraction_overall_score", "trusted").measure
    assert (trusted.n, trusted.label_tiers, trusted.label_status) == (3, {"gold", "ground_truth"}, "mixed")
    silver = card.row("extraction_overall_score", "silver").measure
    assert (silver.n, silver.label_tiers, silver.label_status) == (3, {"silver"}, "interim")
    assert card.row("per_field_scores", "trusted", doc_class=CLASS, field_="claim_ref").measure.n == 2
    assert all(row.measure.value != 0.625 for row in card.rows)
    # Classification: class labels carry no tier yet, so both slices are missing, with the reason.
    for metric in ("accuracy", "f1_macro"):
        for slice_ in ("trusted", "silver"):
            assert card.row(metric, slice_).measure.reason == "class label tier not published"
    # The headline reads the trusted slice only.
    headline = {
        (m.method, m.subject.doc_class, m.subject.field): m.value for m in card.headline(load_metric_table())
    }
    assert headline[("extraction_overall_score", None, None)] == 0.5
    assert all(m.label_slice != "silver" for m in card.headline(load_metric_table()))
    assert card.counts.to_dict() == {
        "documents": 3,
        **{b: 3 if b == "scored" else 0 for b in DOCUMENT_BUCKETS},
    }
    assert card.provenance.contract["checked"] is True and card.contract_failures == ()
    assert card.provenance.schemas == ((f"{CLASS}/core@v1", "c" * 64),)


#: Model free text in the decision's class key (regression, #48 review): an email, a URL and a long
#: string, none of them a class of the profile.
FREE_TEXT_CLASS = "jane.doe@example.com wrote: see https://example.org/x " + "x" * 500


def test_document_results_carry_no_label_or_extracted_value(tmp_path, monkeypatch):
    """Per-document results keep ids, buckets, classes, scores and tiers, never a label or extracted value,
    and never model free text: a predicted class that is not one of the profile's classes is stored as
    ``unknown_class``, which classification counts as wrong (accuracy 2/3 once a class tier is set)."""
    import mailroom_dojo.runs.score as score_module

    monkeypatch.setattr(score_module, "CLASS_LABEL_TIER", "ground_truth")
    card = score(build_run(tmp_path, [A, B, replace(C, doc_type=FREE_TEXT_CLASS)]))
    text = card.to_json().decode()
    for planted in ("P-1", "C-9", "C-1", "premium", "synthetic document", "jane.doe", "example", "x" * 20):
        assert planted not in text
    doc_c = next(doc for doc in card.documents if doc.doc_id == C.doc_id)
    assert doc_c.predicted_class == "unknown_class"
    assert value(card, "accuracy", "trusted") == 0.6667
    doc_a = next(doc for doc in card.documents if doc.doc_id == A.doc_id)
    assert doc_a.fields == (
        ("claim_ref", 0.0, "ground_truth"),
        ("coverage_tier", 1.0, "silver"),
        ("policy_number", 1.0, "gold"),
    )
    assert (doc_a.true_class, doc_a.predicted_class, doc_a.outcome) == (CLASS, CLASS, "ok")


# --- (b) a broken document ------------------------------------------------------------------------


def test_a_broken_document_leaves_every_row_and_is_counted(tmp_path):
    """Closing test (b): a document missing its intake original (S0.intake_original, an integrity
    error) is out of every score row and counted in a contract_failures row and the counts. Its
    labels would change the numbers if it were scored: every field of D is wrong."""
    broken = DocSpec(
        "synthetic document D", {"policy_number": "WRONG", "coverage_tier": "premium"}, intake=False
    )
    labels = base_labels(
        Doc(
            "doc-d",
            broken.doc_id,
            {"policy_number": Label("P-4", "gold"), "coverage_tier": Label("basic", "silver")},
        )
    )
    card = score(build_run(tmp_path, [A, B, C, broken]), labels)

    assert value(card, "extraction_overall_score", "trusted") == 0.5
    assert value(card, "extraction_overall_score", "silver") == 0.6667
    assert card.row("extraction_overall_score", "trusted").measure.n == 3
    assert card.counts.buckets["excluded_by_contract"] == 1
    assert card.counts.buckets["scored"] == 3 and card.counts.documents == 4
    (row,) = [r for r in card.contract_failures if r.rule_id == "S0.intake_original"]
    assert (row.effect, row.documents, row.severity, row.rule_class) == ("excluded", 1, "error", "integrity")
    doc_d = next(doc for doc in card.documents if doc.doc_id == broken.doc_id)
    assert doc_d.bucket == "excluded_by_contract" and "S0.intake_original" in doc_d.contract_rules
    assert doc_d.fields == ()


# --- (c) silver-only labels -----------------------------------------------------------------------


def test_a_silver_only_run_has_no_headline_value_and_a_silver_row(tmp_path):
    """Closing test (c): with only silver labels the headline has no value (missing, with a reason)
    and the silver row carries the number: (1 + 0 + 1) / 3 on coverage_tier and policy_number."""
    silver = Labels(
        tuple(
            replace(doc, fields={name: replace(label, tier="silver") for name, label in doc.fields.items()})
            for doc in base_labels().docs
        )
    )
    card = score(build_run(tmp_path, [A, B, C]), silver)

    headline = [m for m in card.headline(load_metric_table()) if m.method == "extraction_overall_score"]
    assert headline and all(m.value is None and m.reason for m in headline)
    assert all(m.value is None for m in card.headline(load_metric_table()))
    # A {1, 0, 1} -> 0.6667; B {1, 1, 0} -> 0.6667; C {0, 1} -> 0.5; mean = 0.6111
    assert value(card, "extraction_overall_score", "silver") == 0.6111
    assert (
        card.row("extraction_overall_score", "trusted").measure.reason == "no trusted labelled field scored"
    )


# --- refusals ------------------------------------------------------------------------------------


def _tamper(store: Store) -> None:
    segment = store.root / "runs" / RUN_ID / "segments" / "w0.jsonl"
    data = segment.read_bytes()
    assert b'"split":"dev"' in data
    segment.write_bytes(data.replace(b'"split":"dev"', b'"split":"dew"', 1))


def _prune(store: Store) -> None:
    pack_run(store.root, RUN_ID, store.root.parent / "archive.tar.zst")
    prune_run(store.root, RUN_ID)


def _unverified_a() -> Labels:
    docs = base_labels().docs
    return Labels((replace(docs[0], verified=False, unverified_reasons=("hash_mismatch",)), *docs[1:]))


def _duplicate_content() -> Labels:
    docs = base_labels().docs
    return Labels((*docs, replace(docs[0], document_id="doc-a-again")))


BROKEN = DocSpec("synthetic document D", {"policy_number": "P-4"}, intake=False)

REFUSALS = [
    pytest.param({"seal": False}, None, {}, UnsealedRunError, "run_unsealed", id="unsealed"),
    pytest.param({"mutate": _tamper}, None, {}, RunDamagedError, "run_damaged", id="tampered-byte"),
    pytest.param({"mutate": _prune}, None, {}, RunPrunedError, "run_pruned", id="pruned"),
    pytest.param(
        {},
        None,
        {"pins": RunPins(snapshot_id="another-snapshot")},
        PinMismatchError,
        "pin_mismatch",
        id="snapshot-pin",
    ),
    pytest.param(
        {},
        None,
        {"pins": RunPins(snapshot_id=SNAPSHOT, manifest_hash="b" * 64)},
        PinMismatchError,
        "pin_mismatch",
        id="manifest-pin",
    ),
    pytest.param(
        {},
        None,
        {"pins": RunPins(snapshot_id=SNAPSHOT, contract_lineage="legacy", contract_version=1)},
        PinMismatchError,
        "pin_mismatch",
        id="contract-pin",
    ),
    pytest.param(
        {}, None, {"contract": None}, PinMismatchError, "pin_mismatch", id="contract-pinned-but-absent"
    ),
    pytest.param({}, _unverified_a, {}, UnverifiedDocumentError, None, id="unverified-under-refuse"),
    pytest.param(
        {}, None, {"schemas": Schemas("placeholder")}, PlaceholderSchemaError, None, id="placeholder-schema"
    ),
    pytest.param(
        {},
        None,
        {"check_evidence": True},
        EvidenceCheckUnavailable,
        "evidence_check_unavailable",
        id="check-evidence",
    ),
    pytest.param(
        {"extra": BROKEN},
        None,
        {"contract_policy": "refuse"},
        ContractRunRefused,
        "contract_failed",
        id="contract-refuse",
    ),
    pytest.param(
        {},
        None,
        {"vocabularies": None},
        ContractRunRefused,
        "contract_error",
        id="contract-vocabulary-missing",
    ),
    pytest.param(
        {}, _duplicate_content, {}, ScoreRunRefused, "duplicate_label_content", id="duplicate-label-content"
    ),
]


@pytest.mark.parametrize(("build", "labels", "kwargs", "error", "code"), REFUSALS)
def test_score_run_refuses_by_name(tmp_path, build, labels, kwargs, error, code):
    """Each refusal of issue #48, item 6, and the record and contract ones, raises its named error."""
    specs = [A, B, C] + ([build["extra"]] if "extra" in build else [])
    store = build_run(tmp_path / "store", specs, seal=build.get("seal", True))
    if "mutate" in build:
        build["mutate"](store)
    with pytest.raises(error) as caught:
        score(store, labels() if labels else None, **kwargs)
    if code is not None:
        assert caught.value.code == code


# --- the sealed prefix, read only, determinism ---------------------------------------------------


def test_events_appended_after_the_seal_do_not_change_the_scorecard(tmp_path):
    """Only the sealed prefix is scored: a later, all-wrong item event for A changes no byte."""
    store = build_run(tmp_path, [A, B, C])
    before = score(store).to_json()
    wrong = store.blobs.put(
        json.dumps({"policy_number": "NO", "claim_ref": "NO", "coverage_tier": "premium"}).encode(),
        "extraction",
    )
    with store.log.open_writer(RUN_ID, "late") as writer:
        writer.append(
            doc_id=A.doc_id,
            node="item",
            kind="output",
            outputs=[wrong],
            decision={
                "doc_type": CLASS,
                "stage": "archived",
                "review_causes": [],
                "classification_confidence": 0.9,
                "extraction_confidence": 0.8,
            },
            payload={"floor": "item", "ok": True},
            ts=TS,
        )
    assert open_sealed_run(store.log, store.blobs, RUN_ID).notes == {"unsealed_events": 1}
    assert score(store).to_json() == before


def _tree(root: Path) -> list[tuple[str, int, str]]:
    return sorted(
        (str(path.relative_to(root)), path.stat().st_size, hashlib.sha256(path.read_bytes()).hexdigest())
        for path in root.rglob("*")
        if path.is_file()
    )


def test_scoring_writes_nothing_to_the_store(tmp_path):
    """The Dojo reads the record, never writes it: every file's path, size and sha256 is unchanged."""
    store = build_run(tmp_path, [A, B, C])
    before = _tree(tmp_path)
    score(store)
    assert _tree(tmp_path) == before


def test_label_order_does_not_change_the_scorecard_bytes(tmp_path):
    """One input, one byte string: reversing the label snapshot's document order changes nothing."""
    store = build_run(tmp_path, [A, B, C])
    forward = score(store)
    backward = score(store, Labels(tuple(reversed(base_labels().docs))))
    assert forward.to_json() == backward.to_json()
    assert forward.scorecard_hash == backward.scorecard_hash


def _other_table():
    mapping = yaml.safe_load((SOURCE_ROOT / "measures" / "metrics.yaml").read_text(encoding="utf-8"))
    mapping["metrics"][0]["description"] += " (changed)"
    return load_metric_table(mapping)


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(
            lambda: {"profile": load_scoring_profile({**PROFILE_MAPPING, "version": "2"})}, id="profile"
        ),
        pytest.param(lambda: {"table": _other_table()}, id="metric-table"),
        pytest.param(
            lambda: {"selectors": replace(LEGACY_SELECTORS, run_doc_ids=("_run", "_batch"))},
            id="outcome-selectors",
        ),
        pytest.param(
            lambda: {
                "labels": replace(base_labels(), snapshot_id="snapshot-2"),
                "pins": RunPins("snapshot-2"),
            },
            id="snapshot",
        ),
    ],
)
def test_each_input_is_in_the_inputs_hash(tmp_path, change):
    """Changing the profile, the metric table, the label snapshot or the outcome selectors changes
    ``inputs_hash``. Regression (#106 review): the selectors decide which events, blobs and class
    decisions are scored, but were left out of the provenance, so two rules shared one hash."""
    store = build_run(tmp_path, [A, B, C])
    base = score(store)
    overrides = change()
    other = score(store, overrides.pop("labels", None), **overrides)
    assert other.inputs_hash != base.inputs_hash


# --- buckets ---------------------------------------------------------------------------------------


def test_every_document_lands_in_exactly_one_bucket(tmp_path):
    """Bucket conservation over a run with one document per bucket: the buckets sum to the run's eight
    documents, and the zero buckets score every requested field 0. Each failure row says what it did:
    the output error (an item class confidence of 1.5) zeroed its document and the warning (an error
    event with no cause) was only reported; the error document still scores as an output error."""
    specs = [
        A,
        DocSpec("excluded", {"policy_number": "P"}, intake=False),
        DocSpec("unlabelled", {"policy_number": "P"}),
        DocSpec("unverified", {"policy_number": "P"}),
        DocSpec("unreadable", b"[1, 2]"),
        DocSpec("error", None, item_kind="error", error_cause=None),
        DocSpec("missing", None, item_kind=None),
        DocSpec("zeroed", {"policy_number": "P"}, class_confidence=1.5),
    ]
    label = {"policy_number": Label("P", "gold")}
    docs = [base_labels().docs[0]] + [
        Doc(spec.text, spec.doc_id, label, verified=spec.text != "unverified")
        for spec in specs[1:]
        if spec.text != "unlabelled"
    ]
    card = score(build_run(tmp_path, specs), Labels(tuple(docs)), unverified="flag")
    buckets = {doc.doc_id: doc.bucket for doc in card.documents}
    assert [buckets[spec.doc_id] for spec in specs] == [
        "scored",
        "excluded_by_contract",
        "unlabelled",
        "flagged_unverified",
        "excluded_output_unreadable",
        "scored_zero_output_error",
        "scored_zero_output_missing",
        "scored_zero_by_contract",
    ]
    assert card.counts.documents == 8 and sum(card.counts.buckets.values()) == 8
    assert all(card.counts.buckets[b] == 1 for b in DOCUMENT_BUCKETS)
    for spec in specs[5:]:
        doc = next(d for d in card.documents if d.doc_id == spec.doc_id)
        assert doc.fields == (("policy_number", 0.0, "gold"),)
    effects = {row.rule_id: (row.severity, row.rule_class, row.effect) for row in card.contract_failures}
    assert effects["S0.intake_original"] == ("error", "integrity", "excluded")
    assert effects["S5.item_class_confidence_range"] == ("error", "output", "zeroed")
    assert effects["S5.error_has_cause"] == ("warning", "output", "reported")


@pytest.mark.parametrize(
    "buckets",
    [
        pytest.param({**{b: 0 for b in DOCUMENT_BUCKETS}, "scored": 2}, id="short"),
        pytest.param({**{b: 0 for b in DOCUMENT_BUCKETS}, "scored": 4}, id="over"),
        pytest.param({**{b: 0 for b in DOCUMENT_BUCKETS[1:]}, "scored": 3, "lost": 0}, id="unknown-bucket"),
    ],
)
def test_document_counts_refuse_buckets_that_do_not_sum_to_the_run(buckets):
    """A document counted twice, lost, or put in an unknown bucket refuses the scorecard."""
    with pytest.raises(ScoreRunRefused) as caught:
        DocumentCounts(documents=3, buckets=buckets)
    assert caught.value.code == "document_count_mismatch"


def test_class_rows_are_computed_once_the_class_label_tier_is_set(tmp_path, monkeypatch):
    """With the interim class-tier switch set to ground_truth (the tier will come from each label once
    the labels package publishes one), accuracy and f1_macro are computed on the trusted slice. C is
    predicted as ``letter``: accuracy 2/3; one-vs-rest for the one expected class has precision 1,
    recall 2/3, so F1 = 0.8."""
    import mailroom_dojo.runs.score as score_module

    monkeypatch.setattr(score_module, "CLASS_LABEL_TIER", "ground_truth")
    card = score(build_run(tmp_path, [A, B, replace(C, doc_type="letter")]))
    assert value(card, "accuracy", "trusted") == 0.6667
    assert value(card, "f1_macro", "trusted") == 0.8
    assert value(card, "accuracy", "silver") is None


def test_the_accuracy_row_carries_its_wilson_interval(tmp_path, monkeypatch):
    """Regression (#106 review): a reported rate carries its sample size and its interval
    (``.codeant/review.json``, scoring-changes-are-listed). Accuracy 2/3 over n=3 has the 95% Wilson
    interval [0.2076, 0.9386], bounds rounded outward (``statistics.wilson_ci``)."""
    import mailroom_dojo.runs.score as score_module

    monkeypatch.setattr(score_module, "CLASS_LABEL_TIER", "ground_truth")
    card = score(build_run(tmp_path, [A, B, replace(C, doc_type="letter")]))
    measure = card.row("accuracy", "trusted").measure
    assert measure.n == 3 and measure.ci is not None
    assert (measure.ci.low, measure.ci.high, measure.ci.level, measure.ci.method) == (
        0.2076,
        0.9386,
        0.95,
        "wilson",
    )


def test_the_accuracy_interval_contains_the_exact_one(tmp_path, monkeypatch):
    """Regression (#106 pre-PR review): the interval was taken from accuracy's value after rounding to
    4 places, so at 2/6 the reported upper bound 0.7 sat below the exact 0.700012. It now comes from
    the unrounded share of hits, rounded outward: [0.0967, 0.7001] contains [0.096769, 0.700012]."""
    import mailroom_dojo.runs.score as score_module

    monkeypatch.setattr(score_module, "CLASS_LABEL_TIER", "ground_truth")
    wrong = [replace(spec, text=f"{spec.text} {i}", doc_type="letter") for i, spec in enumerate([C, C, C, C])]
    labels = Labels((*base_labels().docs[:2], *(Doc(w.text, w.doc_id, {}, doc_class=CLASS) for w in wrong)))
    card = score(build_run(tmp_path, [A, B, *wrong]), labels)
    measure = card.row("accuracy", "trusted").measure
    assert measure.n == 6 and measure.ci is not None
    assert (measure.ci.low, measure.ci.high) == (0.0967, 0.7001)


def test_scorecard_mappings_cannot_be_changed_after_hashing(tmp_path):
    """Regression (#48 review; outcome selectors since the #106 pre-PR review): the bucket counts, the
    contract provenance, nested vocabularies included, and the outcome selectors were plain dicts, so a
    caller could change them and ``to_json()`` would no longer match ``scorecard_hash``. Each
    assignment now raises ``TypeError``; the bytes and the hash stay as built."""
    card = score(build_run(tmp_path, [A, B, C]))
    before = card.to_json()
    with pytest.raises(TypeError):
        card.counts.buckets["scored"] = 999  # type: ignore[index]
    with pytest.raises(TypeError):
        card.provenance.contract["policy"] = "tampered"  # type: ignore[index]
    with pytest.raises(TypeError):
        card.provenance.contract["vocabularies"]["review_causes"] = "tampered"  # type: ignore[index]
    with pytest.raises(TypeError):
        card.provenance.outcome_selectors["class_key"] = "tampered"  # type: ignore[index]
    assert isinstance(card.provenance.outcome_selectors["final_nodes"], tuple)
    assert card.to_json() == before
    body = json.loads(before)
    assert body.pop("scorecard_hash") == card.scorecard_hash == hash_obj(body)
    assert body["provenance"]["contract"]["vocabularies"] == dict(card.provenance.contract["vocabularies"])
    assert pickle.loads(pickle.dumps(card)).to_json() == before


def _tombstone(store: Store, sha: str) -> None:
    store.blobs.tombstone(sha, "synthetic lawful deletion")


def _delete(store: Store, sha: str) -> None:
    store.blobs.content_path(sha).unlink()


def _corrupt(store: Store, sha: str) -> None:
    store.blobs.content_path(sha).write_bytes(b'{"policy_number": "P-1", "changed": true}')


@pytest.mark.parametrize(
    ("damage", "after_open"),
    [
        pytest.param(_tombstone, False, id="tombstoned"),
        pytest.param(_delete, True, id="missing"),
        pytest.param(_corrupt, True, id="corrupt"),
    ],
)
def test_an_extraction_blob_that_cannot_be_read_is_excluded_and_counted(tmp_path, damage, after_open):
    """Regression guard (#48 review): the record's blob errors become ``BlobUnavailable``, so a
    tombstoned (a lawful deletion, which verification passes), missing or corrupt extraction blob puts
    its document in ``excluded_output_unreadable`` instead of failing the run. A missing or corrupt
    blob fails verification, so those are damaged after the run was opened."""
    store = build_run(tmp_path, [A, B, C])
    (event,) = [e for e in store.log.iter_events(RUN_ID, A.doc_id) if e.node == "item"]
    (ref,) = event.outputs
    if not after_open:
        damage(store, ref.sha256)
    run = open_sealed_run(store.log, store.blobs, RUN_ID)
    if after_open:
        damage(store, ref.sha256)
    kwargs = {
        "pins": RunPins(SNAPSHOT),
        "contract": load_contract(CONTRACT_PATH),
        "vocabularies": VOCABULARIES,
    }
    card = score_run(
        run, base_labels(), load_scoring_profile(PROFILE_MAPPING), Schemas(), load_metric_table(), **kwargs
    )
    doc_a = next(doc for doc in card.documents if doc.doc_id == A.doc_id)
    assert (doc_a.bucket, doc_a.outcome, doc_a.fields) == ("excluded_output_unreadable", "unreadable", ())
    assert card.counts.buckets["excluded_output_unreadable"] == 1 and card.counts.buckets["scored"] == 2


def test_a_run_value_rounds_once_not_per_document():
    """Regression (#48 review): document means of 0, 1/7 and 1/7 give a run value of 2/21 = 0.0952. The
    old code rounded each document mean first (0.1429) and the run value again, giving 0.0953."""
    from mailroom_dojo.measures import Subject
    from mailroom_dojo.runs.score import _measure, _ScoredField

    def doc(doc_id: str, right: int) -> list[_ScoredField]:
        return [
            _ScoredField(doc_id, CLASS, f"field_{i}", 1.0 if i < right else 0.0, "gold", "gold")
            for i in range(7)
        ]

    per_doc = {"d0": doc("d0", 0), "d1": doc("d1", 1), "d2": doc("d2", 1)}
    measure = _measure("extraction_overall_score", "trusted", Subject(), per_doc)
    assert (measure.value, measure.n) == (0.0952, 3)


# --- the window between verification and the read -------------------------------------------------


def _segment(store: Store) -> Path:
    return store.root / "runs" / RUN_ID / "segments" / "w0.jsonl"


def _rewrite_line(store: Store, node: str, change: Any) -> None:
    """Rewrite A's event of ``node`` with ``change`` applied and its own hash recomputed."""
    lines = _segment(store).read_bytes().splitlines(keepends=True)
    for i, line in enumerate(lines):
        raw = json.loads(line)
        if raw["doc_id"] == A.doc_id and raw["node"] == node:
            change(raw)
            raw["hash"] = record_event_hash(raw)
            lines[i] = record_canonical_json(raw) + b"\n"
    _segment(store).write_bytes(b"".join(lines))


def _flip_decision_byte(store: Store) -> None:
    data = _segment(store).read_bytes()
    _segment(store).write_bytes(data.replace(b'"stage":"archived"', b'"stage":"archivee"', 1))


def _break_json(store: Store) -> None:
    data = _segment(store).read_bytes()
    _segment(store).write_bytes(b"X" + data[1:])


def _invalid_field(store: Store) -> None:
    _rewrite_line(store, "item", lambda raw: raw.update(attempt=-1))


def _relink(store: Store) -> None:
    _rewrite_line(store, "dataset", lambda raw: raw["payload"].update(split="calibration"))


@pytest.mark.parametrize(
    ("tamper", "kind"),
    [
        pytest.param(_flip_decision_byte, "bad_hash", id="byte-flipped"),
        pytest.param(_break_json, "corrupt_line", id="not-json"),
        pytest.param(_invalid_field, "invalid_event", id="invalid-event-rehashed"),
        pytest.param(_relink, "broken_link", id="earlier-event-rehashed"),
    ],
)
def test_a_record_changed_after_verification_is_refused(tmp_path, monkeypatch, tamper, kind):
    """Regression (#48 review): the reader re-checks what it reads, so segment bytes changed between
    ``verify_run`` and the read are refused as ``RunDamagedError`` naming the record's problem kind: a
    flipped byte (its hash no longer matches), a line that is no JSON, an invalid event whose hash was
    recomputed, and an earlier event rehashed so the next event's ``prev_hash`` no longer links. The old
    reader scored the changed bytes, or raised the record's own ``CorruptLine`` or ``InvalidEvent``."""
    import mailroom_dojo.runs.record_reader as reader

    store = build_run(tmp_path, [A, B, C])
    real_verify = reader.verify_run

    def verify_then_tamper(log, blobs, run_id):
        report = real_verify(log, blobs, run_id)
        tamper(store)
        return report

    monkeypatch.setattr(reader, "verify_run", verify_then_tamper)
    with pytest.raises(RunDamagedError) as caught:
        open_sealed_run(store.log, store.blobs, RUN_ID)
    assert caught.value.kinds == (kind,)


def test_the_run_hash_is_of_the_bytes_the_header_was_read_from(tmp_path, monkeypatch):
    """Regression (#48 review): ``run.json`` is read once, so the header and ``run_hash`` come from the
    same bytes even when the file changes between two reads (here every read after verification after
    the first returns another valid header). The old reader read it twice."""
    import mailroom_dojo.runs.record_reader as reader

    store = build_run(tmp_path, [A, B, C])
    real_verify, real_read_bytes = reader.verify_run, Path.read_bytes
    reads: list[Path] = []

    def read_bytes(path: Path) -> bytes:
        data = real_read_bytes(path)
        if path.name == "run.json":
            reads.append(path)
            if len(reads) > 1:
                return data.replace(b"synthetic-backend", b"synthetic-backenX")
        return data

    def verify_then_watch(log, blobs, run_id):
        report = real_verify(log, blobs, run_id)
        monkeypatch.setattr(Path, "read_bytes", read_bytes)
        return report

    monkeypatch.setattr(reader, "verify_run", verify_then_watch)
    run = open_sealed_run(store.log, store.blobs, RUN_ID)
    stored = record_canonical_json(run.header.model_dump(mode="json"))
    assert run.run_hash == hashlib.sha256(stored).hexdigest()


def _seal_file(store: Store, n: int) -> Path:
    return store.root / "runs" / RUN_ID / "seals" / f"{n}.json"


def _edit_seal_head(store: Store) -> None:
    """Point one sealed head at the document's seq-0 hash, keeping the seal's stale stored hash."""
    raw = json.loads(_seal_file(store, 0).read_bytes())
    lines = [json.loads(line) for line in _segment(store).read_bytes().splitlines()]
    first = next(line for line in lines if line["doc_id"] == A.doc_id and line["seq"] == 0)
    raw["doc_heads"][A.doc_id] = first["hash"]
    _seal_file(store, 0).write_bytes(record_canonical_json(raw))


def _corrupt_seal(store: Store) -> None:
    _seal_file(store, 0).write_bytes(b"{not json")


def _remove_seal(store: Store) -> None:
    _seal_file(store, 0).unlink()


def _unreadable_seal(store: Store) -> None:
    """Replace the seal file with a folder, so reading it fails with an OSError that is not
    FileNotFoundError (IsADirectoryError, as a permission error would)."""
    _seal_file(store, 0).unlink()
    _seal_file(store, 0).mkdir()


@pytest.mark.parametrize(
    ("tamper", "kind"),
    [
        pytest.param(_edit_seal_head, "seal_mismatch", id="head-edited-stale-hash"),
        pytest.param(_corrupt_seal, "seal_corrupt", id="not-json"),
        pytest.param(_remove_seal, "seal_missing", id="removed"),
        pytest.param(_unreadable_seal, "seal_corrupt", id="unreadable"),
    ],
)
def test_a_seal_changed_after_verification_is_refused(tmp_path, monkeypatch, tamper, kind):
    """Regression (#106 review, CodeAnt nitpick 2, and its pre-PR review): the verified seal was read
    again through ``list_seals``, which checks no hash, so a sealed head edited after verification
    shortened the scored prefix while the stale seal hash was recorded as provenance, and a corrupted
    seal file escaped as the record's raw ``SealCorrupt``. The reader now re-checks the seal it reads
    against its own hash and names each problem as a ``RunDamagedError``."""
    import mailroom_dojo.runs.record_reader as reader

    store = build_run(tmp_path, [A, B, C])
    real_verify = reader.verify_run

    def verify_then_tamper(log, blobs, run_id):
        report = real_verify(log, blobs, run_id)
        tamper(store)
        return report

    monkeypatch.setattr(reader, "verify_run", verify_then_tamper)
    with pytest.raises(RunDamagedError) as caught:
        open_sealed_run(store.log, store.blobs, RUN_ID)
    assert caught.value.kinds == (kind,)


def test_a_run_turned_into_a_service_period_after_verification_is_refused(tmp_path, monkeypatch):
    """Regression (#106 review): ``closed`` comes from the header verification read, so a ``run.json``
    rewritten after it as a ``service_period`` run (never closed) with the same run id was scored.
    The reader now applies the closed rule to the header it parsed from the bytes it hashes."""
    import mailroom_dojo.runs.record_reader as reader

    store = build_run(tmp_path, [A, B, C])
    real_verify = reader.verify_run
    run_json = store.root / "runs" / RUN_ID / "run.json"

    def verify_then_reopen(log, blobs, run_id):
        report = real_verify(log, blobs, run_id)
        raw = json.loads(run_json.read_bytes())
        raw["kind"] = "service_period"
        run_json.write_bytes(record_canonical_json(raw))
        return report

    monkeypatch.setattr(reader, "verify_run", verify_then_reopen)
    with pytest.raises(UnsealedRunError):
        open_sealed_run(store.log, store.blobs, RUN_ID)


_SEQUENCES = ["final_nodes", "final_kinds", "error_kinds", "run_doc_ids"]


@pytest.mark.parametrize(
    "change",
    [
        *[pytest.param({f: list(getattr(LEGACY_SELECTORS, f))}, id=f"{f}-list") for f in _SEQUENCES],
        pytest.param({"final_nodes": ("item", 1)}, id="non-string-item"),
        pytest.param({"run_doc_ids": ("_run", "\ud800")}, id="lone-surrogate-item"),
        pytest.param({"class_key": ["doc_type"]}, id="class-key-list"),
        pytest.param({"extraction_role": None}, id="extraction-role-none"),
    ],
)
def test_outcome_selectors_refuse_mutable_or_non_text_values(change):
    """Regression (#106 review and its pre-PR review): ``OutcomeSelectors`` is frozen, but a list
    passed as one of its sequences stayed mutable, so a module-level selector value could change
    after it was hashed; a non-string item, a non-string scalar, or a string that cannot be encoded
    (it would fail the provenance hash with a raw error) was let through too. Each is a TypeError."""
    with pytest.raises(TypeError):
        replace(LEGACY_SELECTORS, **change)


def test_equivalent_outcome_selectors_share_one_inputs_hash(tmp_path):
    """Regression (#106 pre-PR review): the selector sequences are read only as sets, so reordered or
    repeated entries score the same and must give the same ``inputs_hash``."""
    store = build_run(tmp_path, [A, B, C])
    base = score(store)
    shuffled = replace(LEGACY_SELECTORS, final_kinds=("error", "output", "error"))
    assert score(store, selectors=shuffled).inputs_hash == base.inputs_hash


def test_contract_policy_tuple_matches_the_policy_type():
    """The policy tuple used for checks and messages lists exactly the ``ContractPolicy`` values."""
    from typing import get_args

    from mailroom_dojo.runs.contracts_gate import CONTRACT_POLICIES, ContractPolicy

    assert get_args(ContractPolicy) == CONTRACT_POLICIES


@pytest.mark.parametrize("policy", ["exclude", "refuse"])
def test_a_failed_run_scope_error_rule_refuses_the_run_under_either_policy(tmp_path, policy):
    """A run-scope error rule that fails on the run itself (legacy v2 ``S0.run_has_documents``:
    a run with no documents) has no document to leave out, so the gate refuses the run under
    both policies (#96, ``ContractReport.run_errors``) instead of scoring it as clean."""
    from mailroom_dojo.runs.contracts_gate import gate_run

    store = build_run(tmp_path, [A])
    header = open_sealed_run(store.log, store.blobs, RUN_ID).header.model_copy(update={"document_ids": []})
    with pytest.raises(ContractRunRefused) as raised:
        gate_run(load_contract(CONTRACT_PATH), header, [], policy=policy, vocabularies=VOCABULARIES)
    assert raised.value.code == "run_contract_failed", str(raised.value)
    assert "S0.run_has_documents" in str(raised.value)


def test_a_contract_zeroed_document_with_an_unreadable_output_still_scores_zero(tmp_path):
    """Regression (#106 review): a document that failed an output error rule is scored 0 whatever its
    output blob holds. Before, an unreadable extraction was checked first, so the document left every
    row and the run mean rose instead of counting its fields as 0."""
    zeroed = DocSpec("zeroed unreadable", b"[1, 2]", class_confidence=1.5)
    label = {"policy_number": Label("P", "gold")}
    labels = Labels((base_labels().docs[0], Doc(zeroed.text, zeroed.doc_id, label)))
    card = score(build_run(tmp_path, [A, zeroed]), labels)
    doc = next(d for d in card.documents if d.doc_id == zeroed.doc_id)
    assert (doc.bucket, doc.fields) == ("scored_zero_by_contract", (("policy_number", 0.0, "gold"),))


def test_a_field_with_a_tier_but_no_status_takes_the_document_s_status(tmp_path, monkeypatch):
    """Regression (#106 review): a scored field with a tier but no label status of its own (a marker
    derived from the subclass) rests on the document's labels, so it takes their combined status. It
    used to be recorded as ``mixed``, which turned an all-gold slice ``mixed``."""
    import mailroom_dojo.runs.score as score_module

    real = score_module.expected_values

    def without_one_status(*args, **kwargs):
        expected = real(*args, **kwargs)
        statuses = {k: v for k, v in expected.field_status.items() if k != "claim_ref"}
        return replace(expected, field_status=type(expected.field_status)(statuses))

    gold = {"policy_number": Label("P-1", "gold"), "claim_ref": Label("C-9", "gold")}
    monkeypatch.setattr(score_module, "expected_values", without_one_status)
    card = score(build_run(tmp_path, [A]), Labels((Doc(A.text, A.doc_id, gold),)))
    row = next(
        r
        for r in card.rows
        if r.metric == "extraction_overall_score"
        and r.slice == "trusted"
        and r.measure.subject.doc_class is None
    )
    assert row.measure.label_status == "gold"
