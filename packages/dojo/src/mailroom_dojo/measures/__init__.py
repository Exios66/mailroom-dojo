"""Measures: the ``Measure`` value every Dojo layer returns, and the flat metric table.

``Measure`` (``measure.py``) carries a value with its sample size, interval, cost basis,
label status and method, and refuses the combinations the old scorecard-honesty module
refused. The metric table (``metrics.yaml``, loaded by ``table.py``) has one row per
metric: the old registry's ids and meanings, a headline flag, the label tiers it may be
reported on, the layer that produces each metric, the readers that use it and its status.
"""

from .measure import (
    COST_BASES,
    LABEL_STATUS_WORDS,
    LABEL_STATUSES,
    LABEL_TIERS,
    PROVENANCE_KEYS,
    STATUS_TIER,
    ConfidenceInterval,
    IncomparableMeasuresError,
    LabelTierOutsideRowError,
    Measure,
    MeasureError,
    Provenance,
    SilverInHeadlineError,
    Subject,
    assert_comparable,
    combined_label_status,
    combined_label_tier,
    comparability_problems,
)
from .table import (
    AGENT_STATUSES,
    DENOMINATORS,
    LABEL_LAYERS,
    PAIRING_METHODS,
    READERS,
    AgentEntry,
    DefaultView,
    MetricRow,
    MetricTable,
    MetricTableError,
    UnknownMetricError,
    load_metric_table,
    metric_table_canonical_form,
)

__all__ = [
    "AGENT_STATUSES",
    "COST_BASES",
    "DENOMINATORS",
    "LABEL_LAYERS",
    "LABEL_STATUSES",
    "LABEL_STATUS_WORDS",
    "LABEL_TIERS",
    "PAIRING_METHODS",
    "PROVENANCE_KEYS",
    "READERS",
    "STATUS_TIER",
    "AgentEntry",
    "ConfidenceInterval",
    "DefaultView",
    "IncomparableMeasuresError",
    "LabelTierOutsideRowError",
    "Measure",
    "MeasureError",
    "MetricRow",
    "MetricTable",
    "MetricTableError",
    "Provenance",
    "SilverInHeadlineError",
    "Subject",
    "UnknownMetricError",
    "assert_comparable",
    "combined_label_status",
    "comparability_problems",
    "combined_label_tier",
    "load_metric_table",
    "metric_table_canonical_form",
]
