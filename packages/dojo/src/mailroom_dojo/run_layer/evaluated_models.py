"""The evaluated-model roster: every model the sandbox evaluated or configured, and its price status.

Issue #49 (D5). ``config/prices/evaluated-models.yaml`` lists each chat and Decisions API model
that ``local-mailroom-sandbox`` evaluated or configured (at the commit its ``source`` names), the
roles it played there and where it was named. Its ``status`` says how the newest price sheet covers
it: ``priced``, ``skipped`` (with the sheet's skip ``reason``) or ``not_in_catalog`` (OpenRouter no
longer lists it, or never did; ``last_known`` keeps its last known price, or null when none was
ever recorded). A model is never dropped from the roster: one that leaves the catalog is flagged.
:meth:`EvaluatedModels.uncovered` checks the roster against a sheet, and
``packages/dojo/scripts/build_price_sheet.py --all --check --roster`` reports the same against
saved catalogs.

Format (unknown keys, and any value :func:`~.prices.unreadable` names, are refused with a
``ConfigError`` naming the path)::

    schema: mailroom.evaluated-models/v1
    source: local-mailroom-sandbox at efb11c55dea4
    checked: '2026-12-07'
    models:
      openai/gpt-6-luna-decisions:
        endpoint: decisions                 # chat or decisions (prices.ENDPOINTS)
        roles: [decision_reviewer, ...]     # ROSTER_ROLES
        named_in: [config/decisions/LINEAGE.yaml, ...]   # at most 5 sandbox paths
        named_in_count: 12                  # every sandbox file that names it
        status: priced                      # ROSTER_STATUSES
      qwen/qwen-3-7b:
        ...
        status: not_in_catalog
        last_known: null                    # or {input, output, source, checked}, USD per 1M tokens
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

from mailroom_common.errors import ConfigError
from mailroom_common.hashing import hash_obj
from mailroom_common.yamlio import load_yaml

from .prices import ENDPOINTS, SKIP_REASONS, PriceSheet, is_iso_date, unreadable

__all__ = [
    "EVALUATED_MODELS_SCHEMA",
    "ROSTER_ROLES",
    "ROSTER_STATUSES",
    "EvaluatedModels",
    "LastKnownPrice",
    "RosterModel",
    "load_evaluated_models",
    "parse_evaluated_models",
]

EVALUATED_MODELS_SCHEMA = "mailroom.evaluated-models/v1"
ROSTER_STATUSES: tuple[str, ...] = ("priced", "skipped", "not_in_catalog")
#: The roles a model played in the sandbox: a production default, a route, or a candidate.
ROSTER_ROLES: tuple[str, ...] = (
    "default",
    "default_candidate",
    "judge",
    "api_model",
    "agent_route",
    "tier_route",
    "model_map",
    "run_model",
    "cost_model",
    "archive_floor",
    "sandbox_priced",
    "configured",
    "decision_reviewer",
    "decision_reviewer_candidate",
    "decision_candidate",
    "extraction_gate",
    "sorter_candidate",
    "specialist_candidate",
    "supervisor_candidate",
    "autoresearch_candidate",
)
_NAMED_IN_MAX = 5
_KEYS = frozenset({"schema", "source", "checked", "models"})
_MODEL_KEYS = frozenset({"endpoint", "roles", "named_in", "named_in_count", "status"})
_LAST_KNOWN_KEYS = frozenset({"input", "output", "source", "checked"})


def _fail(path: str, message: str) -> ConfigError:
    return ConfigError(f"evaluated-model roster {path}: {message}", path=path)


def _text(value: Any, path: str, *, date: bool = False) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _fail(path, f"must be a non-empty string, got {value!r}")
    if date and not is_iso_date(value):
        raise _fail(path, f"must be an ISO date (YYYY-MM-DD), got {value!r}")
    return value


@dataclass(frozen=True)
class LastKnownPrice:
    """A not-in-catalog model's last recorded price, USD per million tokens, and where it was."""

    input: float
    output: float
    source: str
    checked: str


@dataclass(frozen=True)
class RosterModel:
    """One roster entry (see the module doc)."""

    endpoint: str
    roles: tuple[str, ...]
    named_in: tuple[str, ...]
    named_in_count: int
    status: str
    reason: str | None = None
    last_known: LastKnownPrice | None = None


@dataclass(frozen=True)
class EvaluatedModels:
    """The validated roster; ``content_hash`` is the hash of its parsed form."""

    source: str
    checked: str
    models: Mapping[str, RosterModel]
    content_hash: str

    def uncovered(self, sheet: PriceSheet) -> list[str]:
        """Each roster model whose status ``sheet`` does not bear out (empty: every model covered).

        ``priced`` must be priced on the same endpoint, ``skipped`` skipped for the same reason, and
        ``not_in_catalog`` neither priced nor skipped.
        """
        skipped = dict(sheet.skipped)
        problems = []
        for model, entry in self.models.items():
            if entry.status == "priced":
                info = sheet.info.get(model)
                if model not in sheet.models:
                    problems.append(f"{model}: roster says priced, the sheet does not price it")
                elif info is not None and info.endpoint != entry.endpoint:
                    problems.append(f"{model}: roster endpoint {entry.endpoint}, sheet {info.endpoint}")
            elif entry.status == "skipped":
                if skipped.get(model) != entry.reason:
                    problems.append(
                        f"{model}: roster says skipped {entry.reason}, sheet {skipped.get(model)}"
                    )
            elif model in sheet.models or model in skipped:
                problems.append(f"{model}: roster says not_in_catalog, the sheet lists it")
        return problems


def _last_known(value: Any, path: str) -> LastKnownPrice | None:
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != _LAST_KNOWN_KEYS:
        raise _fail(path, f"must be null or hold exactly {sorted(_LAST_KNOWN_KEYS)}")
    rates = []
    for key in ("input", "output"):
        rate = value[key]
        if isinstance(rate, bool) or not isinstance(rate, (int, float)):
            raise _fail(f"{path}.{key}", f"must be a finite number >= 0, got {rate!r}")
        as_float = float(rate)  # never overflows: unreadable() refused whole numbers above 2**53
        if not math.isfinite(as_float) or as_float < 0:
            raise _fail(f"{path}.{key}", f"must be a finite number >= 0, got {rate!r}")
        rates.append(as_float)
    return LastKnownPrice(
        input=rates[0],
        output=rates[1],
        source=_text(value["source"], f"{path}.source"),
        checked=_text(value["checked"], f"{path}.checked", date=True),
    )


def _model(spec: Any, path: str) -> RosterModel:
    if not isinstance(spec, dict):
        raise _fail(path, "must be a mapping")
    status = spec.get("status")
    if not isinstance(status, str):
        raise _fail(f"{path}.status", f"must be one of {list(ROSTER_STATUSES)}, got {status!r}")
    extra = {"skipped": {"reason"}, "not_in_catalog": {"last_known"}}.get(status, set())
    if set(spec) != _MODEL_KEYS | extra:
        raise _fail(path, f"must hold exactly {sorted(_MODEL_KEYS | extra)} for status {status!r}")
    if status not in ROSTER_STATUSES:
        raise _fail(f"{path}.status", f"must be one of {list(ROSTER_STATUSES)}, got {status!r}")
    if spec["endpoint"] not in ENDPOINTS:
        raise _fail(f"{path}.endpoint", f"must be one of {list(ENDPOINTS)}, got {spec['endpoint']!r}")
    roles, named_in = spec["roles"], spec["named_in"]
    if not isinstance(roles, list) or not roles or any(role not in ROSTER_ROLES for role in roles):
        raise _fail(f"{path}.roles", f"must be a non-empty list of {list(ROSTER_ROLES)}")
    if len(set(roles)) != len(roles):
        raise _fail(f"{path}.roles", "names a role twice")
    if not isinstance(named_in, list) or not 1 <= len(named_in) <= _NAMED_IN_MAX:
        raise _fail(f"{path}.named_in", f"must list 1 to {_NAMED_IN_MAX} paths")
    count = spec["named_in_count"]
    if isinstance(count, bool) or not isinstance(count, int) or count < len(named_in):
        raise _fail(f"{path}.named_in_count", "must be a whole number, at least the paths listed")
    if status == "skipped" and spec["reason"] not in SKIP_REASONS:
        raise _fail(f"{path}.reason", f"must be one of {list(SKIP_REASONS)}, got {spec['reason']!r}")
    return RosterModel(
        endpoint=spec["endpoint"],
        roles=tuple(roles),
        named_in=tuple(_text(item, f"{path}.named_in") for item in named_in),
        named_in_count=count,
        status=status,
        reason=spec.get("reason"),
        last_known=_last_known(spec.get("last_known"), f"{path}.last_known"),
    )


def parse_evaluated_models(raw: Any) -> EvaluatedModels:
    """Validate a parsed roster (see the module doc); ``ConfigError`` names the bad path."""
    if not isinstance(raw, dict):
        raise _fail("<root>", f"must hold exactly {sorted(_KEYS)}")
    problem = unreadable(raw)
    if problem is not None:
        raise _fail(problem[0] or "<root>", problem[1])
    if set(raw) != _KEYS:
        raise _fail("<root>", f"must hold exactly {sorted(_KEYS)}")
    if raw["schema"] != EVALUATED_MODELS_SCHEMA:
        raise _fail("schema", f"must be {EVALUATED_MODELS_SCHEMA!r}, got {raw['schema']!r}")
    models = raw["models"]
    if not isinstance(models, dict) or not models or not all(isinstance(key, str) for key in models):
        raise _fail("models", "must be a non-empty mapping keyed by model id")
    if any(not model.strip() for model in models):
        raise _fail("models", "a model id must not be blank")
    return EvaluatedModels(
        source=_text(raw["source"], "source"),
        checked=_text(raw["checked"], "checked", date=True),
        models=MappingProxyType(
            {model: _model(models[model], f"models.{model}") for model in sorted(models)}
        ),
        content_hash=hash_obj(raw),
    )


def load_evaluated_models(path: str | Path) -> EvaluatedModels:
    """Read and validate a roster file."""
    return parse_evaluated_models(load_yaml(Path(path)))
