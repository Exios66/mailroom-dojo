"""The policy file's schema, ``mailroom.policy/v1`` (ADR-0013: the policy file is the graph).

A policy under ``config/policies/<name>.yaml`` names the graph's nodes, its entry route, each
node's outgoing edge (a conditional route or one plain edge), the budgets that apply and the
toggles it switches. Its shape, abridged (the lists are cut short, so this sketch shows the keys
and would not compile as written; ``config/policies/legacy.yaml`` and the engine's test kit hold
whole policies)::

    schema: mailroom.policy/v1
    name: legacy                    # equals the file's stem
    lineage: legacy                 # the policy family; only `legacy` may read `reproduced.*` ids
    status: skeleton                # skeleton: topology only, not runnable; runnable: rules too
    description: one or more lines
    review_node: human_review       # optional: every route into it names a review cause
    nodes: [intake, classify, ...]
    entry:                          # the route a document enters by
      to: [intake, extract, compile_report]
    routes:                         # conditional edges, one per source node
      classify:
        to: [classify, retry_classify, extract, human_review]   # the declared destinations
        rules:                      # ordered; the first rule whose `when` holds wins
          - when: {field: confidence, op: ">=", threshold: fitted.route.archive_cutoff}
            to: extract
        default: {to: human_review, cause: sorter_low_confidence}
    edges:                          # plain edges, one per source node
      intake: classify
      archive: END                  # END ends the document's path
    budgets:                        # budget slot -> registry id
      extract.retries: policy.retry.extract
    toggles:                        # declared toggle id -> on or off (config/policies/toggles.yaml)
      some_toggle: false

What this module refuses, while the file loads (through :func:`mailroom_common.config.load_config`,
so every refusal is a :class:`~mailroom_common.errors.ConfigError` naming the file):

- any key the schema does not name, at any depth (G9);
- a key that names a provider, a model or a backend, with its own message (R5, G9);
- any numeric literal anywhere in the file (G11: a policy names registry ids, never values);
- a condition outside the closed language (:mod:`mailroom_engine.policy.conditions`).

Cross-references (nodes, targets, causes, threshold ids, toggles) are the compiler's checks.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from types import MappingProxyType
from typing import Annotated, Any, Literal

from pydantic import (
    Field,
    PlainSerializer,
    PlainValidator,
    SerializerFunctionWrapHandler,
    field_serializer,
    field_validator,
    model_validator,
)

from mailroom_common.config import ConfigModel
from mailroom_engine.policy.conditions import Condition, condition_to_data, parse_condition

__all__ = [
    "END",
    "FORBIDDEN_KEYS",
    "NODE_NAME",
    "POLICY_SCHEMA",
    "START",
    "Policy",
    "Route",
    "RouteDefault",
    "RouteRule",
]

POLICY_SCHEMA = "mailroom.policy/v1"

#: The target that ends a document's path, and the name of the entry route's source.
END = "END"
START = "START"

#: Keys that would bind a policy to a provider or a model (R5, G9). They are refused anywhere in
#: a policy with a message of their own, before the generic unknown-key refusal.
FORBIDDEN_KEYS = frozenset(
    {"model", "models", "model_id", "provider", "providers", "backend", "backends", "agent_models"}
)

#: A node name: a lower-case snake_case token starting with a letter. The compiler checks a
#: policy's nodes with it (``bad_node_name``) and the toggle registry each toggle's ``nodes``
#: (where ``START`` also names the entry route).
NODE_NAME = re.compile(r"[a-z][a-z0-9_]*")

_NAME = re.compile(r"[a-z0-9][a-z0-9-]*")
_TOKEN = re.compile(r"[a-z0-9_]+")


def _parse_when(value: Any) -> Condition:
    return parse_condition(value)


When = Annotated[
    Condition,
    PlainValidator(_parse_when),
    PlainSerializer(condition_to_data, return_type=dict),
]


def _dotted(path: tuple[str | int, ...]) -> str:
    return ".".join(str(part) for part in path) or "<root>"


def _guard_raw(data: Any, path: tuple[str | int, ...] = ()) -> None:
    """Refuse provider and model keys (R5) and numeric literals (G11) anywhere in the raw file."""
    if isinstance(data, Mapping):
        for key, value in data.items():
            if isinstance(key, str) and key.lower() in FORBIDDEN_KEYS:
                raise ValueError(
                    f"[provider_or_model] at {_dotted((*path, key))}: a policy names no provider, model or "
                    "backend; the agent-to-model map lives in the run spec and client profile (R5, G9)"
                )
            _guard_raw(value, (*path, key))
    elif isinstance(data, (list, tuple)):
        for index, value in enumerate(data):
            _guard_raw(value, (*path, index))
    elif isinstance(data, (int, float)) and not isinstance(data, bool):
        raise ValueError(
            f"[numeric_literal] at {_dotted(path)}: a policy holds no numbers; name a registry id "
            "from config/thresholds.yaml instead (G11)"
        )


def _tupled(data: Any) -> Any:
    if isinstance(data, Mapping):
        return {key: _tupled(value) for key, value in data.items()}
    if isinstance(data, (list, tuple)):
        return tuple(_tupled(value) for value in data)
    return data


class RouteRule(ConfigModel):
    """One ordered rule of a conditional route: when ``when`` holds, go to ``to``."""

    when: When
    to: str
    cause: str | None = None


class RouteDefault(ConfigModel):
    """Where a route goes when no rule matches."""

    to: str
    cause: str | None = None


class Route(ConfigModel):
    """A conditional edge: its declared destinations, its ordered rules and its default."""

    to: tuple[str, ...] = Field(min_length=1)
    rules: tuple[RouteRule, ...] = ()
    default: RouteDefault | None = None


class Policy(ConfigModel):
    """One policy file, validated (see the module docstring)."""

    schema_: Literal["mailroom.policy/v1"] = Field(alias="schema")
    name: str
    lineage: str
    status: Literal["skeleton", "runnable"]
    description: str = Field(min_length=1)
    review_node: str | None = None
    nodes: tuple[str, ...] = Field(min_length=1)
    entry: Route
    routes: Mapping[str, Route] = Field(default_factory=dict, validate_default=True)
    edges: Mapping[str, str] = Field(default_factory=dict, validate_default=True)
    budgets: Mapping[str, str] = Field(default_factory=dict, validate_default=True)
    toggles: Mapping[str, bool] = Field(default_factory=dict, validate_default=True)

    @model_validator(mode="before")
    @classmethod
    def _guards(cls, data: Any) -> Any:
        _guard_raw(data)
        # After a "before" validator pydantic validates the result in strict Python mode, where a
        # list is not a tuple; the file's lists become tuples here.
        return _tupled(data)

    @field_validator("name", "lineage")
    @classmethod
    def _name_token(cls, value: str) -> str:
        if not _NAME.fullmatch(value):
            raise ValueError("[bad_name] a policy name or lineage is lower-case letters, digits and '-'")
        return value

    @field_validator("toggles")
    @classmethod
    def _toggle_ids(cls, value: Mapping[str, bool]) -> Mapping[str, bool]:
        for key in value:
            if not _TOKEN.fullmatch(key):
                raise ValueError(f"[bad_toggle_id] toggle id {key[:40]!r} is not a snake_case token")
        return value

    @field_validator("routes", "edges", "budgets", "toggles")
    @classmethod
    def _read_only(cls, value: Mapping[str, Any]) -> Mapping[str, Any]:
        # A frozen model still holds mutable dicts; a read-only view keeps a validated policy
        # from gaining a route, an edge, a budget or a toggle afterwards.
        return MappingProxyType(dict(value))

    @field_serializer("routes", "edges", "budgets", "toggles", mode="wrap")
    def _plain(self, value: Mapping[str, Any], handler: SerializerFunctionWrapHandler) -> Any:
        return handler(dict(value))  # pydantic serializes a dict, not a read-only view
