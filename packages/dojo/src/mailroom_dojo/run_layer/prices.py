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

Format (unknown keys, keys that are not UTF-8 strings, blank model ids and whole numbers above
2**53 are refused, naming the path)::

    schema: mailroom.token-prices/v1
    version: 1                # bumped on every change
    currency: USD             # the metric table's cost unit; no other is accepted
    per_tokens: 1000000
    models:
      <model id as recorded>:
        tiers:
          - {from_tokens_in: 0, input: 0.5, output: 1.5, cached_input: 0.05}
          - {from_tokens_in: 200000, input: 1.0, output: 3.0}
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

__all__ = [
    "PRICE_REASONS",
    "PRICE_SHEET_SCHEMA",
    "PriceSheet",
    "PriceTier",
    "load_price_sheet",
    "parse_price_sheet",
]

PRICE_SHEET_SCHEMA = "mailroom.token-prices/v1"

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


@dataclass(frozen=True)
class PriceTier:
    """One tier's rates (per ``per_tokens`` tokens), applying from ``from_tokens_in`` prompt tokens."""

    from_tokens_in: int
    input: float
    output: float
    cached_input: float | None


@dataclass(frozen=True)
class PriceSheet:
    """A validated price sheet; ``content_hash`` is the hash of its canonical JSON form."""

    version: int
    currency: str
    per_tokens: int
    models: Mapping[str, tuple[PriceTier, ...]]
    content_hash: str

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
        """``(price, None)`` for one call, or ``(None, reason)`` when it cannot be priced."""
        if tokens_in is None or tokens_out is None:
            return None, "not_reported_by_backend"
        if model is None or model not in self.models:
            return None, "no_price_for_model"
        cached = tokens_cached or 0
        if cached > tokens_in:
            return None, "cached_above_input"
        tier = self.tier(model, tokens_in)
        cached_rate = tier.input if tier.cached_input is None else tier.cached_input
        try:
            total = (tokens_in - cached) * tier.input + cached * cached_rate + tokens_out * tier.output
            price = total / self.per_tokens
        except OverflowError:  # a token count too large to become a float
            return None, "price_out_of_range"
        if not math.isfinite(price):
            return None, "price_out_of_range"
        return price, None

    def provenance(self) -> dict[str, Any]:
        """What a card records about the sheet it priced with."""
        return {"schema": PRICE_SHEET_SCHEMA, "version": self.version, "content_hash": self.content_hash}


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


def _text_keys(mapping: dict[Any, Any], path: str) -> None:
    """Refuse a key that is not a string, or a string that does not encode as UTF-8 (a lone surrogate)."""
    for key in mapping:
        if not isinstance(key, str):
            raise _fail(path, f"every key must be a string, got {key!r}")
        try:
            key.encode("utf-8")
        except UnicodeEncodeError:
            raise _fail(path, f"key {key!r} does not encode as UTF-8") from None


#: The largest whole number a sheet may hold (``version``, ``per_tokens``, ``from_tokens_in``):
#: every one up to it is exact as a float, and none is too long to hash.
_COUNT_MAX = 2**53


def _count(value: Any, path: str, *, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= _COUNT_MAX:
        shown = repr(value) if not isinstance(value, int) or value.bit_length() < 64 else "a larger number"
        raise _fail(path, f"must be a whole number from {minimum} to 2**53, got {shown}")
    return value


def _tiers(model: str, spec: Any) -> tuple[PriceTier, ...]:
    path = f"models.{model}"
    if not isinstance(spec, dict) or set(spec) != {"tiers"}:
        raise _fail(path, "must hold exactly one key, tiers")
    raw = spec["tiers"]
    if not isinstance(raw, list) or not raw:
        raise _fail(f"{path}.tiers", "must be a non-empty list")
    tiers: list[PriceTier] = []
    for index, item in enumerate(raw):
        where = f"{path}.tiers[{index}]"
        if not isinstance(item, dict):
            raise _fail(where, "must be a mapping")
        _text_keys(item, where)
        unknown = sorted(set(item) - _TIER_KEYS)
        missing = sorted({"from_tokens_in", "input", "output"} - set(item))
        if unknown or missing:
            raise _fail(where, f"unknown keys {unknown}, missing keys {missing}")
        cached = item.get("cached_input")
        tier = PriceTier(
            from_tokens_in=_count(item["from_tokens_in"], f"{where}.from_tokens_in", minimum=0),
            input=_rate(item["input"], f"{where}.input"),
            output=_rate(item["output"], f"{where}.output"),
            cached_input=None if cached is None else _rate(cached, f"{where}.cached_input"),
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
    _text_keys(raw, "<root>")
    unknown = sorted(set(raw) - _SHEET_KEYS)
    missing = sorted(_SHEET_KEYS - set(raw))
    if unknown or missing:
        raise _fail("<root>", f"unknown keys {unknown}, missing keys {missing}")
    if raw["schema"] != PRICE_SHEET_SCHEMA:
        raise _fail("schema", f"must be {PRICE_SHEET_SCHEMA!r}, got {raw['schema']!r}")
    if raw["currency"] != "USD":
        # The metric table's cost rows are in USD; another currency would need its own rows.
        raise _fail("currency", f"must be 'USD' (the metric table's cost unit), got {raw['currency']!r}")
    models = raw["models"]
    if not isinstance(models, dict):
        raise _fail("models", "must be a mapping of model id to tiers")
    _text_keys(models, "models")
    if any(not model.strip() for model in models):
        # The run layer reads a blank recorded model as no model, so a blank id could price nothing.
        raise _fail("models", "a model id must not be blank")
    return PriceSheet(
        version=_count(raw["version"], "version", minimum=1),
        currency=raw["currency"],
        per_tokens=_count(raw["per_tokens"], "per_tokens", minimum=1),
        models=MappingProxyType({model: _tiers(model, models[model]) for model in sorted(models)}),
        content_hash=hash_obj(raw),
    )


def load_price_sheet(path: str | Path) -> PriceSheet:
    """Read and validate the price sheet at ``path`` (strict YAML)."""
    return parse_price_sheet(load_yaml(path))
