"""Statistics for scoring runs: bootstrap and Wilson intervals, calibration, ranking, paired tests and
cost-minimising cutoffs.

Pure, deterministic functions with explicit seeds; no global state, environment,
clock or network. ``bootstrap`` and ``calibration`` are ported from llm-dojo-scoring
0.30.1 with the same numbers; ``paired`` is new (the design's "Comparing runs"); ``cost`` holds the
threshold method's cutoff, cross-fit and sweep (threshold method design, section 3);
``signal_check`` the AUROC check before a cutoff is fitted (predecessor lessons design, L3); and
``risk_coverage`` the risk-coverage curve and AURC of a routing score (field risk routing design).
"""

from __future__ import annotations

from .bootstrap import (
    DEFAULT_ALPHA,
    DEFAULT_N_BOOT,
    DEFAULT_SEED,
    BootstrapInterval,
    DeltaInterval,
    WilsonInterval,
    bootstrap_ci,
    delta_significance,
    round_down,
    round_up,
    wilson_bounds,
    wilson_ci,
)
from .calibration import (
    CrossFitResult,
    GroupCalibration,
    PrecisionCutoff,
    ReliabilityBin,
    auroc,
    brier_score,
    calibration_by_group,
    clopper_pearson_interval,
    clopper_pearson_upper,
    cross_fit_cutoffs,
    cutoff_at_target,
    cutoff_for_precision,
    expected_calibration_error,
    reliability_bins,
    required_samples,
    spearman,
)
from .cost import (
    ClassFit,
    Costs,
    FitRow,
    cross_fit_by_class,
    cutoff_at_min_cost,
    cutoff_within_ceiling,
    doc_cost,
    sweep,
)
from .paired import FlipTest, PairedDelta, outcome_flip_test, paired_bootstrap_delta
from .risk_coverage import CoveragePoint, aurc, optimal_aurc, risk_coverage_curve

# ``signal_check`` the function is not re-exported here: that name stays bound to the submodule
# (``mailroom_dojo.statistics.signal_check``); import the function from there.
from .signal_check import SignalCheck, has_signal, rank_auroc

__all__ = [
    "DEFAULT_ALPHA",
    "DEFAULT_N_BOOT",
    "DEFAULT_SEED",
    "BootstrapInterval",
    "ClassFit",
    "Costs",
    "CoveragePoint",
    "CrossFitResult",
    "DeltaInterval",
    "FitRow",
    "FlipTest",
    "GroupCalibration",
    "PairedDelta",
    "PrecisionCutoff",
    "ReliabilityBin",
    "SignalCheck",
    "WilsonInterval",
    "aurc",
    "auroc",
    "bootstrap_ci",
    "brier_score",
    "calibration_by_group",
    "clopper_pearson_interval",
    "clopper_pearson_upper",
    "cross_fit_by_class",
    "cross_fit_cutoffs",
    "cutoff_at_target",
    "cutoff_at_min_cost",
    "cutoff_for_precision",
    "cutoff_within_ceiling",
    "delta_significance",
    "doc_cost",
    "expected_calibration_error",
    "has_signal",
    "optimal_aurc",
    "outcome_flip_test",
    "paired_bootstrap_delta",
    "rank_auroc",
    "reliability_bins",
    "required_samples",
    "risk_coverage_curve",
    "round_down",
    "round_up",
    "spearman",
    "sweep",
    "wilson_bounds",
    "wilson_ci",
]
