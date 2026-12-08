"""Issue #49 (D5): the v2 price sheet, the one OpenRouter price log for chat and decision models.

Sheets are built here from dicts, apart from the test of the committed ``config/prices/`` files
in ``test_run_layer_backends.py``. No model call, no network, no real price.
"""

from __future__ import annotations

from typing import Any

import pytest

from mailroom_common.errors import ConfigError
from mailroom_dojo.run_layer import parse_price_sheet

MODEL = "synthetic/model-a"


#: The per-model keys a v2 sheet needs besides ``tiers``.
V2_DETAILS: dict[str, Any] = {
    "endpoint": "chat",
    "billing": "input_output",
    "canonical_slug": None,
    "context_length": None,
    "max_completion_tokens": None,
    "source": "catalog",
    "checked": "2026-12-07",
}


def _v2(**change: Any) -> dict[str, Any]:
    tier = {"from_tokens_in": 0, "input": 1.0, "output": 2.0, "cache_write": 1.25}
    sheet = {
        "schema": "mailroom.token-prices/v2",
        "version": 2,
        "currency": "USD",
        "per_tokens": 1_000_000,
        "source": "synthetic catalog",
        "checked": "2026-12-07",
        "models": {MODEL: {**V2_DETAILS, "tiers": [tier]}},
    }
    sheet.update(change)
    return sheet


@pytest.mark.parametrize(
    ("sheet", "path"),
    [
        (_v2(checked="7 Dec 2026"), "checked"),
        (_v2(models={MODEL: {"tiers": [{"from_tokens_in": 0, "input": 1, "output": 1}]}}), f"models.{MODEL}"),
        (
            _v2(
                models={
                    MODEL: {
                        **V2_DETAILS,
                        "tiers": [{"from_tokens_in": 0, "input": 1, "output": 1, "cache_write": -1}],
                    }
                }
            ),
            "cache_write",
        ),
        ({**_v2(), "schema": "mailroom.token-prices/v1"}, "unknown keys"),
        (_v2(skipped={"synthetic/router": "too_expensive"}), "skipped.synthetic/router"),
        (_v2(skipped={MODEL: "free"}), "also priced"),
        (
            _v2(
                models={
                    MODEL: {
                        **V2_DETAILS,
                        "endpoint": "embeddings",
                        "tiers": [{"from_tokens_in": 0, "input": 1, "output": 0}],
                    }
                }
            ),
            "endpoint",
        ),
        (
            _v2(
                models={
                    MODEL: {
                        **V2_DETAILS,
                        "billing": "input_only",
                        "tiers": [{"from_tokens_in": 0, "input": 1, "output": 2}],
                    }
                }
            ),
            "input_only",
        ),
        (
            _v2(
                models={
                    MODEL: {
                        **V2_DETAILS,
                        "context_length": 0,
                        "tiers": [{"from_tokens_in": 0, "input": 1, "output": 0}],
                    }
                }
            ),
            "context_length",
        ),
    ],
    ids=[
        "date",
        "model-without-source",
        "negative-cache-write",
        "v1-with-v2-keys",
        "skip-reason",
        "priced-and-skipped",
        "unknown-endpoint",
        "input-only-charging-output",
        "zero-context",
    ],
)
def test_a_v2_sheet_states_its_sources_and_v1_stays_strict(sheet, path):
    """v2 needs a source and an ISO check date on the sheet and each model, a known endpoint and
    billing (an input-only model charges no output), positive limits, and a skipped model a known
    reason and no price; v1 takes no v2 key."""
    with pytest.raises(ConfigError, match=path):
        parse_price_sheet(sheet)


def test_a_v2_cache_write_rate_is_kept_but_not_applied():
    """The record has no cache-write count, so the rate is read but never changes a price."""
    sheet = parse_price_sheet(_v2())
    assert sheet.models[MODEL][0].cache_write == 1.25
    assert sheet.price(MODEL, 1000, 100, None) == (pytest.approx((1000 * 1.0 + 100 * 2.0) / 1e6), None)
    assert sheet.provenance()["schema"] == "mailroom.token-prices/v2"


def test_a_decisions_model_is_priced_on_its_input_tokens_only():
    """An ``input_only`` model (the Decisions API) costs its prompt tokens alone: the output count
    is not charged and need not be reported; a chat model still needs both counts."""
    decisions = {**V2_DETAILS, "endpoint": "decisions", "billing": "input_only"}
    sheet = parse_price_sheet(
        _v2(
            models={
                MODEL: {**V2_DETAILS, "tiers": [{"from_tokens_in": 0, "input": 1.0, "output": 2.0}]},
                "synthetic/decider": {
                    **decisions,
                    "tiers": [{"from_tokens_in": 0, "input": 0.1, "output": 0}],
                },
            }
        )
    )
    assert sheet.info["synthetic/decider"].billing == "input_only"
    assert sheet.price("synthetic/decider", 10_000, 500, None) == (pytest.approx(10_000 * 0.1 / 1e6), None)
    assert sheet.price("synthetic/decider", 10_000, None, None) == (pytest.approx(10_000 * 0.1 / 1e6), None)
    assert sheet.price("synthetic/decider", None, 500, None) == (None, "not_reported_by_backend")
    assert sheet.price(MODEL, 10_000, None, None) == (None, "not_reported_by_backend")
