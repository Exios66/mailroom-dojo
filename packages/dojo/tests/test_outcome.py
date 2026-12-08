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
import pickle
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest
import yaml
from hypothesis import given
from hypothesis import strategies as st
from scipy.stats import beta

from dojo_testkit import REPOSITORY_ROOT
from mailroom_common.errors import ConfigError
from mailroom_common.thresholds import load_registry
from mailroom_dojo.measures import Measure, SilverInHeadlineError, load_metric_table
from mailroom_dojo.outcome import (
    LEGACY_ROUTES,
    OUTCOMES,
    OutcomeBars,
    OutcomeRow,
    Route,
    exact_interval,
    grade_document,
    grade_run,
    read_route,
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
from mailroom_dojo.runs import score as score_module
from mailroom_record import BlobStore, EventLog, Run, seal_run

REGISTRY = REPOSITORY_ROOT / "config" / "thresholds.yaml"
RUN_ID = "synthetic-outcome-run"
TS = "2026-12-01T00:00:00Z"
SNAPSHOT = "synthetic-snapshot"
POLICY, LETTER, MEMO = "auto_policy_declaration", "letter", "memo"
STATUS = {"gold": "gold", "ground_truth": "hub", "silver": "interim"}
FIELDS = {POLICY: ("a", "b", "c"), LETTER: ("ref",), MEMO: ("m",)}
PROFILE = {
    "profile_format": 1,
    "client": "synthetic",
    "version": "1",
    "classes": [
        {"key": POLICY, "status": "live", "fields": {"a": "id", "b": "id", "c": "id"}},
        {"key": LETTER, "status": "live", "fields": {"ref": "id"}},
        {"key": MEMO, "status": "live", "fields": {"m": "id"}},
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
        "a route-less document is a crash even if its outcome reads",
        result(GOLD2),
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
        "a wrong class is a wrong archive while the class label tier is unpublished",
        result(GOLD2, predicted=LETTER),
        ARCHIVE,
        "wrong",
        "classification:wrong_class",
        -1.0,
    ),
    (
        "an unread class is a wrong archive too",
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


MIXED4 = [("a", 1.0, "gold"), ("b", 1.0, "gold"), ("c", 1.0, "silver"), ("d", 1.0, "silver")]


@pytest.mark.parametrize(
    ("class_tier", "slice_", "outcome", "cause", "tiers"),
    [
        (None, "trusted", "wrong", "classification:wrong_class", {"gold"}),
        (None, "silver", "wrong", "classification:wrong_class", {"silver"}),
        ("ground_truth", "trusted", "wrong", "classification:wrong_class", {"gold"}),
        ("gold", "trusted", "wrong", "classification:wrong_class", {"gold"}),
        ("silver", "trusted", "unscorable", "classification:tier_off_slice", {"gold"}),
        ("silver", "silver", "wrong", "classification:wrong_class", {"silver"}),
        ("ground_truth", "silver", "unscorable", "classification:tier_off_slice", {"silver"}),
    ],
    ids=[
        "unpublished tier, trusted",
        "unpublished tier, silver",
        "ground-truth class label judges trusted",
        "gold class label judges trusted",
        "silver class label never judges trusted",
        "silver class label judges silver",
        "trusted class label never judges silver",
    ],
)
def test_a_class_mismatch_rests_on_the_class_label_tier(class_tier, slice_, outcome, cause, tiers):
    """Owner rulings of 2026-12-07 (outcomes count a class mismatch as wrong) and 2026-12-06 on
    #48 (#50 review, finding 1): while the class label tier is unpublished, a class mismatch is a
    wrong archive on both slices, its tiers are the slice's field tiers alone and it is flagged
    ``class_tier_unpublished``; once published, it is wrong only on the slice of the class
    label's tier, with that tier stated beside the field tiers (gold fields, a ground-truth class
    label: both), and unscorable on the other slice, never wrong there."""
    graded = grade_document(result(MIXED4, predicted=LETTER), ARCHIVE, BARS, slice_, class_tier=class_tier)
    assert (graded.outcome, graded.cause) == (outcome, cause)
    stated = {class_tier} if outcome == "wrong" and class_tier is not None else set()
    assert graded.tiers == tiers | stated
    assert graded.class_tier_unpublished is (class_tier is None)
    assert graded.to_dict()["class_tier_unpublished"] is (class_tier is None)


def test_a_class_match_or_a_below_bar_archive_is_never_flagged_for_the_class_tier():
    """Only a verdict that rests on the class label is flagged ``class_tier_unpublished``: a
    class match, or a below-bar archive of the right class, is graded on its fields alone."""
    for doc in (result(GOLD2), result([("a", 0.0, "gold"), ("b", 0.0, "gold")])):
        graded = grade_document(doc, ARCHIVE, BARS, "trusted")
        assert graded.outcome in ("correct", "wrong") and not graded.class_tier_unpublished


def test_grade_document_refuses_an_ungraded_bucket_or_slice():
    """Only scored buckets, the two slices and a label tier for the class label are graded;
    anything else is refused, never guessed."""
    with pytest.raises(ValueError, match="not graded"):
        grade_document(result(GOLD2, bucket="unlabelled"), ARCHIVE, BARS, "trusted")
    with pytest.raises(ValueError, match="slice"):
        grade_document(result(GOLD2), ARCHIVE, BARS, "pooled")
    with pytest.raises(ValueError, match="class_tier"):
        grade_document(result(GOLD2), ARCHIVE, BARS, "trusted", class_tier="interim")


# --- the route ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class FinalEvent:
    """The four event attributes read_route reads (a stand-in for a record event)."""

    seq: int
    decision: Any
    node: str = "item"
    kind: str = "output"


def test_read_route_reads_the_highest_seq_final_event():
    """The route is the last final event's (highest seq, in any order), as read_outcome reads it;
    a non-final event never decides it."""
    events = [
        FinalEvent(3, {"stage": "archived"}),
        FinalEvent(1, {"stage": "review", "review_causes": ["judge_partial"]}),
        FinalEvent(9, {"stage": "review"}, node="other"),
    ]
    assert read_route(events, LEGACY_SELECTORS, LEGACY_ROUTES) == Route("archive")
    assert read_route(events[1:], LEGACY_SELECTORS, LEGACY_ROUTES) == Route("review", ("judge_partial",))
    assert read_route(events[2:], LEGACY_SELECTORS, LEGACY_ROUTES) == Route("none")


def test_review_causes_outside_the_closed_vocabulary_never_reach_the_report():
    """Regression (#50 review, finding 4): a cause string the selectors' vocabulary does not name
    (a name, a host, free text) is read as the fixed token ``unlisted``, never copied; objects are
    dropped and repeats kept once, in record order."""
    causes = ["Jane Doe", "acme-corp.example.com", {"sha256": "0" * 64, "chars": 3}, "judge_partial"]
    causes += ["judge_partial", "someone", "parse_error"]
    route = read_route(
        [FinalEvent(1, {"stage": "review", "review_causes": causes})], LEGACY_SELECTORS, LEGACY_ROUTES
    )
    assert route == Route("review", ("unlisted", "judge_partial", "parse_error"))
    assert grade_document(result(GOLD2), route, BARS, "trusted").cause == "review:unlisted"


def test_the_legacy_cause_vocabulary_is_the_review_causes_dictionary():
    """LEGACY_ROUTES names exactly the review cause keys of the dictionaries package's data
    (read as a file: the Dojo does not import that package)."""
    path = REPOSITORY_ROOT / "packages/dictionaries/src/mailroom_dictionaries/data/review_causes.yaml"
    keys = {entry["key"] for entry in yaml.safe_load(path.read_text(encoding="utf-8"))["entries"]}
    assert set(LEGACY_ROUTES.cause_vocabulary) == keys


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"review_values": ("archived",)}, ValueError),
        ({"cause_vocabulary": ["judge_partial"]}, TypeError),
        ({"cause_vocabulary": ("unlisted",)}, ValueError),
    ],
    ids=["a value meaning both archive and review", "a vocabulary list", "the fixed token as a cause"],
)
def test_route_selectors_refuse_an_ambiguous_or_mutable_shape(change, error):
    """A route value cannot mean both archive and review, the vocabulary is an immutable tuple,
    and the fixed token for an unlisted cause cannot be listed as a cause."""
    with pytest.raises(error):
        replace(LEGACY_ROUTES, **change)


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


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"utility": {**BARS.utility, "review": math.nan}}, ValueError),
        ({"utility": {**BARS.utility, "wrong": math.inf}}, ValueError),
        ({"quality_bar": math.nan}, ValueError),
        ({"provisional": "measures.outcome.quality_bar"}, TypeError),
        ({"provisional": ("measures.outcome.quality_bar", 3)}, TypeError),
    ],
    ids=[
        "a NaN weight",
        "an infinite weight",
        "a NaN bar",
        "provisional as one string",
        "a provisional non-string",
    ],
)
def test_bars_refuse_a_non_finite_number_or_a_malformed_provisional_list(change, error):
    """A NaN or infinite bar or weight would grade silently (every comparison false); a provisional
    list given as one string would be split into its letters. Both are refused (#50 review)."""
    fields = {
        "quality_bar": BARS.quality_bar,
        "min_labelled_fields": BARS.min_labelled_fields,
        "utility": dict(BARS.utility),
        **change,
    }
    with pytest.raises(error):
        OutcomeBars(**fields)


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
    """One synthetic document: its record events and its labels (``None``: unlabelled). ``kind``
    ``"none"`` writes no event at all; a ``predicted`` that is not a dict is an unreadable output."""

    name: str
    stage: str
    predicted: Any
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
#:   D3 review, causes a scrubbed text object (dropped), then sorter_low_confidence twice
#:      -> review:sorter_low_confidence, -0.25 on both slices
#:   D4 an error item (labelled letter, ref gold)  -> crash mechanism:crashed, -1 on both
#:   D5 archived as letter, labelled policy (a gold, b ground truth, both right)
#:      -> wrong classification:wrong_class, -1            | unscorable 0 (no silver field)
#:      (class label tier unpublished: flagged class_tier_unpublished, tiers the field tiers;
#:      with a ground-truth class tier: the same verdict, ground truth stated, not flagged)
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
        causes=({"sha256": "0" * 64, "chars": 12}, "sorter_low_confidence", "sorter_low_confidence"),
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
            if spec.kind == "none":
                continue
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


#: Two documents only the whole-run test adds (#50 second review, R5 and R6):
#:   D9  no event at all (labelled policy, a and b gold) -> crash mechanism:no_final_event, -1 on
#:       both slices; in review_rate's denominator as not reviewed
#:   D10 a memo routed to review whose output is unreadable -> not graded
#:       (excluded_output_unreadable); the only memo, so the memo rows come from it alone
EXTRA = (
    Spec("doc nine", "archived", None, {"a": gold("A9"), "b": gold("B9")}, kind="none"),
    Spec("doc ten", "review", ["not", "a", "dict"], {"m": gold("M10")}, doc_type=MEMO, label_class=MEMO),
)


def test_a_run_is_graded_per_slice_with_hand_computed_numbers(tmp_path):
    """The run above plus EXTRA, per slice and never pooled (ADR-0026), with the class label tier
    unpublished (owner ruling 2026-12-07: D5's class mismatch is still a wrong archive). Ten run
    documents, eight graded (D7 is unlabelled, D10's output unreadable):
    trusted: correct 1 (D1), review 1 (D3), unscorable 1 (D6), wrong 2 (D2, D5), crash 3 (D4, D8, D9)
    silver:  correct 1 (D6), review 1, unscorable 3 (D1, D2, D5), wrong 0, crash 3
    review_rate (no labels, every run document) = 2/10 = 0.2 (D3, D10; D9 is not reviewed);
             letter (D4) alone: 0/1 = 0.0; memo (D10, graded nowhere) alone: 1/1 = 1.0
    trusted: wrong_archive_rate 2/3 = 0.6667 over 3 scorable archives (Wilson upper 0.9386),
             correct_archive_rate 1/8 = 0.125, utility (1 - 1 - 0.25 - 1 - 1 + 0 - 1 - 1) / 8
             = -0.53125, -0.5312 at four places; one wrong verdict (D5) rests on an unpublished
             class label tier: the rows state the field tiers only (gold, ground truth), status
             mixed, class_label unpublished with a count of 1
    silver:  wrong_archive_rate 0/1 = 0.0, correct_archive_rate 1/8 = 0.125,
             utility (0 + 0 - 0.25 - 1 + 0 + 1 - 1 - 1) / 8 = -0.28125, -0.2812, every silver label
             interim
    silver:  wrong_archive_rate 0/1 = 0.0, correct_archive_rate 1/7,
             utility (0 + 0 - 0.25 - 1 + 0 + 1 - 1) / 7 = -0.1786, every silver label interim
    letter:  no scorable archive, so its wrong-archive rows are missing; on trusted its one graded
             document (a crash) gives correct_archive_rate 0.0 and utility -1.0; it has no silver label.
    memo:    its review_rate row exists though no memo was graded; its label rows are missing.
    Every per-class row reads the class label (class_label unpublished); the run's review_rate
    reads none (unread).
    """
    _, _, _, report = graded_run(tmp_path, SPECS + EXTRA)
    assert report.counts("trusted") == {"correct": 1, "review": 1, "unscorable": 1, "wrong": 2, "crash": 3}
    assert report.counts("silver") == {"correct": 1, "review": 1, "unscorable": 3, "wrong": 0, "crash": 3}
    assert report.not_graded == {"excluded_output_unreadable": 1, "unlabelled": 1}
    assert report.wrong_class_unpublished_tier("trusted") == 1
    assert report.wrong_class_unpublished_tier("silver") == 0
    assert report.to_dict()["wrong_class_unpublished_tier"] == {"silver": 0, "trusted": 1}
    assert report.causes("trusted") == {
        "capability:below_bar": 1,
        "classification:wrong_class": 1,
        "labels:too_few_fields": 1,
        "mechanism:crashed": 1,
        "mechanism:no_final_event": 1,
        "mechanism:unmapped_route": 1,
        "review:sorter_low_confidence": 1,
    }
    review = report.row("review_rate", "none")
    assert (review.measure.value, review.measure.n, review.class_label) == (0.2, 10, "unread")
    letter_review = report.row("review_rate", "none", LETTER)
    assert (letter_review.measure.value, letter_review.measure.n) == (0.0, 1)
    memo_review = report.row("review_rate", "none", MEMO).measure
    assert (memo_review.value, memo_review.n) == (1.0, 1)
    assert value(report, "correct_archive_rate", "trusted", MEMO) is None
    per_class = [row for row in report.rows if row.measure.subject.doc_class is not None]
    assert per_class and {row.class_label for row in per_class} == {"unpublished"}
    assert value(report, "wrong_archive_rate", "trusted") == 0.6667
    assert value(report, "correct_archive_rate", "trusted") == 0.125
    assert value(report, "document_utility", "trusted") == -0.5312
    assert value(report, "wrong_archive_rate", "silver") == 0.0
    assert value(report, "correct_archive_rate", "silver") == 0.125
    assert value(report, "document_utility", "silver") == -0.2812
    for metric in ("wrong_archive_rate", "correct_archive_rate", "document_utility"):
        row = report.row(metric, "trusted")
        assert (row.class_label, row.wrong_class_unpublished_tier) == ("unpublished", 1), metric
    trusted = report.row("wrong_archive_rate", "trusted").measure
    assert (trusted.n, trusted.label_tiers, trusted.label_status) == (3, {"gold", "ground_truth"}, "mixed")
    low, high = exact_interval(2, 3)
    assert trusted.ci.method == "clopper_pearson" and trusted.ci.low <= low and trusted.ci.high >= high
    p, n, z = 2 / 3, 3, 1.96
    wilson_high = (p + z * z / (2 * n) + z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / (
        1 + z * z / n
    )
    assert value(report, "wrong_archive_upper95", "trusted") == pytest.approx(wilson_high, abs=1e-4)
    for metric in ("wrong_archive_rate", "correct_archive_rate", "document_utility"):
        silver = report.row(metric, "silver").measure
        assert (silver.label_tiers, silver.label_status) == ({"silver"}, "interim"), metric
    assert value(report, "correct_archive_rate", "trusted", LETTER) == 0.0
    assert value(report, "document_utility", "trusted", LETTER) == -1.0
    for metric, slice_ in (("wrong_archive_rate", "trusted"), ("document_utility", "silver")):
        letter = report.row(metric, slice_, LETTER).measure
        assert letter.value is None and letter.reason, (metric, slice_)


def test_a_published_class_label_tier_turns_the_class_check_on(tmp_path, monkeypatch):
    """The class tier is read through score_run's seam at call time: once it is ground truth, D5's
    class mismatch stays a trusted wrong archive (2 of 3 scorable archives, utility -0.4643) with
    no code change, no longer flagged as resting on an unpublished tier; the report records the
    tier, and the silver slice is unchanged."""
    monkeypatch.setattr(score_module, "CLASS_LABEL_TIER", "ground_truth")
    _, _, _, report = graded_run(tmp_path)
    assert report.counts("trusted") == {"correct": 1, "review": 1, "unscorable": 1, "wrong": 2, "crash": 2}
    assert report.causes("trusted")["classification:wrong_class"] == 1
    assert report.wrong_class_unpublished_tier("trusted") == 0
    assert report.row("wrong_archive_rate", "trusted").class_label == "ground_truth"
    assert report.row("review_rate", "none", LETTER).class_label == "ground_truth"
    assert report.row("review_rate", "none").class_label == "unread"
    assert value(report, "wrong_archive_rate", "trusted") == 0.6667
    assert value(report, "document_utility", "trusted") == -0.4643
    assert report.counts("silver") == {"correct": 1, "review": 1, "unscorable": 3, "wrong": 0, "crash": 2}
    assert report.to_dict()["class_label_tier"] == "ground_truth"


def test_a_wrong_class_on_an_unpublished_tier_is_wrong_on_both_slices_and_flagged(tmp_path):
    """Owner ruling 2026-12-07: a document archived as a letter but labelled a policy, with one gold
    and one silver field (field minimum 1 here), is a wrong archive on the trusted and on the silver
    slice while the class label tier is unpublished: wrong_archive_rate 1/1 = 1.0 and utility -1.0
    on each. Each verdict is flagged, the report counts one per slice, and each slice's rows state
    only its field tiers (gold; silver), never a class label tier. The flag is in the report's
    hashed body."""
    misfiled = (
        Spec(
            "misfiled",
            "archived",
            {"a": "A", "c": "C"},
            {"a": gold("A"), "c": Label("C", "silver")},
            doc_type=LETTER,
        ),
    )
    run, labels = build(tmp_path, misfiled)
    table = load_metric_table()
    card = score_run(
        run, labels, load_scoring_profile(PROFILE), Schemas(), table, pins=RunPins(snapshot_id=SNAPSHOT)
    )
    report = grade_run(run, card, replace(BARS, min_labelled_fields=1), table)
    for slice_, tiers in (("trusted", {"gold"}), ("silver", {"silver"})):
        assert report.counts(slice_)["wrong"] == 1, slice_
        assert report.causes(slice_) == {"classification:wrong_class": 1}, slice_
        assert report.wrong_class_unpublished_tier(slice_) == 1, slice_
        assert value(report, "wrong_archive_rate", slice_) == 1.0, slice_
        assert value(report, "document_utility", slice_) == -1.0, slice_
        assert report.row("wrong_archive_rate", slice_).measure.label_tiers == tiers, slice_
    assert all(doc.class_tier_unpublished for doc in report.documents)
    body = report.to_dict()
    assert all(doc["class_tier_unpublished"] is True for doc in body["documents"])
    unflagged = [replace(doc, class_tier_unpublished=False) for doc in report.documents]
    assert [doc.to_dict() for doc in unflagged] != body["documents"]


GOOD = Spec("good", "archived", {"a": "A", "b": "B"}, {"a": gold("A"), "b": gold("B")})
MISFILED = Spec(
    "misfiled", "archived", {"a": "A", "b": "B"}, {"a": gold("A"), "b": gold("B")}, doc_type=LETTER
)


@pytest.mark.parametrize(
    ("class_tier", "status", "tiers", "class_label", "flagged"),
    [
        (None, "mixed", {"gold"}, "unpublished", 1),
        ("ground_truth", "mixed", {"gold", "ground_truth"}, "ground_truth", 0),
        ("gold", "gold", {"gold"}, "gold", 0),
    ],
    ids=["unpublished class tier", "ground-truth class tier", "gold class tier"],
)
def test_a_wrong_class_row_states_the_class_label_it_rests_on(
    tmp_path, monkeypatch, class_tier, status, tiers, class_label, flagged
):
    """#50 second review, findings 1a and 3: a trusted wrong-archive rate that counts a class
    mismatch (one right archive, one misfiled with gold fields) never reads as cleanly gold. While
    the class tier is unpublished, the row keeps the verdict (owner ruling 2026-12-07) at status
    mixed, states the field tiers only and says class_label unpublished with a count of 1; the
    headline shows that measure, status mixed. Once published, the class label's status joins the
    field statuses (hub with gold: mixed) and its tier joins the tiers."""
    monkeypatch.setattr(score_module, "CLASS_LABEL_TIER", class_tier)
    _, _, table, report = graded_run(tmp_path, (GOOD, MISFILED))
    row = report.row("wrong_archive_rate", "trusted")
    assert row.measure.value == 0.5
    assert (row.measure.label_status, row.measure.label_tiers) == (status, tiers)
    assert (row.class_label, row.wrong_class_unpublished_tier) == (class_label, flagged)
    assert row.to_dict()["class_label"] == class_label
    shown = [
        m for m in report.headline(table) if m.method == "wrong_archive_rate" and m.subject.doc_class is None
    ]
    assert [(m.value, m.label_status, m.label_tiers) for m in shown] == [(0.5, status, tiers)]


def test_a_published_silver_class_tier_is_off_slice_on_trusted(tmp_path, monkeypatch):
    """#50 second review, finding 1b: with a silver class tier, a misfiled document with gold and
    silver fields is unscorable (classification:tier_off_slice) on trusted and wrong on silver
    (its rows: silver only, status mixed), never a pooled-tier error; the headline shows no silver."""
    monkeypatch.setattr(score_module, "CLASS_LABEL_TIER", "silver")
    misfiled = Spec(
        "misfiled mixed",
        "archived",
        {"a": "A", "b": "B", "c": "C"},
        {"a": gold("A"), "b": gold("B"), "c": Label("C", "silver")},
        doc_type=LETTER,
    )
    run, labels = build(tmp_path, (misfiled,))
    table = load_metric_table()
    card = score_run(
        run, labels, load_scoring_profile(PROFILE), Schemas(), table, pins=RunPins(snapshot_id=SNAPSHOT)
    )
    report = grade_run(run, card, replace(BARS, min_labelled_fields=1), table)
    assert report.causes("trusted") == {"classification:tier_off_slice": 1}
    assert report.causes("silver") == {"classification:wrong_class": 1}
    assert value(report, "wrong_archive_rate", "trusted") is None
    silver = report.row("wrong_archive_rate", "silver")
    assert (silver.measure.value, silver.measure.label_tiers, silver.measure.label_status) == (
        1.0,
        {"silver"},
        "mixed",
    )
    assert silver.class_label == "silver"
    assert all(m.label_slice != "silver" for m in report.headline(table))


def test_wrong_archive_rows_state_the_tiers_of_scorable_archives_only(tmp_path):
    """#50 second review, finding 8 (R3): the wrong-archive rows rest on the scorable archives
    (one gold archive), not on every graded document (a review with ground-truth labels too), so
    their tiers are gold alone while the every-document rows state gold and ground truth."""
    reviewed = Spec(
        "reviewed hub",
        "review",
        {"a": "A"},
        {"a": Label("A", "ground_truth"), "b": Label("B", "ground_truth")},
    )
    _, _, _, report = graded_run(tmp_path, (GOOD, reviewed))
    wrong = report.row("wrong_archive_rate", "trusted").measure
    assert (wrong.n, wrong.label_tiers) == (1, {"gold"})
    every = report.row("correct_archive_rate", "trusted").measure
    assert (every.n, every.label_tiers) == (2, {"gold", "ground_truth"})


def test_outcome_row_refuses_an_unknown_slice_or_class_basis():
    """#50 second review, finding 8 (R2): a row is on trusted, silver or none, its class label basis
    is a known word, and a count of unpublished-tier verdicts needs class_label unpublished."""
    measure = Measure.missing(method="review_rate", reason="no run document", label_status="none")
    with pytest.raises(ValueError, match="slice"):
        OutcomeRow(metric="review_rate", slice="pooled", measure=measure)
    with pytest.raises(ValueError, match="class_label"):
        OutcomeRow(metric="review_rate", slice="none", measure=measure, class_label="hub")
    with pytest.raises(ValueError, match="unpublished"):
        OutcomeRow(metric="review_rate", slice="none", measure=measure, wrong_class_unpublished_tier=1)
    assert OutcomeRow(metric="review_rate", slice="none", measure=measure).class_label == "unread"


def _same_specs(name, stage, kind="output"):
    labels = {"a": gold("A"), "b": gold("B")}
    predicted = None if kind == "error" else {"a": "A", "b": "B"}
    return tuple(Spec(f"{name} {i}", stage, predicted, labels, kind=kind) for i in range(4))


@pytest.mark.parametrize(
    ("specs", "outcome", "review_rate", "utility"),
    [
        (_same_specs("reviewed", "review"), "review", 1.0, -0.25),
        (_same_specs("crashed", "error", "error"), "crash", 0.0, -1.0),
    ],
    ids=["every document reviewed", "every document crashed"],
)
def test_rates_over_every_document_need_no_scorable_archive(tmp_path, specs, outcome, review_rate, utility):
    """Regression (#50 review, finding 2): correct_archive_rate and document_utility divide by every
    graded document, so a run that archived nothing still has them (0.0 and the outcome's weight);
    only the wrong-archive rows, over scorable archives, are missing."""
    _, _, _, report = graded_run(tmp_path, specs)
    assert report.counts("trusted")[outcome] == 4
    assert value(report, "review_rate", "none") == review_rate
    assert value(report, "correct_archive_rate", "trusted") == 0.0
    assert value(report, "document_utility", "trusted") == utility
    assert report.row("document_utility", "trusted").measure.label_tiers == {"gold"}
    documented = report.row("document_utility", "trusted").measure
    for metric in ("wrong_archive_rate", "wrong_archive_upper95"):
        missing = report.row(metric, "trusted").measure
        assert missing.value is None
        # Regression (#118, Bugbot): the slice has labels, only no scorable archive, so the missing
        # row states those labels' status and tiers, not the fail-closed "unverified" of absent labels.
        assert (missing.label_status, missing.label_tiers) == (documented.label_status, {"gold"})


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
    silver_rows = [row.measure for row in report.rows if row.slice == "silver"]
    assert any(measure.value is None for measure in silver_rows)  # the letter class has no silver label
    assert all(measure.label_tiers == {"silver"} for measure in silver_rows)
    assert not any(shown_measure is measure for shown_measure in shown for measure in silver_rows)


def test_the_report_hash_covers_the_bars_and_the_routes(tmp_path):
    """Two gradings that differ only in a bar's provenance or in a route value no document uses
    give the same outcomes but different report hashes: the hash names what the numbers rest on."""
    run, card, table, report = graded_run(tmp_path)
    flagged = replace(BARS, provisional=("measures.outcome.quality_bar",))
    widened = replace(LEGACY_ROUTES, archive_values=("archived", "filed"))
    for other in (grade_run(run, card, flagged, table), grade_run(run, card, BARS, table, routes=widened)):
        assert other.documents == report.documents
        assert other.report_hash != report.report_hash


def test_the_report_and_its_bars_pickle_and_stay_read_only(tmp_path):
    """Regression (#50 review, finding 7): the report and its bars round-trip through pickle (a
    MappingProxyType field did not) and their mappings stay read-only."""
    _, _, _, report = graded_run(tmp_path)
    back = pickle.loads(pickle.dumps(report))
    assert back.to_dict() == report.to_dict() and back.report_hash == report.report_hash
    assert pickle.loads(pickle.dumps(BARS)) == BARS
    with pytest.raises(TypeError):
        report.bars.utility["wrong"] = 0.0  # type: ignore[index]
    with pytest.raises(TypeError):
        report.not_graded["unlabelled"] = 0  # type: ignore[index]


def test_grade_run_refuses_another_runs_scorecard_or_other_selectors(tmp_path):
    """The scorecard must be this run's, read with the same outcome selectors; else refused."""
    run, card, table, _ = graded_run(tmp_path / "one")
    other, _ = build(tmp_path / "two", SPECS[:3])
    with pytest.raises(ScoreRunRefused) as caught:
        grade_run(other, card, BARS, table)
    assert caught.value.code == "scorecard_run_mismatch"
    resealed = replace(card, provenance=replace(card.provenance, seal_hash="0" * 64))
    with pytest.raises(ScoreRunRefused, match="seal"):
        grade_run(run, resealed, BARS, table)
    with pytest.raises(ScoreRunRefused, match="selectors"):
        grade_run(run, card, BARS, table, selectors=replace(LEGACY_SELECTORS, class_key="other"))


def test_grade_run_refuses_a_metric_table_other_than_the_scorecards(tmp_path):
    """Regression (#118, bot review): a scorecard scored with one metric table was graded with
    another, whose rows can check or show measures differently; the table must be the card's."""
    run, card, table, _ = graded_run(tmp_path)
    other = replace(card, provenance=replace(card.provenance, metric_table_hash="0" * 64))
    with pytest.raises(ScoreRunRefused, match="metric table") as caught:
        grade_run(run, other, BARS, table)
    assert caught.value.code == "scorecard_table_mismatch"


def test_outcome_imports_no_private_name_from_another_subpackage():
    """#50 second review, finding 9: the outcome package reads the scorecard's read-only mapping
    and the class label status map through their public names (``FrozenMapping``,
    ``CLASS_LABEL_STATUS``), never a private ``_`` name of another subpackage; the earlier private
    names stay aliases of the public ones."""
    import ast

    from mailroom_dojo.runs import scorecard as scorecard_module

    outcome_dir = REPOSITORY_ROOT / "packages" / "dojo" / "src" / "mailroom_dojo" / "outcome"
    private = []
    for path in sorted(outcome_dir.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom) and node.level >= 2:
                private += [(path.name, alias.name) for alias in node.names if alias.name.startswith("_")]
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == "run_score"
                and node.attr.startswith("_")
            ):
                private.append((path.name, node.attr))
    assert private == []
    assert scorecard_module._FrozenMapping is scorecard_module.FrozenMapping
    assert score_module._CLASS_STATUS is score_module.CLASS_LABEL_STATUS
