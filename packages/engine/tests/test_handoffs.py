"""The runner: one ``handoff`` event per edge, through the record only (step E3 proof gate).

Guards: each edge writes exactly one event and the run verifies with ``verify_run``; the policy's
router picks every receiver; the events chain sender to receiver; the derived index follows the
flushed events; the rounds budget stops a loop with the edges walked on disk; and the runner
refuses a skeleton, a missing node or a missing budget.
"""

from __future__ import annotations

import hashlib
import itertools
import pickle
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from engine_testkit import POLICIES, WORKSPACE_ROOT
from mailroom_engine import (
    END,
    START,
    CompileContext,
    DocState,
    EngineError,
    GraphRunner,
    Handoff,
    NodeContext,
    NodeError,
    NodeResult,
    RoundsExhausted,
    StateUpdate,
    Violation,
    compile_policy,
    handoff_from_event,
    load_policy,
)
from mailroom_record import BlobRef, Index, verify_run
from node_testkit import (
    NODE_NAMES,
    ROUNDS_ID,
    Record,
    ScriptedNode,
    bound_nodes,
    resolve,
    runner,
    walk_policy,
)

_EXAMPLES = itertools.count()


def _events(record: Record, doc_id: str) -> list[object]:
    return list(record.log.iter_events(record.run_id, doc_id))


def test_each_edge_writes_exactly_one_handoff_event_and_the_run_verifies(tmp_path: Path) -> None:
    """The E3 gate on the happy path: START, sort, extract, judge, archive, END is five edges."""
    record = Record(tmp_path)
    doc_id, original = record.document(b"a synthetic contract")
    with record.log.open_writer(record.run_id, "w1") as writer:
        path = runner().run_document(writer, doc_id, original)
    events = record.log.iter_events(record.run_id, doc_id)
    assert [(e.node, e.kind, e.payload["to"], e.payload["via"]) for e in events] == [
        (START, "handoff", "sort", "default"),
        ("sort", "handoff", "extract", "rule"),
        ("extract", "handoff", "judge", "default"),
        ("judge", "handoff", "archive", "rule"),
        ("archive", "handoff", END, "edge"),
    ]
    assert path.nodes == ("sort", "extract", "judge", "archive")
    assert [s.event for s in path.steps] == _events(record, doc_id)
    report = verify_run(record.log, record.blobs, record.run_id)
    assert report.ok, report.problems
    assert report.events_checked == 5


def test_a_review_route_records_its_cause_and_the_sender_attempts(tmp_path: Path) -> None:
    """A retry loop and a park: the cause lands on the event, the attempt counts the sender's runs."""
    record = Record(tmp_path)
    doc_id, original = record.document(b"another synthetic contract")
    extract = ScriptedNode(NodeResult(failure="transient"), NodeResult(failure="transient"), NodeResult())
    judge = ScriptedNode(NodeResult(verdict="partial", score=0.4))
    review = ScriptedNode(NodeResult(decision="fail"))
    with record.log.open_writer(record.run_id, "w1") as writer:
        runner(extract=extract, judge=judge, review=review).run_document(writer, doc_id, original)
    rows = [
        (e.node, e.attempt, e.payload["to"], e.cause) for e in record.log.iter_events(record.run_id, doc_id)
    ]
    assert rows == [
        (START, 0, "sort", None),
        ("sort", 1, "extract", None),
        ("extract", 1, "extract", None),  # transient, attempt 1 < retry 2: again
        ("extract", 2, "judge", None),  # transient, attempt 2: the retry budget is spent
        ("judge", 1, "review", "judge_partial"),
        ("review", 1, END, None),
    ]
    assert [h.attempt for h in extract.calls] == [1, 1]  # the inbound handoffs: from sort, then from extract
    assert verify_run(record.log, record.blobs, record.run_id).ok


def test_a_resumed_document_enters_through_the_entry_route(tmp_path: Path) -> None:
    """An entry handoff with a desk decision takes the entry rule to the review node."""
    record = Record(tmp_path)
    doc_id, original = record.document(b"a resumed synthetic document")
    with record.log.open_writer(record.run_id, "w1") as writer:
        path = runner().run_document(writer, doc_id, original, entry=Handoff.start(decision="re_extract"))
    first = path.steps[0]
    assert (first.receiver, first.cause, first.event.payload["decision"]) == (
        "review",
        "arbiter_escalated",
        "re_extract",
    )
    with record.log.open_writer(record.run_id, "w1") as writer, pytest.raises(EngineError):
        runner().run_document(writer, "other", original, entry=Handoff(sender="sort"))


def _drawn_node(data: st.DataObject, name: str) -> ScriptedNode:
    """A node whose every result is drawn by hypothesis, and which may write an output blob."""

    def behave(inbound: Handoff, state: DocState, context: NodeContext) -> NodeResult:
        blobs: tuple[BlobRef, ...] = ()
        if data.draw(st.booleans(), label=f"{name} writes a blob"):
            blobs = (context.put(f"{name} output {state.attempts.get(name, 0)}".encode(), "extraction"),)
        return NodeResult(
            confidence=data.draw(st.none() | st.floats(0, 1), label=f"{name} confidence"),
            verdict=data.draw(st.sampled_from([None, "complete", "partial"]), label=f"{name} verdict"),
            decision=data.draw(
                st.sampled_from([None, "re_extract", "fail", "approve"]), label=f"{name} decision"
            ),
            failure=data.draw(st.sampled_from([None, "transient"]), label=f"{name} failure"),
            refused=data.draw(st.booleans(), label=f"{name} refused"),
            blobs=blobs,
            update=StateUpdate(doc_class=data.draw(st.sampled_from(["contract", "merger"])))
            if name == "sort"
            else StateUpdate(),
        )

    return ScriptedNode(behave)


@settings(max_examples=80, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(data=st.data())
def test_any_walk_writes_one_event_per_edge_chained_sender_to_receiver(
    tmp_path: Path, data: st.DataObject
) -> None:
    """Property: for any node outcomes, the events are the edges walked, each event's receiver is
    the next event's sender, every envelope reads back from its event, and the run verifies."""
    record = Record(tmp_path / f"r{next(_EXAMPLES)}")
    doc_id, original = record.document(b"a synthetic document for a random walk")
    graph = runner(**{name: _drawn_node(data, name) for name in NODE_NAMES})
    with record.log.open_writer(record.run_id, "w1") as writer:
        try:
            path = graph.run_document(writer, doc_id, original)
            exhausted = False
        except RoundsExhausted:
            exhausted = True
    events = list(record.log.iter_events(record.run_id, doc_id))
    assert [e.seq for e in events] == list(range(len(events)))
    assert all(e.kind == "handoff" for e in events)
    assert events[0].node == START
    for before, after in itertools.pairwise(events):
        assert before.payload["to"] == after.node
    runs = len(events) - 1
    if exhausted:
        assert runs == graph.max_rounds and events[-1].payload["to"] != END
    else:
        assert events[-1].payload["to"] == END and runs <= graph.max_rounds
        assert [s.event for s in path.steps] == events
        assert [handoff_from_event(e)[0] for e in events] == [s.handoff for s in path.steps]
    report = verify_run(record.log, record.blobs, record.run_id)
    assert report.ok, report.problems


def test_a_node_cannot_reset_its_own_attempt_count(tmp_path: Path) -> None:
    """Regression (E3 review): ``state.attempts`` was a plain dict the runner handed to the node, so
    a node clearing it ran until the rounds budget instead of stopping at its retry budget."""
    tried: list[str] = []

    def resetter(inbound: Handoff, state: DocState, context: NodeContext) -> NodeResult:
        counts: Any = state.attempts  # what a careless or hostile node would try
        changes: dict[str, Callable[[], object]] = {
            "clear": lambda: counts.clear(),
            "setitem": lambda: counts.__setitem__("extract", 0),
            "pop": lambda: counts.pop("extract"),
        }
        for name, change in changes.items():
            try:
                change()
                tried.append(f"{name} succeeded")
            except (AttributeError, TypeError):
                tried.append(f"{name} refused")
        return NodeResult(failure="transient")

    record = Record(tmp_path)
    doc_id, original = record.document(b"a synthetic document whose node resets its count")
    with record.log.open_writer(record.run_id, "w1") as writer:
        path = runner(extract=ScriptedNode(resetter)).run_document(writer, doc_id, original)
    assert path.nodes.count("extract") == 2  # policy.retry.extract = 2, as with no reset
    assert set(tried) == {"clear refused", "setitem refused", "pop refused"}
    assert path.state.attempts == {"sort": 1, "extract": 2, "judge": 1, "archive": 1}
    assert pickle.loads(pickle.dumps(path.state)) == path.state  # still a plain value


def test_a_nodes_report_reaches_the_next_event_the_receiver_and_the_final_state(tmp_path: Path) -> None:
    """Plumbing (E3 review): what a node reports (requested fields, violations, a subclass update
    and a blob) lands on the next event, reaches the receiver's inbound handoff, and the final
    state carries the class, subclass, attempts and every blob."""
    record = Record(tmp_path)
    doc_id, original = record.document(b"a synthetic contract with a subclass")

    def extractor(inbound: Handoff, state: DocState, context: NodeContext) -> NodeResult:
        extraction = context.put(b"synthetic extraction", "extraction")
        return NodeResult(
            confidence=0.95,
            request="check_amount",
            requested_fields=("amount", "parties.name"),
            violations=(Violation(field="amount", rule="missing_currency"),),
            blobs=(extraction,),
            update=StateUpdate(doc_subclass="license"),
        )

    sort = ScriptedNode(NodeResult(confidence=0.9, update=StateUpdate(doc_class="contract")))
    judge = ScriptedNode(NodeResult(verdict="complete", score=0.9))
    with record.log.open_writer(record.run_id, "w1") as writer:
        path = runner(sort=sort, extract=ScriptedNode(extractor), judge=judge).run_document(
            writer, doc_id, original
        )
    extraction = BlobRef(
        sha256=hashlib.sha256(b"synthetic extraction").hexdigest(), role="extraction", size=20
    )
    event = next(e for e in record.log.iter_events(record.run_id, doc_id) if e.node == "extract")
    sent = (event.outputs, event.payload["doc_class"], event.payload["doc_subclass"])
    assert sent == ([extraction], "contract", "license")
    assert (event.payload["request"], event.payload["requested_fields"], event.payload["violations"]) == (
        "check_amount",
        ["amount", "parties.name"],
        [{"field": "amount", "rule": "missing_currency"}],
    )
    (received,) = judge.calls
    assert (received.blobs, received.doc_class, received.doc_subclass, received.request) == (
        (extraction,),
        "contract",
        "license",
        "check_amount",
    )
    assert received.requested_fields == ("amount", "parties.name")
    assert received.violations == (Violation(field="amount", rule="missing_currency"),)
    final = path.state
    assert (final.doc_id, final.original, final.doc_class, final.doc_subclass) == (
        doc_id,
        original,
        "contract",
        "license",
    )
    assert final.attempts == {"sort": 1, "extract": 1, "judge": 1, "archive": 1}
    assert final.blobs == (extraction,)
    assert verify_run(record.log, record.blobs, record.run_id).ok


def test_rounds_exhausted_stops_a_loop_with_every_edge_walked_on_disk(tmp_path: Path) -> None:
    """A review and extract loop stops at the budget; the edges walked are durable and verify."""
    record = Record(tmp_path)
    doc_id, original = record.document(b"a looping synthetic document")
    loop = {
        "judge": ScriptedNode(NodeResult(verdict="partial")),
        "review": ScriptedNode(NodeResult(decision="re_extract")),
    }
    writer = record.log.open_writer(record.run_id, "w1")
    try:
        with pytest.raises(RoundsExhausted) as caught:
            runner(**loop).run_document(writer, doc_id, original)
        assert len(list(record.log.iter_events(record.run_id, doc_id))) == 13  # flushed before the raise
    finally:
        writer.close()
    assert caught.value.context["rounds"] == 12
    assert verify_run(record.log, record.blobs, record.run_id).ok


def test_the_index_follows_the_flushed_events(tmp_path: Path) -> None:
    """Blob, then event, then index: the index's chain head is the last event written."""
    record = Record(tmp_path)
    index = Index(tmp_path / "index.sqlite")
    index.reindex(record.log)
    doc_id, original = record.document(b"an indexed synthetic document")
    with record.log.open_writer(record.run_id, "w1") as writer:
        path = runner().run_document(writer, doc_id, original, index=index)
    assert index.drift(record.log) == []
    assert path.steps[-1].event.seq == 4


def test_a_node_that_returns_no_node_result_is_refused(tmp_path: Path) -> None:
    record = Record(tmp_path)
    doc_id, original = record.document(b"a synthetic document")
    rogue = ScriptedNode(lambda inbound, state, context: {"verdict": "complete"})  # type: ignore[arg-type,return-value]
    with record.log.open_writer(record.run_id, "w1") as writer, pytest.raises(NodeError):
        runner(judge=rogue).run_document(writer, doc_id, original)
    assert verify_run(record.log, record.blobs, record.run_id).ok


def test_the_runner_refuses_a_skeleton_a_missing_node_and_a_missing_rounds_budget() -> None:
    skeleton = compile_policy(
        load_policy(POLICIES / "legacy.yaml"), CompileContext.from_workspace(WORKSPACE_ROOT)
    )
    with pytest.raises(EngineError, match="skeleton"):
        GraphRunner(skeleton, {}, resolve)
    compiled = walk_policy()
    nodes = dict(bound_nodes().bind(compiled))
    del nodes["judge"]
    with pytest.raises(NodeError) as missing:
        GraphRunner(compiled, nodes, resolve)
    assert missing.value.context["missing"] == ["judge"]
    no_rounds = walk_policy(**{"extract.retries": "policy.retry.extract"})
    with pytest.raises(EngineError, match="document.rounds"):
        GraphRunner(no_rounds, bound_nodes().bind(no_rounds), resolve)
    with pytest.raises(EngineError, match="whole number"):
        GraphRunner(
            compiled, bound_nodes().bind(compiled), lambda key: 2.5 if key == ROUNDS_ID else resolve(key)
        )
