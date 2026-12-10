"""Compile a policy into the graph's topology, and route a handoff through it (ADR-0013, G4).

:func:`load_policy` reads and validates one file (:mod:`mailroom_engine.policy.schema`);
:func:`compile_policy` checks every cross-reference against a :class:`CompileContext` and
returns a :class:`CompiledPolicy`, which has no edge the file does not name. :func:`decide`
is the one router: every conditional edge of every policy is decided by it, from the
compiled rules, so there is no Python router per node and no way to register a rule at run
time.

The compiler collects every problem before it refuses, each a :class:`Problem` with a stable
``rule`` token and the dotted path ``at`` in the file, so a test can name the exact refusal.
Its checks:

====================== ===========================================================================
``bad_node_name``      a node is not a snake_case token
``duplicate_node``     a node is listed twice
``unknown_node``       a route, an edge or ``review_node`` names a node the policy lacks
``two_outgoing``       a node has both a route and a plain edge
``no_outgoing``        a node has neither
``unknown_target``     a destination is neither a node nor ``END`` (the entry route may not go to END)
``self_loop``          a plain edge goes back to its own source (a route may loop, by its rules)
``duplicate_target``   a route lists a destination twice
``undeclared_target``  a rule or default goes somewhere its route's ``to`` does not list
``unreachable_node``   no path from the entry route reaches the node
``skeleton_has_rules`` a skeleton carries rules or a default (a skeleton is topology only)
``missing_default``    a runnable policy's route has no default
``unused_target``      a runnable policy's route declares a destination no rule or default reaches
``missing_cause``      a rule or default into ``review_node`` names no review cause (HF-036)
``unknown_cause``      a cause is not in the ``review_causes`` dictionary
``oracle_cause``       a cause whose family may not route production documents (it reads labels)
``bad_condition``      a condition outside the closed language (a policy built or copied in Python)
``unknown_field``      a condition reads a field the handoff catalog lacks
``bad_operator``       an operator the field's kind does not accept
``bad_value``          an equality value whose type does not match the field's kind
``unknown_threshold``  a threshold or budget names an id the threshold registry lacks
``reproduced_outside_legacy`` a ``reproduced.*`` id read by a policy whose lineage is not legacy
``bad_budget``         a budget slot other than ``<node>.retries`` or ``document.<rounds|calls|spend_usd>``,
                       a ``<node>.retries`` slot whose node the policy lacks included
``unknown_toggle``     a toggle the registry does not declare
``promoted_toggle``    a toggle the registry marks promoted (G6: its key is deleted on promotion)
``undeclared_toggle``  a condition reads a toggle the policy's ``toggles:`` does not set
``unused_toggle``      the policy sets a toggle no condition reads
``toggle_node``        a toggle is read on a node its registry entry does not name (G7 counts nodes)
``name_mismatch``      the policy's ``name`` differs from its file's stem
====================== ===========================================================================

The hash (:attr:`CompiledPolicy.policy_hash`) is :func:`mailroom_common.config.config_hash` of
the validated policy: independent of key order, comments, layout and YAML or JSON. The run
will store it beside the threshold registry's and the fitted file's hashes (ADR-0013), with the
run header writer, a later engine step.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any

from mailroom_common.config import config_hash, load_config
from mailroom_common.errors import ConfigError
from mailroom_common.thresholds import Registry, load_registry
from mailroom_dictionaries import DictionarySet, shipped_dictionaries
from mailroom_engine.policy.conditions import (
    HANDOFF_FIELDS,
    OPERATORS,
    Compare,
    FieldKind,
    IsNull,
    Matches,
    Member,
    ThresholdResolver,
    ToggleOn,
    check_fields,
    condition_to_data,
    evaluate,
    parse_condition,
    walk,
)
from mailroom_engine.policy.conditions import fields_read as condition_fields
from mailroom_engine.policy.schema import END, NODE_NAME, START, Policy, Route, RouteDefault, RouteRule
from mailroom_engine.policy.toggles import ToggleRegistry, load_toggles

__all__ = [
    "BUDGET_SLOTS",
    "ROUNDS_BUDGET",
    "CompileContext",
    "CompiledPolicy",
    "CompiledRoute",
    "PolicyError",
    "Problem",
    "RouteDecision",
    "compile_policy",
    "decide",
    "load_policy",
]

#: The budget slot that caps node runs per document (the runner's loop governor).
ROUNDS_BUDGET = "document.rounds"
#: Per-document budget slots (HF-018's loop governor); a node's own is ``<node>.retries`` (HF-012).
BUDGET_SLOTS = frozenset({ROUNDS_BUDGET, "document.calls", "document.spend_usd"})
_REPRODUCED = "reproduced."
_LEGACY_LINEAGE = "legacy"


@dataclass(frozen=True, order=True)
class Problem:
    """One reason a policy is refused: the dotted path in the file, a stable token, a message."""

    at: str
    rule: str
    message: str

    def __str__(self) -> str:
        return f"[{self.rule}] at {self.at}: {self.message}"


class PolicyError(ConfigError):
    """The policy does not compile. ``problems`` holds every reason, sorted by path."""

    code = "policy_error"

    def __init__(self, problems: Iterable[Problem], *, source: str) -> None:
        self.problems: tuple[Problem, ...] = tuple(sorted(set(problems)))
        super().__init__(
            "policy does not compile:\n  - " + "\n  - ".join(str(problem) for problem in self.problems),
            source=source,
            problems=len(self.problems),
        )


@dataclass(frozen=True)
class CompileContext:
    """What a policy is checked against: threshold ids, toggles and review causes.

    ``causes`` maps each review cause to whether a production policy may park on it (its
    family's ``production_route``, ``review_cause_families``). It is copied into a read-only
    view at construction, so a context cannot gain a cause after it is built.
    """

    threshold_ids: frozenset[str]
    toggles: ToggleRegistry
    causes: Mapping[str, bool]

    def __post_init__(self) -> None:
        object.__setattr__(self, "causes", MappingProxyType(dict(self.causes)))

    @classmethod
    def build(
        cls, registry: Registry, toggles: ToggleRegistry, dictionaries: DictionarySet | None = None
    ) -> CompileContext:
        members = dictionaries if dictionaries is not None else shipped_dictionaries()
        review_causes = members["review_causes"]
        families = members["review_cause_families"]
        causes: dict[str, bool] = {}
        for key in review_causes:
            entry = review_causes.get(key)
            if entry is None:  # pragma: no cover - iteration lists entries only
                continue
            family = families.get(str(entry.attributes["family"]))
            causes[key] = bool(family is not None and family.attributes["production_route"])
        ids = frozenset(registry.owner_entries()) | frozenset(registry.fitted_ids())
        return cls(threshold_ids=ids, toggles=toggles, causes=causes)

    @classmethod
    def from_workspace(cls, root: str | Path) -> CompileContext:
        """The context of a workspace checkout: its threshold registry and toggle registry."""
        root = Path(root)
        return cls.build(
            load_registry(root / "config" / "thresholds.yaml"),
            load_toggles(root / "config" / "policies" / "toggles.yaml"),
        )


@dataclass(frozen=True)
class CompiledRoute:
    """One conditional edge of a compiled policy. ``source`` is ``START`` for the entry route."""

    source: str
    targets: tuple[str, ...]
    rules: tuple[RouteRule, ...]
    default: RouteDefault | None


@dataclass(frozen=True)
class RouteDecision:
    """Where :func:`decide` sent a handoff: the target, the cause and the rule (None: default)."""

    target: str
    cause: str | None
    rule: int | None


@dataclass(frozen=True)
class CompiledPolicy:
    """A policy that compiled: its identity, its nodes and every edge, and nothing else.

    Its mappings (``routes``, ``edges``, ``budgets``, ``toggles``) are read-only views, made at
    construction (a :func:`dataclasses.replace` copy included), so a compiled policy cannot gain a
    route or a rule after the compiler checked it (G4); the :class:`Policy` it keeps holds
    read-only views too. For the
    same reason it is not picklable: a worker in another process compiles the policy file again
    (cheap, and it re-runs every check) rather than receiving a pickled one.
    """

    name: str
    lineage: str
    status: str
    policy_hash: str
    nodes: tuple[str, ...]
    entry: CompiledRoute
    routes: Mapping[str, CompiledRoute]
    edges: Mapping[str, str]
    budgets: Mapping[str, str]
    toggles: Mapping[str, bool]
    review_node: str | None = None
    policy: Policy | None = field(default=None, compare=False, repr=False)
    #: Every handoff field a rule of any route reads; :func:`decide` checks each is present.
    fields_read: frozenset[str] = field(init=False, compare=False, repr=False)

    def __post_init__(self) -> None:
        for name in ("routes", "edges", "budgets", "toggles"):  # also for a dataclasses.replace copy
            object.__setattr__(self, name, MappingProxyType(dict(getattr(self, name))))
        rules = [*self.entry.rules, *(rule for route in self.routes.values() for rule in route.rules)]
        read = frozenset(name for rule in rules for name in condition_fields(rule.when))
        object.__setattr__(self, "fields_read", read)

    @property
    def runnable(self) -> bool:
        return self.status == "runnable"

    def topology(self) -> dict[str, Any]:
        """The graph's shape: each conditional source's sorted destinations and each plain edge.

        ``START`` keys the entry route. This is what the ``legacy`` skeleton is compared on with
        the vendored ``ROUTE_SPECS`` and ``PLAIN_EDGES`` capture.
        """
        routes = {START: sorted(self.entry.targets)}
        routes.update({source: sorted(route.targets) for source, route in self.routes.items()})
        return {
            "nodes": sorted(self.nodes),
            "routes": dict(sorted(routes.items())),
            "edges": dict(sorted(self.edges.items())),
        }


def load_policy(path: str | Path) -> Policy:
    """Read and validate one policy file; its ``name`` must equal the file's stem."""
    path = Path(path)
    policy = load_config(path, Policy)
    if policy.name != path.stem:
        raise PolicyError(
            [
                Problem(
                    "name",
                    "name_mismatch",
                    f"name {policy.name!r} differs from the file's stem {path.stem!r}",
                )
            ],
            source=str(path),
        )
    return policy


class _Checker:
    def __init__(self, policy: Policy, context: CompileContext) -> None:
        self.policy = policy
        self.context = context
        self.problems: list[Problem] = []
        self.nodes = set(policy.nodes)
        self.toggles_read: dict[str, set[str]] = {}

    def add(self, at: str, rule: str, message: str) -> None:
        self.problems.append(Problem(at, rule, message))

    def run(self) -> None:
        policy = self.policy
        seen: set[str] = set()
        for index, node in enumerate(policy.nodes):
            if not NODE_NAME.fullmatch(node):
                self.add(f"nodes.{index}", "bad_node_name", f"node {node[:40]!r} is not a snake_case token")
            if node in seen:
                self.add(f"nodes.{index}", "duplicate_node", f"node {node!r} is listed twice")
            seen.add(node)
        if policy.review_node is not None and policy.review_node not in self.nodes:
            self.add("review_node", "unknown_node", f"review_node {policy.review_node!r} is not a node")
        self.route("entry", START, policy.entry)
        for source, route in policy.routes.items():
            at = f"routes.{source}"
            if source not in self.nodes:
                self.add(at, "unknown_node", f"route from {source!r}, which is not a node")
            if source in policy.edges:
                self.add(at, "two_outgoing", f"{source!r} has a route and a plain edge")
            self.route(at, source, route)
        for source, target in policy.edges.items():
            at = f"edges.{source}"
            if source not in self.nodes:
                self.add(at, "unknown_node", f"plain edge from {source!r}, which is not a node")
            if target not in self.nodes and target != END:
                self.add(at, "unknown_target", f"plain edge to {target!r}, which is not a node or END")
            if target == source:
                self.add(at, "self_loop", f"plain edge from {source!r} to itself: it would never end")
        for index, node in enumerate(policy.nodes):
            if node not in policy.routes and node not in policy.edges:
                self.add(f"nodes.{index}", "no_outgoing", f"node {node!r} has no route and no plain edge")
        self.reachability()
        self.budgets()
        self.toggles()

    def route(self, at: str, source: str, route: Route) -> None:
        policy = self.policy
        declared = set(route.to)
        for index, target in enumerate(route.to):
            if route.to.index(target) != index:
                self.add(f"{at}.to.{index}", "duplicate_target", f"destination {target!r} is listed twice")
            allowed = target in self.nodes or (target == END and source != START)
            if not allowed:
                self.add(f"{at}.to.{index}", "unknown_target", f"destination {target!r} is not a node or END")
        if policy.status == "skeleton":
            if route.rules or route.default is not None:
                self.add(at, "skeleton_has_rules", "a skeleton policy declares destinations only")
            return
        if route.default is None:
            self.add(at, "missing_default", "a runnable route needs a default")
        reached: set[str] = set()
        for index, rule in enumerate(route.rules):
            rule_at = f"{at}.rules.{index}"
            self.target(rule_at, rule.to, rule.cause, declared)
            reached.add(rule.to)
            try:  # a policy copied with a swapped condition skipped the schema's checks
                parse_condition(condition_to_data(rule.when))
            except (ValueError, TypeError, AttributeError) as error:
                self.add(f"{rule_at}.when", "bad_condition", str(error)[:200])
                continue
            for where, leaf in walk(rule.when):
                self.condition(f"{rule_at}.when{('.' + where) if where else ''}", source, leaf)
        if route.default is not None:
            self.target(f"{at}.default", route.default.to, route.default.cause, declared)
            reached.add(route.default.to)
        for index, target in enumerate(route.to):
            if target not in reached and route.to.index(target) == index:
                self.add(f"{at}.to.{index}", "unused_target", f"no rule or default goes to {target!r}")

    def target(self, at: str, target: str, cause: str | None, declared: set[str]) -> None:
        if target not in declared:
            self.add(f"{at}.to", "undeclared_target", f"{target!r} is not in the route's 'to'")
        if target == self.policy.review_node and cause is None:
            self.add(at, "missing_cause", f"a route into {target!r} names its review cause (HF-036)")
        if cause is not None:
            if cause not in self.context.causes:
                self.add(f"{at}.cause", "unknown_cause", f"cause {cause[:60]!r} is not a review cause")
            elif not self.context.causes[cause]:
                self.add(
                    f"{at}.cause",
                    "oracle_cause",
                    f"cause {cause!r} reads labels; a policy may not route on it",
                )

    def condition(self, at: str, source: str, leaf: Any) -> None:
        if isinstance(leaf, ToggleOn):
            self.toggles_read.setdefault(leaf.toggle, set()).add(source)
            if leaf.toggle not in self.policy.toggles:
                self.add(
                    at, "undeclared_toggle", f"toggle {leaf.toggle!r} is read but not set under 'toggles'"
                )
            entry = self.context.toggles.by_id().get(leaf.toggle)
            if entry is not None and source not in entry.nodes:
                self.add(at, "toggle_node", f"toggle {leaf.toggle!r} does not name node {source!r}")
            return
        assert isinstance(leaf, (Compare, Matches, Member, IsNull))
        kind = HANDOFF_FIELDS.get(leaf.field)
        if kind is None:
            self.add(at, "unknown_field", f"field {leaf.field!r} is not a handoff field")
            return
        if kind not in OPERATORS[leaf.op]:
            self.add(at, "bad_operator", f"operator {leaf.op!r} does not apply to a {kind.value} field")
            return
        if isinstance(leaf, Matches):
            wants_bool = kind is FieldKind.FLAG
            if isinstance(leaf.value, bool) != wants_bool:
                expected = "true or false" if wants_bool else "a string token"
                self.add(at, "bad_value", f"a {kind.value} field compares with {expected}")
        if isinstance(leaf, Compare):
            self.threshold(f"{at}.threshold", leaf.threshold)

    def threshold(self, at: str, threshold_id: str) -> None:
        if threshold_id.startswith(_REPRODUCED) and self.policy.lineage != _LEGACY_LINEAGE:
            self.add(
                at,
                "reproduced_outside_legacy",
                f"{threshold_id!r} is a reproduced legacy value; only the legacy lineage reads one",
            )
        elif threshold_id not in self.context.threshold_ids:
            self.add(at, "unknown_threshold", f"{threshold_id!r} is not in the threshold registry")

    def budgets(self) -> None:
        for slot, threshold_id in self.policy.budgets.items():
            at = f"budgets.{slot}"
            node, _, kind = slot.partition(".")
            if slot not in BUDGET_SLOTS and not (kind == "retries" and node in self.nodes):
                self.add(
                    at,
                    "bad_budget",
                    "a budget slot is <node>.retries or document.rounds, document.calls, document.spend_usd",
                )
            self.threshold(at, threshold_id)

    def toggles(self) -> None:
        registry = self.context.toggles.by_id()
        for toggle_id in self.policy.toggles:
            at = f"toggles.{toggle_id}"
            entry = registry.get(toggle_id)
            if entry is None:
                self.add(at, "unknown_toggle", f"toggle {toggle_id!r} is not in config/policies/toggles.yaml")
            elif entry.state == "promoted":
                self.add(at, "promoted_toggle", f"toggle {toggle_id!r} is promoted: delete its key (G6)")
            if toggle_id not in self.toggles_read:
                self.add(at, "unused_toggle", f"toggle {toggle_id!r} is set but no rule reads it")

    def reachability(self) -> None:
        policy = self.policy
        reached: set[str] = set()
        frontier = [target for target in policy.entry.to if target in self.nodes]
        while frontier:
            node = frontier.pop()
            if node in reached:
                continue
            reached.add(node)
            if node in policy.routes:
                frontier.extend(policy.routes[node].to)
            elif node in policy.edges:
                frontier.append(policy.edges[node])
        for index, node in enumerate(policy.nodes):
            if node not in reached:
                self.add(
                    f"nodes.{index}", "unreachable_node", f"no path from the entry route reaches {node!r}"
                )


def _compiled_route(source: str, route: Route) -> CompiledRoute:
    return CompiledRoute(
        source=source, targets=tuple(route.to), rules=tuple(route.rules), default=route.default
    )


def compile_policy(policy: Policy, context: CompileContext, *, source: str = "<policy>") -> CompiledPolicy:
    """Check ``policy`` against ``context`` and compile it, or raise :class:`PolicyError`."""
    checker = _Checker(policy, context)
    checker.run()
    if checker.problems:
        raise PolicyError(checker.problems, source=source)
    return CompiledPolicy(
        name=policy.name,
        lineage=policy.lineage,
        status=policy.status,
        policy_hash=config_hash(policy),
        nodes=tuple(policy.nodes),
        entry=_compiled_route(START, policy.entry),
        routes={
            source_node: _compiled_route(source_node, route) for source_node, route in policy.routes.items()
        },
        edges=policy.edges,
        budgets=policy.budgets,
        toggles=policy.toggles,
        review_node=policy.review_node,
        policy=policy,
    )


def decide(
    compiled: CompiledPolicy, source: str, fields: Mapping[str, Any], thresholds: ThresholdResolver
) -> RouteDecision:
    """Route a handoff leaving ``source`` (``START`` for the entry route): the policy's one router.

    The first rule whose condition holds wins; otherwise the default. A plain edge needs no
    decision and is refused here, as is any route of a skeleton policy (it has no rules). Every
    field any rule of the policy reads is checked before the first rule runs, so a handoff that
    lacks one, or holds a value that does not fit its kind, is an
    :class:`~mailroom_engine.policy.conditions.EvaluationError` even when this route's rules
    would not read it.
    """
    if not compiled.runnable:
        raise ConfigError("a skeleton policy has no rules to route by", policy=compiled.name)
    route = compiled.entry if source == START else compiled.routes.get(source)
    if route is None:
        raise ConfigError("no conditional route leaves this node", policy=compiled.name, node=source)
    check_fields(fields, compiled.fields_read)
    for index, rule in enumerate(route.rules):
        if evaluate(rule.when, fields, thresholds, compiled.toggles):
            return RouteDecision(target=rule.to, cause=rule.cause, rule=index)
    default = route.default
    if default is None:  # pragma: no cover - the compiler refuses a runnable route without one
        raise ConfigError("a route has no default", policy=compiled.name, node=source)
    return RouteDecision(target=default.to, cause=default.cause, rule=None)
