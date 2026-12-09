"""Write a new token price sheet from saved provider catalogs, or report drift against the newest.

Issue #49 (D5). Reads OpenRouter's two model catalogs, saved as JSON: the chat catalog
(``GET /api/v1/models``) and the Decisions API catalog (``GET /api/v1/models?output_modalities=
decisions``, models called through ``/api/alpha/decisions``). Each holds ``data[*].id``,
``canonical_slug``, ``context_length``, ``top_provider.max_completion_tokens`` and ``pricing`` with
USD *per token* as strings (``pricing.overrides[*].min_prompt_tokens`` for the rates above a
prompt-size threshold). It also reads a backend profile (``config/backends/<name>.yaml``) and,
optionally, the evaluated-model roster (``config/prices/evaluated-models.yaml``). It never fetches
anything: save the catalogs first, then point this script at the files. Catalogs are untrusted
data: run the script with ``python -I``; a model id or slug that is not ``provider/model`` in plain
characters (letters, digits and ``._-``, a ``:`` variant tag after the slash, an optional leading
``~``, no ``..``, at most 200 characters) is never written, nor is a side-price name that is not a
lowercase word.

**Which models.** With ``--all``, every model of both catalogs, plus the profile's named models
(``api_models`` when it is a list, and ``sandbox_considered``). Without it, the named models only.
Every named model must be priced, or nothing is written. Each model carries its ``endpoint``
(``chat`` or ``decisions``) and ``billing``: ``input_only`` for a Decisions model (the Decisions API
bills prompt tokens only), ``input_output`` for a chat model. A Decisions model the catalog lists
with a completion price contradicts that: the input is refused (exit 2), nothing is written.

**The rule for each catalog model** (one rule, :func:`classify`): it is priced when its prompt and
completion prices are finite numbers, neither negative, not both 0 unless a paid cache-read rate
or an override carries a non-zero applied rate (a free base tier with a paid cache-read rate or a
paid prompt-size tier is priced, every tier kept; a cache-write rate alone does not count, since
the sheet keeps it but never applies it), and its overrides are only prompt-size tiers. Otherwise
it goes under the sheet's ``skipped`` with its reason: ``free`` (prompt and completion both 0, no
paid cache-read rate or override with a non-zero applied rate and no other price: its cost is
reported missing, never zero), ``per_request_price`` (token prices 0, no paid
override, but a price per request or per feature, which the sheet cannot apply per token),
``variable_price`` (a negative price: the router prices each call),
``time_of_day_pricing`` (an override with ``utc_start``/``utc_end``: the sheet has no clock) or
``unreadable_price``. Catalog prices that are not per token (web search, images, audio, reasoning,
request) are listed under the model's ``not_applied``.

The sheet's ``source`` names each catalog with the SHA-256 of the saved file, so the sheet pins
the exact inputs it was written from (they are kept outside the repository).

Run (writes ``config/prices/token-prices.v<N+1>.yaml``; refuses to overwrite)::

    .venv/bin/python -I packages/dojo/scripts/build_price_sheet.py --all \\
        --catalog <chat catalog.json> --decisions-catalog <decisions catalog.json> \\
        --backend config/backends/openrouter.yaml --roster config/prices/evaluated-models.yaml \\
        --checked 2026-12-07

``--check`` (with the same arguments) writes nothing: it compares the newest sheet in
``--prices-dir`` with the catalogs and prints each drift: a changed rate, tier, endpoint, billing,
slug, limit or unapplied side price (``not_applied``), a model added to or removed from the priced
set, a changed skip reason, a named model not priced, and each roster model whose status the
catalogs no longer bear out (a priced model that left the catalog, a skip reason that changed, a
missing model that came back).
``--roster`` needs ``--all``: the roster is checked against whole catalogs. Exit status: 0 clean
or written, 1 drift found or a named model not priced, 2 bad input (a catalog nested too deeply or
too large to read included).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import tempfile
from collections.abc import Mapping, Sequence
from decimal import Decimal, DecimalException
from pathlib import Path
from typing import Any

import yaml

from mailroom_common.errors import ConfigError
from mailroom_common.yamlio import load_yaml
from mailroom_dojo.run_layer import (
    PRICE_SHEET_SCHEMA_V2,
    load_evaluated_models,
    newest_price_sheet,
    parse_backend_profile,
    parse_price_sheet,
)

PER_TOKENS = 1_000_000
#: Catalog pricing keys and the tier keys they become.
RATE_KEYS = (("prompt", "input"), ("completion", "output"), ("input_cache_read", "cached_input"),
             ("input_cache_write", "cache_write"))  # fmt: skip
#: The catalog rates a sheet applies to a call. ``input_cache_write`` is kept as ``cache_write`` but
#: never applied (the record carries no cache-write token count), so it cannot make a zero base
#: priced: that model would cost exactly 0 per call instead of being reported missing.
APPLIED_RATE_KEYS = ("prompt", "completion", "input_cache_read")
#: The per-model keys besides the tiers that ``--check`` compares.
DETAIL_KEYS = (
    "endpoint",
    "billing",
    "canonical_slug",
    "context_length",
    "max_completion_tokens",
    "not_applied",
)
#: Each catalog's name in the sheet's ``source``, and the short ``source`` of each model it prices.
CATALOG_SOURCES = {
    "chat": ("OpenRouter chat catalog (GET /api/v1/models)", "openrouter chat catalog"),
    "decisions": (
        "OpenRouter Decisions catalog (GET /api/v1/models?output_modalities=decisions)",
        "openrouter decisions catalog",
    ),
}
#: A model id or slug written into the sheet: ``provider/model`` in plain characters, an optional
#: leading ``~`` (an alias) and ``:`` variant tag (``:free``), never free text, a URL, an email
#: address or a path (no ``..``, at most 200 characters; see :func:`safe_id`).
SAFE_ID = re.compile(r"~?[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._:-]*")
#: A side-price name written under ``not_applied`` (``web_search``, ``image``): a lowercase word.
SAFE_KEY = re.compile(r"[a-z][a-z0-9_]{0,63}")


def safe_id(value: Any) -> bool:
    """Whether ``value`` may be written as a model id or slug (:data:`SAFE_ID`)."""
    return (
        isinstance(value, str) and len(value) <= 200 and ".." not in value and bool(SAFE_ID.fullmatch(value))
    )


class InputError(Exception):
    """A catalog or profile this script cannot read."""


def _per_million(value: Any, where: str) -> float:
    """A per-token USD string or number as USD per million tokens, exactly (Decimal, then float).

    ``InputError`` for anything that is not a finite price >= 0 as a float too: a Decimal that
    overflows, or a nonzero price that becomes inf or 0 when scaled or as a float."""
    try:
        parsed = Decimal(str(value))  # exact: the constructor does not round
        number = (parsed * PER_TOKENS).normalize()
        if not number.is_finite() or number < 0:
            raise InputError(f"{where}: not a finite price >= 0")
    except DecimalException:
        raise InputError(f"{where}: not a number") from None
    rate = float(number)
    # Compared with the parsed price, not the scaled one: a price below Decimal's smallest exponent
    # underflows to 0 when scaled, and must not be priced at 0.
    if not math.isfinite(rate) or (rate == 0) != (parsed == 0):
        raise InputError(f"{where}: out of a float's range")
    return rate


#: The largest limit or tier threshold the sheet holds (larger whole numbers are refused by the
#: sheet's loader).
LIMIT_MAX = 2**53


def catalog_tiers(pricing: Mapping[str, Any], model: str) -> list[dict[str, Any]]:
    """The tiers of one catalog entry; an override inherits each rate it does not state."""
    base: dict[str, Any] = {"from_tokens_in": 0}
    for source, target in RATE_KEYS:
        if pricing.get(source) not in (None, ""):
            base[target] = _per_million(pricing[source], f"{model}.pricing.{source}")
    if "input" not in base or "output" not in base:
        raise InputError(f"{model}: the catalog gives no prompt or completion price")
    tiers = [base]
    overrides = pricing.get("overrides")
    overrides = [] if overrides is None else overrides
    if not isinstance(overrides, list) or not all(isinstance(item, dict) for item in overrides):
        raise InputError(f"{model}: pricing.overrides is not a list of mappings")

    def start_of(item: Mapping[str, Any]) -> int:
        start = item.get("min_prompt_tokens")
        return start if isinstance(start, int) and not isinstance(start, bool) else -1

    for index, override in enumerate(sorted(overrides, key=start_of)):
        start = override.get("min_prompt_tokens")
        if isinstance(start, bool) or not isinstance(start, int) or start <= tiers[-1]["from_tokens_in"]:
            raise InputError(f"{model}: overrides[{index}].min_prompt_tokens is not increasing")
        if start > LIMIT_MAX:  # the sheet's loader refuses it, which would stop the whole build
            raise InputError(f"{model}: overrides[{index}].min_prompt_tokens is above 2**53")
        tier = {**base, "from_tokens_in": start}
        for source, target in RATE_KEYS:
            if override.get(source) not in (None, ""):
                tier[target] = _per_million(override[source], f"{model}.overrides[{index}].{source}")
        tiers.append(tier)
    return tiers


def classify(pricing: Any, model: str) -> tuple[list[dict[str, Any]] | None, str | None]:
    """``(tiers, None)`` for a model the sheet prices, or ``(None, reason)`` (see the module doc)."""
    if not isinstance(pricing, dict):
        return None, "unreadable_price"
    try:
        prompt, completion = Decimal(str(pricing.get("prompt"))), Decimal(str(pricing.get("completion")))
    except DecimalException:
        return None, "unreadable_price"
    if not (prompt.is_finite() and completion.is_finite()):
        return None, "unreadable_price"
    if prompt < 0 or completion < 0:
        return None, "variable_price"
    overrides = pricing.get("overrides")
    overrides = [] if overrides is None else overrides
    # A zero base is free only if no applied side rate (cached prompt tokens) and no prompt-size
    # tier costs money; a cache-write rate is kept but never applied, so it does not count.
    paid_tier = any(_is_price(pricing.get(source)) for source in APPLIED_RATE_KEYS) or (
        isinstance(overrides, list)
        and any(
            isinstance(item, dict) and any(_is_price(item.get(source)) for source in APPLIED_RATE_KEYS)
            for item in overrides
        )
    )
    if prompt == 0 and completion == 0 and not paid_tier:
        return None, "per_request_price" if not_applied(pricing) else "free"
    if isinstance(overrides, list) and any(
        isinstance(item, dict) and ("utc_start" in item or "utc_end" in item) for item in overrides
    ):
        return None, "time_of_day_pricing"
    try:
        return catalog_tiers(pricing, model), None
    except InputError:
        return None, "unreadable_price"


def _limit(value: Any) -> int | None:
    """A positive whole number up to 2**53 from the catalog, or None (0, absent, too large or not a
    number)."""
    ok = isinstance(value, int) and not isinstance(value, bool) and 0 < value <= LIMIT_MAX
    return value if ok else None


def details(row: Mapping[str, Any], endpoint: str, tiers: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """A priced model's endpoint, billing, dated snapshot slug and limits, from its catalog row."""
    slug = row.get("canonical_slug")
    top = row.get("top_provider") if isinstance(row.get("top_provider"), dict) else {}
    if endpoint == "decisions" and any(tier["output"] != 0 for tier in tiers):
        raise InputError(
            f"{row.get('id')}: the Decisions catalog lists a completion price, but the Decisions API"
            " bills prompt tokens only"
        )
    return {
        "endpoint": endpoint,
        "billing": "input_only" if endpoint == "decisions" else "input_output",
        "canonical_slug": slug if safe_id(slug) else None,
        "context_length": _limit(row.get("context_length")),
        "max_completion_tokens": _limit(top.get("max_completion_tokens")),
    }


def _is_price(value: Any) -> bool:
    """A side price that is not 0 as a number ("0.0" and "0E-7" are no price); one that is not a
    number at all is listed, so a reader sees it."""
    if value is None or value == "":
        return False
    try:
        return bool(Decimal(str(value)) != 0)
    except DecimalException:
        return True


def not_applied(pricing: Mapping[str, Any]) -> list[str]:
    """Non-zero catalog prices the sheet does not apply (web search, images, reasoning, ...)."""
    known = {source for source, _ in RATE_KEYS} | {"overrides"}
    return sorted(
        key
        for key, value in pricing.items()
        if key not in known and SAFE_KEY.fullmatch(str(key)) and _is_price(value)
    )


def build_sheet(
    catalogs: Mapping[str, Mapping[str, Any]],
    named: Sequence[str],
    *,
    every: bool,
    version: int,
    checked: str,
    hashes: Mapping[str, str] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The sheet from ``{endpoint: catalog}`` and a digest (counts per endpoint, skipped,
    named models not priced, unsafe ids). A model id in two catalogs, or twice in one, is refused.
    ``hashes`` (``{endpoint: SHA-256 of the saved file}``) goes into the sheet's ``source``, so the
    sheet names the exact catalogs it was written from."""
    by_id: dict[str, tuple[str, Mapping[str, Any]]] = {}
    unsafe = 0
    for endpoint, catalog in catalogs.items():
        rows = catalog.get("data")
        if not isinstance(rows, list):
            raise InputError(f"the {endpoint} catalog has no data list")
        for row in rows:
            model = row.get("id") if isinstance(row, dict) else None
            if not safe_id(model):
                unsafe += 1
            elif model in by_id and by_id[model][0] == endpoint:
                raise InputError(f"{model}: listed twice in the {endpoint} catalog")
            elif model in by_id:
                raise InputError(f"{model}: listed in the {by_id[model][0]} and {endpoint} catalogs")
            else:
                by_id[model] = (endpoint, row)
    wanted = sorted(set(by_id) | set(named)) if every else sorted(set(named))
    digest: dict[str, Any] = {
        "priced": {endpoint: 0 for endpoint in catalogs},
        "skipped": {},
        "missing": [],
        "unsafe_ids": unsafe,
    }
    models: dict[str, Any] = {}
    for model in wanted:
        if model in by_id:
            endpoint, row = by_id[model]
            pricing = row.get("pricing")
            tiers, reason = classify(pricing, model)
            if tiers is not None:
                entry: dict[str, Any] = {
                    **details(row, endpoint, tiers),
                    "source": CATALOG_SOURCES[endpoint][1],
                    "checked": checked,
                    "tiers": tiers,
                }
                extra = not_applied(pricing)
                if extra:
                    entry["not_applied"] = extra
                models[model] = entry
                digest["priced"][endpoint] += 1
                continue
            digest["skipped"][model] = reason
        if model in named:
            digest["missing"].append(model)
    sheet: dict[str, Any] = {
        "schema": PRICE_SHEET_SCHEMA_V2,
        "version": version,
        "currency": "USD",
        "per_tokens": PER_TOKENS,
        "source": "; ".join(
            CATALOG_SOURCES[endpoint][0]
            + (f", sha256 {hashes[endpoint]}" if hashes and endpoint in hashes else "")
            for endpoint in catalogs
        ),
        "checked": checked,
        "models": models,
    }
    if digest["skipped"]:
        sheet["skipped"] = dict(sorted(digest["skipped"].items()))
    return sheet, digest


def render(sheet: Mapping[str, Any], digest: Mapping[str, Any], catalog_names: Sequence[str]) -> str:
    """The sheet as YAML under a header that says how it was written; validated before it returns."""
    parse_price_sheet(json.loads(json.dumps(sheet)))
    reasons: dict[str, int] = {}
    for reason in digest["skipped"].values():
        reasons[reason] = reasons.get(reason, 0) + 1
    by_reason = ", ".join(f"{reason} {count}" for reason, count in sorted(reasons.items()))
    lines = [
        "# The token price sheet (issue #49, D5): format and pricing rule in",
        "# packages/dojo/src/mailroom_dojo/run_layer/prices.py and config/prices/README.md.",
        "# Generated: do not edit. Written by packages/dojo/scripts/build_price_sheet.py from the saved",
        f"# catalogs {', '.join(catalog_names)}",
        f"# (checked {sheet['checked']}); a change is a new version. Priced: "
        + ", ".join(f"{count} {endpoint}" for endpoint, count in digest["priced"].items())
        + ".",
        "# billing input_only (Decisions API models): priced on prompt tokens only; it bills no output.",
        f"# Skipped: {sum(reasons.values())} ({by_reason or 'none'}).",
        f"# Ids not written (not provider/model in plain characters): {digest['unsafe_ids']}.",
        "# cache_write is kept but not applied: the record carries no cache-write token count.",
    ]
    head = {key: value for key, value in sheet.items() if key not in ("models", "skipped")}
    body = yaml.safe_dump(head, sort_keys=False, width=110)
    # One line per model, so a review or a drift reads as one changed line per model.
    body += "models:\n" + "".join(
        f"  {_one_line({model: entry})}\n" for model, entry in sheet["models"].items()
    )
    if sheet.get("skipped"):
        body += yaml.safe_dump(
            {"skipped": sheet["skipped"]}, sort_keys=False, default_flow_style=False, width=110
        )
    return "\n".join(lines) + "\n" + body


def _one_line(item: Mapping[str, Any]) -> str:
    """``model: {source: ..., tiers: [...]}`` on one line (flow style, outer braces dropped)."""
    text = yaml.safe_dump(dict(item), sort_keys=False, default_flow_style=True, width=1_000_000).strip()
    return text[1:-1]


def drift(
    current: Mapping[str, Any], fresh: Mapping[str, Any], digest: Mapping[str, Any], every: bool
) -> list[str]:
    """Every difference between the newest sheet and what the catalogs give now."""
    problems = [f"{model}: a named model not priced" for model in digest["missing"]]
    old, new = current.get("models") or {}, fresh["models"]
    in_scope = set(new) | set(digest["skipped"]) | set(digest["missing"])
    for model in sorted(set(new) - set(old)):
        problems.append(f"{model}: added")
    for model, spec in sorted(old.items()):
        if model not in new:
            if every or model in in_scope:
                problems.append(f"{model}: removed ({digest['skipped'].get(model, 'not in the catalog')})")
            continue
        for key in ("tiers", *DETAIL_KEYS):
            if spec.get(key) != new[model].get(key):
                problems.append(f"{model}: {key} {spec.get(key)} -> {new[model].get(key)}")
    old_skipped, new_skipped = current.get("skipped") or {}, fresh.get("skipped") or {}
    for model in sorted(set(old_skipped) | set(new_skipped)):
        if model in old or model in new or (not every and model not in in_scope):
            continue
        if old_skipped.get(model) != new_skipped.get(model):
            problems.append(f"{model}: skipped {old_skipped.get(model)} -> {new_skipped.get(model)}")
    return problems


def roster_drift(roster_path: Path, fresh: Mapping[str, Any]) -> list[str]:
    """Each roster model whose recorded status the catalogs no longer bear out."""
    roster = load_evaluated_models(roster_path)
    models, skipped = fresh["models"], fresh.get("skipped") or {}
    problems = []
    for model, entry in roster.models.items():
        now = "priced" if model in models else "skipped" if model in skipped else "not_in_catalog"
        if now != entry.status or (now == "skipped" and skipped[model] != entry.reason):
            seen = f"skipped {skipped[model]}" if now == "skipped" else now
            problems.append(f"{model}: roster says {entry.status}, the catalogs say {seen}")
        elif now == "priced" and models[model]["endpoint"] != entry.endpoint:
            problems.append(f"{model}: roster endpoint {entry.endpoint}, catalog {models[model]['endpoint']}")
    return problems


def named_models(profile_path: Path) -> list[str]:
    """The profile's named models: ``api_models`` when it is a list, and ``sandbox_considered``."""
    profile = parse_backend_profile(load_yaml(profile_path), where=profile_path.name)
    return sorted(set(profile.api_models or ()) | set(profile.sandbox_considered))


def write_new(out: Path, text: str) -> None:
    """Write ``text`` to ``out`` all or nothing, and only when ``out`` does not exist.

    The text goes to a temporary file in the same folder, which is then hard-linked into place:
    ``FileExistsError`` when ``out`` exists at that moment (a sheet another writer put there after
    any earlier check included), so a released sheet is never overwritten and a failed write never
    leaves a partial one. The temporary file is always removed."""
    handle, temp = tempfile.mkstemp(prefix=f".{out.name}.", suffix=".tmp", dir=out.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        os.link(temp, out)
    finally:
        Path(temp).unlink(missing_ok=True)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--catalog", required=True, type=Path, help="the saved chat catalog")
    parser.add_argument("--decisions-catalog", type=Path, help="the saved Decisions API catalog")
    parser.add_argument(
        "--backend", required=True, type=Path, help="a backend profile; its named models are priced"
    )
    parser.add_argument(
        "--roster", type=Path, help="the evaluated-model roster to check against the catalogs (needs --all)"
    )
    parser.add_argument(
        "--all", action="store_true", help="price every catalog model, not only the named ones"
    )
    parser.add_argument("--checked", required=True, help="the date the catalogs were saved (YYYY-MM-DD)")
    parser.add_argument("--prices-dir", type=Path, default=Path("config/prices"))
    parser.add_argument("--out", type=Path, help="default: <prices-dir>/token-prices.v<N+1>.yaml")
    parser.add_argument(
        "--check", action="store_true", help="report drift against the newest sheet; write nothing"
    )
    args = parser.parse_args(argv)
    if args.roster is not None and not args.all:
        # Without --all only the named models are classified: every other roster model would read
        # as not_in_catalog, a false drift.
        print("build_price_sheet: --roster needs --all (the roster is checked against whole catalogs)",
              file=sys.stderr)  # fmt: skip
        return 2
    try:
        catalogs: dict[str, Any] = {}
        hashes: dict[str, str] = {}
        names = []
        for endpoint, path in (("chat", args.catalog), ("decisions", args.decisions_catalog)):
            if path is None:
                continue
            raw = path.read_bytes()
            catalogs[endpoint] = json.loads(raw.decode("utf-8"))
            hashes[endpoint] = hashlib.sha256(raw).hexdigest()
            names.append(path.name)
        named = named_models(args.backend)
        if not named and not args.all:
            raise InputError("the profile names no model; use --all")
        number, newest = newest_price_sheet(args.prices_dir)
        sheet, digest = build_sheet(
            catalogs, named, every=args.all, version=number + 1, checked=args.checked, hashes=hashes
        )
        text = render(sheet, digest, names)
        problems = roster_drift(args.roster, sheet) if args.roster is not None else []
        if args.check and newest is not None:
            current = load_yaml(newest)
            parse_price_sheet(current)  # a broken newest sheet is bad input, not a crash in drift()
            problems = drift(current, sheet, digest, args.all) + problems
    except (InputError, ConfigError, OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"build_price_sheet: {error}", file=sys.stderr)
        return 2
    except (RecursionError, MemoryError) as error:  # a hostile catalog: bad input, never "drift"
        print(f"build_price_sheet: an input is nested too deeply or too large ({type(error).__name__})",
              file=sys.stderr)  # fmt: skip
        return 2
    priced = ", ".join(f"{endpoint} {count}" for endpoint, count in digest["priced"].items())
    print(f"priced: {priced}; skipped {len(digest['skipped'])}; "
          f"named not priced {len(digest['missing'])}; unsafe ids {digest['unsafe_ids']}")  # fmt: skip
    if args.check:
        if newest is None:
            print("drift: no sheet in the prices folder")
            return 1
        for line in problems[:50]:
            print(f"drift: {line}")
        print(f"{newest.name}: {len(problems)} drift(s)")
        return 1 if problems else 0
    if digest["missing"]:
        print(f"named models not priced, nothing written: {', '.join(digest['missing'])}")
        return 1
    for line in problems:
        print(f"roster: {line}")
    out = args.out or args.prices_dir / f"token-prices.v{number + 1}.yaml"
    try:
        write_new(out, text)
    except FileExistsError:
        print(f"build_price_sheet: {out.name} exists; a released sheet is never overwritten", file=sys.stderr)
        return 2
    except OSError as error:
        print(f"build_price_sheet: {out.name} not written ({type(error).__name__})", file=sys.stderr)
        return 2
    print(f"wrote {out.name} (version {number + 1})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
