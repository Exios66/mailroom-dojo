"""The policy schema and compiler: what compiles, what is refused (and exactly why), the hash.

Guards (engine plan, step E2; ADR-0013; guardrails G4, G9, G11): every compile-time refusal the
compiler documents is produced, with its path and token, and nothing else; random valid policies
compile and hash stably under reload, key order and YAML or JSON; random invalid ones are refused
with the exact problem; a number or a provider or model key anywhere in a policy is refused;
the committed policies compile; the public surface has no rule-registration function.
"""

from __future__ import annotations

import dataclasses
import json
import random
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

import mailroom_engine
from engine_testkit import (
    POLICIES,
    WORKSPACE_ROOT,
    context,
    registry,
    runnable_policy,
    toggle,
    workspace_policy,
    write_policy,
)
from mailroom_common.errors import ConfigError
from mailroom_engine.cli import main
from mailroom_engine.policy import (
    CompileContext,
    Policy,
    PolicyError,
    ToggleRegistry,
    compile_policy,
    load_policy,
)
from mailroom_engine.policy.conditions import HANDOFF_FIELDS, OPERATORS, Compare, FieldKind, parse_condition
from mailroom_engine.policy.toggles import RATCHET_START, Toggle

Mutation = Callable[[dict[str, Any]], None]


def _problems(
    tmp_path: Path, data: dict[str, Any], ctx: CompileContext | None = None
) -> set[tuple[str, str]]:
    with pytest.raises(PolicyError) as caught:
        compile_policy(load_policy(write_policy(tmp_path, data)), ctx or context())
    return {(problem.at, problem.rule) for problem in caught.value.problems}


def test_the_sample_policy_compiles(tmp_path: Path) -> None:
    """The testkit's runnable policy is valid, so each refusal below is caused by its one change."""
    compiled = compile_policy(load_policy(write_policy(tmp_path, runnable_policy())), context())
    assert compiled.runnable and compiled.nodes == ("sort", "extract", "judge", "review", "archive")


def _set(path: str, value: Any) -> Mutation:
    def mutate(data: dict[str, Any]) -> None:
        *parents, last = path.split("/")
        node: Any = data
        for part in parents:
            node = node[int(part)] if isinstance(node, list) else node[part]
        if isinstance(node, list):
            node[int(last)] = value
        else:
            node[last] = value

    return mutate


def _many(*mutations: Mutation) -> Mutation:
    def mutate(data: dict[str, Any]) -> None:
        for mutation in mutations:
            mutation(data)

    return mutate


_LEAF = "routes/sort/rules/0/when"
_SORT_RULE = "routes.sort.rules.0"

#: One change to the sample policy per compile-time refusal, and the exact problems it causes.
REFUSALS: list[tuple[str, Mutation, set[tuple[str, str]]]] = [
    (
        "bad_node_name",
        _many(
            _set("nodes/4", "Archive"),
            _set("edges", {"Archive": "END"}),
            _set("routes/judge/to", ["Archive", "review"]),
            _set("routes/judge/rules/0/to", "Archive"),
            _set("routes/review/to", ["extract", "Archive", "END"]),
            _set("routes/review/default/to", "Archive"),
        ),
        {("nodes.4", "bad_node_name")},
    ),
    ("duplicate_node", lambda d: d["nodes"].append("archive"), {("nodes.5", "duplicate_node")}),
    ("unknown_node", lambda d: d["edges"].update({"ghost": "END"}), {("edges.ghost", "unknown_node")}),
    ("unknown_review_node", _set("review_node", "ghost"), {("review_node", "unknown_node")}),
    (
        "unknown_route_source",
        lambda d: d["routes"].update({"ghost": {"to": ["archive"], "default": {"to": "archive"}}}),
        {("routes.ghost", "unknown_node")},
    ),
    ("two_outgoing", lambda d: d["edges"].update({"judge": "archive"}), {("routes.judge", "two_outgoing")}),
    ("no_outgoing", lambda d: d["edges"].pop("archive"), {("nodes.4", "no_outgoing")}),
    (
        "unknown_target",
        _many(
            _set("routes/judge/to", ["archive", "review", "ghost"]),
            lambda d: d["routes"]["judge"]["rules"].append(
                {"when": {"field": "refused", "op": "==", "value": True}, "to": "ghost"}
            ),
        ),
        {("routes.judge.to.2", "unknown_target")},
    ),
    ("unknown_edge_target", _set("edges/archive", "ghost"), {("edges.archive", "unknown_target")}),
    ("self_loop", _set("edges/archive", "archive"), {("edges.archive", "self_loop")}),
    (
        "entry_to_end",
        _many(
            _set("entry/to", ["sort", "review", "END"]),
            lambda d: d["entry"]["rules"].append(
                {"when": {"field": "refused", "op": "==", "value": True}, "to": "END"}
            ),
        ),
        {("entry.to.2", "unknown_target")},
    ),
    (
        "duplicate_target",
        _set("routes/judge/to", ["archive", "review", "archive"]),
        {("routes.judge.to.2", "duplicate_target")},
    ),
    (
        "undeclared_target",
        _set("routes/judge/rules/0/to", "extract"),
        {("routes.judge.rules.0.to", "undeclared_target"), ("routes.judge.to.0", "unused_target")},
    ),
    (
        "unreachable_node",
        _many(lambda d: d["nodes"].append("orphan"), lambda d: d["edges"].update({"orphan": "END"})),
        {("nodes.5", "unreachable_node")},
    ),
    (
        "skeleton_has_rules",
        _set("status", "skeleton"),
        {
            ("entry", "skeleton_has_rules"),
            *{(f"routes.{n}", "skeleton_has_rules") for n in ("sort", "extract", "judge", "review")},
        },
    ),
    (
        "missing_default",
        lambda d: d["routes"]["judge"].pop("default"),
        {("routes.judge", "missing_default"), ("routes.judge.to.1", "unused_target")},
    ),
    (
        "unused_target",
        _set("routes/judge/to", ["archive", "review", "extract"]),
        {("routes.judge.to.2", "unused_target")},
    ),
    ("missing_cause", _set("routes/judge/default/cause", None), {("routes.judge.default", "missing_cause")}),
    (
        "unknown_cause",
        _set("routes/judge/default/cause", "no_such_cause"),
        {("routes.judge.default.cause", "unknown_cause")},
    ),
    (
        "oracle_cause",
        _set("routes/judge/default/cause", "class_miss"),
        {("routes.judge.default.cause", "oracle_cause")},
    ),
    (
        "unknown_field",
        _set(_LEAF, {"field": "mood", "op": "is_null"}),
        {(f"{_SORT_RULE}.when", "unknown_field")},
    ),
    (
        "bad_operator",
        _set(_LEAF, {"field": "doc_class", "op": "<", "threshold": "fitted.route.archive_cutoff"}),
        {(f"{_SORT_RULE}.when", "bad_operator")},
    ),
    (
        "bad_operator_null_on_flag",
        _set(_LEAF, {"field": "refused", "op": "is_null"}),
        {(f"{_SORT_RULE}.when", "bad_operator")},
    ),
    (
        "bad_operator_null_on_count",
        _set(_LEAF, {"field": "attempt", "op": "not_null"}),
        {(f"{_SORT_RULE}.when", "bad_operator")},
    ),
    (
        "bad_value_flag",
        _set(_LEAF, {"field": "refused", "op": "==", "value": "yes"}),
        {(f"{_SORT_RULE}.when", "bad_value")},
    ),
    (
        "bad_value_token",
        _set(_LEAF, {"field": "verdict", "op": "!=", "value": False}),
        {(f"{_SORT_RULE}.when", "bad_value")},
    ),
    (
        "unknown_threshold",
        _set(_LEAF, {"field": "confidence", "op": ">", "threshold": "policy.nope"}),
        {(f"{_SORT_RULE}.when.threshold", "unknown_threshold")},
    ),
    (
        "reproduced_outside_legacy",
        _set(_LEAF, {"field": "confidence", "op": ">", "threshold": "reproduced.legacy.floor"}),
        {(f"{_SORT_RULE}.when.threshold", "reproduced_outside_legacy")},
    ),
    (
        "nested_leaf_path",
        _set(
            _LEAF,
            {
                "any": [
                    {"field": "refused", "op": "==", "value": True},
                    {"not": {"field": "mood", "op": "is_null"}},
                ]
            },
        ),
        {(f"{_SORT_RULE}.when.any.1.not", "unknown_field")},
    ),
    (
        "bad_budget",
        lambda d: d["budgets"].update({"ghost.retries": "policy.retry.extract"}),
        {("budgets.ghost.retries", "bad_budget")},
    ),
    (
        "unknown_budget_threshold",
        lambda d: d["budgets"].update({"document.rounds": "policy.nope"}),
        {("budgets.document.rounds", "unknown_threshold")},
    ),
    (
        "unknown_toggle",
        _set("toggles", {"ghost": True}),
        {("toggles.ghost", "unknown_toggle"), ("toggles.ghost", "unused_toggle")},
    ),
    ("undeclared_toggle", _set(_LEAF, {"toggle": "ghost"}), {(f"{_SORT_RULE}.when", "undeclared_toggle")}),
]


@pytest.mark.parametrize(
    ("mutation", "expected"), [(m, e) for _, m, e in REFUSALS], ids=[i for i, _, _ in REFUSALS]
)
def test_each_compile_time_refusal_names_its_path_and_token(
    tmp_path: Path, mutation: Mutation, expected: set[tuple[str, str]]
) -> None:
    data = runnable_policy()
    mutation(data)
    assert _problems(tmp_path, data) == expected


def test_a_real_oracle_cause_is_refused_against_the_workspace_context(tmp_path: Path) -> None:
    """``oracle_cause`` from the installed dictionaries, not the testkit's synthetic causes:
    ``class_miss`` belongs to a family whose ``production_route`` is false, so a route may not
    park on it."""
    data = workspace_policy()
    data["routes"]["judge"]["default"]["cause"] = "class_miss"
    workspace = CompileContext.from_workspace(WORKSPACE_ROOT)
    assert _problems(tmp_path, data, workspace) == {("routes.judge.default.cause", "oracle_cause")}


def test_the_catalogs_the_context_and_the_compiled_policy_are_read_only(tmp_path: Path) -> None:
    """Nothing can add a field, an operator, a cause, a route or a cap after import or compile
    (G4, G7); regression (E2 review): the policy behind a compiled one, a ``replace`` copy and
    ``RATCHET_START`` were writable."""
    compiled = compile_policy(load_policy(write_policy(tmp_path, runnable_policy())), context())
    copied = dataclasses.replace(compiled, edges={"archive": "END"}, routes=dict(compiled.routes))
    workspace = CompileContext.from_workspace(WORKSPACE_ROOT)
    bare = runnable_policy()
    del bare["budgets"], bare["toggles"]
    defaults = load_policy(write_policy(tmp_path, bare))
    assert compiled.policy is not None
    for mapping in (
        HANDOFF_FIELDS,
        OPERATORS,
        RATCHET_START,
        context().causes,
        workspace.causes,
        compiled.routes,
        compiled.edges,
        compiled.budgets,
        compiled.toggles,
        copied.routes,
        copied.edges,
        compiled.policy.routes,
        compiled.policy.edges,
        compiled.policy.budgets,
        compiled.policy.toggles,
        defaults.budgets,
        defaults.toggles,
    ):
        with pytest.raises(TypeError):
            mapping["planted"] = True  # type: ignore[index]


def test_a_condition_built_in_python_is_checked_like_one_from_a_file(tmp_path: Path) -> None:
    """Regression (E2 review): a parsed condition passed into a ``Policy`` skipped the language's
    checks (G11 included), and an unknown operator reached the compiler as a raw ``KeyError``.
    ``model_validate`` now refuses it with the file's token, and a policy whose condition was
    swapped in by ``model_copy`` (which skips validation) is refused by the compiler."""
    data = runnable_policy()
    data["routes"]["sort"]["rules"][0]["when"] = Compare("confidence", "~", "fitted.route.archive_cutoff")
    with pytest.raises(ValueError, match=r"\[unknown_operator\]"):
        Policy.model_validate(data)
    data["routes"]["sort"]["rules"][0]["when"] = Compare("confidence", ">", 0.85)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=r"\[bad_threshold_ref\]"):
        Policy.model_validate(data)
    policy = load_policy(write_policy(tmp_path, runnable_policy()))
    sort = policy.routes["sort"]
    swapped = sort.rules[0].model_copy(update={"when": Compare("confidence", "~", "x")})
    tampered = policy.model_copy(
        update={"routes": {**policy.routes, "sort": sort.model_copy(update={"rules": (swapped,)})}}
    )
    with pytest.raises(PolicyError) as caught:
        compile_policy(tampered, context())
    assert {(p.at, p.rule) for p in caught.value.problems} == {(f"{_SORT_RULE}.when", "bad_condition")}


def test_toggle_refusals_need_the_registry(tmp_path: Path) -> None:
    """A promoted toggle (G6), a toggle read on a node its entry does not name, and an unused one."""
    data = runnable_policy()
    data["toggles"] = {"fast": True}
    data["routes"]["sort"]["rules"][0]["when"] = {"toggle": "fast"}
    assert _problems(tmp_path, data, context(toggle("fast", state="promoted", nodes=("sort",)))) == {
        ("toggles.fast", "promoted_toggle")
    }
    assert _problems(tmp_path, data, context(toggle("fast", nodes=("judge",)))) == {
        (f"{_SORT_RULE}.when", "toggle_node")
    }
    data["routes"]["sort"]["rules"][0]["when"] = {"field": "refused", "op": "==", "value": True}
    assert _problems(tmp_path, data, context(toggle("fast", nodes=("sort",)))) == {
        ("toggles.fast", "unused_toggle")
    }


def test_an_entry_rule_reads_a_toggle_that_names_start(tmp_path: Path) -> None:
    """Regression (PR #122 review): the entry route's source is ``START``; a toggle naming it is
    accepted there, and one naming only real nodes is still refused with ``toggle_node``."""
    data = runnable_policy()
    data["toggles"] = {"fast": True}
    data["entry"]["rules"][0]["when"] = {"toggle": "fast"}
    compiled = compile_policy(
        load_policy(write_policy(tmp_path, data)), context(toggle("fast", nodes=("START",)))
    )
    assert compiled.entry.source == "START"
    assert _problems(tmp_path, data, context(toggle("fast", nodes=("sort",)))) == {
        ("entry.rules.0.when", "toggle_node")
    }


def test_a_name_that_differs_from_the_file_stem_is_refused(tmp_path: Path) -> None:
    data = runnable_policy()
    path = write_policy(tmp_path, data)
    renamed = path.rename(tmp_path / "other.yaml")
    with pytest.raises(PolicyError) as caught:
        load_policy(renamed)
    assert [(p.at, p.rule) for p in caught.value.problems] == [("name", "name_mismatch")]


# --- load-time refusals: closed schema, R5, G11 -------------------------------------------------


@pytest.mark.parametrize(
    ("mutation", "token", "where"),
    [
        (_set("routes/sort/model", "some-model"), "provider_or_model", "routes.sort.model"),
        (_set("provider", "some-provider"), "provider_or_model", "provider"),
        (_set("routes/sort/rules/0/Backend", "x"), "provider_or_model", "routes.sort.rules.0.Backend"),
        (_set("agent_models", {"sorter": "x"}), "provider_or_model", "agent_models"),
        (_set(f"{_LEAF}/threshold", 0.85), "numeric_literal", f"{_LEAF.replace('/', '.')}.threshold"),
        (_set("description", 3), "numeric_literal", "description"),
        (_set("entry/to/0", 1), "numeric_literal", "entry.to.0"),
        (_set(_LEAF, {"field": "confidence", "op": "~", "threshold": "x"}), "unknown_operator", "when"),
        (_set(_LEAF, {"field": "verdict", "op": "in", "values": []}), "bad_value", "when"),
        (_set(_LEAF, {"field": "verdict", "op": "==", "value": ""}), "bad_value", "when"),
        (_set(_LEAF, {"field": "verdict", "op": "in", "values": ["complete", ""]}), "bad_value", "when"),
        (_set(_LEAF, {"field": "verdict", "op": "!=", "value": "Not A Token"}), "bad_value", "when"),
        (
            _set(_LEAF, {"field": "verdict", "op": "in", "values": ["complete", "complete"]}),
            "bad_value",
            "when",
        ),
        (
            _set(_LEAF, {"field": "verdict", "op": "==", "value": "x", "extra": "y"}),
            "unknown_condition_key",
            "when",
        ),
        (_set(_LEAF, {"all": []}), "bad_condition", "all"),
        (_set(_LEAF, "confidence > 0.5"), "bad_condition", "when"),
        (
            _set(_LEAF, {"field": "confidence", "op": ">", "threshold": "Not An Id"}),
            "bad_threshold_ref",
            "when",
        ),
    ],
    ids=[
        "model-key",
        "provider-key",
        "backend-key-any-case",
        "agent-models-key",
        "threshold-number",
        "number-in-a-string-slot",
        "number-in-a-list",
        "unknown-op",
        "empty-values",
        "empty-string-value",
        "empty-string-in-values",
        "free-text-value",
        "repeated-values",
        "extra-key",
        "empty-all",
        "expression-string",
        "threshold-not-an-id",
    ],
)
def test_a_provider_key_a_number_or_a_condition_outside_the_language_is_refused_at_load(
    tmp_path: Path, mutation: Mutation, token: str, where: str
) -> None:
    """R5 and G9: no provider or model key; G11: no numeric literal; the closed condition language."""
    data = runnable_policy()
    mutation(data)
    with pytest.raises(ConfigError) as caught:
        load_policy(write_policy(tmp_path, data))
    assert f"[{token}] at {where}" in str(caught.value)


def test_an_unknown_key_anywhere_is_refused(tmp_path: Path) -> None:
    data = runnable_policy()
    data["routes"]["judge"]["default"]["priority"] = "high"
    with pytest.raises(
        ConfigError, match=r"routes\.judge\.default\.priority: Extra inputs are not permitted"
    ):
        load_policy(write_policy(tmp_path, data))


def _refusal(probe: Callable[[], object]) -> str:
    try:
        probe()
    except (ValueError, ConfigError) as error:
        return str(error)
    return "accepted"


def _cli_refusal(name: str, capsys: pytest.CaptureFixture[str]) -> str:
    code = main(["check", "--policy", name, "--root", str(WORKSPACE_ROOT)])
    return f"exit {code}: {capsys.readouterr().err}"


def _renamed_node(data: dict[str, Any]) -> None:
    {name: mutation for name, mutation, _ in REFUSALS}["bad_node_name"](data)
    text = json.dumps(data).replace('"Archive"', '"archive\\n"')
    data.clear()
    data.update(json.loads(text))


_TRAILING_NEWLINE: list[tuple[str, Callable[[Path, pytest.CaptureFixture[str]], str], str]] = [
    (
        "node",
        lambda tmp, _c: str(_problems(tmp, _changed(_renamed_node))),
        "('nodes.4', 'bad_node_name')",
    ),
    (
        "lineage",
        lambda tmp, _c: _refusal(
            lambda: load_policy(write_policy(tmp, _changed(_set("lineage", "sample\n"))))
        ),
        "[bad_name]",
    ),
    (
        "policy-toggle-id",
        lambda tmp, _c: _refusal(
            lambda: load_policy(write_policy(tmp, _changed(_set("toggles", {"fast\n": True}))))
        ),
        "[bad_toggle_id]",
    ),
    (
        "condition-field",
        lambda _t, _c: _refusal(lambda: parse_condition({"field": "verdict\n", "op": "is_null"})),
        "[bad_field_name]",
    ),
    (
        "condition-toggle",
        lambda _t, _c: _refusal(lambda: parse_condition({"toggle": "fast\n"})),
        "[bad_toggle_id]",
    ),
    (
        "equality-value",
        lambda _t, _c: _refusal(
            lambda: parse_condition({"field": "verdict", "op": "==", "value": "complete\n"})
        ),
        "[bad_value]",
    ),
    (
        "membership-value",
        lambda _t, _c: _refusal(
            lambda: parse_condition({"field": "verdict", "op": "in", "values": ["complete\n"]})
        ),
        "[bad_value]",
    ),
    (
        "threshold-id",
        lambda _t, _c: _refusal(lambda: parse_condition({"field": "score", "op": ">", "threshold": "a.b\n"})),
        "[bad_threshold_ref]",
    ),
    (
        "registry-toggle-id",
        lambda _t, _c: _refusal(lambda: Toggle.model_validate({**_entry(), "id": "fast\n"}, strict=False)),
        "snake_case token",
    ),
    (
        "registry-toggle-node",
        lambda _t, _c: _refusal(
            lambda: Toggle.model_validate({**_entry(), "nodes": ["extract\n"]}, strict=False)
        ),
        "node name",
    ),
    (
        "toggle-owner",
        lambda _t, _c: _refusal(lambda: Toggle.model_validate({**_entry(), "owner": "ABC\n"}, strict=False)),
        "initials",
    ),
    (
        "toggle-test-id",
        lambda _t, _c: _refusal(
            lambda: Toggle.model_validate({**_entry(), "test": "a.py::test_a\n"}, strict=False)
        ),
        "pytest id",
    ),
    (
        "caps-adr",
        lambda _t, _c: _refusal(
            lambda: ToggleRegistry.model_validate(
                {**registry().model_dump(by_alias=True), "caps_adr": "ADR-0001\n"}, strict=False
            )
        ),
        "ADR-NNNN",
    ),
    ("cli-policy-name", lambda _t, capsys: _cli_refusal("legacy\n", capsys), "takes a policy name"),
]


def _changed(mutation: Mutation) -> dict[str, Any]:
    data = runnable_policy()
    mutation(data)
    return data


def _entry() -> dict[str, Any]:
    entry: dict[str, Any] = toggle("fast").model_dump(mode="json")
    return entry


@pytest.mark.parametrize(
    ("probe", "refusal"), [(p, r) for _, p, r in _TRAILING_NEWLINE], ids=[i for i, _, _ in _TRAILING_NEWLINE]
)
def test_a_trailing_newline_never_passes_a_name_or_token_check(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    probe: Callable[[Path, pytest.CaptureFixture[str]], str],
    refusal: str,
) -> None:
    """Regression (E2 review): ``re.match`` with ``$`` let ``"x\\n"`` through every name, id and
    token check; each now uses ``fullmatch``."""
    assert refusal in probe(tmp_path, capsys)


#: Provider and model-family names a policy or a prompt may never carry (R5, G9).
PROVIDER_AND_MODEL_NAMES = (
    "openrouter",
    "openai",
    "anthropic",
    "gpt-",
    "claude",
    "gemini",
    "llama",
    "mistral",
    "deepseek",
    "qwen",
    "grok",
    "x-ai",
    "cohere",
    "azure",
    "bedrock",
    "gemma",
    "phi-",
    "o3-",
)


def provider_names_under(root: Path) -> dict[str, list[str]]:
    """Every file under ``config/policies/`` and ``config/prompts/`` of ``root`` that names a
    provider or a model, with the names it carries. Every file is read as text (prompts are
    ``.txt``, ``.md`` and ``.yaml``), so no suffix is skipped."""
    found: dict[str, list[str]] = {}
    for folder in ("policies", "prompts"):
        for path in sorted((root / "config" / folder).rglob("*")):
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8").lower()
            names = [name for name in PROVIDER_AND_MODEL_NAMES if name in text]
            if names:
                found[path.relative_to(root).as_posix()] = names
    return found


def test_no_committed_policy_or_prompt_names_a_provider_or_a_model() -> None:
    """R5 name scan over every file in config/policies/ and config/prompts/ (engine plan, R5 row)."""
    assert provider_names_under(WORKSPACE_ROOT) == {}


@pytest.mark.parametrize("suffix", [".txt", ".md", ".yaml"])
def test_the_name_scan_finds_a_planted_name_in_any_prompt_or_policy_file(tmp_path: Path, suffix: str) -> None:
    """Positive control: a copy of both folders is clean until one file names a model."""
    for folder in ("policies", "prompts"):
        shutil.copytree(WORKSPACE_ROOT / "config" / folder, tmp_path / "config" / folder)
    assert provider_names_under(tmp_path) == {}
    planted = next(p for p in sorted((tmp_path / "config" / "prompts").rglob(f"*{suffix}")) if p.is_file())
    planted.write_text(planted.read_text(encoding="utf-8") + "\nAsk Claude.\n", encoding="utf-8")
    assert provider_names_under(tmp_path) == {planted.relative_to(tmp_path).as_posix(): ["claude"]}


# --- the committed policies ---------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(p.stem for p in POLICIES.glob("*.yaml") if p.stem != "toggles"))
def test_every_committed_policy_compiles_against_the_workspace(name: str) -> None:
    compiled = compile_policy(
        load_policy(POLICIES / f"{name}.yaml"), CompileContext.from_workspace(WORKSPACE_ROOT)
    )
    assert len(compiled.policy_hash) == 64


def test_the_public_surface_has_no_rule_registration_function() -> None:
    """G4: routing is data; there is no counterpart of the old add_route_rule."""
    words = ("register", "add_rule", "add_route", "route_rule", "patch", "hook")
    assert mailroom_engine.__all__, "E2 exports the compiler"
    assert [name for name in mailroom_engine.__all__ if any(w in name.lower() for w in words)] == []
    assert all(hasattr(mailroom_engine, name) for name in mailroom_engine.__all__)


# --- properties: random valid policies compile and hash stably; random invalid ones refused ------

_ORDERED = ("<", "<=", ">", ">=")
_THRESHOLDS = ("fitted.route.archive_cutoff", "policy.retry.extract", "policy.governor.calls")
_TOKENS = st.sampled_from(["complete", "partial", "transient", "merger", "auto"])


def _leaf(field: str) -> st.SearchStrategy[dict[str, Any]]:
    kind = HANDOFF_FIELDS[field]
    options: list[st.SearchStrategy[dict[str, Any]]] = []
    if kind in (FieldKind.NUMBER, FieldKind.COUNT):
        options.append(
            st.builds(
                lambda op, t: {"field": field, "op": op, "threshold": t},
                st.sampled_from(_ORDERED),
                st.sampled_from(_THRESHOLDS),
            )
        )
    if kind in (FieldKind.NUMBER, FieldKind.TOKEN):
        options.append(
            st.sampled_from([{"field": field, "op": "is_null"}, {"field": field, "op": "not_null"}])
        )
    if kind is FieldKind.TOKEN:
        options.append(
            st.builds(
                lambda op, v: {"field": field, "op": op, "value": v}, st.sampled_from(["==", "!="]), _TOKENS
            )
        )
        options.append(
            st.builds(
                lambda op, vs: {"field": field, "op": op, "values": vs},
                st.sampled_from(["in", "not_in"]),
                st.lists(_TOKENS, min_size=1, max_size=3, unique=True),
            )
        )
    if kind is FieldKind.FLAG:
        options.append(
            st.builds(
                lambda op, v: {"field": field, "op": op, "value": v},
                st.sampled_from(["==", "!="]),
                st.booleans(),
            )
        )
    return st.one_of(options)


CONDITIONS: st.SearchStrategy[dict[str, Any]] = st.recursive(
    st.sampled_from(sorted(HANDOFF_FIELDS)).flatmap(_leaf),
    lambda children: st.one_of(
        st.builds(lambda xs: {"all": xs}, st.lists(children, min_size=1, max_size=3)),
        st.builds(lambda xs: {"any": xs}, st.lists(children, min_size=1, max_size=3)),
        st.builds(lambda x: {"not": x}, children),
    ),
    max_leaves=6,
)


@st.composite
def valid_policies(draw: st.DrawFn) -> dict[str, Any]:
    """A random runnable policy: a chain of nodes (so every node is reachable) with random extra
    destinations, random conditions and causes on every route into the review node."""
    size = draw(st.integers(min_value=1, max_value=7))
    nodes = [f"n{i}" for i in range(size)]
    review = draw(st.sampled_from([None, *nodes]))
    causes = ["sorter_low_confidence", "judge_partial", "arbiter_escalated"]

    def route_to(targets: list[str]) -> dict[str, Any]:
        default, *ruled = targets
        rules = []
        for target in ruled:
            rule: dict[str, Any] = {"when": draw(CONDITIONS), "to": target}
            if target == review:
                rule["cause"] = draw(st.sampled_from(causes))
            rules.append(rule)
        route: dict[str, Any] = {"to": targets, "rules": rules, "default": {"to": default}}
        if default == review:
            route["default"]["cause"] = draw(st.sampled_from(causes))
        return route

    routes: dict[str, Any] = {}
    edges: dict[str, str] = {}
    for index, node in enumerate(nodes):
        nxt = nodes[index + 1] if index + 1 < size else "END"
        if draw(st.booleans()):
            edges[node] = nxt
        else:
            extra = draw(st.lists(st.sampled_from([*nodes, "END"]), max_size=3, unique=True))
            routes[node] = route_to([nxt, *[t for t in extra if t != nxt]])
    return {
        "schema": "mailroom.policy/v1",
        "name": "random",
        "lineage": draw(st.sampled_from(["legacy", "core-v1"])),
        "status": "runnable",
        "description": "a random policy",
        **({"review_node": review} if review else {}),
        "nodes": nodes,
        "entry": route_to(["n0"]),
        "routes": routes,
        "edges": edges,
        "budgets": draw(
            st.dictionaries(
                st.sampled_from(["document.rounds", "document.calls", "n0.retries"]),
                st.sampled_from(_THRESHOLDS),
                max_size=2,
            )
        ),
    }


def _shuffled(value: Any, rng: random.Random) -> Any:
    if isinstance(value, dict):
        items = list(value.items())
        rng.shuffle(items)
        return {key: _shuffled(item, rng) for key, item in items}
    if isinstance(value, list):
        return [_shuffled(item, rng) for item in value]
    return value


_SETTINGS = settings(
    max_examples=60, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)


@_SETTINGS
@given(data=valid_policies(), seed=st.integers(min_value=0, max_value=2**16))
def test_random_valid_policies_compile_and_hash_stably(
    tmp_path: Path, data: dict[str, Any], seed: int
) -> None:
    """Same hash on reload, under any key order and in YAML or JSON; a changed rule order or text
    changes it."""
    yaml_path = write_policy(tmp_path, data)
    first = compile_policy(load_policy(yaml_path), context())
    again = compile_policy(load_policy(yaml_path), context())
    assert first.policy_hash == again.policy_hash
    shuffled = _shuffled(data, random.Random(seed))
    (tmp_path / "random.json").write_text(json.dumps(shuffled), encoding="utf-8")
    assert compile_policy(load_policy(tmp_path / "random.json"), context()).policy_hash == first.policy_hash
    assert set(first.topology()["nodes"]) == set(data["nodes"])
    changed = json.loads(json.dumps(data))
    changed["description"] = "another description"
    assert (
        compile_policy(load_policy(write_policy(tmp_path, changed)), context()).policy_hash
        != first.policy_hash
    )
    reordered = json.loads(json.dumps(data))  # an unmodified copy: only the rule order differs
    for route in reordered["routes"].values():
        if route["rules"] != route["rules"][::-1]:
            route["rules"].reverse()
            assert compile_policy(load_policy(write_policy(tmp_path, reordered)), context()).policy_hash != (
                first.policy_hash
            )
            break


def _invalid(kind: str, data: dict[str, Any]) -> set[tuple[str, str]]:
    """Apply one generic mutation to a valid random policy and return the problems it must cause."""
    nodes = data["nodes"]
    if kind == "orphan_node":
        nodes.append("orphan")
        index = len(nodes) - 1
        return {(f"nodes.{index}", "no_outgoing"), (f"nodes.{index}", "unreachable_node")}
    if kind == "entry_unknown_threshold":
        data["entry"]["rules"].append(
            {
                "when": {"field": "score", "op": ">", "threshold": "policy.nope"},
                "to": "n0",
                "cause": "judge_partial",
            }
        )
        return {(f"entry.rules.{len(data['entry']['rules']) - 1}.when.threshold", "unknown_threshold")}
    if kind == "entry_bad_operator":
        data["entry"]["rules"].append(
            {
                "when": {"field": "refused", "op": "<", "threshold": _THRESHOLDS[0]},
                "to": "n0",
                "cause": "judge_partial",
            }
        )
        return {(f"entry.rules.{len(data['entry']['rules']) - 1}.when", "bad_operator")}
    if kind == "entry_unknown_cause":
        data["entry"]["default"]["cause"] = "no_such_cause"
        return {("entry.default.cause", "unknown_cause")}
    if kind == "entry_undeclared_target":
        data["entry"]["default"]["to"] = "END"
        return {("entry.default.to", "undeclared_target"), ("entry.to.0", "unused_target")}
    data["toggles"] = {"ghost": True}
    return {("toggles.ghost", "unknown_toggle"), ("toggles.ghost", "unused_toggle")}


@_SETTINGS
@given(
    data=valid_policies(),
    kind=st.sampled_from(
        [
            "orphan_node",
            "entry_unknown_threshold",
            "entry_bad_operator",
            "entry_unknown_cause",
            "entry_undeclared_target",
            "unknown_toggle",
        ]
    ),
)
def test_random_invalid_policies_are_refused_with_the_exact_problems(
    tmp_path: Path, data: dict[str, Any], kind: str
) -> None:
    expected = _invalid(kind, data)
    assert _problems(tmp_path, data) == expected
