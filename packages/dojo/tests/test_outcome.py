"""Issue #50 (D6): document outcomes, cause codes, utility and the archive gate's rates.

Guards, each named on its test:

- the outcome rules and their order, one row per rule (``grade_document``);
- the bars and utility weights come from the threshold registry file, never from code;
- the exact two-sided interval equals the Clopper-Pearson beta quantiles;
- a whole synthetic run graded per label slice, never pooled, with hand-computed counts, rates
  and utility; the headline never shows silver;
- a scorecard of another run, or read with other selectors, is refused.

Runs are synthetic, written under ``tmp_path`` through the record package's public writer in the
record importer's sandbox shape (``decision["stage"]`` and ``decision["review_causes"]``). No
model call, no network.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from scipy.stats import beta

from dojo_testkit import REPOSITORY_ROOT
from mailroom_common.errors import ConfigError
from mailroom_common.thresholds import load_registry
from mailroom_dojo.measures import SilverInHeadlineError, load_metric_table
from mailroom_dojo.outcome import (
    OUTCOMES,
    OutcomeBars,
    Route,
    exact_interval,
    grade_document,
    grade_run,
)
from mailroom_dojo.profile import load_scoring_profile
from mailroom_dojo.runs import (
    LEGACY_SELECTORS,
    DocumentResult,
    RunPins,
    ScoreRunRefused,
    open_sealed_run,
    score_run,
)
from mailroom_record import BlobStore, EventLog, Run, seal_run

REGISTRY = REPOSITORY_ROOT / "config" / "thresholds.yaml"
RUN_ID = "synthetic-outcome-run"
TS = "2026-12-01T00:00:00Z"
SNAPSHOT = "synthetic-snapshot"
POLICY, LETTER = "auto_policy_declaration", "letter"
STATUS = {"gold": "gold", "ground_truth": "hub", "silver": "interim"}
FIELDS = {POLICY: ("a", "b", "c"), LETTER: ("ref",)}
PROFILE = {
    "profile_format": 1,
    "client": "synthetic",
    "version": "1",
    "classes": [
        {"key": POLICY, "status": "live", "fields": {"a": "id", "b": "id", "c": "id"}},
        {"key": LETTER, "status": "live", "fields": {"ref": "id"}},
    ],
}
BARS = OutcomeBars(
    quality_bar=0.9,
    min_labelled_fields=2,
    utility={"correct": 1.0, "review": -0.25, "unscorable": 0.0, "wrong": -1.0, "crash": -1.0},
)


# --- the outcome rules, one row each --------------------------------------------------------------


def result(fields, *, bucket="scored", state="ok", predicted=POLICY) -> DocumentResult:
    return DocumentResult("d", bucket, state, (), "s", POLICY, predicted, tuple(fields))


GOLD2 = [("a", 1.0, "gold"), ("b", 1.0, "ground_truth")]
ARCHIVE = Route("archive")
RULES = [
    # (name, result, route, slice, outcome, cause, utility)
    (
        "an error final event is a crash",
        result(GOLD2, state="error"),
        ARCHIVE,
        "crash",
        "mechanism:crashed",
        -1.0,
    ),
    (
        "no final event is a crash",
        result(GOLD2, state="no_final_event"),
        Route("none"),
        "crash",
        "mechanism:no_final_event",
        -1.0,
    ),
    (
        "an unmapped route is a crash",
        result(GOLD2),
        Route("unmapped"),
        "crash",
        "mechanism:unmapped_route",
        -1.0,
    ),
    (
        "review keeps its first recorded cause",
        result(GOLD2),
        Route("review", ("judge_partial", "x")),
        "review",
        "review:judge_partial",
        -0.25,
    ),
    ("review with no recorded cause", result(GOLD2), Route("review"), "review", "review:unstated", -0.25),
    (
        "one labelled field is unscorable",
        result(GOLD2[:1]),
        ARCHIVE,
        "unscorable",
        "labels:too_few_fields",
        0.0,
    ),
    (
        "silver fields do not count on the trusted slice",
        result([("a", 1.0, "gold"), ("b", 1.0, "silver"), ("c", 1.0, "silver")]),
        ARCHIVE,
        "unscorable",
        "labels:too_few_fields",
        0.0,
    ),
    (
        "too few fields stays unscorable under a wrong class",
        result(GOLD2[:1], predicted=LETTER),
        ARCHIVE,
        "unscorable",
        "labels:too_few_fields",
        0.0,
    ),
    (
        "a wrong class is a wrong archive",
        result(GOLD2, predicted=LETTER),
        ARCHIVE,
        "wrong",
        "classification:wrong_class",
        -1.0,
    ),
    (
        "an unread class is a wrong archive",
        result(GOLD2, predicted=None),
        ARCHIVE,
        "wrong",
        "classification:wrong_class",
        -1.0,
    ),
    (
        "a score at the bar is correct and earns its score",
        result([("a", 0.9, "gold"), ("b", 0.9, "gold")]),
        ARCHIVE,
        "correct",
        None,
        0.9,
    ),
    (
        "a score just below the bar is wrong (capability)",
        result([("a", 0.9, "gold"), ("b", 0.8998, "gold")]),
        ARCHIVE,
        "wrong",
        "capability:below_bar",
        -1.0,
    ),
    (
        "a contract-zeroed archive is a format failure",
        result([("a", 0.0, "gold"), ("b", 0.0, "gold")], bucket="scored_zero_by_contract"),
        ARCHIVE,
        "wrong",
        "format:contract",
        -1.0,
    ),
    (
        "an archive with no extraction is a format failure",
        result(
            [("a", 0.0, "gold"), ("b", 0.0, "gold")],
            bucket="scored_zero_output_missing",
            state="no_extraction",
        ),
        ARCHIVE,
        "wrong",
        "format:no_extraction",
        -1.0,
    ),
]


@pytest.mark.parametrize(
    ("doc", "route", "outcome", "cause", "utility"), [row[1:] for row in RULES], ids=[row[0] for row in RULES]
)
def test_outcome_rules_grade_a_document(doc, route, outcome, cause, utility):
    """Each outcome rule, in order, gives its outcome, cause code and utility on the trusted slice."""
    graded = grade_document(doc, route, BARS, "trusted")
    assert (graded.outcome, graded.cause) == (outcome, cause)
    assert graded.utility == pytest.approx(utility)


def test_grade_document_refuses_an_ungraded_bucket_or_slice():
    """Only scored buckets and the two slices are graded; anything else is refused, never guessed."""
    with pytest.raises(ValueError, match="not graded"):
        grade_document(result(GOLD2, bucket="unlabelled"), ARCHIVE, BARS, "trusted")
    with pytest.raises(ValueError, match="slice"):
        grade_document(result(GOLD2), ARCHIVE, BARS, "pooled")


# --- the bars come from the registry ----------------------------------------------------------


def _registry_copy(tmp_path: Path, *edits: tuple[str, str]) -> Path:
    path = tmp_path / "thresholds.yaml"
    text = REGISTRY.read_text(encoding="utf-8")
    for old, new in edits:
        assert old in text, old
        text = text.replace(old, new)
    path.write_text(text, encoding="utf-8")
    return path


def test_bars_are_read_from_the_registry_and_move_the_verdict(tmp_path):
    """The quality bar and utility weights are the registry's: editing the file moves the verdict
    and the utility, with no code change (#50; workspace port design, P3a row)."""
    committed = OutcomeBars.from_registry(load_registry(REGISTRY))
    assert committed.quality_bar == 0.9 and set(committed.utility) == set(OUTCOMES)
    assert "measures.outcome.quality_bar" in committed.provisional
    doc = result([("a", 0.6, "gold"), ("b", 0.6, "gold")])
    assert grade_document(doc, ARCHIVE, committed, "trusted").outcome == "wrong"
    edited = _registry_copy(
        tmp_path,
        ("outcome.quality_bar:\n    {value: 0.90", "outcome.quality_bar:\n    {value: 0.5"),
        ("outcome.utility.correct:\n    {value: 1.0", "outcome.utility.correct:\n    {value: 2.0"),
    )
    bars = OutcomeBars.from_registry(load_registry(edited))
    graded = grade_document(doc, ARCHIVE, bars, "trusted")
    assert (graded.outcome, graded.utility) == ("correct", pytest.approx(1.2))


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        (
            "  outcome.utility.crash:\n    {value: -1,",
            "  outcome.utility.crashed:\n    {value: -1,",
            "outcome.utility.crash",
        ),
        (
            "outcome.quality_bar:\n    {value: 0.90",
            "outcome.quality_bar:\n    {value: [0.9, 0.95]",
            "not a list",
        ),
        ("outcome.quality_bar:\n    {value: 0.90", "outcome.quality_bar:\n    {value: 1.5", "quality_bar"),
        (
            "outcome.min_labelled_fields:\n    {value: 2",
            "outcome.min_labelled_fields:\n    {value: 0",
            "min_labelled_fields",
        ),
    ],
    ids=["a missing weight", "a list for one number", "a bar above 1", "no field needed"],
)
def test_bars_refuse_a_missing_or_invalid_registry_entry(tmp_path, old, new, message):
    """A bar the registry lacks or holds out of range is a ConfigError naming it, never a default."""
    with pytest.raises(ConfigError, match=message):
        OutcomeBars.from_registry(load_registry(_registry_copy(tmp_path, (old, new))))


# --- the exact interval -----------------------------------------------------------------------


@given(st.integers(min_value=1, max_value=400).flatmap(lambda n: st.tuples(st.integers(0, n), st.just(n))))
def test_exact_interval_is_the_clopper_pearson_beta_quantiles(case):
    """The two-sided 95% interval equals the beta quantiles Beta(0.025; k, n-k+1) and
    Beta(0.975; k+1, n-k), with 0 and 1 at the edges, and contains k/n."""
    hits, n = case
    low, high = exact_interval(hits, n)
    want_low = 0.0 if hits == 0 else beta.ppf(0.025, hits, n - hits + 1)
    want_high = 1.0 if hits == n else beta.ppf(0.975, hits + 1, n - hits)
    assert low == pytest.approx(want_low, abs=1e-9)
    assert high == pytest.approx(want_high, abs=1e-9)
    assert low <= hits / n <= high


# --- a whole run --------------------------------------------------------------------------------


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
    doc_class: str = POLICY
    subclass: str | None = None
    verified: bool = True
    unverified_reasons: tuple[str, ...] = ()

    @property
    def scorable_fields(self) -> frozenset[str]:
        return frozenset(self.fields)


@dataclass(frozen=True)
class Labels:
    docs: tuple[Doc, ...]
    snapshot_id: str = SNAPSHOT
    manifest_hash: str = "a" * 64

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


class Schemas:
    def effective_schema(self, doc_class: str, subclass: str | None) -> Schema:
        fields = tuple(SchemaField(name, "id") for name in FIELDS[doc_class])
        return Schema(f"{doc_class}/core@v1", "c" * 64, doc_class, subclass, fields)


@dataclass(frozen=True)
class Spec:
    """One synthetic document: its record events and its labels (``None``: unlabelled)."""

    name: str
    stage: str
    predicted: dict[str, str] | None
    labels: dict[str, Label] | None
    doc_type: str = POLICY
    label_class: str = POLICY
    kind: str = "output"
    causes: tuple[Any, ...] = ()

    @property
    def doc_id(self) -> str:
        return hashlib.sha256(self.name.encode()).hexdigest()


def gold(value):
    return Label(value, "gold")


#: The run. Per document (trusted slice | silver slice), with the bars above (bar 0.9, two fields):
#:   D1 archived, a gold + b ground truth both right (1.0) | c silver wrong, one field
#:      -> correct, utility 1.0                            | unscorable 0
#:   D2 archived, a right, b wrong (0.5)                   | no silver field
#:      -> wrong capability:below_bar, -1                  | unscorable 0
#:   D3 review, causes a scrubbed text object (dropped), then low_confidence twice
#:      -> review:low_confidence, -0.25 on both slices
#:   D4 an error item (labelled letter, ref gold)  -> crash mechanism:crashed, -1 on both
#:   D5 archived as letter, labelled policy (a gold, b ground truth, both right)
#:      -> wrong classification:wrong_class, -1            | unscorable 0
#:   D6 archived, a, b, c silver, all right                | -> correct 1.0
#:      -> unscorable 0
#:   D7 unlabelled -> not graded
#:   D8 stage "parked" (no route the selectors name), a and b gold right
#:      -> crash mechanism:unmapped_route, -1 on both
SPECS = (
    Spec(
        "doc one",
        "archived",
        {"a": "A1", "b": "B1", "c": "X"},
        {"a": gold("A1"), "b": Label("B1", "ground_truth"), "c": Label("C1", "silver")},
    ),
    Spec("doc two", "archived", {"a": "A2", "b": "X"}, {"a": gold("A2"), "b": gold("B2")}),
    Spec(
        "doc three",
        "review",
        {"a": "A3", "b": "B3"},
        {"a": gold("A3"), "b": gold("B3")},
        causes=({"sha256": "0" * 64, "chars": 12}, "low_confidence", "low_confidence"),
    ),
    Spec("doc four", "error", None, {"ref": gold("R4")}, label_class=LETTER, kind="error"),
    Spec(
        "doc five",
        "archived",
        {"a": "A5", "b": "B5"},
        {"a": gold("A5"), "b": Label("B5", "ground_truth")},
        doc_type=LETTER,
    ),
    Spec(
        "doc six",
        "archived",
        {"a": "A6", "b": "B6", "c": "C6"},
        {name: Label(f"{name.upper()}6", "silver") for name in "abc"},
    ),
    Spec("doc seven", "archived", {"a": "A7"}, None),
    Spec("doc eight", "parked", {"a": "A8", "b": "B8"}, {"a": gold("A8"), "b": gold("B8")}),
)


def build(root: Path, specs=SPECS):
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
            outputs = (
                []
                if spec.predicted is None
                else [blobs.put(json.dumps(spec.predicted).encode(), "extraction")]
            )
            writer.append(
                doc_id=spec.doc_id,
                node="item",
                kind=spec.kind,
                outputs=outputs,
                cause="parse_error" if spec.kind == "error" else None,
                decision={"doc_type": spec.doc_type, "stage": spec.stage, "review_causes": list(spec.causes)},
                payload={"floor": "item"},
                ts=TS,
            )
    seal_run(log, RUN_ID, sealed_at=TS)
    run = open_sealed_run(log, blobs, RUN_ID)
    labels = Labels(
        tuple(
            Doc(spec.name, spec.doc_id, spec.labels, doc_class=spec.label_class)
            for spec in specs
            if spec.labels is not None
        )
    )
    return run, labels


def graded_run(tmp_path, specs=SPECS):
    table = load_metric_table()
    run, labels = build(tmp_path, specs)
    card = score_run(
        run, labels, load_scoring_profile(PROFILE), Schemas(), table, pins=RunPins(snapshot_id=SNAPSHOT)
    )
    return run, card, table, grade_run(run, card, BARS, table)


def value(report, metric, slice_, doc_class=None):
    return report.row(metric, slice_, doc_class).measure.value


def test_a_run_is_graded_per_slice_with_hand_computed_numbers(tmp_path):
    """The run above, per slice and never pooled (ADR-0026). Seven graded documents:
    trusted: correct 1 (D1), review 1 (D3), unscorable 1 (D6), wrong 2 (D2, D5), crash 2 (D4, D8)
    silver:  correct 1 (D6), review 1, unscorable 3 (D1, D2, D5), wrong 0, crash 2
    review_rate (no labels) = 1/7 = 0.1429; letter alone: 0/1 = 0.0
    trusted: wrong_archive_rate 2/3 = 0.6667 over 3 scorable archives, correct_archive_rate 1/7,
             utility (1 - 1 - 0.25 - 1 - 1 + 0 - 1) / 7 = -0.4643
    silver:  wrong_archive_rate 0/1 = 0.0, correct_archive_rate 1/7,
             utility (0 + 0 - 0.25 - 1 + 0 + 1 - 1) / 7 = -0.1786
    letter: no scorable archive on either slice, so its label rows are missing.
    """
    _, _, _, report = graded_run(tmp_path)
    assert report.counts("trusted") == {"correct": 1, "review": 1, "unscorable": 1, "wrong": 2, "crash": 2}
    assert report.counts("silver") == {"correct": 1, "review": 1, "unscorable": 3, "wrong": 0, "crash": 2}
    assert report.not_graded == {"unlabelled": 1}
    assert report.causes("trusted") == {
        "capability:below_bar": 1,
        "classification:wrong_class": 1,
        "labels:too_few_fields": 1,
        "mechanism:crashed": 1,
        "mechanism:unmapped_route": 1,
        "review:low_confidence": 1,
    }
    assert value(report, "review_rate", "none") == 0.1429
    assert value(report, "review_rate", "none", LETTER) == 0.0
    assert value(report, "wrong_archive_rate", "trusted") == 0.6667
    assert value(report, "correct_archive_rate", "trusted") == 0.1429
    assert value(report, "document_utility", "trusted") == -0.4643
    assert value(report, "wrong_archive_rate", "silver") == 0.0
    assert value(report, "document_utility", "silver") == -0.1786
    assert value(report, "wrong_archive_rate", "trusted", POLICY) == 0.6667
    trusted = report.row("wrong_archive_rate", "trusted").measure
    assert (trusted.n, trusted.label_tiers, trusted.label_status) == (3, {"gold", "ground_truth"}, "mixed")
    low, high = exact_interval(2, 3)
    assert trusted.ci.method == "clopper_pearson" and trusted.ci.low <= low and trusted.ci.high >= high
    p, n, z = 2 / 3, 3, 1.96
    wilson_high = (p + z * z / (2 * n) + z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / (
        1 + z * z / n
    )
    assert value(report, "wrong_archive_upper95", "trusted") == pytest.approx(wilson_high, abs=1e-4)
    assert report.row("wrong_archive_rate", "silver").measure.label_tiers == {"silver"}
    letter = report.row("document_utility", "trusted", LETTER).measure
    assert letter.value is None and "no scorable archive" in letter.reason


def test_the_headline_never_shows_silver_and_the_report_is_deterministic(tmp_path):
    """A headline or the archive gate reads gold and ground truth only (ADR-0026); grading the same
    run and scorecard twice gives the same bytes."""
    run, card, table, report = graded_run(tmp_path)
    shown = report.headline(table)
    assert shown and all(measure.label_slice != "silver" for measure in shown)
    assert any(m.method == "wrong_archive_rate" and m.label_slice == "trusted" for m in shown)
    with pytest.raises(SilverInHeadlineError):
        table.check_for_view(report.row("wrong_archive_rate", "silver").measure)
    assert grade_run(run, card, BARS, table).report_hash == report.report_hash


def test_grade_run_refuses_another_runs_scorecard_or_other_selectors(tmp_path):
    """The scorecard must be this run's, read with the same outcome selectors; else refused."""
    run, card, table, _ = graded_run(tmp_path / "one")
    other, _ = build(tmp_path / "two", SPECS[:3])
    with pytest.raises(ScoreRunRefused) as caught:
        grade_run(other, card, BARS, table)
    assert caught.value.code == "scorecard_run_mismatch"
    with pytest.raises(ScoreRunRefused, match="selectors"):
        grade_run(run, card, BARS, table, selectors=replace(LEGACY_SELECTORS, class_key="other"))
