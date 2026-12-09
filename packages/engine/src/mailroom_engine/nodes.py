"""Nodes: the Protocol a node meets, what it may touch, and the closed node registry (E3, G3).

A node is any object with ``run(inbound, state, context) -> NodeResult``
(:class:`Node`). It reads the handoff that reached it and the document's state, may read and
write blobs through its :class:`NodeContext` (document and model text go there, never into
the handoff), and returns a :class:`~mailroom_engine.handoff.NodeResult`. It never writes an
event: the runner writes one ``handoff`` event per edge.

Nodes are found by name, the name the policy lists (owner decision Q1: policies name registry
ids). :class:`NodeRegistry` maps each name to a zero-argument factory (a node class is one).
Plug-ins arrive through the entry-point group :data:`NODE_GROUP` (``mailroom.nodes``), which
is how the desk's review node loads without the engine importing the desk; an entry point's
name is the node's name and its object is the factory. :meth:`NodeRegistry.bind` freezes the
registry, so nothing can be added once a policy is bound and before the first document is
claimed (guardrail G3), and refuses a policy that names a node nobody provides.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Protocol, runtime_checkable

from mailroom_common.errors import MailroomError
from mailroom_common.registry import Registry
from mailroom_engine.handoff import DocState, Handoff, NodeResult
from mailroom_engine.policy.compiler import CompiledPolicy
from mailroom_record import BlobRef, BlobStore

__all__ = ["NODE_GROUP", "Node", "NodeContext", "NodeError", "NodeFactory", "NodeRegistry"]

#: The entry-point group node plug-ins are published under.
NODE_GROUP = "mailroom.nodes"


class NodeError(MailroomError):
    """A node is missing, is not a node, or returned something other than a ``NodeResult``."""

    code = "node_error"


@dataclass(frozen=True)
class NodeContext:
    """What a node may touch besides its inputs: the run's blob store (``doc_id`` names the
    document being walked; reads are not limited to its blobs)."""

    doc_id: str
    blobs: BlobStore

    def get(self, sha256: str) -> bytes:
        """The content of a stored blob."""
        return bytes(self.blobs.get(sha256))

    def put(self, data: bytes, role: str) -> BlobRef:
        """Store ``data`` as a blob (before the event that names it: blob, then event)."""
        return self.blobs.put(data, role)


@runtime_checkable
class Node(Protocol):
    """One step of the graph."""

    def run(self, inbound: Handoff, state: DocState, context: NodeContext) -> NodeResult:
        """Do the step for one document and report it."""
        ...


NodeFactory = Callable[[], Node]


class NodeRegistry:
    """Node factories by name; closed (frozen) once a policy is bound (G3)."""

    def __init__(self) -> None:
        self._factories: Registry[NodeFactory] = Registry("node")

    def __repr__(self) -> str:
        return f"NodeRegistry({self._factories.names()!r}, frozen={self.frozen})"

    def register(self, name: str, factory: NodeFactory) -> None:
        """Add a factory at startup. A taken name, or a frozen registry, is refused."""
        self._factories.register(name, factory)

    def load_entry_points(self, group: str = NODE_GROUP) -> list[str]:
        """Add every factory published under ``group``, all or nothing; return their names."""
        return self._factories.load_entry_points(group)

    def names(self) -> list[str]:
        return self._factories.names()

    @property
    def frozen(self) -> bool:
        return self._factories.frozen

    def bind(self, compiled: CompiledPolicy) -> Mapping[str, Node]:
        """Freeze the registry and build one node for each node ``compiled`` lists."""
        self._factories.freeze()
        missing = sorted(name for name in compiled.nodes if name not in self._factories)
        if missing:
            raise NodeError(
                "the policy names nodes no plug-in provides",
                policy=compiled.name,
                missing=missing,
                available=self._factories.names(),
            )
        nodes: dict[str, Node] = {}
        for name in compiled.nodes:
            node = self._factories.get(name)()
            if not isinstance(node, Node):
                raise NodeError("a node factory built something that is not a node", node=name)
            nodes[name] = node
        return MappingProxyType(nodes)
