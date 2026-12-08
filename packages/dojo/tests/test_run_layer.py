"""Issue #49 (D5): the run layer scores every launch path through one reader of record events.

Runs are synthetic, written under ``tmp_path`` through the record package's public writer
(``EventLog.create_run``, ``open_writer().append``, ``seal_run``) and read back through
``open_sealed_run``, so the run layer reads exactly what a sealed record holds. The property test
uses an in-memory sealed run built from ``Event.build`` to stay fast. No model call, no network,
no real price: the price sheets here are synthetic.
"""

from __future__ import annotations

import hashlib
import json
import os
import pickle
import subprocess
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from dojo_testkit import REPOSITORY_ROOT
from mailroom_common.errors import ConfigError
from mailroom_common.hashing import hash_obj
from mailroom_dojo.measures import load_metric_table
from mailroom_dojo.run_layer import (
    DEFAULT_CALL_SELECTORS,
    CallSelectors,
    RunLayerCard,
    completion_class,
    load_price_sheet,
    parse_price_sheet,
    read_calls,
    score_run_layer,
)
from mailroom_dojo.runs import open_sealed_run
from mailroom_dojo.runs.outcomes import LEGACY_SELECTORS
from mailroom_record import GENESIS, BlobStore, Event, EventLog, Run, seal_run

TS = "2026-12-01T00:00:00Z"
RUN_ID = "synthetic-run-layer-1"
MODEL = "synthetic/model-a"
TABLE = load_metric_table()
SHEET: dict[str, Any] = {
    "schema": "mailroom.token-prices/v1",
    "version": 1,
    "currency": "USD",
    "per_tokens": 1_000_000,
    "models": {
        MODEL: {
            "tiers": [
                {"from_tokens_in": 0, "input": 1.0, "output": 2.0, "cached_input": 0.5},
                {"from_tokens_in": 1000, "input": 2.0, "output": 4.0},
            ]
        }
    },
}
PRICES = parse_price_sheet(SHEET)


def doc_id(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


A, B = doc_id("synthetic document A"), doc_id("synthetic document B")


@dataclass(frozen=True)
class Call:
    """One model call as a backend reports it; None is a field it does not report."""

    doc: str
    agent: str
    tokens_in: int | None
    tokens_out: int | None
    tokens_cached: int | None
    latency_ms: float | None
    cause: str | None = None
    model: str = MODEL


#: The hand-computed run (prices per million tokens; tier 2 from 1000 prompt tokens):
#:   1 A sorter     400 in (200 cached), 100 out, 0.5 s:  (200*1 + 200*0.5 + 100*2) / 1e6 = 0.000500
#:   2 A extractor 1000 in, 50 out, 1.0 s, tier 2:        (1000*2 + 50*4) / 1e6        = 0.002200
#:   3 B sorter     300 in (cached not reported), 60 out, 0.25 s: (300*1 + 60*2) / 1e6 = 0.000420
#:   4 B extractor  999 in, 10 out, 2.0 s, tier 1, cut at its length cap: (999 + 20)/1e6 = 0.001019
CALLS = (
    Call(A, "sorter", 400, 100, 200, 500.0),
    Call(A, "extractor", 1000, 50, 0, 1000.0),
    Call(B, "sorter", 300, 60, None, 250.0),
    Call(B, "extractor", 999, 10, 0, 2000.0, cause="length"),
)


def build_run(root: Path, backend: str, calls: tuple[Call, ...], *, items: bool = True):
    """Write, seal and open a run of documents A and B: model calls, then each document's item
    event (A finishes, B ends in an error), in the record importer's shape."""
    blobs = BlobStore(root)
    log = EventLog(root, blobs)
    log.create_run(
        Run(
            run_id=RUN_ID,
            kind="full_pipeline",
            backend=backend,
            origin="native",
            policy_name=None,
            policy_hash=None,
            prompt_set="deploy_v1",
            prompt_hashes={"sorter@v1": "e" * 64},
            agent_models={},
            code_version="0000000",
            label_snapshot_ids=[],
            document_ids=sorted([A, B]),
            caps={},
            signed_by="XX",
            created_at=TS,
            source={},
        )
    )
    with log.open_writer(RUN_ID, "w0") as writer:
        for call in calls:
            writer.append(
                doc_id=call.doc,
                node=call.agent,
                kind="model_call",
                agent=call.agent,
                model=call.model,
                prompt_id=f"{call.agent}@v1",
                tokens_in=call.tokens_in,
                tokens_out=call.tokens_out,
                tokens_cached=call.tokens_cached,
                latency_ms=call.latency_ms,
                price_basis="list",
                cause=call.cause,
                ts=TS,
            )
        if items:
            for doc, kind in ((A, "output"), (B, "error")):
                writer.append(
                    doc_id=doc,
                    node="item",
                    kind=kind,
                    cause="defect" if kind == "error" else None,
                    decision={"doc_type": "letter"},
                    ts=TS,
                )
    seal_run(log, RUN_ID, sealed_at=TS)
    return open_sealed_run(log, blobs, RUN_ID)


def card_for(
    tmp_path: Path, backend: str = "openrouter-like", calls: tuple[Call, ...] = CALLS, **kwargs: Any
):
    return score_run_layer(build_run(tmp_path, backend, calls), TABLE, PRICES, **kwargs)


def test_hand_computed_tokens_latency_completion_and_cost(tmp_path):
    """Every run-scope figure of the worked run above, and one agent's and one class's."""
    card = card_for(tmp_path, doc_classes={A: "letter", B: "invoice"})
    value = {row.metric: row.measure.value for row in card.rows if row.scope == "run"}
    assert value["llm_call_count"] == 4
    assert (value["prompt_tokens"], value["completion_tokens"], value["total_tokens"]) == (2699, 220, 2919)
    assert value["e2e_latency_seconds"] == pytest.approx(0.9375)
    assert value["e2e_p50"] == pytest.approx(0.75)  # between 0.5 and 1.0
    assert value["e2e_p95"] == pytest.approx(1.85)  # 1.0 + 0.85 * (2.0 - 1.0)
    assert value["tokens_per_second"] == pytest.approx((200 + 50 + 240 + 5) / 4)
    assert value["error_rate"] == pytest.approx(0.25)
    assert value["success_rate"] == pytest.approx(0.5)  # A finished, B ended in an error
    assert value["estimated_cost_usd"] == pytest.approx(0.004139)
    assert value["cost_per_document"] == pytest.approx(0.004139 / 2)
    cost = card.row("estimated_cost_usd")
    assert (cost.measure.cost_basis, cost.measure.n, cost.backend) == (
        "token_price_estimate",
        4,
        "openrouter-like",
    )
    sorter = card.row("estimated_cost_usd", "agent_model", agent="sorter", model=MODEL)
    assert sorter.measure.value == pytest.approx(0.00092)
    assert sorter.measure.subject.agent == "sorter"  # an ALL row names the agent in its subject
    latency = card.row("e2e_latency_seconds", "agent_model", agent="sorter", model=MODEL)
    assert latency.measure.subject.agent is None  # a SERVING row targets local_vs_api only
    assert card.row("cost_per_document", "class", doc_class="letter").measure.value == pytest.approx(0.0027)
    assert card.row("cost_per_document", "class", doc_class="invoice").measure.value == pytest.approx(
        0.001439
    )
    run_completion = card.completion[0].to_dict()
    assert (run_completion["completed"], run_completion["length_finish"], run_completion["other_error"]) == (
        3,
        1,
        0,
    )


#: What each launch path reports, and what the run layer must then say. A metric maps to True
#: (valued) or to the reason it is missing.
LAUNCH_PATHS = {
    "openrouter-like": (
        CALLS,
        {"prompt_tokens": True, "tokens_per_second": True, "estimated_cost_usd": True},
    ),
    "modal-vllm-like": (
        tuple(replace(call, model="synthetic/vllm-served", tokens_cached=None) for call in CALLS),
        {"prompt_tokens": True, "tokens_per_second": True, "estimated_cost_usd": "no_price_for_model"},
    ),
    "compose-like": (
        tuple(replace(call, latency_ms=None) for call in CALLS),
        {"prompt_tokens": True, "e2e_latency_seconds": "not_reported_by_backend", "estimated_cost_usd": True},
    ),
    "local-like": (
        tuple(replace(call, tokens_in=None, tokens_cached=None) for call in CALLS),
        {
            "prompt_tokens": "not_reported_by_backend",
            "total_tokens": "not_reported_by_backend",
            "completion_tokens": True,
            "tokens_per_second": True,
            "estimated_cost_usd": "not_reported_by_backend",
            "cost_per_document": "not_reported_by_backend",
        },
    ),
}


@pytest.mark.parametrize("backend", sorted(LAUNCH_PATHS))
def test_each_launch_path_reports_its_fields_or_says_they_are_missing(tmp_path, backend):
    """One code path for every launch path: a field the backend did not report is missing with a
    reason, never a zero or a partial sum."""
    calls, expected = LAUNCH_PATHS[backend]
    card = card_for(tmp_path, backend, calls)
    for metric, want in expected.items():
        measure = card.row(metric).measure
        if want is True:
            assert measure.value is not None and measure.value > 0, (backend, metric)
        else:
            assert (measure.value, measure.reason) == (None, want), (backend, metric)
    assert {row.backend for row in card.rows} == {backend}


def test_a_new_backend_label_scores_with_no_code_change(tmp_path):
    """A backend label the Dojo has never seen scores like any other: same rows and values, with
    the label as a column."""
    known = card_for(tmp_path / "known", "openrouter-like")
    new = card_for(tmp_path / "new", "brand-new-backend-never-seen")

    def body(card):
        return [{**row.to_dict(), "backend": None} for row in card.rows]

    assert body(new) == body(known)
    assert {row.backend for row in new.rows} == {"brand-new-backend-never-seen"}
    assert new.provenance.backend == "brand-new-backend-never-seen"


def test_a_run_with_no_model_call_reports_every_call_figure_missing(tmp_path):
    """An imported sandbox run records no model call: no figure is a zero."""
    card = card_for(tmp_path, calls=())
    for row in card.rows:
        if row.metric != "success_rate":
            assert (row.measure.value, row.measure.reason) == (None, "no_model_call_recorded"), row.metric
    assert card.row("success_rate").measure.value == pytest.approx(0.5)


def test_the_reader_keeps_record_fields_as_written(tmp_path):
    """``read_calls`` takes each field from the event; the prompt hash from the header's map."""
    calls = read_calls(build_run(tmp_path, "openrouter-like", CALLS))
    b_sorter = [
        (c.tokens_in, c.tokens_cached, c.latency_ms) for c in calls if (c.doc_id, c.agent) == (B, "sorter")
    ]
    assert b_sorter == [(300, None, 250.0)]
    assert {c.prompt_hash for c in calls if c.agent == "sorter"} == {"e" * 64}
    assert {c.prompt_hash for c in calls if c.agent == "extractor"} == {None}


@pytest.mark.parametrize(
    ("cause", "expected"),
    [
        (None, "completed"),
        ("stop", "completed"),
        ("end_turn", "completed"),
        ("tool_calls", "completed"),
        ("tool_use", "completed"),
        ("function_call", "completed"),
        ("content_filter", "other_error"),
        ("error", "other_error"),
        ("length", "length_finish"),
        ("max_tokens", "length_finish"),
        ("length_finish", "length_finish"),
        ("context_length_exceeded", "context_overflow"),
        ("context_overflow", "context_overflow"),
        ("defect", "other_error"),
    ],
)
def test_completion_classes_keep_error_signals(cause, expected):
    """Normal finish reasons count as completed; length and overflow keep their own class.
    Regression (PR #119 bot review): a tool-call finish (``tool_calls``, ``tool_use``,
    ``function_call``) counted as ``other_error``; a filtered or errored call still does."""
    assert completion_class(cause, DEFAULT_CALL_SELECTORS) == expected


def test_a_backend_with_other_finish_tokens_is_a_selector_value(tmp_path):
    """A backend's own token for a length cap is configured, not coded; a token in two classes is
    refused."""
    selectors = replace(DEFAULT_CALL_SELECTORS, length_finish_causes=("CUT_AT_CAP",))
    calls = (replace(CALLS[0], cause="CUT_AT_CAP"),)
    card = card_for(tmp_path, calls=calls, call_selectors=selectors)
    assert dict(card.completion[0].counts)["length_finish"] == 1
    assert card.provenance.to_dict()["call_selectors"]["length_finish_causes"] == ["CUT_AT_CAP"]
    with pytest.raises(ValueError, match="two classes"):
        CallSelectors(("model_call",), ("stop",), ("stop",), ())


def _sheet(**change: Any) -> dict[str, Any]:
    tiers = change.pop("tiers", None)
    sheet = {**SHEET, **change}
    if tiers is not None:
        sheet["models"] = {MODEL: {"tiers": tiers}}
    return sheet


@pytest.mark.parametrize(
    ("sheet", "path"),
    [
        (_sheet(tiers=[{"from_tokens_in": 5, "input": 1, "output": 1}]), r"tiers\[0\]"),
        (
            _sheet(
                tiers=[
                    {"from_tokens_in": 0, "input": 1, "output": 1},
                    {"from_tokens_in": 0, "input": 2, "output": 2},
                ]
            ),
            r"tiers\[1\]",
        ),
        (_sheet(tiers=[{"from_tokens_in": 0, "input": -1, "output": 1}]), "input"),
        (_sheet(tiers=[{"from_tokens_in": 0, "input": True, "output": 1}]), "input"),
        (_sheet(tiers=[{"from_tokens_in": 0, "input": 1, "output": 1, "discount": 1}]), "unknown keys"),
        (_sheet(tiers=[]), "non-empty"),
        (_sheet(currency="EUR"), "currency"),
        (_sheet(schema="mailroom.token-prices/v0"), "schema"),
        (_sheet(per_tokens=0), "per_tokens"),
        (_sheet(discount=1), r"<root>: unknown keys \['discount'\]"),
        (_sheet(models=[MODEL]), "models: must be a mapping"),
        (_sheet(tiers=[{"from_tokens_in": 0, "input": 10**400, "output": 1}]), r"tiers\[0\]\.input"),
        (_sheet(models={1: SHEET["models"][MODEL], "a": SHEET["models"][MODEL]}), "models: .*1"),
        (_sheet(models={"\ud800": SHEET["models"][MODEL]}), "models: .*UTF-8"),
        ({**SHEET, 1: 1, "extra": 1}, "<root>: .*1"),
        (_sheet(version=10**5000), "version: must be a whole number"),
        (_sheet(tiers=[{"from_tokens_in": 0, "input": 1, "output": 1, 7: 1, "z": 1}]), r"tiers\[0\]: .*7"),
        (_sheet(models={"": SHEET["models"][MODEL]}), "models: .*blank"),
        (_sheet(models={" ": SHEET["models"][MODEL]}), "models: .*blank"),
    ],
    ids=[
        "first-tier",
        "order",
        "negative",
        "bool",
        "unknown-key",
        "no-tier",
        "currency",
        "schema",
        "per-tokens",
        "unknown-root-key",
        "models-not-mapping",
        "rate-too-big-for-float",
        "model-key-not-text",
        "model-key-not-utf8",
        "root-key-not-text",
        "count-too-big-to-hash",
        "tier-key-not-text",
        "model-key-empty",
        "model-key-space",
    ],
)
def test_the_price_sheet_loader_refuses_a_broken_sheet(sheet, path):
    """A broken price sheet is refused, naming its path, never priced from."""
    with pytest.raises(ConfigError, match=path):
        parse_price_sheet(sheet)


@pytest.mark.parametrize(
    ("model", "tokens", "reason"),
    [
        (MODEL, (None, 5, None), "not_reported_by_backend"),
        (MODEL, (5, None, None), "not_reported_by_backend"),
        (None, (5, 5, None), "no_price_for_model"),
        (MODEL, (10, 1, 11), "cached_above_input"),
    ],
    ids=["no-tokens-in", "no-tokens-out", "no-model", "cached-above-input"],
)
def test_a_call_the_sheet_cannot_price_gets_a_reason_not_a_price(model, tokens, reason):
    """Each reason a call has no price; never a price of 0."""
    assert PRICES.price(model, *tokens) == (None, reason)


def test_a_price_too_large_for_a_float_is_missing_with_a_reason_not_inf():
    """A finite rate times a large token count can overflow: the call is unpriced, never inf."""
    huge = parse_price_sheet(_sheet(tiers=[{"from_tokens_in": 0, "input": 1e300, "output": 1e300}]))
    assert huge.price(MODEL, 10**18, 10**18, None) == (None, "price_out_of_range")
    assert huge.price(MODEL, 10**400, 1, None) == (None, "price_out_of_range")


def test_cached_tokens_fall_back_to_the_input_rate_when_a_tier_has_none():
    """Tier 2 lists no cached_input: its cached tokens cost the input rate, never 0."""
    assert PRICES.price(MODEL, 2000, 0, 1000) == (pytest.approx(2000 * 2.0 / 1e6), None)


def test_the_committed_price_sheet_loads_and_lists_no_unchecked_price():
    """The committed sheet parses; with no model listed every cost is missing, never zero."""
    sheet = load_price_sheet(REPOSITORY_ROOT / "config" / "prices" / "token-prices.v1.yaml")
    assert (sheet.version, dict(sheet.models)) == (1, {})
    assert sheet.price(MODEL, 10, 10, None) == (None, "no_price_for_model")


def test_a_v2_sheet_prices_chat_calls_on_both_counts_and_decisions_calls_on_input_only():
    """The run layer prices a chat call on its prompt and output tokens and a Decisions API call
    (``billing: input_only``) on its prompt tokens alone, also when its record has no output count;
    a chat call with no output count stays missing."""
    decider = "synthetic/decider"
    details = {
        "canonical_slug": None,
        "context_length": None,
        "max_completion_tokens": None,
        "source": "synthetic catalog",
        "checked": "2026-12-07",
    }
    sheet = parse_price_sheet(
        {
            "schema": "mailroom.token-prices/v2",
            "version": 2,
            "currency": "USD",
            "per_tokens": 1_000_000,
            "source": "synthetic catalog",
            "checked": "2026-12-07",
            "models": {
                MODEL: {
                    **details,
                    "endpoint": "chat",
                    "billing": "input_output",
                    "tiers": [{"from_tokens_in": 0, "input": 1.0, "output": 2.0}],
                },
                decider: {
                    **details,
                    "endpoint": "decisions",
                    "billing": "input_only",
                    "tiers": [{"from_tokens_in": 0, "input": 0.1, "output": 0}],
                },
            },
        }
    )
    calls = [
        (A, "sorter", MODEL, 1000, 100, 500.0, None),
        (A, "reviewer", decider, 2000, None, 500.0, None),
        (A, "reviewer", decider, 3000, 40, 500.0, None),
    ]
    card = score_run_layer(MemoryRun(memory_header([A]), memory_events(calls)), TABLE, sheet)
    chat, decisions = (1000 * 1.0 + 100 * 2.0) / 1e6, (2000 + 3000) * 0.1 / 1e6
    assert card.row("estimated_cost_usd").measure.value == pytest.approx(chat + decisions)
    reviewer = card.row("estimated_cost_usd", "agent_model", agent="reviewer", model=decider)
    assert reviewer.measure.value == pytest.approx(decisions)
    unreported = [(A, "sorter", MODEL, 1000, None, 500.0, None)]
    card = score_run_layer(MemoryRun(memory_header([A]), memory_events(unreported)), TABLE, sheet)
    assert card.row("estimated_cost_usd").measure.reason == "not_reported_by_backend"


def test_the_price_sheet_and_selectors_are_in_the_card_hash(tmp_path):
    """Another price sheet, or other call selectors, give another card hash and provenance."""
    run = build_run(tmp_path, "openrouter-like", CALLS)
    base = score_run_layer(run, TABLE, PRICES)
    assert score_run_layer(run, TABLE, PRICES).to_json() == base.to_json()
    cheaper = parse_price_sheet(_sheet(version=2))
    assert score_run_layer(run, TABLE, cheaper).card_hash != base.card_hash
    other = replace(DEFAULT_CALL_SELECTORS, normal_causes=("stop",))
    assert score_run_layer(run, TABLE, PRICES, call_selectors=other).card_hash != base.card_hash


def test_every_input_that_leaves_the_rows_alone_still_changes_the_card_hash(tmp_path):
    """Regression (D5 review): a rate of a model no call uses (same version), the class map
    (empty against none) and the outcome selectors each change only the provenance, and each is
    in the card hash."""
    run = build_run(tmp_path, "openrouter-like", CALLS)
    base = score_run_layer(run, TABLE, PRICES)

    def rows(card):
        return [row.to_dict() for row in card.rows]

    unused = _sheet()
    unused["models"] = {
        **SHEET["models"],
        "synthetic/unused": {"tiers": [{"from_tokens_in": 0, "input": 9, "output": 9}]},
    }
    sheet = parse_price_sheet(unused)
    repriced = score_run_layer(run, TABLE, sheet)
    assert rows(repriced) == rows(base) and sheet.version == PRICES.version
    assert repriced.provenance.to_dict()["price_sheet"]["content_hash"] == sheet.content_hash
    assert repriced.card_hash != base.card_hash

    classes = score_run_layer(run, TABLE, PRICES, doc_classes={})
    assert rows(classes) == rows(base) and classes.card_hash != base.card_hash

    selectors = replace(LEGACY_SELECTORS, class_key="synthetic_key")
    outcomes = score_run_layer(run, TABLE, PRICES, outcome_selectors=selectors)
    assert rows(outcomes) == rows(base) and outcomes.card_hash != base.card_hash


# --- property: groups add up to the run ---------------------------------------------------


@dataclass(frozen=True)
class MemoryRun:
    """A sealed run held in memory (the ``SealedRun`` protocol), for fast generated cases."""

    header: Run
    sealed_events: tuple[Event, ...]
    run_hash: str = "0" * 64
    seal_n: int = 0
    seal_hash: str = "0" * 64

    def events(self):
        return iter(self.sealed_events)

    def read_blob(self, ref):
        raise AssertionError("no blob is read for a run without extraction outputs")


_call = st.tuples(
    st.sampled_from(["sorter", "extractor", "judge"]),
    st.integers(0, 5000),
    st.integers(0, 2000),
    st.floats(1.0, 10_000.0, allow_nan=False),
    st.sampled_from([None, "length", "defect"]),
)


def memory_header(document_ids: list[str]) -> Run:
    return Run(
        run_id=RUN_ID,
        kind="specialist_only",
        backend="memory",
        origin="native",
        policy_name=None,
        policy_hash=None,
        prompt_set=None,
        prompt_hashes={},
        agent_models={},
        code_version=None,
        label_snapshot_ids=[],
        document_ids=document_ids,
        caps={},
        signed_by=None,
        created_at=TS,
        source={},
    )


def memory_events(specs: list[tuple[Any, ...]]) -> tuple[Event, ...]:
    """Chained model_call events from ``(doc, agent, model, tokens_in, tokens_out, latency, cause)``."""
    events, previous = [], GENESIS
    for seq, (doc, agent, model, tokens_in, tokens_out, latency, cause) in enumerate(specs):
        event = Event.build(
            run_id=RUN_ID,
            doc_id=doc,
            seq=seq,
            ts=TS,
            node="node",
            agent=agent,
            attempt=0,
            kind="model_call",
            model=model,
            prompt_id=None,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            tokens_cached=None,
            price_basis=None,
            latency_ms=latency,
            decision=None,
            cause=cause,
            inputs=[],
            outputs=[],
            payload={},
            prev_hash=previous,
        )
        events.append(event)
        previous = event.hash
    return tuple(events)


def memory_card(specs: list[tuple[Any, ...]], document_ids: list[str] | None = None, **kwargs: Any):
    run = MemoryRun(memory_header([A] if document_ids is None else document_ids), memory_events(specs))
    return score_run_layer(run, TABLE, PRICES, **kwargs)


@given(st.lists(_call, min_size=1, max_size=12))
def test_agent_groups_add_up_to_the_run(calls):
    """For any reported, priced calls, the per-agent costs, tokens and call counts sum to the run's."""
    card = memory_card([(A, agent, MODEL, ti, to, latency, cause) for agent, ti, to, latency, cause in calls])
    for metric in ("estimated_cost_usd", "prompt_tokens", "completion_tokens", "llm_call_count"):
        parts = [
            row.measure.value for row in card.rows if row.metric == metric and row.scope == "agent_model"
        ]
        assert sum(parts) == pytest.approx(card.row(metric).measure.value, rel=1e-9, abs=1e-12)
    assert 0.0 <= card.row("error_rate").measure.value <= 1.0


# --- regressions from the D5 pre-PR review ----------------------------------------------------

_SEED_SCRIPT = f"""
import sys
sys.path.insert(0, {str(Path(__file__).parent)!r})
from test_run_layer import A, MODEL, memory_card
calls = [(A, "x", None, 1, 1, 1.0, None), (A, "x", "", 3, 3, 3.0, None), (A, "y", MODEL, 1, 1, 1.0, None)]
card = memory_card(calls)
print(card.card_hash)
"""


def test_the_card_hash_does_not_depend_on_the_hash_seed(tmp_path):
    """Regression (D5 review): a None model and an empty model sorted as equal, so the group
    order, and the card hash, followed set order, which varies with PYTHONHASHSEED."""
    script = tmp_path / "seed_probe.py"
    script.write_text(_SEED_SCRIPT, encoding="utf-8")
    hashes = set()
    for seed in ("0", "1"):
        env = {**os.environ, "PYTHONHASHSEED": seed, "PYTHONDONTWRITEBYTECODE": "1"}
        done = subprocess.run(
            [sys.executable, str(script)], cwd=tmp_path, env=env, capture_output=True, text=True, check=True
        )
        hashes.add(done.stdout.strip())
    assert len(hashes) == 1, hashes


def test_rows_tied_but_for_none_against_empty_sort_the_same_whatever_their_input_order():
    """The row order separates None from "" (None first), so the card body never follows input
    order. The reader turns a blank model into None, so the "" rows are built here directly."""
    card = memory_card([(A, "x", None, 1, 1, 1.0, None)])
    rows = card.rows + tuple(replace(row, model="") for row in card.rows if row.scope == "agent_model")
    ordered = RunLayerCard(card.provenance, card.documents, rows, card.completion)
    flipped = RunLayerCard(card.provenance, card.documents, tuple(reversed(rows)), card.completion)
    assert flipped.card_hash == ordered.card_hash
    models = [
        row.model for row in ordered.rows if row.metric == "llm_call_count" and row.scope == "agent_model"
    ]
    assert models == [None, ""]


@pytest.mark.parametrize("blank", ["", " "], ids=["empty", "space"])
def test_a_blank_agent_or_model_scores_as_none_named(blank):
    """Regression (D5 reviews): the record accepts a blank agent, which made scoring raise, and a
    blank model, which made a group of its own beside the calls that name none. Each is read as
    None and grouped with the calls that name none; a blank model has no price."""
    card = memory_card([(A, blank, MODEL, 10, 10, 1.0, None), (A, None, MODEL, 10, 10, 1.0, None)])
    row = card.row("llm_call_count", "agent_model", agent=None, model=MODEL)
    assert row.measure.value == 2
    card = memory_card([(A, "x", blank, 10, 10, 1.0, None), (A, "x", None, 10, 10, 1.0, None)])
    groups = [
        (row.agent, row.model) for row in card.rows if row.metric == "llm_call_count" and row.scope != "run"
    ]
    assert groups == [("x", None)]
    assert card.row("llm_call_count", "agent_model", agent="x", model=None).measure.value == 2
    assert card.row("estimated_cost_usd").measure.reason == "no_price_for_model"


@pytest.mark.parametrize("value", ["", " ", None, 7], ids=["empty", "space", "none", "not-text"])
def test_a_class_map_value_that_is_not_a_class_name_is_refused(value):
    """Regression (D5 second review): a blank class made ``Measure`` raise, and None beside a
    class name made the sort raise ``TypeError``; each is refused, naming the document."""
    with pytest.raises(ValueError, match=f"doc_classes.*{B}"):
        memory_card(
            [(A, "x", MODEL, 1, 1, 1.0, None)], document_ids=[A, B], doc_classes={A: "letter", B: value}
        )


def test_a_zero_latency_gives_no_tokens_per_second():
    """A call timed at 0 ms has no rate: the figure is missing with ``zero_latency``."""
    card = memory_card([(A, "x", MODEL, 10, 10, 0.0, None)])
    assert (card.row("tokens_per_second").measure.value, card.row("tokens_per_second").measure.reason) == (
        None,
        "zero_latency",
    )


def test_run_level_calls_count_in_the_run_cost_but_in_no_class():
    """A call on the run's own doc id (``_run``) is in the run's cost per document, never a class's."""
    card = memory_card(
        [(A, "x", MODEL, 100, 0, 1.0, None), ("_run", "planner", MODEL, 300, 0, 1.0, None)],
        doc_classes={A: "letter"},
    )
    assert card.documents == 1
    assert card.row("cost_per_document").measure.value == pytest.approx(400 / 1e6)
    assert card.row("cost_per_document", "class", doc_class="letter").measure.value == pytest.approx(
        100 / 1e6
    )


def test_a_figure_missing_for_several_reasons_names_one_by_fixed_priority():
    """Regression (D5 review): reasons were joined into one string; the reason is one token, the
    first of ``MISSING_REASON_PRIORITY`` among the calls' reasons (an unreported count before an
    unpriced model)."""
    card = memory_card([(A, "x", "synthetic/unpriced", 1, 1, 1.0, None), (A, "x", MODEL, None, 1, 1.0, None)])
    assert card.row("estimated_cost_usd").measure.reason == "not_reported_by_backend"


def test_a_run_with_no_document_says_so_in_one_token():
    """Regression (D5 review): the reasons were prose; a run with no document gives ``no_document``.
    A missing rate carries no interval (PR #119)."""
    card = memory_card([], document_ids=[])
    assert card.row("success_rate").measure.reason == "no_document"
    assert card.row("success_rate").measure.ci is None and card.row("error_rate").measure.ci is None
    assert card.row("cost_per_document").measure.reason == "no_document"


# --- regressions from the second D5 pre-PR review: the card stays whole at the float limits ------


@pytest.mark.parametrize(
    ("latency_ms", "reason"),
    [(5e-324, "zero_latency"), (1e-310, "value_out_of_range")],
    ids=["seconds-round-to-zero", "rate-overflows"],
)
def test_a_tiny_positive_latency_gives_a_missing_rate_not_a_crash(latency_ms, reason):
    """Regression (D5 second review): the record accepts any finite latency >= 0; one this small
    made the seconds 0 (ZeroDivisionError) or the rate inf (MeasureError), and the whole card
    failed. The rate is missing with a reason; the other figures stay."""
    card = memory_card([(A, "x", MODEL, 10, 10, latency_ms, None)])
    measure = card.row("tokens_per_second").measure
    assert (measure.value, measure.reason) == (None, reason)
    assert card.row("e2e_latency_seconds").measure.value is not None


def test_an_aggregate_too_large_for_a_float_is_missing_not_a_crash():
    """Regression (D5 second review): each call's price (and latency) is finite, but their sum
    overflowed to inf and ``Measure`` refused it, failing the whole card. A cost figure is missing
    with ``price_out_of_range``, any other with ``value_out_of_range``."""
    big = parse_price_sheet(_sheet(tiers=[{"from_tokens_in": 0, "input": 1e300, "output": 0}], per_tokens=1))
    run = MemoryRun(memory_header([A]), memory_events([(A, "x", MODEL, 10**8, 0, 1.0, None)] * 2))
    card = score_run_layer(run, TABLE, big)
    for metric in ("estimated_cost_usd", "cost_per_document"):
        assert (card.row(metric).measure.value, card.row(metric).measure.reason) == (
            None,
            "price_out_of_range",
        )
    slow = memory_card([(A, "x", MODEL, 1, 1, 1.7e308, None)] * 1100)
    latency = slow.row("e2e_latency_seconds").measure
    assert (latency.value, latency.reason) == (None, "value_out_of_range")
    assert slow.row("e2e_p95").measure.value == pytest.approx(1.7e305)


def test_token_counts_sum_exactly_before_one_conversion_to_float():
    """Regression (D5 second review): each count became a float before the sum, so counts near
    int64 max rounded once per call; the sum is exact and rounds once."""
    big = 2**63 - 1
    card = memory_card([(A, "x", MODEL, big, 1, 1.0, None), (A, "x", MODEL, 1025, 1, 1.0, None)])
    assert card.row("prompt_tokens").measure.value == float(big + 1025)
    assert card.row("total_tokens").measure.value == float(big + 1 + 1025 + 1)


def test_a_run_layer_card_cannot_be_changed_after_hashing_and_pickles(tmp_path):
    """Regression (D5 second review, as ``test_score_run.py`` does for the scorecard): the card,
    its provenance, rows and measures refuse assignment, so ``to_json()`` always matches
    ``card_hash``; a pickled card reads back with the same bytes."""
    card = card_for(tmp_path, doc_classes={A: "letter", B: "invoice"})
    before = card.to_json()
    for target, name in (
        (card, "rows"),
        (card.provenance, "price_sheet"),
        (card.provenance, "doc_classes_hash"),
        (card.provenance.call_selectors, "call_kinds"),
        (card.rows[0], "metric"),
        (card.rows[0].measure, "value"),
        (card.completion[0], "counts"),
    ):
        with pytest.raises(AttributeError):
            setattr(target, name, "tampered")
    assert isinstance(card.provenance.price_sheet, tuple)
    assert card.to_json() == before
    body = json.loads(before)
    assert body.pop("card_hash") == card.card_hash == hash_obj(body)
    copy = pickle.loads(pickle.dumps(card))
    assert (copy.to_json(), copy.card_hash) == (before, card.card_hash)


# --- regressions from the PR #119 bot reviews -------------------------------------------------

_SURROGATE = "\ud800"


@pytest.mark.parametrize(
    "doc_classes",
    [{A: _SURROGATE}, {_SURROGATE: "letter"}],
    ids=["class-name", "doc-id"],
)
def test_a_class_map_string_that_is_not_utf8_is_refused_naming_it(doc_classes):
    """Regression (PR #119 bot review): a lone surrogate in ``doc_classes`` passed the check, then
    hashing the map raised ``UnicodeEncodeError``; it is refused up front, naming ``doc_classes``."""
    with pytest.raises(ValueError, match="doc_classes") as raised:
        memory_card([(A, "x", MODEL, 1, 1, 1.0, None)], doc_classes=doc_classes)
    assert not isinstance(raised.value, UnicodeError)


@pytest.mark.parametrize(
    "field", ["call_kinds", "normal_causes", "length_finish_causes", "context_overflow_causes"]
)
def test_a_call_selector_token_that_is_not_utf8_is_refused_naming_its_field(field):
    """Regression (PR #119 bot review): a lone surrogate in a selector token was accepted, then
    hashing the card's provenance raised ``UnicodeEncodeError``; it is refused when built."""
    with pytest.raises(ValueError, match=f"CallSelectors.{field}") as raised:
        replace(DEFAULT_CALL_SELECTORS, **{field: (_SURROGATE,)})
    assert not isinstance(raised.value, UnicodeError)


def _exact_interval(k: int, n: int) -> tuple[float, float]:
    """The two-sided 95% Clopper-Pearson bounds from ``scipy.stats.beta``, the reference."""
    from scipy.stats import beta

    low = 0.0 if k == 0 else float(beta.ppf(0.025, k, n - k + 1))
    high = 1.0 if k == n else float(beta.ppf(0.975, k + 1, n - k))
    return low, high


def test_success_and_error_rates_carry_an_exact_interval_that_holds_their_value(tmp_path):
    """Regression (PR #119 bot review): the two proportion figures carried n but no interval. Each
    now has a two-sided 95% Clopper-Pearson interval, rounded outward, around its value; the
    per-group error rates too."""
    card = card_for(tmp_path)
    for row, (k, n) in (
        (card.row("error_rate"), (1, 4)),
        (card.row("success_rate"), (1, 2)),
        (card.row("error_rate", "agent_model", agent="extractor", model=MODEL), (1, 2)),
        (card.row("error_rate", "agent_model", agent="sorter", model=MODEL), (0, 2)),
    ):
        ci = row.measure.ci
        assert ci is not None, row
        low, high = _exact_interval(k, n)
        assert (ci.level, ci.method) == (0.95, "clopper_pearson_exact")
        assert ci.low <= low <= ci.low + 1e-4 and high - 1e-4 <= high <= ci.high <= high + 1e-4
        assert ci.low <= row.measure.value <= ci.high
    for metric in ("llm_call_count", "estimated_cost_usd", "e2e_latency_seconds", "cost_per_document"):
        assert card.row(metric).measure.ci is None
