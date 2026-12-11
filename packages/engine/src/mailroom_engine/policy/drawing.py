"""Draw a compiled policy as a Mermaid flowchart, from the same bytes the run compiles (ADR-0013).

The picture is made from a :class:`~mailroom_engine.policy.compiler.CompiledPolicy`, never from
a second description of the graph, so it cannot drift from what runs. Conditional edges are
dashed and labelled with the rules that take them (``r1`` is the first rule, ``default`` the
default, and a review cause follows a colon); plain edges are solid. A skeleton's conditional
edges carry no label (it has no rules yet). The output is deterministic: the same policy draws
the same text.
"""

from __future__ import annotations

from mailroom_engine.policy.compiler import CompiledPolicy, CompiledRoute
from mailroom_engine.policy.schema import END, START

__all__ = ["to_mermaid"]


def _node_id(name: str) -> str:
    # Mermaid reserves `end`; the policy's own END is drawn as a terminal node instead.
    return {START: "START", END: "END"}.get(name, f"n_{name}")


def _labels(route: CompiledRoute) -> dict[str, list[str]]:
    labels: dict[str, list[str]] = {}
    for index, rule in enumerate(route.rules, start=1):
        labels.setdefault(rule.to, []).append(f"r{index}" + (f": {rule.cause}" if rule.cause else ""))
    if route.default is not None:
        default = route.default
        labels.setdefault(default.to, []).append("default" + (f": {default.cause}" if default.cause else ""))
    return labels


def to_mermaid(compiled: CompiledPolicy) -> str:
    """The Mermaid ``flowchart`` text of ``compiled``, ending in a newline."""
    lines = [
        f"%% policy {compiled.name} ({compiled.status}), lineage {compiled.lineage}",
        f"%% policy_hash {compiled.policy_hash}",
        "flowchart TD",
        f"  {_node_id(START)}([{START}])",
        f"  {_node_id(END)}([{END}])",
    ]
    lines.extend(f"  {_node_id(node)}[{node}]" for node in compiled.nodes)
    routes = [
        compiled.entry,
        *(compiled.routes[source] for source in compiled.nodes if source in compiled.routes),
    ]
    for route in routes:
        labels = _labels(route)
        for target in route.targets:
            label = labels.get(target)
            arrow = f"-.->|{'; '.join(label)}|" if label else "-.->"
            lines.append(f"  {_node_id(route.source)} {arrow} {_node_id(target)}")
    for source in compiled.nodes:
        if source in compiled.edges:
            lines.append(f"  {_node_id(source)} --> {_node_id(compiled.edges[source])}")
    return "\n".join(lines) + "\n"
