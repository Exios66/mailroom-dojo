"""Backend profiles: each launch path's provider, models and deployment defaults, from configuration.

Issue #49 (D5). A backend profile (``config/backends/<name>.yaml``) names a launch path's provider,
base URL, the *name* of its key variable, its models and price sheet. Nothing in the run layer
reads a profile yet; the price sheet script reads its named models, and the launcher will read the
rest (project 6; no launcher package exists yet), so a loaded :class:`BackendProfile` keeps every
field. ``config/backends/default.yaml`` names the default backend (``openrouter``) for the launcher.
``endpoints`` and ``role_models`` are the deployment defaults the launcher will read: each role
names its model and endpoint (a Decisions API role is billed on input tokens only), and ``default``
and ``judge`` must agree with ``default_model`` and ``judge_model``. They are launcher defaults that
a run spec overrides; the Dojo never reads them. The Dojo never falls back to the default backend
either: a run is scored by the backend label its header records.

Format (unknown keys, and any value :func:`~.prices.unreadable` names, are refused with a
``ConfigError`` naming the path)::

    schema: mailroom.backend-profile/v1
    name: openrouter               # the run header's backend label; the file is <name>.yaml
    description: ...
    provider: openrouter
    base_url: https://...          # or null
    base_url_env: OPENROUTER_BASE_URL   # a variable name, or null
    api_key_env: OPENROUTER_API_KEY     # a variable name, or null; never a key
    default_model: ...             # or null
    judge_model: ...               # or null
    api_models: [...]              # the models a run may call, never empty; it must hold
                                   # default_model, judge_model and every role_models model
                                   # that is set; null: no closed list (any model the price
                                   # sheet prices, or with no sheet, any model the run spec names)
    sandbox_considered: [...]      # optional, informational only: models the sandbox evaluated
    endpoints:                     # optional: the API paths a run calls, and how each is billed
                                   # (decisions must bill input_only: prices.ENDPOINT_BILLING)
      chat: {path: /api/v1/chat/completions, billing: input_output}
      decisions: {path: /api/alpha/decisions, billing: input_only}
    role_models:                   # optional: the model each role runs by default, and where from
      decision_reviewer: {model: ..., endpoint: decisions, source: ..., candidates: [...]}
    price_sheet: config/prices/token-prices.v2.yaml   # or null
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any

from mailroom_common.errors import ConfigError
from mailroom_common.hashing import hash_obj
from mailroom_common.yamlio import load_yaml

from .prices import BILLINGS, ENDPOINT_BILLING, ENDPOINTS, unreadable

__all__ = [
    "BACKEND_DEFAULT_SCHEMA",
    "BACKEND_PROFILE_SCHEMA",
    "BackendEndpoint",
    "BackendProfile",
    "BackendProfiles",
    "RoleModel",
    "load_backend_profiles",
    "parse_backend_profile",
]

BACKEND_PROFILE_SCHEMA = "mailroom.backend-profile/v1"
BACKEND_DEFAULT_SCHEMA = "mailroom.backend-default/v1"
_KEYS = frozenset(
    {
        "schema",
        "name",
        "description",
        "provider",
        "base_url",
        "base_url_env",
        "api_key_env",
        "default_model",
        "judge_model",
        "api_models",
        "price_sheet",
    }
)
_OPTIONAL_KEYS = frozenset({"sandbox_considered", "endpoints", "role_models"})
_ENDPOINT_KEYS = frozenset({"path", "billing"})
_ROLE_KEYS = frozenset({"model", "endpoint", "source"})
_ROLE_OPTIONAL_KEYS = frozenset({"candidates", "questions"})
_ENV_NAME = re.compile(r"[A-Z][A-Z0-9_]*")


def _fail(path: str, message: str) -> ConfigError:
    return ConfigError(f"backend profile {path}: {message}", path=path)


@dataclass(frozen=True)
class BackendEndpoint:
    """One API path a backend serves and how its calls are billed (:data:`~.prices.BILLINGS`)."""

    path: str
    billing: str


@dataclass(frozen=True)
class RoleModel:
    """The model a role runs by default, through which endpoint, and where that default comes from."""

    model: str
    endpoint: str
    source: str
    candidates: tuple[str, ...] = ()
    questions: str | None = None


@dataclass(frozen=True)
class BackendProfile:
    """One backend's profile (see the module doc)."""

    name: str
    provider: str
    default_model: str | None
    #: None: no closed list: any model the backend's price sheet prices (OpenRouter) or, with no
    #: price sheet, any model the run spec names (Compose); else the closed, non-empty list.
    api_models: tuple[str, ...] | None
    content_hash: str
    #: Informational only: the models the sandbox evaluated on this backend; never a limit.
    sandbox_considered: tuple[str, ...] = ()
    #: The API paths a run calls, by endpoint (:data:`~.prices.ENDPOINTS`); empty when not stated.
    endpoints: Mapping[str, BackendEndpoint] = field(default_factory=lambda: MappingProxyType({}))
    #: The default model of each role; empty when not stated.
    role_models: Mapping[str, RoleModel] = field(default_factory=lambda: MappingProxyType({}))
    #: The *name* of the environment variable holding the key (never a key), or None.
    api_key_env: str | None = None
    base_url: str | None = None
    #: The name of the environment variable that may override ``base_url``, or None.
    base_url_env: str | None = None
    judge_model: str | None = None
    #: The repository path of the price sheet this backend is priced with, or None (not per token).
    price_sheet: str | None = None


def _text(raw: Mapping[str, Any], key: str, where: str, *, nullable: bool) -> str | None:
    value = raw[key]
    if value is None and nullable:
        return None
    if not isinstance(value, str) or not value.strip():
        raise _fail(f"{where}.{key}", f"must be a non-empty string{' or null' if nullable else ''}")
    return value


def _names(value: Any, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
        raise _fail(where, "must be a list of non-empty strings")
    if len(set(value)) != len(value):
        raise _fail(where, "names an entry twice")
    return tuple(value)


def _api_models(value: Any, where: str) -> tuple[str, ...] | None:
    """None (no closed list), or a closed list that names at least one model."""
    if value is None:
        return None
    names = _names(value, where)
    if not names:
        raise _fail(where, "an empty list allows no model; use null for no closed list")
    return names


def parse_backend_profile(raw: Any, *, where: str = "<profile>") -> BackendProfile:
    """Validate one parsed profile (see the module doc); ``ConfigError`` names the bad path."""
    if not isinstance(raw, dict):
        raise _fail(where, "must be a mapping")
    problem = unreadable(raw)
    if problem is not None:
        raise _fail(f"{where}.{problem[0]}" if problem[0] else where, problem[1])
    unknown = sorted(set(raw) - _KEYS - _OPTIONAL_KEYS)
    missing = sorted(_KEYS - set(raw))
    if unknown or missing:
        raise _fail(where, f"unknown keys {unknown}, missing keys {missing}")
    if raw["schema"] != BACKEND_PROFILE_SCHEMA:
        raise _fail(f"{where}.schema", f"must be {BACKEND_PROFILE_SCHEMA!r}, got {raw['schema']!r}")
    texts: dict[str, str | None] = {}
    for key in ("base_url_env", "api_key_env"):
        value = texts[key] = _text(raw, key, where, nullable=True)
        if value is not None and not _ENV_NAME.fullmatch(value):
            raise _fail(
                f"{where}.{key}", "must name an environment variable (A-Z, 0-9, _), never hold a value"
            )
    for key in ("description", "base_url", "judge_model", "price_sheet"):
        texts[key] = _text(raw, key, where, nullable=key != "description")
    name = _text(raw, "name", where, nullable=False)
    provider = _text(raw, "provider", where, nullable=False)
    assert name is not None and provider is not None  # not nullable
    endpoints = _endpoints(raw.get("endpoints", {}), f"{where}.endpoints")
    role_models = _role_models(raw.get("role_models", {}), endpoints, f"{where}.role_models")
    for role, key in (("default", "default_model"), ("judge", "judge_model")):
        if role in role_models and role_models[role].model != raw[key]:
            raise _fail(f"{where}.role_models.{role}.model", f"must equal {key} {raw[key]!r}")
    default_model = _text(raw, "default_model", where, nullable=True)
    api_models = _api_models(raw["api_models"], f"{where}.api_models")
    if api_models is not None:  # a closed list must allow the profile's own models
        named = [(f"{where}.default_model", default_model), (f"{where}.judge_model", texts["judge_model"])]
        named += [(f"{where}.role_models.{role}.model", spec.model) for role, spec in role_models.items()]
        for at, model in named:
            if model is not None and model not in api_models:
                raise _fail(at, f"{model!r} is not in api_models {list(api_models)}")
    return BackendProfile(
        endpoints=MappingProxyType(endpoints),
        role_models=MappingProxyType(role_models),
        name=name,
        provider=provider,
        default_model=default_model,
        api_models=api_models,
        sandbox_considered=_names(raw.get("sandbox_considered", []), f"{where}.sandbox_considered"),
        content_hash=hash_obj(raw),
        api_key_env=texts["api_key_env"],
        base_url=texts["base_url"],
        base_url_env=texts["base_url_env"],
        judge_model=texts["judge_model"],
        price_sheet=texts["price_sheet"],
    )


def _exact(value: Any, keys: frozenset[str], optional: frozenset[str], where: str) -> dict[str, Any]:
    if not isinstance(value, dict) or not keys <= set(value) <= keys | optional:
        raise _fail(where, f"must hold {sorted(keys)}, optionally {sorted(optional)}")
    return value


def _endpoints(value: Any, where: str) -> dict[str, BackendEndpoint]:
    if not isinstance(value, dict) or not set(value) <= set(ENDPOINTS):
        raise _fail(where, f"must be a mapping keyed by {list(ENDPOINTS)}")
    found = {}
    for name, spec in value.items():
        spec = _exact(spec, _ENDPOINT_KEYS, frozenset(), f"{where}.{name}")
        path = _text(spec, "path", f"{where}.{name}", nullable=False)
        if spec["billing"] not in BILLINGS:
            raise _fail(
                f"{where}.{name}.billing", f"must be one of {list(BILLINGS)}, got {spec['billing']!r}"
            )
        fixed = ENDPOINT_BILLING.get(name)
        if fixed is not None and spec["billing"] != fixed:
            raise _fail(
                f"{where}.{name}.billing", f"the {name} endpoint bills {fixed}, got {spec['billing']!r}"
            )
        assert path is not None  # not nullable
        found[name] = BackendEndpoint(path=path, billing=spec["billing"])
    return found


def _role_models(value: Any, endpoints: Mapping[str, BackendEndpoint], where: str) -> dict[str, RoleModel]:
    if not isinstance(value, dict) or not all(isinstance(role, str) and role for role in value):
        raise _fail(where, "must be a mapping keyed by role")
    found = {}
    for role, spec in value.items():
        at = f"{where}.{role}"
        spec = _exact(spec, _ROLE_KEYS, _ROLE_OPTIONAL_KEYS, at)
        if not isinstance(spec["endpoint"], str) or spec["endpoint"] not in endpoints:
            raise _fail(f"{at}.endpoint", f"must name one of this profile's endpoints {sorted(endpoints)}")
        model, source = _text(spec, "model", at, nullable=False), _text(spec, "source", at, nullable=False)
        assert model is not None and source is not None  # not nullable
        found[role] = RoleModel(
            model=model,
            endpoint=spec["endpoint"],
            source=source,
            candidates=_names(spec.get("candidates", []), f"{at}.candidates"),
            questions=_text(spec, "questions", at, nullable=False) if "questions" in spec else None,
        )
    return found


@dataclass(frozen=True)
class BackendProfiles:
    """Every profile of a backends folder, by name, and the default the launcher uses."""

    profiles: Mapping[str, BackendProfile]
    default: str

    def get(self, label: str) -> BackendProfile | None:
        """The profile for a run header's backend label; None when no profile has that name."""
        return self.profiles.get(label)

    def provenance(self) -> dict[str, str]:
        """Each profile's content hash, by name, for a card's provenance."""
        return {name: self.profiles[name].content_hash for name in sorted(self.profiles)}


def load_backend_profiles(folder: str | Path) -> BackendProfiles:
    """Read ``default.yaml`` and every other ``*.yaml`` profile in ``folder``.

    A profile's ``name`` must equal its file name, and ``default.yaml`` must name a profile that
    exists; ``ConfigError`` otherwise.
    """
    root = Path(folder)
    pointer = load_yaml(root / "default.yaml")
    if not isinstance(pointer, dict):
        raise _fail("default.yaml", "must hold exactly schema and default")
    problem = unreadable(pointer)
    if problem is not None:
        raise _fail(f"default.yaml.{problem[0]}" if problem[0] else "default.yaml", problem[1])
    if set(pointer) != {"schema", "default"}:
        raise _fail("default.yaml", "must hold exactly schema and default")
    if pointer["schema"] != BACKEND_DEFAULT_SCHEMA:
        raise _fail("default.yaml.schema", f"must be {BACKEND_DEFAULT_SCHEMA!r}")
    default = pointer["default"]
    if not isinstance(default, str) or not default.strip():
        raise _fail("default.yaml.default", f"must be a profile name, got {type(default).__name__}")
    profiles: dict[str, BackendProfile] = {}
    for path in sorted(root.glob("*.yaml")):
        if path.name == "default.yaml":
            continue
        profile = parse_backend_profile(load_yaml(path), where=path.name)
        if profile.name != path.stem:
            raise _fail(f"{path.name}.name", f"must equal the file name {path.stem!r}, got {profile.name!r}")
        profiles[profile.name] = profile
    if default not in profiles:
        raise _fail("default.yaml.default", f"names no profile here: {default!r}")
    return BackendProfiles(profiles=MappingProxyType(profiles), default=default)
