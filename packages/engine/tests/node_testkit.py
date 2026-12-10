"""Shared helpers for the E3 tests: a runnable synthetic policy, a record and synthetic nodes.

Everything is synthetic: the policy is the policy testkit's sample with a ``document.rounds``
budget, the threshold values are fixed here (never the committed registry's), the documents
are made-up bytes, and the nodes are scripted. No model is called.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from engine_testkit import CAUSES, THRESHOLD_IDS, registry, runnable_policy
from mailroom_engine import (
    CompileContext,
    CompiledPolicy,
    DocState,
    GraphRunner,
    Handoff,
    Node,
    NodeContext,
    NodeRegistry,
    NodeResult,
    Policy,
    StateUpdate,
    compile_policy,
)
from mailroom_engine.nodes import NodeFactory
from mailroom_record import BlobRef, BlobStore, EventLog, Run

ROUNDS_ID = "policy.governor.rounds"
#: Synthetic threshold values; ``policy.retry.extract`` = 2 lets extract run twice.
THRESHOLDS: dict[str, float] = {
    "fitted.route.archive_cutoff": 0.8,
    "policy.retry.extract": 2,
    "policy.governor.calls": 50,
    ROUNDS_ID: 12,
}
NODE_NAMES = ("sort", "extract", "judge", "review", "archive")


def resolve(threshold_id: str) -> float:
    return THRESHOLDS[threshold_id]


def walk_policy(**budgets: str) -> CompiledPolicy:
    """The sample policy with a rounds budget (or the budgets given), compiled."""
    data = runnable_policy()
    data["budgets"] = dict(data["budgets"]) | (budgets or {"document.rounds": ROUNDS_ID})
    context = CompileContext(
        threshold_ids=THRESHOLD_IDS | {ROUNDS_ID}, toggles=registry(), causes=dict(CAUSES)
    )
    return compile_policy(Policy.model_validate(data, strict=False), context)


@dataclass
class Record:
    """A fresh record under one folder with one run created."""

    root: Path
    run_id: str = "e3-run"
    blobs: BlobStore = field(init=False)
    log: EventLog = field(init=False)

    def __post_init__(self) -> None:
        self.blobs = BlobStore(self.root / "blobs")
        self.log = EventLog(self.root, self.blobs)
        self.log.create_run(
            Run(
                run_id=self.run_id,
                kind="full_pipeline",
                backend="fake",
                origin="native",
                policy_name="sample",
                policy_hash=None,
                prompt_set=None,
                prompt_hashes={},
                agent_models={},
                code_version=None,
                label_snapshot_ids=[],
                document_ids=[],
                caps={},
                signed_by=None,
                created_at="2026-12-08T00:00:00Z",
                source={},
            )
        )

    def document(self, text: bytes) -> tuple[str, BlobRef]:
        """Store a synthetic document; its id is its content hash, as the record expects."""
        return hashlib.sha256(text).hexdigest(), self.blobs.put(text, "original")


Behaviour = Callable[[Handoff, DocState, NodeContext], NodeResult]


class ScriptedNode:
    """A node that plays its results in order, repeating the last one."""

    def __init__(self, *results: NodeResult | Behaviour) -> None:
        self.results = list(results) or [NodeResult()]
        self.calls: list[Handoff] = []

    def run(self, inbound: Handoff, state: DocState, context: NodeContext) -> NodeResult:
        self.calls.append(inbound)
        item = self.results[min(len(self.calls) - 1, len(self.results) - 1)]
        return item(inbound, state, context) if callable(item) else item


def _factory(node: Node) -> NodeFactory:
    def build() -> Node:
        return node

    return build


def bound_nodes(**overrides: Node) -> NodeRegistry:
    """A registry with one default scripted node per policy node, overridden by name."""
    nodes = NodeRegistry()
    defaults: dict[str, Any] = {
        "sort": ScriptedNode(NodeResult(confidence=0.9, update=StateUpdate(doc_class="contract"))),
        "extract": ScriptedNode(NodeResult(confidence=0.95)),
        "judge": ScriptedNode(NodeResult(verdict="complete", score=0.9)),
        "review": ScriptedNode(NodeResult(decision="approve")),
        "archive": ScriptedNode(),
    }
    for name in NODE_NAMES:
        nodes.register(name, _factory(overrides.get(name, defaults[name])))
    return nodes


def runner(**overrides: Node) -> GraphRunner:
    """A runner over :func:`walk_policy` with the default scripted nodes, overridden by name."""
    compiled = walk_policy()
    return GraphRunner(compiled, bound_nodes(**overrides).bind(compiled), resolve)


def stored_files(root: Path, run_id: str) -> Iterator[Path]:
    """Every file of a run's folder (header, segments, seals): never the blob store."""
    yield from sorted(p for p in (root / "runs" / run_id).rglob("*") if p.is_file())


def files_holding(needle: bytes, files: Sequence[Path]) -> list[str]:
    """The names of the files whose raw bytes contain ``needle``."""
    return [p.name for p in files if needle in p.read_bytes()]
