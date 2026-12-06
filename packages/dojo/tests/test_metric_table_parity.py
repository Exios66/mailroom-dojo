"""Parity of the metric table with the old Dojo's registry, metric ids and golden baseline.

The expected side is ``fixtures/measures/old_metric_registry.json``, captured once from
llm-dojo-scoring at 23f8234c by ``scripts/capture_old_metric_registry.py``; nothing here
reads an old checkout.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

import pytest

from dojo_testkit import OLD_DOJO_COMMIT, PACKAGE_ROOT
from mailroom_dojo.measures import MetricRow, MetricTable, load_metric_table

FIXTURE_PATH = PACKAGE_ROOT / "tests" / "fixtures" / "measures" / "old_metric_registry.json"
OLD: Mapping[str, Any] = MappingProxyType(json.loads(FIXTURE_PATH.read_text(encoding="utf-8")))

#: Golden names that are another row's value under a second name, and why the two are one.
GOLDEN_ALIASES: Mapping[str, tuple[str, str]] = MappingProxyType(
    {
        "overall_score": (
            "extraction_overall_score",
            "METRIC_IDS.md maps both names to pipeline.extraction.overall",
        ),
        "doc_type_accuracy": (
            "accuracy",
            "old tasks.score_task (docclass) sets accuracy and doc_type_accuracy to the same doc_acc",
        ),
        "jaccard_mean": (
            "jaccard_similarity",
            "old tasks.contracteval_metrics: the mean of tasks.get_jaccard, "
            "the registry row's mean aggregation",
        ),
    }
)

_COUNT = (
    "a sample size or a confusion count: it becomes a Measure's n (or the counts behind it), not a metric"
)
_INTAKE = (
    "a per-document check inside the intake task (old pipeline/intake.py score_intake) that feeds its "
    "accuracy; the task reports it as detail, not as a metric"
)
#: Golden names that are not metrics, and why.
GOLDEN_EXCEPTIONS: Mapping[str, str] = MappingProxyType(
    {
        **dict.fromkeys(
            (
                "n",
                "n_aligned",
                "n_ambiguous",
                "n_documents",
                "n_exact",
                "n_pairs",
                "n_positive",
                "n_pred_conflicts",
                "n_present",
                "n_questions",
                "n_subclass_scored",
                "n_subclass_unannotated",
                "tp",
                "tn",
                "fp",
                "fn",
                "false_no_related_denominator",
            ),
            _COUNT,
        ),
        **dict.fromkeys(
            (
                "intake_changed_match",
                "intake_messy_match",
                "intake_hyphen_unwraps_match",
                "intake_collapsed_blanks_match",
                "intake_method_valid",
            ),
            _INTAKE,
        ),
        **dict.fromkeys(
            ("raw_chars", "intake_chars", "cleaned_chars"),
            "a character count of one document's text in the intake task's detail, not a metric",
        ),
        "reason": "the reason an unscorable MAUD payload gives (null when scored); a Measure's reason",
        "ttft_delta": "a two-run comparison output (delta_significance): the pairing of ttft_seconds",
        "e2e_delta": "a two-run comparison output (delta_significance): the pairing of e2e_latency_seconds",
    }
)

_INTERVAL = (
    "a bootstrap interval of its metric (lo, hi, half, n, seed, n_boot): a Measure's ci and n, not a metric"
)
_SIDES = (
    "the serving comparison's per-side copy (api, local, delta): figures under row names, most of them "
    "kept rows (ttft_seconds, e2e_latency_seconds, cost_per_document, estimated_cost_usd, ...), some "
    "dropped serving telemetry (gpu_memory_used_gb, kv_cache_utilization, queue_time_seconds, "
    "prompt_tokens_per_second: INTENDED_PARITY_DIFFERENCES), plus run settings and sample sizes; a "
    "breakdown by serving side, D5"
)
_PER_FIELD = "a per-field breakdown of extraction rows (per_field_scores, the entity_list_* rows); D3b"
#: Every nested block of a golden payload (the nested-breakdown rule in
#: scripts/capture_old_metric_registry.py) and what it is. None of them adds a metric id.
BREAKDOWN_BLOCKS: Mapping[str, str] = MappingProxyType(
    {
        "chained_summary.extractor": "the chained run's extractor stage: leaves mapped one by one below",
        "chained_summary.sorter": "the chained run's sorter stage: leaves mapped one by one below",
        "chained_summary.weights": "the composite's weights: leaves mapped one by one below",
        "score.per_question": "MAUD per-question breakdown: leaves mapped one by one below",
        "score.api": _SIDES,
        "score.local": _SIDES,
        "score.cost": _SIDES,
        "score.quality": _SIDES,
        "score.scorecard": _SIDES,
        "score.binary": (
            "LegalBench's binary breakdown of one task: accuracy, precision, recall, f1 and f2 (kept rows), "
            "the confusion counts, and false_negative_rate and false_positive_rate, dropped rows whose "
            "values are INTENDED_PARITY_DIFFERENCES"
        ),
        "score.confusion": "the confusion matrix (row confusion_matrix); its cells are counts",
        "score.doc_type_accuracy_ci": _INTERVAL,
        "score.exact_match_ci": _INTERVAL,
        "score.subclass_accuracy_ci": _INTERVAL,
        "score.entity_list_audit": "per-field entity-list audit detail (field_scoring audits), not a metric",
        "score.entity_list_scores": _PER_FIELD,
        "score.extraction": "an auditor suite's nested extraction score: " + _PER_FIELD,
        "score.field_scores": _PER_FIELD,
        "score_document.extraction": _PER_FIELD,
        "score.per_category": "ContractEval per-category breakdown of the classification and Jaccard rows",
        "score.per_class": "per-class breakdown of the classification rows (R2: per class is standard)",
        "score.per_subclass": "per-subclass breakdown of the classification rows",
        "score.prep_invariants": "the per-invariant flags behind intake_prep_completeness",
        "score.trace": "per-document trace detail behind confidence_calibration_error",
        "score_document.detail": (
            "per-document detail under the names of rows amount_exactness and determination_consistency"
        ),
        "score_document.provenance": "the provenance stamp (a Measure's provenance), not a metric",
        "score_document.schema": "schema detail (the subtype index), not a metric",
        "score_document.schema_promotion_gate": (
            "schema_valid against its gate threshold (row schema_valid; the threshold is configuration)"
        ),
    }
)
#: The blocks whose leaves carry metric values under their own names: each leaf maps to
#: the row it breaks down (``row:<id>``) or to a reason it is not a metric.
BREAKDOWN_LEAVES: Mapping[str, Mapping[str, str]] = MappingProxyType(
    {
        "chained_summary.sorter": {
            "exact_match": "row:exact_match",
            "subtype_accuracy": "row:subclass_accuracy",
        },
        "chained_summary.extractor": {
            "overall_extraction_score": "row:extraction_overall_score",
            "field_presence": "row:field_presence",
        },
        "chained_summary.weights": {
            "sorter": "configuration: chained_composite's sorter weight (default 0.25), not a measurement",
            "extractor": (
                "configuration: chained_composite's extractor weight (default 0.75), not a measurement"
            ),
        },
        "score.per_question": {
            "accuracy": "row:maud_question_accuracy",
            "category_accuracy": "row:maud_category_accuracy",
            "presence": "row:maud_clause_presence",
            "valid_class_rate": "row:maud_valid_class_rate",
            "n": _COUNT,
        },
    }
)

#: The rows R2's keep rule reads for per-field, per-class extraction accuracy.
PER_FIELD_ROWS = ("per_field_scores",)


@pytest.fixture(scope="module")
def table() -> MetricTable:
    return load_metric_table()


def _old_ids() -> list[str]:
    return list(OLD["order"])


def test_the_fixture_is_from_the_old_commit() -> None:
    assert OLD["old_commit"] == OLD_DOJO_COMMIT
    assert len(OLD["metrics"]) == 184 == len(OLD["order"])
    assert sum(entry["tier"] == 0 for entry in OLD["metrics"].values()) == 14


def test_the_table_names_its_source(table: MetricTable) -> None:
    assert table.source["old_dojo_commit"] == OLD_DOJO_COMMIT
    assert table.source["old_dojo_version"] == OLD["old_version"]


def test_every_old_id_is_a_row_in_the_old_order(table: MetricTable) -> None:
    registry_rows = [row.id for row in table.rows if row.origin == "registry"]
    assert registry_rows == _old_ids()


#: The old units the table writes differently, with the same meaning: one spelling of a unit
#: (``usd`` is ``USD``, ``int`` is ``count``), and the rows whose value is a structure, which
#: the old registry labelled ``float[0,1]``.
UNIT_NORMALISED: Mapping[tuple[str, str], str] = MappingProxyType(
    {
        ("reviewer_cost_per_accepted_usd", "usd"): "USD",
        ("reviewer_accept_rule_violations", "int"): "count",
        ("confusion_matrix", "float[0,1]"): "structure",
        ("per_class_stats", "float[0,1]"): "structure",
        ("bootstrap_ci", "float[0,1]"): "structure",
    }
)


#: Kept numeric rows whose ground truth the old registry left unset or never listed (null,
#: unknown; ``no_related_rate`` is a golden-baseline row), stated
#: here so ``check`` knows whether ``label_status="none"`` is honest: scores against gold
#: need labels; counts of calls, tokens and attempts and the share of pairs answered "no
#: related clause" (a behaviour rate over every pair) do not.
GROUND_TRUTH_STATED: Mapping[str, str] = MappingProxyType(
    {
        "maud_category_accuracy": "required",
        "character_accuracy": "required",
        "per_field_scores": "required",
        "extraction_category_presence": "required",
        "llm_call_count": "none",
        "total_tokens": "none",
        "classification_attempts": "none",
        "extraction_attempts": "none",
        "no_related_rate": "none",
    }
)


#: Old rows whose stated ground truth was wrong: (old value, value here). The old registry said
#: ``none`` for the calibration gap, but the old suite fed it ``overall_score``, graded against
#: the expected fields (suites.py line 588), so it needs labels.
GROUND_TRUTH_CORRECTED: Mapping[str, tuple[str, str]] = MappingProxyType(
    {"confidence_calibration_error": ("none", "required")}
)


def test_each_corrected_ground_truth_was_stated_otherwise_in_the_old_registry(table: MetricTable) -> None:
    for metric, (old, new) in GROUND_TRUTH_CORRECTED.items():
        assert OLD["metrics"][metric]["ground_truth"] == old, metric
        assert table.get(metric).ground_truth == new, metric
    assert not set(GROUND_TRUTH_CORRECTED) & set(GROUND_TRUTH_STATED)


def test_every_stated_ground_truth_was_unset_in_the_old_registry(table: MetricTable) -> None:
    for metric, ground_truth in GROUND_TRUTH_STATED.items():
        if metric in OLD["metrics"]:
            assert not OLD["metrics"][metric]["ground_truth"], metric
        else:  # a golden-baseline row: the old registry had no entry at all
            assert table.get(metric).origin == "golden", metric
        assert table.get(metric).ground_truth == ground_truth


def test_every_unit_normalisation_is_used(table: MetricTable) -> None:
    for (metric, old_unit), unit in UNIT_NORMALISED.items():
        assert OLD["metrics"][metric]["units"] == old_unit
        assert table.get(metric).unit == unit


@pytest.mark.parametrize("metric", _old_ids())
def test_each_old_metric_keeps_its_meaning(table: MetricTable, metric: str) -> None:
    old = OLD["metrics"][metric]
    row: MetricRow = table.get(metric)
    assert row.aggregation == old["aggregation"]
    assert list(row.expanded_agents) == old["applicable_agents"]
    if metric in GROUND_TRUTH_CORRECTED:
        assert row.ground_truth == GROUND_TRUTH_CORRECTED[metric][1]
    else:
        assert row.ground_truth == GROUND_TRUTH_STATED.get(metric, old["ground_truth"] or None)
    assert row.description == old["description"]
    assert row.unit == UNIT_NORMALISED.get((metric, old["units"]), old["units"])
    assert row.citation == old["citation"]
    assert row.inclusion == old["inclusion"]
    assert row.notes == old["notes"]
    assert row.old_source == old["source"]
    assert row.headline == (old["tier"] == 0)


def test_the_agent_families_are_the_old_roster(table: MetricTable) -> None:
    assert {name: list(members) for name, members in table.agent_families.items()} == OLD["agent_families"]


def test_new_rows_come_from_the_golden_baseline(table: MetricTable) -> None:
    new = {row.id for row in table.rows if row.id not in OLD["metrics"]}
    golden = {row.id for row in table.rows if row.origin == "golden"}
    design = {row.id for row in table.rows if row.origin == "design"}
    assert new == golden | design and not golden & design
    assert golden <= set(OLD["golden"]["names"])
    assert not design & set(OLD["golden"]["names"])


def test_design_rows_are_planned_needs_with_a_named_reader(table: MetricTable) -> None:
    """Each need the master design names with no old metric is a planned row with a reader."""
    design = [row for row in table.rows if row.origin == "design"]
    assert {row.id for row in design} == DESIGN_ROWS
    for row in design:
        assert row.status == "planned" and row.readers and row.layer in ("D4", "D5", "D6", "D7", "G7"), row.id
        assert row.metric_id == f"dojo:{row.id}" and not row.headline, row.id
        assert row.status_reason and "Reader" in row.status_reason, row.id
        if "keep_rule" in row.readers:
            # paired, unless the run's own decisions set the denominator (a note then says why)
            assert row.pairing == "paired_percentile_bootstrap" or row.denominator == "run", row.id


#: The labeling benchmark's numbers (gold gate design, section 5; plan step G7), planned rows
#: so the gate's numbers have ids.
LABELING_ROWS = frozenset(
    {
        "labeling_agreement_rate",
        "labeling_distance",
        "labeling_wrong_accept_rate",
        "labeling_wrong_accept_upper_95",
        "labeling_over_correction_rate",
        "labeling_verdict_kappa",
        "labeling_confidence_ece",
        "labeling_confidence_brier",
        "labeling_confidence_reliability",
    }
)

#: The design needs with no old metric (orchestrator revision, 2026-11-18; the labeling
#: benchmark's rows, gold gate design, section 5).
DESIGN_ROWS = frozenset(
    {
        "silent_wrong_per_1000",
        "wrong_archive_rate",
        "wrong_archive_upper95",
        "review_rate",
        "correct_archive_rate",
        "document_utility",
        "slot_override_rate",
        "slot_cap_use",
        "slot_cap_breaches",
        "cost_per_decision",
        "outcome_flip_rate",
        "cost_per_classification",
        "cost_per_1000_documents",
        "intake_class_accuracy",
        "documents_per_minute",
        "log_complete_step_rate",
        "log_chains_verified",
        "cost_estimate_to_billed_ratio",
        "fields_without_gold",
        "routing_aurc",
        "routing_aurc_optimal",
        *(f"{metric}_vs_gold" for metric in ("reviewer_class_accuracy", "reviewer_wrong_accept_upper_95")),
        *(f"{metric}_vs_gold" for metric in ("judge_verdict_accuracy", "judge_escalation_recall")),
        *(f"{metric}_vs_gold" for metric in ("arbiter_decision_accuracy", "arbiter_wrongful_accept_rate")),
        *(f"{metric}_vs_gold" for metric in ("boss_wrongful_approve_rate", "boss_needless_review_rate")),
        *LABELING_ROWS,
    }
)

#: The design rows that carry a decision agent's derived gold, computed per tier slice; their
#: default views read the trusted slice (gold gate design, section 2; ADR-0026; table version
#: 4). Derived gold is a new rule, so it gets a new row beside the old id, which keeps the old
#: rule (port design, section 10, decision 4).
VS_GOLD_ROWS = frozenset(metric for metric in DESIGN_ROWS if metric.endswith("_vs_gold"))


def test_each_derived_gold_row_stands_beside_its_unchanged_old_row(table: MetricTable) -> None:
    assert len(VS_GOLD_ROWS) == 8
    for metric in sorted(VS_GOLD_ROWS):
        new, old = table.get(metric), table.get(metric.removesuffix("_vs_gold"))
        assert old.origin == "registry" and old.status_reason is None, old.id
        assert table.ids.index(new.id) == table.ids.index(old.id) + 1, metric
        for key in ("unit", "direction", "aggregation", "agents", "ground_truth"):
            assert getattr(new, key) == getattr(old, key), (metric, key)
        assert new.description != old.description and new.citation != old.citation, metric


def test_each_vs_gold_row_is_computed_per_tier_slice_and_its_view_reads_the_trusted_one(
    table: MetricTable,
) -> None:
    """ADR-0026: ``<old>_vs_gold`` keeps its id and default-view role, takes every tier (its silver
    slice is reported under the same id), and its view reads gold and ground truth only; no
    ``_vs_silver`` twin row exists; the old id keeps its own tiers."""
    shown = {metric for view in table.default_views.values() for metric in (view.metric, view.guard)}
    assert shown >= VS_GOLD_ROWS
    assert not [metric for metric in table.ids if metric.endswith("_vs_silver")]
    every_tier = ("gold", "ground_truth", "silver")
    for metric in sorted(VS_GOLD_ROWS):
        row = table.get(metric)
        assert row.tiers == every_tier and table.reads_trusted_only(metric), metric
        assert table.get(metric.removesuffix("_vs_gold")).tiers == every_tier, metric


#: Kept labelled rows never computed on silver (ADR-0026, decision 3): calibration reads gold and
#: ground truth only (ADR-0011), and the labeling benchmark rests on gold only (ADR-0012).
CALIBRATION_ROWS = frozenset({"confidence_calibration_error", "reviewer_confidence_ece"})
#: The threshold fit's routing AURC rows (#92): the fit reads gold and ground truth only (ADR-0011).
THRESHOLD_FIT_ROWS = frozenset({"routing_aurc", "routing_aurc_optimal"})


def test_only_calibration_the_threshold_fit_and_the_labeling_benchmark_leave_silver_out(
    table: MetricTable,
) -> None:
    """Every other kept labelled row takes all three tiers, headlines and gate rows included."""
    without_silver = {
        row.id for row in table.rows if row.status != "not_ported" and row.tiers and "silver" not in row.tiers
    }
    assert without_silver == CALIBRATION_ROWS | THRESHOLD_FIT_ROWS | LABELING_ROWS
    for metric in sorted(CALIBRATION_ROWS | THRESHOLD_FIT_ROWS):
        assert table.get(metric).tiers == ("gold", "ground_truth"), metric


def test_the_labeling_rows_rest_on_gold_and_feed_the_benchmark_only(table: MetricTable) -> None:
    """Every labeling benchmark number is ``label_tier: gold`` (gold gate design, section 5)."""
    for metric in sorted(LABELING_ROWS):
        row = table.get(metric)
        assert row.tiers == ("gold",) and row.layer == "G7", metric
        assert row.readers == ("labeling_benchmark",) and row.agents == ("labeler",), metric
    assert {row.id for row in table.rows_for_reader("labeling_benchmark")} == LABELING_ROWS
    assert table.agent_roster["labeler"].status == "labeling" and "labeler" not in table.default_views


def test_every_nested_block_is_a_breakdown_with_a_reason() -> None:
    blocks = OLD["golden"]["breakdowns"]
    assert set(blocks) == set(BREAKDOWN_BLOCKS), "a nested block is unlisted, or a listed one is stale"
    assert all(reason.strip() for reason in BREAKDOWN_BLOCKS.values())
    assert set(BREAKDOWN_LEAVES) <= set(BREAKDOWN_BLOCKS)


def test_every_leaf_of_a_metric_block_maps_to_a_kept_row_or_a_reason(table: MetricTable) -> None:
    for block, mapping in BREAKDOWN_LEAVES.items():
        assert set(OLD["golden"]["breakdowns"][block]["leaves"]) == set(mapping), block
        for leaf, target in mapping.items():
            if target.startswith("row:"):
                row = table.get(target.removeprefix("row:"))
                assert row.status != "not_ported", (block, leaf)
            else:
                assert target.strip(), (block, leaf)


#: The serving comparison's per-side blocks and LegalBench's binary block: their leaves carry
#: values under row names, so each named row is kept, or its value is a listed difference.
SIDE_AND_BINARY_BLOCKS = ("score.api", "score.local", "score.cost", "score.scorecard", "score.binary")
_TELEMETRY = (
    "serving telemetry of the old serving scorecard (vLLM and nvidia-smi readings) that the new engine "
    "does not emit and no gate, report or projection reads"
)
_BINARY_RATE = "LegalBench's binary error rate: no gate, report or projection of the new system reads it"
#: Golden values whose rows are not ported: the D3b golden-parity gate reports them as intended
#: differences, each listed in docs/score-changelog.md.
INTENDED_PARITY_DIFFERENCES: Mapping[str, str] = MappingProxyType(
    {
        "gpu_memory_used_gb": _TELEMETRY,
        "kv_cache_utilization": _TELEMETRY,
        "queue_time_seconds": _TELEMETRY,
        "prompt_tokens_per_second": _TELEMETRY,
        "false_negative_rate": _BINARY_RATE,
        "false_positive_rate": _BINARY_RATE,
    }
)
#: Not-ported rows named in those blocks that are no measurement: a run setting (a Measure's
#: provenance) or a sample size (a Measure's n). Their status_reason says which.
SIDE_SETTINGS_AND_SIZES = frozenset(
    {
        "base_url_host",
        "dtype",
        "gpu_count",
        "max_model_len",
        "prompt_version",
        "quantization",
        "tensor_parallel",
        "n_docs",
        "n_requests",
    }
)


def test_every_row_a_side_or_binary_block_names_is_kept_or_a_listed_difference(table: MetricTable) -> None:
    named: set[str] = set()
    for block in SIDE_AND_BINARY_BLOCKS:
        for leaf in OLD["golden"]["breakdowns"][block]["leaves"]:
            if leaf not in table:
                continue
            named.add(leaf)
            row = table.resolve(leaf)
            if row.status != "not_ported":
                continue
            assert leaf in INTENDED_PARITY_DIFFERENCES or leaf in SIDE_SETTINGS_AND_SIZES, (block, leaf)
    assert set(INTENDED_PARITY_DIFFERENCES) | SIDE_SETTINGS_AND_SIZES <= named, "a stale listing"
    for leaf in SIDE_SETTINGS_AND_SIZES:
        reason = str(table.get(leaf).status_reason)
        assert reason.startswith(("Run metadata", "A sample size")), leaf


def test_each_intended_parity_difference_is_dropped_and_in_the_score_changelog(table: MetricTable) -> None:
    changelog = (PACKAGE_ROOT / "docs" / "score-changelog.md").read_text(encoding="utf-8")
    section = changelog.split("## D2:", 1)[1]
    for metric, reason in INTENDED_PARITY_DIFFERENCES.items():
        assert table.get(metric).status == "not_ported" and reason.strip(), metric
        assert f"`{metric}`" in section, f"{metric} is not listed in the score changelog's D2 section"


def test_the_chained_composite_is_a_row(table: MetricTable) -> None:
    assert "chained_summary" in "".join(OLD["golden"]["names"]["composite"])
    row = table.get("composite")
    assert row.origin == "golden" and "golden_parity_gate" in row.readers


def test_the_old_metric_id_code_and_doc_agree() -> None:
    assert OLD["metric_ids"]["code"] == OLD["metric_ids"]["doc"]


def test_metric_ids_are_the_old_canonical_ids(table: MetricTable) -> None:
    canonical = OLD["metric_ids"]["code"]
    for row in table.rows:
        fallback = f"dojo:{row.id}" if row.origin == "design" else f"registry:{row.id}"
        assert row.metric_id == canonical.get(row.id, fallback), row.id


def test_headline_ids_match_metric_ids_md(table: MetricTable) -> None:
    doc = OLD["metric_ids"]["doc"]
    headline = table.headline_rows(include_not_ported=True)
    assert {row.id for row in headline} == {
        name for name, entry in OLD["metrics"].items() if entry["tier"] == 0
    }
    in_doc = [row for row in headline if row.id in doc]
    assert len(in_doc) == 11  # ttft_seconds, tokens_per_second and bert_elapsed_ms have no canonical id
    for row in in_doc:
        assert row.metric_id == doc[row.id]


def test_every_golden_name_maps_to_a_row_or_a_reasoned_exception(table: MetricTable) -> None:
    names = set(OLD["golden"]["names"])
    assert not set(GOLDEN_ALIASES) & set(GOLDEN_EXCEPTIONS)
    assert set(GOLDEN_ALIASES) | set(GOLDEN_EXCEPTIONS) <= names, "a stale alias or exception"
    unmapped = sorted(
        name
        for name in names
        if name not in table and name not in GOLDEN_ALIASES and name not in GOLDEN_EXCEPTIONS
    )
    assert unmapped == []
    for alias, (target, reason) in GOLDEN_ALIASES.items():
        assert alias not in table and target in table and reason, alias


def test_every_golden_metric_is_kept_for_the_parity_gate(table: MetricTable) -> None:
    names = set(OLD["golden"]["names"])
    golden_rows = {GOLDEN_ALIASES[name][0] if name in GOLDEN_ALIASES else name for name in names} - set(
        GOLDEN_EXCEPTIONS
    )
    for metric in sorted(OWNER_DROPPED_GOLDEN):
        row = table.get(metric)
        assert row.status == "not_ported" and "owner decision" in str(row.status_reason), metric
    kept = golden_rows - OWNER_DROPPED_GOLDEN
    for metric in kept:
        row = table.get(metric)
        assert row.status != "not_ported" and "golden_parity_gate" in row.readers, metric
    assert {row.id for row in table.rows_for_reader("golden_parity_gate")} == kept


#: Golden metrics the owner dropped (2026-11-18): intake's clerk diagnostics are not needed to
#: judge intake. The rows keep their meaning; D3b lists them as intended parity differences.
OWNER_DROPPED_GOLDEN = frozenset(
    {
        "intake_prep_completeness",
        "intake_changed_rate",
        "intake_messy_rate",
        "intake_hyphen_unwraps",
        "intake_collapsed_blanks",
    }
)


def test_only_read_metrics_are_kept(table: MetricTable) -> None:
    for row in table.rows:
        if row.status == "not_ported":
            assert not row.readers and row.status_reason, row.id
        else:
            assert row.readers, row.id


def test_per_field_extraction_accuracy_is_kept_for_the_keep_rule(table: MetricTable) -> None:
    for metric in PER_FIELD_ROWS:
        row = table.get(metric)
        assert row.status != "not_ported"
        assert {"keep_rule", "specialist_report"} <= set(row.readers)
        assert row.aggregation == "none"  # per field, never averaged away


def test_counts(table: MetricTable) -> None:
    """The table's shape, so a change to it is a visible, reviewed change."""
    statuses = [row.status for row in table.rows]
    assert len(table.rows) == 184 + 10 + len(DESIGN_ROWS) == 232
    assert len(table.headline_rows(include_not_ported=True)) == 14
    assert len(table.headline_rows()) == 13  # bert_elapsed_ms is not ported
    assert {status: statuses.count(status) for status in set(statuses)} == {
        "implemented": 19,
        "planned": 127,
        "not_ported": 86,
    }
