"""Walk one document through a compiled policy, writing one ``handoff`` event per edge (E3).

:class:`GraphRunner` holds a runnable :class:`~mailroom_engine.policy.CompiledPolicy`, the
nodes bound to it (:meth:`~mailroom_engine.nodes.NodeRegistry.bind`) and a threshold
resolver. :meth:`GraphRunner.run_document` starts at ``START`` with an entry handoff and, for
each edge:

1. picks the receiver: a conditional route is decided by the policy's one router
   (:func:`~mailroom_engine.policy.decide`, G4) over the handoff's routing fields; a plain edge
   needs no decision;
2. appends one ``handoff`` event through the record's writer (``node`` the sender, ``cause``
   the route's review cause, ``outputs`` the sender's blob refs, ``payload`` the envelope and
   the receiver; :meth:`~mailroom_engine.handoff.Handoff.event_payload`);
3. stops at ``END``; otherwise runs the receiver, applies its partial state update and builds
   the next handoff from its result.

The record's write order holds: a node stores its blobs before it returns, the event naming
them is appended after (the writer refuses a blob that is not stored), and the derived index,
when one is given, is updated only after the flush that made the events durable. The writer
is flushed when the document ends, normally or not, so every edge already walked is on disk.

A policy must set the ``document.rounds`` budget: the most node runs one document may take
(HF-018's loop governor, a registry id like every number). A walk that would run one more node
stops with :class:`RoundsExhausted` after the handoff to that node is written; where the
document goes then is a policy decision for step E7.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from mailroom_common.errors import MailroomError
from mailroom_engine.handoff import DocState, Handoff, NodeResult, RouteVia
from mailroom_engine.nodes import Node, NodeContext, NodeError
from mailroom_engine.policy.compiler import ROUNDS_BUDGET, CompiledPolicy, decide
from mailroom_engine.policy.conditions import ThresholdResolver
from mailroom_engine.policy.schema import END, START
from mailroom_record import BlobRef, Event, Index
from mailroom_record.log import LogWriter

__all__ = ["ROUNDS_BUDGET", "DocumentPath", "EngineError", "GraphRunner", "RoundsExhausted", "Step"]


class EngineError(MailroomError):
    """The runner cannot run this policy (a skeleton, a missing node or budget)."""

    code = "engine_error"


class RoundsExhausted(EngineError):
    """A document reached its ``document.rounds`` budget; the edges walked are recorded."""

    code = "rounds_exhausted"


@dataclass(frozen=True)
class Step:
    """One edge walked: the handoff that crossed it, where it went and the event written."""

    handoff: Handoff
    receiver: str
    cause: str | None
    event: Event


@dataclass(frozen=True)
class DocumentPath:
    """A finished walk: every edge in order and the document's final state."""

    doc_id: str
    steps: tuple[Step, ...]
    state: DocState

    @property
    def nodes(self) -> tuple[str, ...]:
        """The nodes that ran, in order."""
        return tuple(step.receiver for step in self.steps if step.receiver != END)


class GraphRunner:
    """Runs documents through one compiled, runnable policy with its bound nodes.

    The caller must pass the nodes :meth:`~mailroom_engine.nodes.NodeRegistry.bind` returned for
    ``compiled``, so the registry is closed before the first document runs (G3).
    """

    def __init__(
        self, compiled: CompiledPolicy, nodes: Mapping[str, Node], thresholds: ThresholdResolver
    ) -> None:
        if not compiled.runnable:
            raise EngineError("a skeleton policy cannot run a document", policy=compiled.name)
        missing = sorted(set(compiled.nodes) - set(nodes))
        if missing:
            raise NodeError("no node is bound for these policy nodes", policy=compiled.name, missing=missing)
        budget = compiled.budgets.get(ROUNDS_BUDGET)
        if budget is None:
            raise EngineError(f"the policy sets no {ROUNDS_BUDGET} budget", policy=compiled.name)
        rounds = thresholds(budget)
        if isinstance(rounds, bool) or not float(rounds).is_integer() or rounds < 1:
            raise EngineError("the rounds budget must be a whole number of at least 1", threshold=budget)
        self.compiled = compiled
        self.nodes = nodes
        self.thresholds = thresholds
        self.max_rounds = int(rounds)

    def _route(self, sender: str, handoff: Handoff) -> tuple[str, str | None, RouteVia, int | None]:
        if sender in self.compiled.edges:
            return self.compiled.edges[sender], None, "edge", None
        decision = decide(self.compiled, sender, handoff.routing_fields(), self.thresholds)
        via: RouteVia = "default" if decision.rule is None else "rule"
        return decision.target, decision.cause, via, decision.rule

    def run_document(
        self,
        writer: LogWriter,
        doc_id: str,
        original: BlobRef,
        *,
        entry: Handoff | None = None,
        index: Index | None = None,
    ) -> DocumentPath:
        """Walk ``doc_id`` from ``START`` to ``END``, one ``handoff`` event per edge."""
        inbound = Handoff.start() if entry is None else entry
        if inbound.sender != START:
            raise EngineError("an entry handoff must come from START", sender=inbound.sender)
        state = DocState(doc_id=doc_id, original=original)
        context = NodeContext(doc_id=doc_id, blobs=writer.log.blobs)
        steps: list[Step] = []
        sender = START
        rounds = 0
        try:
            while True:
                receiver, cause, via, rule = self._route(sender, inbound)
                event = writer.append(
                    doc_id=doc_id,
                    node=sender,
                    kind="handoff",
                    attempt=inbound.attempt,
                    cause=cause,
                    outputs=inbound.blobs,
                    payload=inbound.event_payload(to=receiver, via=via, rule=rule),
                )
                steps.append(Step(handoff=inbound, receiver=receiver, cause=cause, event=event))
                if receiver == END:
                    return DocumentPath(doc_id=doc_id, steps=tuple(steps), state=state)
                if rounds >= self.max_rounds:
                    raise RoundsExhausted(
                        "the document used its rounds budget",
                        doc_id=doc_id,
                        rounds=rounds,
                        next_node=receiver,
                    )
                result = self.nodes[receiver].run(inbound, state, context)
                if not isinstance(result, NodeResult):
                    raise NodeError("a node returned something other than a NodeResult", node=receiver)
                rounds += 1
                state = state.after_run(receiver, result)
                inbound = Handoff.from_result(receiver, state, result)
                sender = receiver
        finally:
            writer.flush()
            if index is not None:
                for step in steps:
                    index.apply(step.event)
