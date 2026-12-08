"""``mailroom-engine graph`` and ``check``: the picture comes from the compiled policy (ADR-0013).

Guards: ``graph`` prints every edge of the compiled policy and nothing else, with its hash;
``check`` prints the hash and fails on a toggle-registry problem; a path instead of a name, a
policy that does not compile and an unreadable file each get their own exit code.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any

import pytest

from engine_testkit import POLICIES, WORKSPACE_ROOT, runnable_policy, write_policy
from mailroom_engine.cli import main
from mailroom_engine.policy import CompileContext, compile_policy, load_policy


def _workspace(tmp_path: Path) -> Path:
    """A minimal workspace copy: the threshold registry and the committed policies."""
    (tmp_path / "config").mkdir()
    shutil.copy(WORKSPACE_ROOT / "config" / "thresholds.yaml", tmp_path / "config" / "thresholds.yaml")
    shutil.copytree(POLICIES, tmp_path / "config" / "policies")
    return tmp_path


def _sample_for_the_workspace() -> dict[str, Any]:
    """The testkit's sample policy with its synthetic threshold ids swapped for registered ones."""
    text = json.dumps(runnable_policy())
    for synthetic in ("policy.retry.extract", "policy.governor.calls"):
        text = text.replace(synthetic, "policy.judge_band_class_pool")
    data: dict[str, Any] = json.loads(text)
    return data


def _edges(mermaid: str) -> set[tuple[str, str, str]]:
    found = set()
    for line in mermaid.splitlines():
        match = re.match(r"^\s+(\S+) (-\.->(?:\|[^|]*\|)?|-->) (\S+)$", line)
        if match:
            kind = "plain" if match.group(2) == "-->" else "route"
            found.add((match.group(1), kind, match.group(3)))
    return found


def test_graph_draws_exactly_the_compiled_legacy_edges(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["graph", "--policy", "legacy", "--root", str(WORKSPACE_ROOT)]) == 0
    out = capsys.readouterr().out
    compiled = compile_policy(
        load_policy(POLICIES / "legacy.yaml"), CompileContext.from_workspace(WORKSPACE_ROOT)
    )
    assert f"%% policy_hash {compiled.policy_hash}" in out

    def node(name: str) -> str:
        return name if name in ("START", "END") else f"n_{name}"

    expected = {
        (node(source), "route", node(target))
        for source, targets in compiled.topology()["routes"].items()
        for target in targets
    } | {(node(source), "plain", node(target)) for source, target in compiled.edges.items()}
    assert _edges(out) == expected
    assert len(expected) == 3 + 3 + sum(len(r.targets) for r in compiled.routes.values())


def test_graph_labels_rules_defaults_and_causes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _workspace(tmp_path)
    data = _sample_for_the_workspace()
    write_policy(root / "config" / "policies", data)
    out_file = tmp_path / "graph.mmd"
    assert main(["graph", "--policy", "sample", "--root", str(root), "--out", str(out_file)]) == 0
    text = out_file.read_text(encoding="utf-8")
    assert "n_judge -.->|default: judge_partial| n_review" in text
    assert "n_sort -.->|r1| n_extract" in text
    assert "n_archive --> END" in text


def test_check_prints_the_hash_and_fails_on_an_expired_toggle(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["check", "--policy", "legacy", "--root", str(WORKSPACE_ROOT)]) == 0
    assert re.search(r"^policy legacy \(skeleton\) policy_hash [0-9a-f]{64}$", capsys.readouterr().out, re.M)
    root = _workspace(tmp_path)
    (root / "config" / "policies" / "toggles.yaml").write_text(
        "schema: mailroom.policy-toggles/v1\nmax_experimental: 6\nmax_per_node: 3\ntoggles:\n"
        "  - {id: old, owner: ABC, introduced: 2020-01-01, expires: 2020-02-01, state: experimental,\n"
        "     nodes: [classify], test: 'a.py::test_a', description: x}\n",
        encoding="utf-8",
    )
    assert main(["check", "--policy", "legacy", "--root", str(root)]) == 1
    assert "G5: toggle old expired on 2020-02-01" in capsys.readouterr().err


@pytest.mark.parametrize("name", ["../legacy", "legacy.yaml", "/etc/passwd", "Legacy"])
def test_a_path_or_a_bad_name_is_refused(name: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["graph", "--policy", name, "--root", str(WORKSPACE_ROOT)]) == 2
    assert "takes a policy name" in capsys.readouterr().err


def test_a_policy_that_does_not_compile_exits_1_and_a_missing_one_exits_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _workspace(tmp_path)
    data = _sample_for_the_workspace()
    data["routes"]["judge"]["default"]["cause"] = "no_such_cause"
    write_policy(root / "config" / "policies", data)
    assert main(["graph", "--policy", "sample", "--root", str(root)]) == 1
    assert "[unknown_cause] at routes.judge.default.cause" in capsys.readouterr().err
    assert main(["graph", "--policy", "absent", "--root", str(root)]) == 2
    assert "cannot read config file" in capsys.readouterr().err
