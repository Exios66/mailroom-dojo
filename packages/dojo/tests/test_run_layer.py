"""Issue #49 (D5): the run layer scores every launch path through one reader of record events.

Runs are synthetic, written under ``tmp_path`` through the record package's public writer
(``EventLog.create_run``, ``open_writer().append``, ``seal_run``) and read back through
``open_sealed_run``, so the run layer reads exactly what a sealed record holds. The property test
uses an in-memory sealed run built from ``Event.build`` to stay fast. No model call, no network,
no real price: the price sheets here are synthetic.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from dojo_testkit import REPOSITORY_ROOT
from mailroom_common.errors import ConfigError
from mailroom_dojo.measures import load_metric_table
from mailroom_dojo.run_layer import (
    DEFAULT_CALL_SELECTORS,
    CallSelectors,
    completion_class,
    load_price_sheet,
    parse_price_sheet,
    read_calls,
    score_run_layer,
)
from mailroom_dojo.runs import open_sealed_run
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
        ("length", "length_finish"),
        ("max_tokens", "length_finish"),
        ("length_finish", "length_finish"),
        ("context_length_exceeded", "context_overflow"),
        ("context_overflow", "context_overflow"),
        ("defect", "other_error"),
    ],
)
def test_completion_classes_keep_error_signals(cause, expected):
    """Normal finish reasons count as completed; length and overflow keep their own class."""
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


def test_the_committed_price_sheet_loads_and_lists_no_unchecked_price():
    """The committed sheet parses; with no model listed every cost is missing, never zero."""
    sheet = load_price_sheet(REPOSITORY_ROOT / "config" / "prices" / "token-prices.v1.yaml")
    assert (sheet.version, dict(sheet.models)) == (1, {})
    assert sheet.price(MODEL, 10, 10, None) == (None, "no_price_for_model")


def test_the_price_sheet_and_selectors_are_in_the_card_hash(tmp_path):
    """Another price sheet, or other call selectors, give another card hash and provenance."""
    run = build_run(tmp_path, "openrouter-like", CALLS)
    base = score_run_layer(run, TABLE, PRICES)
    assert score_run_layer(run, TABLE, PRICES).to_json() == base.to_json()
    cheaper = parse_price_sheet(_sheet(version=2))
    assert score_run_layer(run, TABLE, cheaper).card_hash != base.card_hash
    other = replace(DEFAULT_CALL_SELECTORS, normal_causes=("stop",))
    assert score_run_layer(run, TABLE, PRICES, call_selectors=other).card_hash != base.card_hash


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


@given(st.lists(_call, min_size=1, max_size=12))
def test_agent_groups_add_up_to_the_run(calls):
    """For any reported, priced calls, the per-agent costs, tokens and call counts sum to the run's."""
    header = Run(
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
        document_ids=[A],
        caps={},
        signed_by=None,
        created_at=TS,
        source={},
    )
    events, previous = [], GENESIS
    for seq, (agent, tokens_in, tokens_out, latency, cause) in enumerate(calls):
        event = Event.build(
            run_id=RUN_ID,
            doc_id=A,
            seq=seq,
            ts=TS,
            node=agent,
            agent=agent,
            attempt=0,
            kind="model_call",
            model=MODEL,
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
    card = score_run_layer(MemoryRun(header, tuple(events)), TABLE, PRICES)
    for metric in ("estimated_cost_usd", "prompt_tokens", "completion_tokens", "llm_call_count"):
        parts = [
            row.measure.value for row in card.rows if row.metric == metric and row.scope == "agent_model"
        ]
        assert sum(parts) == pytest.approx(card.row(metric).measure.value, rel=1e-9, abs=1e-12)
    assert 0.0 <= card.row("error_rate").measure.value <= 1.0
