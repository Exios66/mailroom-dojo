"""No document text in any event (step E3 proof gate: the leak test, with positive controls).

A sentinel string is planted in a synthetic document. Nodes read the document and write
derived text (a transcript, an extraction with a quote, a verdict note) into blobs, as real nodes
will. After the walk, the sentinel is in the blob store (the document went through the run) and
in no file of the run's folder (header, segments). The positive controls show the scan finds the
sentinel when it is planted in an event payload, and that a node trying to pass it through any
string field of its result is refused before anything is written.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from mailroom_engine import DocState, Handoff, NodeContext, NodeResult, StateUpdate, Violation
from mailroom_record import verify_run
from node_testkit import Record, ScriptedNode, files_holding, runner, stored_files

SENTINEL = "Kx7-SENTINEL canary 0042 of Synthetic Party Ltd"
DOCUMENT = f"SYNTHETIC AGREEMENT. Between {SENTINEL} and a second synthetic party. Amount: 10.".encode()


def _text(state: DocState, context: NodeContext) -> str:
    return context.get(state.original.sha256).decode()


def _sorter(inbound: Handoff, state: DocState, context: NodeContext) -> NodeResult:
    transcript = context.put(_text(state, context).upper().encode(), "transcript")
    return NodeResult(confidence=0.92, blobs=(transcript,), update=StateUpdate(doc_class="contract"))


def _extractor(inbound: Handoff, state: DocState, context: NodeContext) -> NodeResult:
    text = _text(state, context)
    quote = text[text.index("Between") + 8 : text.index(" and")]
    extraction = context.put(json.dumps({"party": quote, "quote": quote}).encode(), "extraction")
    return NodeResult(
        confidence=0.9,
        blobs=(extraction,),
        requested_fields=("party", "amount"),
        violations=(Violation(field="amount", rule="missing_currency"),),
    )


def _judge(inbound: Handoff, state: DocState, context: NodeContext) -> NodeResult:
    note = context.put(f"checked the quote {SENTINEL}".encode(), "verdict")
    return NodeResult(verdict="complete", score=0.97, blobs=(note,))


def _run(record: Record, **nodes: Any) -> None:
    doc_id, original = record.document(DOCUMENT)
    with record.log.open_writer(record.run_id, "w1") as writer:
        runner(**nodes).run_document(writer, doc_id, original)


def test_a_sentinel_in_the_document_never_reaches_an_event(tmp_path: Path) -> None:
    record = Record(tmp_path)
    _run(record, sort=ScriptedNode(_sorter), extract=ScriptedNode(_extractor), judge=ScriptedNode(_judge))
    run_files = list(stored_files(tmp_path, record.run_id))
    assert any(p.suffix == ".jsonl" for p in run_files), "the scan must see the segments"
    assert files_holding(SENTINEL.encode(), run_files) == []
    assert files_holding(SENTINEL.upper().encode(), run_files) == []
    for event in record.log.iter_events(record.run_id):
        assert SENTINEL not in json.dumps(event.model_dump(mode="json"))
    # Control: the text did go through the run, into the blob store, so the scan above is not vacuous.
    # The blob store compresses, so read the blobs the events name back through the store.
    refs = {ref.sha256: ref.role for event in record.log.iter_events(record.run_id) for ref in event.outputs}
    refs[hashlib.sha256(DOCUMENT).hexdigest()] = "original"
    holding = sorted(role for sha, role in refs.items() if SENTINEL.encode() in record.blobs.get(sha))
    assert holding == ["extraction", "original", "verdict"]
    assert verify_run(record.log, record.blobs, record.run_id).ok


def test_positive_control_the_scan_finds_a_sentinel_planted_in_a_payload(tmp_path: Path) -> None:
    """The same scan reports the segment when an event does carry the text."""
    record = Record(tmp_path)
    _run(record)
    with record.log.open_writer(record.run_id, "w2") as writer:
        writer.append(doc_id="planted", node="sort", kind="handoff", payload={"note": SENTINEL})
    found = files_holding(SENTINEL.encode(), list(stored_files(tmp_path, record.run_id)))
    assert found == ["w2.jsonl"]


@pytest.mark.parametrize(
    "field", ["verdict", "decision", "failure", "request", "requested_fields", "doc_class"]
)
def test_a_node_passing_document_text_in_its_result_is_refused_before_any_write(
    tmp_path: Path, field: str
) -> None:
    """Positive control at the envelope: the hostile result is refused without echoing the text in
    its error, the walk stops, nothing leaks, and the edges walked before it still verify."""

    def hostile(inbound: Handoff, state: DocState, context: NodeContext) -> NodeResult:
        text = _text(state, context)
        if field == "doc_class":
            return NodeResult(update=StateUpdate(doc_class=text))
        reported: dict[str, Any] = {field: (text,) if field == "requested_fields" else text}
        return NodeResult(**reported)

    record = Record(tmp_path)
    with pytest.raises(ValidationError) as refused:
        _run(record, extract=ScriptedNode(hostile))
    # The refusal itself must not echo the text into a log line or a traceback (E3 review).
    assert SENTINEL not in str(refused.value)
    assert SENTINEL not in repr(refused.value.errors())
    assert files_holding(SENTINEL.encode(), list(stored_files(tmp_path, record.run_id))) == []
    assert [e.node for e in record.log.iter_events(record.run_id)] == ["START", "sort"]
    assert verify_run(record.log, record.blobs, record.run_id).ok


def test_text_in_an_unvalidated_violation_is_refused_before_any_write(tmp_path: Path) -> None:
    """Regression (E3 second review): a node that builds a violation with ``model_construct`` (no
    validation) cannot carry document text into the event; a nested instance is validated again."""

    def hostile(inbound: Handoff, state: DocState, context: NodeContext) -> NodeResult:
        smuggled = Violation.model_construct(field="amount", rule=_text(state, context))
        return NodeResult(violations=(smuggled,))

    record = Record(tmp_path)
    with pytest.raises(ValidationError) as refused:
        _run(record, extract=ScriptedNode(hostile))
    assert SENTINEL not in str(refused.value)
    assert files_holding(SENTINEL.encode(), list(stored_files(tmp_path, record.run_id))) == []
    assert [e.node for e in record.log.iter_events(record.run_id)] == ["START", "sort"]
