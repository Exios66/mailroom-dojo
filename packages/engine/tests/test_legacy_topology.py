"""The `legacy` skeleton's topology equals the vendored llm-mailroom route table (step E2 gate).

The expected side is ``fixtures/vendored_route_topology.json``, captured from the vendored
``ROUTE_SPECS`` and ``PLAIN_EDGES`` by ``scripts/capture_vendored_routes.py`` (read with
``ast``; nothing of the sandbox is imported or copied). The capture's pin is provisional until
the owner answers the engine plan's open question 1. The script's own parsing is tested here
on synthetic sources, so a vendored file of another shape is refused rather than captured wrong.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import subprocess
from functools import cache
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from engine_testkit import FIXTURES, PACKAGE_ROOT, POLICIES, WORKSPACE_ROOT
from mailroom_engine.policy import END, START, CompileContext, compile_policy, load_policy

CAPTURE = FIXTURES / "vendored_route_topology.json"
SCRIPT_PATH = PACKAGE_ROOT / "scripts" / "capture_vendored_routes.py"


@cache
def capture_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("capture_vendored_routes", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _capture() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(CAPTURE.read_text(encoding="utf-8"))
    return data


def _vendored_topology(capture: dict[str, Any]) -> dict[str, Any]:
    """The capture in the compiled policy's terms: targets per source, plain edges, nodes."""
    symbols = {"START": START, "END": END}
    routes = {
        symbols.get(route["source"], route["source"]): sorted(
            symbols.get(target, target) for target in set(route["destinations"].values())
        )
        for route in capture["routes"]
    }
    edges = {source: symbols.get(target, target) for source, target in capture["plain_edges"]}
    nodes = set(routes) | set(edges)
    for targets in routes.values():
        nodes.update(targets)
    nodes.update(edges.values())
    nodes -= {START, END}
    return {
        "nodes": sorted(nodes),
        "routes": dict(sorted(routes.items())),
        "edges": dict(sorted(edges.items())),
    }


def test_the_capture_holds_eleven_routes_plus_the_entry_and_three_plain_edges() -> None:
    """The plan's count (11 conditional routes plus the entry route, 3 plain edges) at the pin."""
    capture = _capture()
    sources = [route["source"] for route in capture["routes"]]
    assert len(sources) == 12 and sources.count("START") == 1 and len(set(sources)) == 12
    assert len(capture["plain_edges"]) == 3
    assert capture["counts"] == {"routes": 12, "conditional_routes_excluding_entry": 11, "plain_edges": 3}
    assert capture["source"]["vendored_commit"].startswith("8cebcd86")
    assert capture["pin_status"].startswith("provisional")


def test_legacy_skeleton_topology_equals_the_vendored_route_table() -> None:
    """The E2 proof gate: same nodes, same destinations per conditional source, same plain edges."""
    compiled = compile_policy(
        load_policy(POLICIES / "legacy.yaml"), CompileContext.from_workspace(WORKSPACE_ROOT)
    )
    assert compiled.status == "skeleton" and not compiled.runnable
    assert compiled.topology() == _vendored_topology(_capture())


def test_the_capture_is_what_the_script_writes_from_its_recorded_source() -> None:
    """The script turns a route_spec.py into the committed capture's routes and edges.

    The vendored file is not here, so a synthetic source with the same declarations is rebuilt
    from the capture and parsed back; the round trip must give the same data.
    """
    capture = _capture()

    def literal(name: str) -> str:
        return name if name in ("START", "END") else repr(name)

    specs = []
    for route in capture["routes"]:
        mapping = ", ".join(f"{literal(k)}: {literal(v)}" for k, v in route["destinations"].items())
        specs.append(f"    RouteSpec({literal(route['source'])}, {route['router']}, {{{mapping}}}),")
    edges = [f"    ({literal(a)}, {literal(b)})," for a, b in capture["plain_edges"]]
    source = "ROUTE_SPECS = (\n" + "\n".join(specs) + "\n)\nPLAIN_EDGES = (\n" + "\n".join(edges) + "\n)\n"
    parsed = capture_script().parse_route_spec(source)
    assert parsed == {"routes": capture["routes"], "plain_edges": capture["plain_edges"]}


def test_the_script_expands_same_and_reads_annotated_assignments() -> None:
    source = (
        "ROUTE_SPECS: tuple = (RouteSpec(START, entry, _same('a', 'b')),\n"
        "    RouteSpec('a', after_a, {'x': END}))\n"
        "PLAIN_EDGES: tuple = (('b', END),)\n"
    )
    parsed = capture_script().parse_route_spec(source)
    assert parsed["routes"][0] == {"source": "START", "router": "entry", "destinations": {"a": "a", "b": "b"}}
    assert parsed["routes"][1]["destinations"] == {"x": "END"}
    assert parsed["plain_edges"] == [["b", "END"]]


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ("PLAIN_EDGES = ()\n", "no module-level assignment to ROUTE_SPECS"),
        ("ROUTE_SPECS = [RouteSpec(START, r, {})]\nPLAIN_EDGES = ()\n", "ROUTE_SPECS is not a tuple literal"),
        ("ROUTE_SPECS = (Other(START, r, {}),)\nPLAIN_EDGES = ()\n", "not a RouteSpec"),
        ("ROUTE_SPECS = (RouteSpec(START, r, {}, rules=()),)\nPLAIN_EDGES = ()\n", "by position"),
        ("ROUTE_SPECS = (RouteSpec(START, mod.r, {}),)\nPLAIN_EDGES = ()\n", "not a plain name"),
        (
            "ROUTE_SPECS = (RouteSpec(START, r, dict(a='a')),)\nPLAIN_EDGES = ()\n",
            "unexpected destination map",
        ),
        ("ROUTE_SPECS = (RouteSpec(START, r, {**x}),)\nPLAIN_EDGES = ()\n", "a ** expansion"),
        ("ROUTE_SPECS = (RouteSpec(OTHER, r, {}),)\nPLAIN_EDGES = ()\n", "expected a string or START/END"),
        ("ROUTE_SPECS = ()\nPLAIN_EDGES = (('a', 'b', 'c'),)\n", "not a (source, target) pair"),
        ("ROUTE_SPECS = ()\nPLAIN_EDGES = ()\nROUTE_SPECS = ()\n", "ROUTE_SPECS is assigned more than once"),
        (
            "ROUTE_SPECS = ()\nPLAIN_EDGES = ()\nPLAIN_EDGES: tuple = ()\n",
            "PLAIN_EDGES is assigned more than once",
        ),
        ("ROUTE_SPECS = ()\nROUTE_SPECS += (x,)\nPLAIN_EDGES = ()\n", "ROUTE_SPECS is extended by +="),
        (
            "ROUTE_SPECS = ()\nPLAIN_EDGES = ()\nPLAIN_EDGES += (('a', END),)\n",
            "PLAIN_EDGES is extended by +=",
        ),
    ],
    ids=[
        "no-specs",
        "a-list",
        "not-routespec",
        "keywords",
        "dotted-router",
        "dict-call",
        "expansion",
        "unknown-symbol",
        "triple-edge",
        "specs-twice",
        "edges-twice-annotated",
        "specs-augmented",
        "edges-augmented",
    ],
)
def test_the_script_refuses_a_shape_it_cannot_capture_faithfully(source: str, message: str) -> None:
    script = capture_script()
    with pytest.raises(script.CaptureError, match=re.escape(message)):
        script.parse_route_spec(source)


def test_the_script_refuses_an_output_inside_the_sandbox_and_a_missing_input(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Nothing is written inside the checkout; a missing file or a non-git folder exits 2."""
    script = capture_script()
    sandbox = tmp_path / "sandbox"
    route_file = sandbox / script.ROUTE_FILE
    route_file.parent.mkdir(parents=True)
    out = tmp_path / "out.json"
    assert script.main(["--sandbox", str(sandbox), "--output", str(out)]) == 2  # no route file
    assert "missing vendor/llm-mailroom/src/graph/route_spec.py" in capsys.readouterr().err
    route_file.write_text("ROUTE_SPECS = (RouteSpec(START, r, _same('a')),)\nPLAIN_EDGES = (('a', END),)\n")
    inside = sandbox / "capture.json"
    assert script.main(["--sandbox", str(sandbox), "--output", str(inside)]) == 2
    assert not inside.exists()
    monkeypatch.setattr(script.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 128, "", ""))
    assert script.main(["--sandbox", str(sandbox), "--output", str(out)]) == 2  # not a git checkout
    assert "not a git checkout" in capsys.readouterr().err
    assert not out.exists()


def _git(cwd: Path, *args: str) -> str:
    """Run git in a fixture repository, isolated from the user's and the system's git config."""
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(cwd),
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "fixture",
        "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
        "GIT_COMMITTER_NAME": "fixture",
        "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
    }
    done = subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True, check=True)
    return done.stdout.strip()


def test_git_head_refuses_a_folder_inside_another_checkout(tmp_path: Path) -> None:
    """Regression (PR #122 review): a non-git sandbox folder inside a git repository was read as
    that enclosing repository's HEAD; only a checkout's own root is accepted."""
    script = capture_script()
    outer = tmp_path / "outer"
    outer.mkdir()
    _git(outer, "init", "-q")
    _git(outer, "commit", "-q", "--allow-empty", "-m", "fixture")
    head = _git(outer, "rev-parse", "HEAD")
    assert script._git_head(outer) == head
    plain = outer / "not-a-checkout"
    plain.mkdir()
    with pytest.raises(script.CaptureError, match="not the root of a git checkout"):
        script._git_head(plain)


def test_the_script_records_the_pin_and_the_file_hash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = capture_script()
    sandbox = tmp_path / "sandbox"
    route_file = sandbox / script.ROUTE_FILE
    route_file.parent.mkdir(parents=True)
    route_file.write_text("ROUTE_SPECS = (RouteSpec(START, r, _same('a')),)\nPLAIN_EDGES = (('a', END),)\n")
    (sandbox / script.VENDOR_NOTE).write_text(f"- Exact source commit: `{'ab' * 20}`\n")
    monkeypatch.setattr(script, "_git_head", lambda _path: "cd" * 20)
    out = tmp_path / "out.json"
    assert script.main(["--sandbox", str(sandbox), "--output", str(out)]) == 0
    written = json.loads(out.read_text(encoding="utf-8"))
    assert written["source"]["commit"] == "cd" * 20
    assert written["source"]["vendored_commit"] == "ab" * 20
    assert written["source"]["sha256"] == hashlib.sha256(route_file.read_bytes()).hexdigest()
    assert written["counts"] == {"routes": 1, "conditional_routes_excluding_entry": 0, "plain_edges": 1}


@pytest.mark.parametrize(
    ("head", "resolved", "note"),
    [
        (
            "ab" * 20,
            None,
            "6cc8f74 is not in the capturing clone, so this capture is taken at the clone's HEAD.",
        ),
        ("6cc8f74" + "0" * 33, "6cc8f74" + "0" * 33, "this capture is taken at 6cc8f74."),
        ("ab" * 20, "6cc8f74" + "0" * 33, "6cc8f74 is in the capturing clone, but this capture is taken at"),
    ],
    ids=["pin-absent", "pin-is-head", "pin-present-not-head"],
)
def test_the_pin_note_says_whether_the_proposed_sandbox_commit_resolves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, head: str, resolved: str | None, note: str
) -> None:
    """The pin note follows the clone, never a hard-coded claim about it (E2 review)."""
    script = capture_script()
    sandbox = tmp_path / "sandbox"
    route_file = sandbox / script.ROUTE_FILE
    route_file.parent.mkdir(parents=True)
    route_file.write_text("ROUTE_SPECS = (RouteSpec(START, r, _same('a')),)\nPLAIN_EDGES = (('a', END),)\n")
    monkeypatch.setattr(script, "_git_head", lambda _path: head)
    monkeypatch.setattr(script, "_resolve", lambda _path, _rev: resolved)
    pin = script.capture(sandbox)["pin_status"]
    assert pin.startswith("provisional: engine plan open question 1") and note in pin


def test_the_committed_capture_keeps_its_recorded_pin_note() -> None:
    """The fixture is not re-captured: its note is the one the absent-pin case writes."""
    assert _capture()["pin_status"] == capture_script().pin_status(None, head="ab" * 20)


def test_resolve_asks_git_for_a_commit_and_reads_a_miss_as_none(monkeypatch: pytest.MonkeyPatch) -> None:
    script = capture_script()
    calls: list[list[str]] = []

    def run(args: list[str], **_kw: object) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        found = args[-1].startswith("6cc8f74")
        return subprocess.CompletedProcess(
            args, 0 if found else 1, "6cc8f74" + "0" * 33 + "\n" if found else "", ""
        )

    monkeypatch.setattr(script.subprocess, "run", run)
    assert script._resolve(Path("clone"), "6cc8f74") == "6cc8f74" + "0" * 33
    assert script._resolve(Path("clone"), "deadbee") is None
    assert calls[0] == ["git", "-C", "clone", "rev-parse", "--verify", "--quiet", "6cc8f74^{commit}"]


def test_the_script_exits_2_when_the_output_cannot_be_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    script = capture_script()
    sandbox = tmp_path / "sandbox"
    route_file = sandbox / script.ROUTE_FILE
    route_file.parent.mkdir(parents=True)
    route_file.write_text("ROUTE_SPECS = (RouteSpec(START, r, _same('a')),)\nPLAIN_EDGES = (('a', END),)\n")
    monkeypatch.setattr(script, "_git_head", lambda _path: "cd" * 20)
    monkeypatch.setattr(script, "_resolve", lambda _path, _rev: None)
    out = tmp_path / "missing" / "out.json"
    assert script.main(["--sandbox", str(sandbox), "--output", str(out)]) == 2
    assert "cannot write the output" in capsys.readouterr().err
