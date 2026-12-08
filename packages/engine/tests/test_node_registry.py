"""The node registry: plug-ins through ``mailroom.nodes``, closed before the first document (E3, G3).

Guards: nodes published under the real entry-point group load and run a document (how the desk's
node will load); binding a policy freezes the registry, so a later registration or plug-in load
is refused; a policy naming a node nobody provides, or a factory that builds no node, is refused;
and no engine source passes ``replace=True`` (the G3 scan, with a planted positive control).
"""

from __future__ import annotations

import ast
import sys
import textwrap
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest

from engine_testkit import PACKAGE_ROOT
from mailroom_common.errors import RegistryError
from mailroom_engine import NODE_GROUP, GraphRunner, NodeError, NodeRegistry
from mailroom_record import verify_run
from node_testkit import NODE_NAMES, Record, ScriptedNode, resolve, walk_policy

PLUGIN_SOURCE = textwrap.dedent(
    """
    from mailroom_engine import NodeResult, StateUpdate

    class Sort:
        def run(self, inbound, state, context):
            return NodeResult(confidence=0.9, update=StateUpdate(doc_class="contract"))

    class Plain:
        def run(self, inbound, state, context):
            return NodeResult(verdict="complete")

    class NotANode:
        pass
    """
)


@pytest.fixture
def plugin_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Path, str]]:
    """``tmp_path`` on ``sys.path`` and a unique module name, removed again afterwards."""
    module = f"e3_nodes_{uuid.uuid4().hex[:8]}"
    (tmp_path / f"{module}.py").write_text(PLUGIN_SOURCE, encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    yield tmp_path, module
    sys.modules.pop(module, None)


def publish(root: Path, group: str, entries: dict[str, str]) -> None:
    """An installed-looking distribution in ``root`` publishing ``entries`` under ``group``."""
    info = root / f"e3_plugin_{uuid.uuid4().hex[:8]}-0.1.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(
        f"Metadata-Version: 2.1\nName: {info.stem}\nVersion: 0.1\n", encoding="utf-8"
    )
    lines = "".join(f"{name} = {target}\n" for name, target in entries.items())
    (info / "entry_points.txt").write_text(f"[{group}]\n{lines}", encoding="utf-8")


def test_nodes_published_under_mailroom_nodes_load_and_run_a_document(
    plugin_root: tuple[Path, str], tmp_path: Path
) -> None:
    root, module = plugin_root
    entries = {name: f"{module}:{'Sort' if name == 'sort' else 'Plain'}" for name in NODE_NAMES}
    publish(root, NODE_GROUP, entries)
    nodes = NodeRegistry()
    assert NODE_GROUP == "mailroom.nodes"
    assert set(NODE_NAMES) <= set(nodes.load_entry_points())  # the default group
    compiled = walk_policy()
    record = Record(tmp_path / "record")
    doc_id, original = record.document(b"a synthetic document for plug-in nodes")
    with record.log.open_writer(record.run_id, "w1") as writer:
        path = GraphRunner(compiled, nodes.bind(compiled), resolve).run_document(writer, doc_id, original)
    assert path.nodes == ("sort", "extract", "judge", "archive")
    assert verify_run(record.log, record.blobs, record.run_id).ok


def test_binding_a_policy_closes_the_registry(plugin_root: tuple[Path, str]) -> None:
    """G3: after ``bind`` nothing can be added, by hand or through a plug-in group."""
    root, module = plugin_root
    group = f"mailroom_test_{uuid.uuid4().hex[:8]}.nodes"
    publish(root, group, {"late": f"{module}:Plain"})
    nodes = NodeRegistry()
    for name in NODE_NAMES:
        nodes.register(name, ScriptedNode)
    assert not nodes.frozen
    nodes.bind(walk_policy())
    assert nodes.frozen
    with pytest.raises(RegistryError, match="frozen"):
        nodes.register("late", ScriptedNode)
    with pytest.raises(RegistryError, match="frozen"):
        nodes.load_entry_points(group)
    assert "late" not in nodes.names()


def test_a_taken_name_is_refused_rather_than_replaced() -> None:
    nodes = NodeRegistry()
    nodes.register("sort", ScriptedNode)
    with pytest.raises(RegistryError, match="duplicate"):
        nodes.register("sort", ScriptedNode)


def test_bind_refuses_a_missing_node_and_a_factory_that_builds_no_node(plugin_root: tuple[Path, str]) -> None:
    root, module = plugin_root
    nodes = NodeRegistry()
    for name in NODE_NAMES[:-1]:
        nodes.register(name, ScriptedNode)
    with pytest.raises(NodeError) as missing:
        nodes.bind(walk_policy())
    assert missing.value.context["missing"] == ["archive"]

    group = f"mailroom_test_{uuid.uuid4().hex[:8]}.nodes"
    publish(
        root, group, {name: f"{module}:{'NotANode' if name == 'judge' else 'Plain'}" for name in NODE_NAMES}
    )
    plugins = NodeRegistry()
    plugins.load_entry_points(group)
    with pytest.raises(NodeError) as not_a_node:
        plugins.bind(walk_policy())
    assert not_a_node.value.context["node"] == "judge"


def passes_replace_true(source: str) -> list[int]:
    """The lines of ``source`` with a call that passes ``replace=True`` (G3)."""
    return [
        node.lineno
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call)
        and any(
            kw.arg == "replace" and isinstance(kw.value, ast.Constant) and kw.value.value is True
            for kw in node.keywords
        )
    ]


def test_no_engine_source_passes_replace_true() -> None:
    sources = sorted((PACKAGE_ROOT / "src").rglob("*.py"))
    assert len(sources) > 5, "the scan must see the engine source"
    found = {
        str(p.relative_to(PACKAGE_ROOT)): passes_replace_true(p.read_text(encoding="utf-8")) for p in sources
    }
    assert {path: lines for path, lines in found.items() if lines} == {}


def test_positive_control_the_replace_scan_sees_a_planted_call() -> None:
    planted = "nodes._factories.register('sort', f, replace=True)\nnodes.register('x', f, replace=False)\n"
    assert passes_replace_true(planted) == [1]
