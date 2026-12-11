"""The token price sheet: what a model call costs, read from configuration, never from code.

Issue #49 (D5). A price sheet (``config/prices/token-prices.v<N>.yaml``, format below) maps the
model id a ``model_call`` event records to its rates in ``currency`` per ``per_tokens`` tokens.
Each model has one or more **tiers**: a tier applies from ``from_tokens_in`` prompt tokens of
one call upward, so a provider whose rates change above a prompt-size threshold is two tiers.
The first tier starts at 0 and the thresholds strictly increase.

A call's price is ``((tokens_in - tokens_cached) * input + tokens_cached * cached_input +
tokens_out * output) / per_tokens`` on the tier its ``tokens_in`` falls in. ``tokens_cached``
is part of ``tokens_in`` (the cached share of the prompt); a backend that reports no cached
count has none subtracted; a tier with no ``cached_input`` rate prices cached tokens at
``input``. Every figure priced here is a ``token_price_estimate`` (``COST_BASES``): an
estimate, never compared with a billed or metered figure.

:meth:`PriceSheet.price` never returns 0 for a call it cannot price: it returns a reason
instead (:data:`PRICE_REASONS`), so the cost layer reports the cost missing, never zero; a price
too large for a float is ``price_out_of_range``, never inf.

Format (unknown keys, keys that are not strings, text that does not encode as UTF-8, blank model
ids, whole numbers above 2**53 and numbers that are not finite are refused with a ``ConfigError``
naming the path: :func:`unreadable`, which the backend profile and roster loaders share). Schema
``v2`` (:data:`PRICE_SHEET_SCHEMA_V2`) adds where the prices come from: ``source`` and ``checked``
(an ISO date) on the sheet and on each model; per model its ``endpoint`` (:data:`ENDPOINTS`),
``billing`` (:data:`BILLINGS`: an ``input_only`` model is priced on prompt tokens alone; a
``decisions`` model must be ``input_only``, :data:`ENDPOINT_BILLING`),
``canonical_slug`` (the dated snapshot), ``context_length`` and ``max_completion_tokens`` (each may
be null); an optional ``cache_write`` rate per tier, an optional ``not_applied`` list per model
(catalog prices that are not per token, such as web search or images), and an optional ``skipped``
mapping of catalog models it does not price, each with its reason (:data:`SKIP_REASONS`). The record
carries no cache-write token count, so ``cache_write`` is kept for the reader and the spend gate but
not applied: a cache write is priced as prompt input.
``v1`` sheets load unchanged::

    schema: mailroom.token-prices/v1
    version: 1                # bumped on every change
    currency: USD             # the metric table's cost unit; no other is accepted
    per_tokens: 1000000
    models:
      <model id as recorded>:
        tiers:
          - {from_tokens_in: 0, input: 0.5, output: 1.5, cached_input: 0.05}
          - {from_tokens_in: 200000, input: 1.0, output: 3.0}

    schema: mailroom.token-prices/v2
    version: 2
    currency: USD
    per_tokens: 1000000
    source: OpenRouter chat catalog (GET /api/v1/models); ...
    checked: "2026-12-07"
    models:
      <model id>:
        endpoint: decisions      # or chat
        billing: input_only      # or input_output
        canonical_slug: <model id>-20261006   # or null
        context_length: 1050000  # or null
        max_completion_tokens: null
        source: openrouter decisions catalog
        checked: "2026-12-07"
        tiers:
          - {from_tokens_in: 0, input: 0.5, output: 1.5, cached_input: 0.05, cache_write: 0.6}
"""

from __future__ import annotations

import datetime
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any

from mailroom_common.errors import ConfigError
from mailroom_common.hashing import hash_obj
from mailroom_common.yamlio import load_yaml

__all__ = [
    "BILLINGS",
    "ENDPOINT_BILLING",
    "ENDPOINTS",
    "PRICE_REASONS",
    "PRICE_SHEET_SCHEMA",
    "PRICE_SHEET_SCHEMA_V2",
    "SKIP_REASONS",
    "ModelInfo",
    "PriceSheet",
    "PriceTier",
    "is_iso_date",
    "load_price_sheet",
    "newest_price_sheet",
    "parse_price_sheet",
    "unreadable",
]

PRICE_SHEET_SCHEMA = "mailroom.token-prices/v1"
PRICE_SHEET_SCHEMA_V2 = "mailroom.token-prices/v2"
#: Why a v2 sheet lists a catalog model under ``skipped`` instead of pricing it: no per-token
#: price (``free``: prompt and completion both 0, no paid cache-read rate and no paid prompt-size
#: tier, a cache-write rate being kept but not applied; its cost is reported missing, never
#: zero), a per-request price and no token price (``per_request_price``), a price the router
#: sets per call (``variable_price``: a negative catalog price), rates that change with the time
#: of day (``time_of_day_pricing``: the sheet has no clock), or a price that is not a finite
#: number (``unreadable_price``).
SKIP_REASONS: tuple[str, ...] = (
    "free",
    "per_request_price",
    "variable_price",
    "time_of_day_pricing",
    "unreadable_price",
)
#: Which API a model is called through: OpenRouter's chat completions or its Decisions API.
ENDPOINTS: tuple[str, ...] = ("chat", "decisions")
#: What a call is billed on: prompt and completion tokens, or prompt tokens only (the Decisions
#: API bills no output).
BILLINGS: tuple[str, ...] = ("input_output", "input_only")
#: The billing an endpoint fixes, where it fixes one: the Decisions API bills prompt tokens only,
#: so a ``decisions`` model, or a backend's ``decisions`` endpoint, billed any other way is refused.
ENDPOINT_BILLING: Mapping[str, str] = MappingProxyType({"decisions": "input_only"})

#: Why a call has no price: a token count the backend did not report, a model the sheet does not
#: list (or no model recorded), a cached count above the prompt count (a broken report), or a
#: price too large for a float (a finite rate times a huge count, never reported as inf).
PRICE_REASONS: tuple[str, ...] = (
    "not_reported_by_backend",
    "no_price_for_model",
    "cached_above_input",
    "price_out_of_range",
)

_SHEET_KEYS = frozenset({"schema", "version", "currency", "per_tokens", "models"})
_TIER_KEYS = frozenset({"from_tokens_in", "input", "output", "cached_input"})
#: What v2 adds: where the prices come from, and the cache-write rate.
_V2_SHEET_KEYS = _SHEET_KEYS | {"source", "checked"}
_V2_MODEL_KEYS = frozenset(
    {
        "tiers",
        "source",
        "checked",
        "endpoint",
        "billing",
        "canonical_slug",
        "context_length",
        "max_completion_tokens",
    }
)
#: Optional in v2: per model, the catalog prices it does not apply; per sheet, the skipped models.
_V2_OPTIONAL_SHEET_KEYS = frozenset({"skipped"})
_V2_OPTIONAL_MODEL_KEYS = frozenset({"not_applied"})
_V2_TIER_KEYS = _TIER_KEYS | {"cache_write"}
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def is_iso_date(value: str) -> bool:
    """``YYYY-MM-DD`` naming a real day (``2026-13-45`` and ``2026-02-30`` are not)."""
    if not _ISO_DATE.fullmatch(value):
        return False
    try:
        datetime.date.fromisoformat(value)
    except ValueError:
        return False
    return True


@dataclass(frozen=True)
class PriceTier:
    """One tier's rates (per ``per_tokens`` tokens), applying from ``from_tokens_in`` prompt tokens."""

    from_tokens_in: int
    input: float
    output: float
    cached_input: float | None
    #: Kept, not applied: the record has no cache-write token count (v2 sheets only).
    cache_write: float | None = None


@dataclass(frozen=True)
class ModelInfo:
    """What a v2 sheet says about one priced model besides its rates."""

    endpoint: str
    billing: str
    canonical_slug: str | None
    context_length: int | None
    max_completion_tokens: int | None
    source: str
    checked: str
    #: Catalog prices that are not per token (web search, images, ...), kept for the reader and the
    #: spend gate, never applied to a call; empty when the sheet lists none.
    not_applied: tuple[str, ...] = ()


@dataclass(frozen=True)
class PriceSheet:
    """A validated price sheet; ``content_hash`` is the hash of its canonical JSON form."""

    version: int
    currency: str
    per_tokens: int
    models: Mapping[str, tuple[PriceTier, ...]]
    content_hash: str
    schema: str = PRICE_SHEET_SCHEMA
    #: v2: the sheet's source and check date (each model's are on its :attr:`info`).
    source: str | None = None
    checked: str | None = None
    #: v2: (model, reason) for each catalog model the sheet does not price (:data:`SKIP_REASONS`).
    skipped: tuple[tuple[str, str], ...] = ()
    #: v2: each priced model's endpoint, billing, snapshot slug, limits, source and check date.
    info: Mapping[str, ModelInfo] = field(default_factory=lambda: MappingProxyType({}))

    def billing(self, model: str) -> str:
        """How ``model`` is billed; a v1 sheet bills input and output."""
        found = self.info.get(model)
        return "input_output" if found is None else found.billing

    def tier(self, model: str, tokens_in: int) -> PriceTier:
        """The tier of ``model`` that ``tokens_in`` falls in (``KeyError`` for an unlisted model)."""
        chosen = self.models[model][0]
        for tier in self.models[model]:
            if tokens_in >= tier.from_tokens_in:
                chosen = tier
        return chosen

    def price(
        self, model: str | None, tokens_in: int | None, tokens_out: int | None, tokens_cached: int | None
    ) -> tuple[float | None, str | None]:
        """``(price, None)`` for one call, or ``(None, reason)`` when it cannot be priced.

        A model billed ``input_only`` (a Decisions API model) is priced on its prompt tokens alone:
        its output count is neither needed nor charged. An unreported count is named before an
        unlisted model (:data:`~.card.MISSING_REASON_PRIORITY`), as on v1 sheets.
        """
        input_only = model is not None and model in self.models and self.billing(model) == "input_only"
        if tokens_in is None or (tokens_out is None and not input_only):
            return None, "not_reported_by_backend"
        if model is None or model not in self.models:
            return None, "no_price_for_model"
        charged_out = tokens_out or 0  # an input_only model has an output rate of 0 on every tier
        cached = tokens_cached or 0
        if cached > tokens_in:
            return None, "cached_above_input"
        tier = self.tier(model, tokens_in)
        cached_rate = tier.input if tier.cached_input is None else tier.cached_input
        try:
            total = (tokens_in - cached) * tier.input + cached * cached_rate + charged_out * tier.output
            price = total / self.per_tokens
        except OverflowError:  # a token count too large to become a float
            return None, "price_out_of_range"
        if not math.isfinite(price):
            return None, "price_out_of_range"
        return price, None

    def provenance(self) -> dict[str, Any]:
        """What a card records about the sheet it priced with."""
        return {"schema": self.schema, "version": self.version, "content_hash": self.content_hash}


def _fail(path: str, message: str) -> ConfigError:
    return ConfigError(f"price sheet {path}: {message}", path=path)


def _rate(value: Any, path: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _fail(path, f"must be a finite number >= 0, got {value!r}")
    try:
        rate = float(value)
    except OverflowError:  # an integer too large for a float
        raise _fail(path, "must be a finite number >= 0, got an integer too large for a float") from None
    if not math.isfinite(rate) or rate < 0:
        raise _fail(path, f"must be a finite number >= 0, got {value!r}")
    return rate


#: The largest whole number a sheet may hold (``version``, ``per_tokens``, ``from_tokens_in``):
#: every one up to it is exact as a float, and none is too long to hash.
_COUNT_MAX = 2**53
#: The most values :func:`unreadable` walks, counting each value an alias reuses once per place.
#: A YAML alias bomb (a few hundred bytes, each list repeating an alias of the one before) parses
#: to a few objects but expands to billions of values, so a walk without a budget never ends. The
#: largest config the run-layer loaders read, ``config/prices/token-prices.v2.yaml``, held 7,751
#: values when this was set (2026-12-09); the cap leaves more than ten times that.
_WALK_MAX = 100_000


def _utf8(text: str) -> bool:
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:  # a lone surrogate
        return False
    return True


def unreadable(raw: Any) -> tuple[str, str] | None:
    """The first value in a parsed config file that no loader can read, as ``(path, problem)``.

    A mapping key that is not a string, a key or string that does not encode as UTF-8 (a lone
    surrogate), a whole number above 2**53 (too long to show or hash), a number that is not
    finite, a value that is not plain YAML (mapping, list, text, number, bool or null), or a
    mapping or list that holds itself (a YAML alias loop, which no walk would finish), or more
    than :data:`_WALK_MAX` values to walk, an alias counted once per place (a YAML alias bomb). The
    path is dotted from the root (``""``), with ``[i]`` for a list item. ``None`` when there is
    none. The price sheet, backend profile and roster loaders refuse it with a ``ConfigError``
    before anything compares, hashes or prints the value, so none escapes as a raw
    ``TypeError``, ``UnicodeEncodeError``, ``OverflowError`` or ``ValueError``.
    """
    # Each entry carries the ids of the mappings and lists it sits inside, so a value met again in
    # its own walk is a loop; one mapping an alias reuses in two places is walked twice, not refused.
    stack: list[tuple[Any, str, frozenset[int]]] = [(raw, "", frozenset())]
    walked = 0
    too_many = f"more than {_WALK_MAX} values to walk (a YAML alias bomb, or far too large a file)"
    while stack:
        value, path, inside = stack.pop()
        walked += 1
        if walked > _WALK_MAX:
            return path, too_many
        if isinstance(value, (dict, list)):
            # Counted before its items are queued, so one very wide node cannot fill the queue.
            if walked + len(stack) + len(value) > _WALK_MAX:
                return path, too_many
            if id(value) in inside:
                return path, "a mapping or list holds itself (a YAML alias loop)"
            inside = inside | {id(value)}
        if isinstance(value, dict):
            children = []
            for key, child in value.items():
                if not isinstance(key, str):
                    shown = (
                        "a number too long to show"
                        if isinstance(key, int) and abs(key) > _COUNT_MAX
                        else repr(key)
                    )
                    return path, f"every key must be a string, got {shown}"
                if not _utf8(key):
                    return path, f"key {key!r} does not encode as UTF-8"
                children.append((child, f"{path}.{key}" if path else key, inside))
            stack.extend(reversed(children))
        elif isinstance(value, list):
            stack.extend(reversed([(child, f"{path}[{index}]", inside) for index, child in enumerate(value)]))
        elif isinstance(value, str):
            if not _utf8(value):
                return path, "does not encode as UTF-8"
        elif isinstance(value, bool) or value is None:
            continue
        elif isinstance(value, int):
            if abs(value) > _COUNT_MAX:
                return path, "a whole number above 2**53 is refused"
        elif isinstance(value, float):
            if not math.isfinite(value):
                return path, f"must be a finite number, got {value!r}"
        else:
            return (
                path,
                f"must be plain YAML (mapping, list, text, number, bool or null), got {type(value).__name__}",
            )
    return None


def _count(value: Any, path: str, *, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= _COUNT_MAX:
        shown = repr(value) if not isinstance(value, int) or value.bit_length() < 64 else "a larger number"
        raise _fail(path, f"must be a whole number from {minimum} to 2**53, got {shown}")
    return value


def _text(value: Any, path: str, *, date: bool = False) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _fail(path, f"must be a non-empty string, got {value!r}")
    if date and not is_iso_date(value):
        raise _fail(path, f"must be an ISO date (YYYY-MM-DD), got {value!r}")
    return value


def _optional_count(value: Any, path: str) -> int | None:
    return None if value is None else _count(value, path, minimum=1)


def _info(model: str, spec: dict[str, Any], tiers: tuple[PriceTier, ...]) -> ModelInfo:
    """A v2 model's details; an ``input_only`` model must have an output rate of 0 on every tier."""
    path = f"models.{model}"
    if spec["endpoint"] not in ENDPOINTS:
        raise _fail(f"{path}.endpoint", f"must be one of {list(ENDPOINTS)}, got {spec['endpoint']!r}")
    if spec["billing"] not in BILLINGS:
        raise _fail(f"{path}.billing", f"must be one of {list(BILLINGS)}, got {spec['billing']!r}")
    fixed = ENDPOINT_BILLING.get(spec["endpoint"])
    if fixed is not None and spec["billing"] != fixed:
        raise _fail(
            f"{path}.billing", f"the {spec['endpoint']} endpoint bills {fixed}, got {spec['billing']!r}"
        )
    if spec["billing"] == "input_only" and any(tier.output != 0 for tier in tiers):
        raise _fail(f"{path}.billing", "input_only, but a tier charges output")
    slug = spec["canonical_slug"]
    return ModelInfo(
        endpoint=spec["endpoint"],
        billing=spec["billing"],
        canonical_slug=None if slug is None else _text(slug, f"{path}.canonical_slug"),
        context_length=_optional_count(spec["context_length"], f"{path}.context_length"),
        max_completion_tokens=_optional_count(spec["max_completion_tokens"], f"{path}.max_completion_tokens"),
        source=_text(spec["source"], f"{path}.source"),
        checked=_text(spec["checked"], f"{path}.checked", date=True),
        not_applied=tuple(spec.get("not_applied", [])),
    )


def _tiers(model: str, spec: Any, v2: bool = False) -> tuple[PriceTier, ...]:
    path = f"models.{model}"
    model_keys, tier_keys = (_V2_MODEL_KEYS, _V2_TIER_KEYS) if v2 else (frozenset({"tiers"}), _TIER_KEYS)
    optional = _V2_OPTIONAL_MODEL_KEYS if v2 else frozenset()
    if not isinstance(spec, dict) or not model_keys <= set(spec) <= model_keys | optional:
        raise _fail(path, f"must hold {sorted(model_keys)}, optionally {sorted(optional)}")
    not_applied = spec.get("not_applied", [])
    if not isinstance(not_applied, list) or not all(isinstance(item, str) and item for item in not_applied):
        raise _fail(f"{path}.not_applied", "must be a list of price names")
    raw = spec["tiers"]
    if not isinstance(raw, list) or not raw:
        raise _fail(f"{path}.tiers", "must be a non-empty list")
    tiers: list[PriceTier] = []
    for index, item in enumerate(raw):
        where = f"{path}.tiers[{index}]"
        if not isinstance(item, dict):
            raise _fail(where, "must be a mapping")
        unknown = sorted(set(item) - tier_keys)
        missing = sorted({"from_tokens_in", "input", "output"} - set(item))
        if unknown or missing:
            raise _fail(where, f"unknown keys {unknown}, missing keys {missing}")
        cached, write = item.get("cached_input"), item.get("cache_write")
        tier = PriceTier(
            from_tokens_in=_count(item["from_tokens_in"], f"{where}.from_tokens_in", minimum=0),
            input=_rate(item["input"], f"{where}.input"),
            output=_rate(item["output"], f"{where}.output"),
            cached_input=None if cached is None else _rate(cached, f"{where}.cached_input"),
            cache_write=None if write is None else _rate(write, f"{where}.cache_write"),
        )
        if index == 0 and tier.from_tokens_in != 0:
            raise _fail(where, "the first tier starts at from_tokens_in 0")
        if tiers and tier.from_tokens_in <= tiers[-1].from_tokens_in:
            raise _fail(where, "from_tokens_in must strictly increase from tier to tier")
        tiers.append(tier)
    return tuple(tiers)


def parse_price_sheet(raw: Any) -> PriceSheet:
    """Validate a parsed price sheet (see the module doc); ``ConfigError`` names the bad path."""
    if not isinstance(raw, dict):
        raise _fail("<root>", "must be a mapping")
    problem = unreadable(raw)
    if problem is not None:
        raise _fail(problem[0] or "<root>", problem[1])
    if raw.get("schema") not in (PRICE_SHEET_SCHEMA, PRICE_SHEET_SCHEMA_V2):
        raise _fail(
            "schema",
            f"must be {PRICE_SHEET_SCHEMA!r} or {PRICE_SHEET_SCHEMA_V2!r}, got {raw.get('schema')!r}",
        )
    v2 = raw["schema"] == PRICE_SHEET_SCHEMA_V2
    keys = _V2_SHEET_KEYS if v2 else _SHEET_KEYS
    unknown = sorted(set(raw) - keys - (_V2_OPTIONAL_SHEET_KEYS if v2 else frozenset()))
    missing = sorted(keys - set(raw))
    if unknown or missing:
        raise _fail("<root>", f"unknown keys {unknown}, missing keys {missing}")
    if raw["currency"] != "USD":
        # The metric table's cost rows are in USD; another currency would need its own rows.
        raise _fail("currency", f"must be 'USD' (the metric table's cost unit), got {raw['currency']!r}")
    models = raw["models"]
    if not isinstance(models, dict):
        raise _fail("models", "must be a mapping of model id to tiers")
    if any(not model.strip() for model in models):
        # The run layer reads a blank recorded model as no model, so a blank id could price nothing.
        raise _fail("models", "a model id must not be blank")
    tiers = MappingProxyType({model: _tiers(model, models[model], v2) for model in sorted(models)})
    info = {model: _info(model, models[model], tiers[model]) for model in sorted(models)} if v2 else {}
    skipped = raw.get("skipped", {})
    if not isinstance(skipped, dict):
        raise _fail("skipped", "must be a mapping of model id to reason")
    if any(not model.strip() for model in skipped):
        raise _fail("skipped", "a model id must not be blank")
    for model, reason in skipped.items():
        if reason not in SKIP_REASONS:
            raise _fail(f"skipped.{model}", f"must be one of {list(SKIP_REASONS)}, got {reason!r}")
        if model in models:
            raise _fail(f"skipped.{model}", "is also priced under models")
    return PriceSheet(
        version=_count(raw["version"], "version", minimum=1),
        currency=raw["currency"],
        per_tokens=_count(raw["per_tokens"], "per_tokens", minimum=1),
        models=tiers,
        content_hash=hash_obj(raw),
        schema=raw["schema"],
        source=_text(raw["source"], "source") if v2 else None,
        checked=_text(raw["checked"], "checked", date=True) if v2 else None,
        skipped=tuple(sorted(skipped.items())),
        info=MappingProxyType(info),
    )


def load_price_sheet(path: str | Path) -> PriceSheet:
    """Read and validate the price sheet at ``path`` (strict YAML)."""
    return parse_price_sheet(load_yaml(path))


_SHEET_NAME = re.compile(r"token-prices\.v(\d+)\.yaml")


def newest_price_sheet(folder: str | Path) -> tuple[int, Path | None]:
    """The highest ``token-prices.v<N>.yaml`` version in ``folder`` and its path (0 and None when
    there is none). The price sheet script writes the next version after it and ``--check`` compares
    against it; the committed-config tests read it and check the OpenRouter profile names it."""
    found = [
        (int(match.group(1)), path)
        for path in Path(folder).iterdir()
        if (match := _SHEET_NAME.fullmatch(path.name))
    ]
    return max(found) if found else (0, None)
