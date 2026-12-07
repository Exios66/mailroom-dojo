"""The run layer (issue #49, D5): completion, tokens, latency and cost with its basis, per backend.

One reader for every launch path: :func:`read_calls` (``calls.py``) reads the model calls of a
sealed run from the record's event fields, and :func:`score_run_layer` (``card.py``) turns them
into a frozen :class:`RunLayerCard` of ``Measure`` rows per run and per (agent, model), plus
the cost per document of each class when the caller passes the classes. Prices come from a
versioned price sheet in ``config/prices/`` (``prices.py``), never from code; a figure a
backend did not report is missing with a reason, never zero. The backend is the run header's
label, a column of each row: a new backend needs no change here.

Usage::

    run = open_sealed_run(log, blobs, run_id)
    card = score_run_layer(run, load_metric_table(), load_price_sheet(path))
    card.row("estimated_cost_usd").measure   # cost_basis "token_price_estimate"
"""

from .calls import (
    COMPLETION_CLASSES,
    DEFAULT_CALL_SELECTORS,
    CallSelectors,
    ModelCall,
    completion_class,
    read_calls,
)
from .card import (
    MISSING_REASON_PRIORITY,
    RUN_LAYER_FORMAT,
    SCOPES,
    CompletionRow,
    RunLayerCard,
    RunLayerProvenance,
    RunLayerRow,
    score_run_layer,
)
from .prices import (
    PRICE_REASONS,
    PRICE_SHEET_SCHEMA,
    PriceSheet,
    PriceTier,
    load_price_sheet,
    parse_price_sheet,
)

__all__ = [
    "COMPLETION_CLASSES",
    "DEFAULT_CALL_SELECTORS",
    "MISSING_REASON_PRIORITY",
    "PRICE_REASONS",
    "PRICE_SHEET_SCHEMA",
    "RUN_LAYER_FORMAT",
    "SCOPES",
    "CallSelectors",
    "CompletionRow",
    "ModelCall",
    "PriceSheet",
    "PriceTier",
    "RunLayerCard",
    "RunLayerProvenance",
    "RunLayerRow",
    "completion_class",
    "load_price_sheet",
    "parse_price_sheet",
    "read_calls",
    "score_run_layer",
]
