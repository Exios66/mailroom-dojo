"""``scripts/build_price_sheet.py`` writes a valid sheet from a saved catalog and reports drift.

Every input is synthetic and written under ``tmp_path``: small chat and Decisions catalogs in the
shape of OpenRouter's ``/api/v1/models`` (prices in USD per token, as strings), a backend profile
and an evaluated-model roster. The script reads files only.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
from functools import cache
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

from dojo_testkit import PACKAGE_ROOT
from mailroom_dojo.run_layer import load_evaluated_models, load_price_sheet

SCRIPT_PATH = PACKAGE_ROOT / "scripts" / "build_price_sheet.py"


@cache
def script() -> ModuleType:
    """The script, loaded by path."""
    spec = importlib.util.spec_from_file_location("build_price_sheet", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CATALOG: dict[str, Any] = {
    "data": [
        {
            "id": "synthetic/tiered",
            "pricing": {
                "prompt": "0.000000085",
                "completion": "0.000000125",
                "input_cache_read": "0.0000000765",
                "web_search": "0.01",
                "overrides": [{"min_prompt_tokens": 32000, "prompt": "0.0000002", "completion": "0.0000008"}],
            },
        },
        {
            "id": "synthetic/flat",
            "canonical_slug": "synthetic/flat-20261201",
            "context_length": 131072,
            "top_provider": {"max_completion_tokens": 0},
            "pricing": {"prompt": "0.000002", "completion": "0.00001"},
        },
        {"id": "synthetic/not-asked", "pricing": {"prompt": "1", "completion": "1"}},
    ]
}
#: A Decisions API catalog: completion is always 0; one model has only a per-request price.
DECISIONS: dict[str, Any] = {
    "data": [
        {
            "id": "synthetic/decider",
            "canonical_slug": "synthetic/decider-20261006",
            "context_length": 1050000,
            "top_provider": {"max_completion_tokens": 945000},
            "pricing": {"prompt": "0.0000001", "completion": "0"},
        },
        {"id": "synthetic/per-call", "pricing": {"prompt": "0", "completion": "0", "request": "0.001"}},
    ]
}


def setup(
    tmp_path: Path,
    models: list[str],
    catalog: dict[str, Any] = CATALOG,
    decisions: dict[str, Any] = DECISIONS,
) -> list[str]:
    """Write the inputs and an empty prices folder; return the script's arguments."""
    (tmp_path / "prices").mkdir(exist_ok=True)
    (tmp_path / "catalog.json").write_text(json.dumps(catalog), encoding="utf-8")
    (tmp_path / "decisions.json").write_text(json.dumps(decisions), encoding="utf-8")
    profile = {
        "schema": "mailroom.backend-profile/v1",
        "name": "synthetic",
        "description": "synthetic",
        "provider": "synthetic",
        "base_url": None,
        "base_url_env": None,
        "api_key_env": None,
        "default_model": None,
        "judge_model": None,
        "api_models": models,
        "price_sheet": None,
    }
    (tmp_path / "synthetic.yaml").write_text(yaml.safe_dump(profile), encoding="utf-8")
    return [
        "--catalog", str(tmp_path / "catalog.json"),
        "--backend", str(tmp_path / "synthetic.yaml"),
        "--checked", "2026-12-07",
        "--prices-dir", str(tmp_path / "prices"),
        "--decisions-catalog", str(tmp_path / "decisions.json"),
    ]  # fmt: skip


def test_a_sheet_is_written_from_both_catalogs_with_tiers_details_and_billing(tmp_path, capsys):
    """Per-token strings become exact per-million rates, overrides become tiers that inherit the
    rates they leave out, each model keeps its endpoint, snapshot slug and limits (0 is null), a
    Decisions model is billed on input only, the sheet's source names each catalog's SHA-256 (D5
    part 2a review: the inputs are not in the repository), and the result loads."""
    args = setup(tmp_path, ["synthetic/tiered", "synthetic/flat", "synthetic/decider"])
    assert script().main(args) == 0
    path = tmp_path / "prices" / "token-prices.v1.yaml"
    sheet = load_price_sheet(path)
    tiered = sheet.models["synthetic/tiered"]
    assert [(t.from_tokens_in, t.input, t.output, t.cached_input) for t in tiered] == [
        (0, 0.085, 0.125, 0.0765),
        (32000, 0.2, 0.8, 0.0765),
    ]
    assert set(sheet.models) == {"synthetic/tiered", "synthetic/flat", "synthetic/decider"}
    flat, decider = sheet.info["synthetic/flat"], sheet.info["synthetic/decider"]
    assert (flat.endpoint, flat.billing, flat.canonical_slug) == (
        "chat",
        "input_output",
        "synthetic/flat-20261201",
    )
    assert (flat.context_length, flat.max_completion_tokens) == (131072, None)
    assert (decider.endpoint, decider.billing, decider.max_completion_tokens) == (
        "decisions",
        "input_only",
        945000,
    )
    assert sheet.price("synthetic/decider", 1_000_000, None, None) == (pytest.approx(0.1), None)
    assert "not_applied: [web_search]" in path.read_text(encoding="utf-8")
    assert "priced: chat 2, decisions 1; skipped 0; named not priced 0" in capsys.readouterr().out
    for name in ("catalog.json", "decisions.json"):  # each input pinned by its bytes' hash
        assert f"sha256 {hashlib.sha256((tmp_path / name).read_bytes()).hexdigest()}" in (sheet.source or "")


def test_a_model_in_both_catalogs_is_refused(tmp_path, capsys):
    """An id the chat and the Decisions catalog both list has no single endpoint: bad input, exit 2."""
    both = {"data": [*DECISIONS["data"], CATALOG["data"][1]]}
    assert script().main([*setup(tmp_path, ["synthetic/flat"], decisions=both), "--all"]) == 2
    assert not list((tmp_path / "prices").iterdir())
    assert "synthetic/flat: listed in the chat and decisions catalogs" in capsys.readouterr().err


def test_a_decisions_model_with_a_completion_price_is_refused(tmp_path, capsys):
    """Regression (PR #124 review): the Decisions API bills prompt tokens only, so a Decisions
    catalog row with a completion price was written ``input_output`` and priced on output; now it
    is bad input (exit 2) and nothing is written."""
    priced_out = {**DECISIONS["data"][0], "pricing": {"prompt": "0.0000001", "completion": "0.0000002"}}
    args = setup(tmp_path, ["synthetic/decider"], decisions={"data": [priced_out]})
    assert script().main(args) == 2
    assert not list((tmp_path / "prices").iterdir())
    assert "synthetic/decider: the Decisions catalog lists a completion price" in capsys.readouterr().err


def test_a_model_listed_twice_in_one_catalog_is_named_as_a_repeat(tmp_path, capsys):
    """Regression (D5 part 2a, second review): an id one catalog lists twice was reported as
    "listed in the chat and chat catalogs". It is named as a repeat: bad input, exit 2."""
    twice = {"data": [*CATALOG["data"], CATALOG["data"][1]]}
    assert script().main([*setup(tmp_path, ["synthetic/flat"], twice), "--all"]) == 2
    assert "synthetic/flat: listed twice in the chat catalog" in capsys.readouterr().err
    assert not list((tmp_path / "prices").iterdir())


def test_a_model_in_neither_source_writes_nothing(tmp_path, capsys):
    """A named model neither catalog lists is never written unpriced."""
    assert script().main(setup(tmp_path, ["synthetic/flat", "synthetic/unknown"])) == 1
    assert not list((tmp_path / "prices").iterdir())
    assert "synthetic/unknown" in capsys.readouterr().out


def test_a_released_sheet_is_never_overwritten_and_the_next_version_is_new(tmp_path):
    """A second run writes v2 beside v1; an explicit --out onto an existing sheet is refused."""
    args = setup(tmp_path, ["synthetic/flat"])
    assert script().main(args) == 0
    assert script().main(args) == 0
    assert load_price_sheet(tmp_path / "prices" / "token-prices.v2.yaml").version == 2
    v1 = tmp_path / "prices" / "token-prices.v1.yaml"
    before = v1.read_bytes()
    assert script().main([*args, "--out", str(v1)]) == 2
    assert v1.read_bytes() == before


def test_a_sheet_that_appears_after_the_check_is_never_overwritten(tmp_path, monkeypatch, capsys):
    """Regression (D5 part 2a, second review): the write was check-then-act, so a sheet another
    writer put in place after the existence check was overwritten. The write now fails when the
    target exists at the moment it lands: simulated by an existence check that misses the sheet."""
    args = setup(tmp_path, ["synthetic/flat"])
    target = tmp_path / "prices" / "token-prices.v1.yaml"
    real_exists = Path.exists

    def misses_the_target(self: Path, **kw: Any) -> bool:
        return False if self == target else real_exists(self, **kw)

    monkeypatch.setattr(Path, "exists", misses_the_target)
    target.write_text("# another writer's sheet\n", encoding="utf-8")
    monkeypatch.setattr(script(), "newest_price_sheet", lambda folder: (0, None))  # its check missed it too
    assert script().main(args) == 2
    assert "token-prices.v1.yaml exists" in capsys.readouterr().err
    assert target.read_text(encoding="utf-8") == "# another writer's sheet\n"
    assert [p.name for p in (tmp_path / "prices").iterdir()] == ["token-prices.v1.yaml"]


@pytest.mark.parametrize("fails", ["fsync", "link"])
def test_a_failed_write_leaves_no_partial_sheet(tmp_path, monkeypatch, capsys, fails):
    """D5 part 2a, second review: a write that fails part way (injected: flushing the text to disk,
    or moving it into place) is bad input, exit 2, and leaves neither a partial sheet nor its
    temporary file behind."""
    args = setup(tmp_path, ["synthetic/flat"])

    def broken(*_: Any) -> None:
        raise OSError(5, "injected")

    monkeypatch.setattr(script().os, fails, broken)
    assert script().main(args) == 2
    assert "token-prices.v1.yaml not written (OSError)" in capsys.readouterr().err
    assert not list((tmp_path / "prices").iterdir())


def test_check_reports_a_drifted_rate_and_writes_nothing(tmp_path, capsys):
    """--check is clean against the sheet it built, and names a model whose catalog price, snapshot
    slug or unapplied side prices moved."""
    args = setup(tmp_path, ["synthetic/tiered", "synthetic/flat"])
    assert script().main(args) == 0
    assert script().main([*args, "--check"]) == 0
    moved = json.loads(json.dumps(CATALOG))
    moved["data"][1]["pricing"]["prompt"] = "0.000003"
    setup(tmp_path, ["synthetic/tiered", "synthetic/flat"], moved)
    capsys.readouterr()
    assert script().main([*args, "--check"]) == 1
    out = capsys.readouterr().out
    assert "drift: synthetic/flat: tiers" in out and "1 drift(s)" in out
    moved["data"][1]["pricing"]["prompt"] = CATALOG["data"][1]["pricing"]["prompt"]
    moved["data"][1]["canonical_slug"] = "synthetic/flat-20270101"
    setup(tmp_path, ["synthetic/tiered", "synthetic/flat"], moved)
    assert script().main([*args, "--check"]) == 1
    assert "drift: synthetic/flat: canonical_slug" in capsys.readouterr().out
    # Regression (D5 part 2a, second review): a side price the sheet does not apply was not compared.
    moved["data"][1]["canonical_slug"] = CATALOG["data"][1]["canonical_slug"]
    moved["data"][1]["pricing"]["web_search"] = "0.01"
    setup(tmp_path, ["synthetic/tiered", "synthetic/flat"], moved)
    assert script().main([*args, "--check"]) == 1
    assert "drift: synthetic/flat: not_applied None -> ['web_search']" in capsys.readouterr().out
    assert [p.name for p in (tmp_path / "prices").iterdir()] == ["token-prices.v1.yaml"]


#: A catalog with one model per skip reason, an id that is not a plain token, and a priced model.
EVERY: dict[str, Any] = {
    "data": [
        *CATALOG["data"],
        {"id": "synthetic/free:free", "pricing": {"prompt": "0", "completion": "0"}},
        {"id": "synthetic/router", "pricing": {"prompt": "-1", "completion": "-1"}},
        {
            "id": "synthetic/night-rate",
            "pricing": {
                "prompt": "0.000001",
                "completion": "0.000002",
                "overrides": [
                    {"utc_start": 0, "utc_end": 600, "prompt": "0.0000005", "completion": "0.000001"}
                ],
            },
        },
        {"id": "synthetic/odd", "pricing": {"prompt": "abc", "completion": "0.1"}},
        {"id": "bad id; with text", "pricing": {"prompt": "0.000001", "completion": "0.000001"}},
        {"id": "~synthetic/flat-latest", "pricing": {"prompt": "0.000002", "completion": "0.00001"}},
    ]
}


def test_all_prices_every_catalog_model_and_skips_the_rest_with_a_reason(tmp_path, capsys):
    """--all prices every model of both catalogs with a token price (aliases too), lists each other
    model under skipped with its reason, and never writes an unsafe id."""
    args = setup(tmp_path, ["synthetic/flat"], EVERY)
    assert script().main([*args, "--all"]) == 0
    path = tmp_path / "prices" / "token-prices.v1.yaml"
    sheet = load_price_sheet(path)
    assert set(sheet.models) == {
        "synthetic/tiered",
        "synthetic/flat",
        "synthetic/not-asked",
        "~synthetic/flat-latest",
        "synthetic/decider",
    }
    assert dict(sheet.skipped) == {
        "synthetic/free:free": "free",
        "synthetic/router": "variable_price",
        "synthetic/night-rate": "time_of_day_pricing",
        "synthetic/odd": "unreadable_price",
        "synthetic/per-call": "per_request_price",
    }
    assert "bad id" not in path.read_text(encoding="utf-8")
    assert "unsafe ids 1" in capsys.readouterr().out


def test_a_free_base_tier_with_a_paid_prompt_size_tier_is_priced(tmp_path):
    """Regression (PR #124 bot review): a model whose base prompt and completion rates are 0 but
    whose larger prompts cost money was skipped as ``free``, so its larger calls got no estimate.
    It is priced with both tiers; a zero base whose overrides are all 0 is still ``free``."""
    catalog = {
        "data": [
            {
                "id": "synthetic/free-then-paid",
                "pricing": {
                    "prompt": "0",
                    "completion": "0",
                    "overrides": [
                        {"min_prompt_tokens": 128000, "prompt": "0.000001", "completion": "0.000002"}
                    ],
                },
            },
            {
                "id": "synthetic/free-throughout",
                "pricing": {
                    "prompt": "0",
                    "completion": "0",
                    "overrides": [{"min_prompt_tokens": 128000, "prompt": "0", "completion": "0.0"}],
                },
            },
        ]
    }
    args = setup(tmp_path, ["synthetic/free-then-paid"], catalog, {"data": []})
    assert script().main([*args, "--all"]) == 0
    sheet = load_price_sheet(tmp_path / "prices" / "token-prices.v1.yaml")
    tiers = sheet.models["synthetic/free-then-paid"]
    assert [(t.from_tokens_in, t.input, t.output) for t in tiers] == [(0, 0, 0), (128000, 1.0, 2.0)]
    assert dict(sheet.skipped) == {"synthetic/free-throughout": "free"}


def test_check_all_reports_models_added_and_removed(tmp_path, capsys):
    """--check --all is clean on the sheet it built and names a model added to or gone from the catalog."""
    args = [*setup(tmp_path, ["synthetic/flat"], EVERY), "--all"]
    assert script().main(args) == 0
    assert script().main([*args, "--check"]) == 0
    changed = json.loads(json.dumps(EVERY))
    changed["data"] = [row for row in changed["data"] if row["id"] != "synthetic/not-asked"]
    changed["data"].append(
        {"id": "synthetic/new", "pricing": {"prompt": "0.000001", "completion": "0.000001"}}
    )
    setup(tmp_path, ["synthetic/flat"], changed)
    capsys.readouterr()
    assert script().main([*args, "--check"]) == 1
    out = capsys.readouterr().out
    assert "drift: synthetic/new: added" in out and "drift: synthetic/not-asked: removed" in out


@pytest.mark.parametrize(
    "pricing",
    [{"prompt": "abc", "completion": "0"}, {"prompt": "-0.1", "completion": "0"}, {"completion": "0.1"}],
    ids=["not-a-number", "negative", "no-prompt"],
)
def test_a_named_model_with_a_broken_price_writes_nothing(tmp_path, pricing):
    """A named model whose catalog price is unreadable, negative or absent is not priced: exit 1,
    nothing written."""
    catalog = {"data": [{"id": "synthetic/flat", "pricing": pricing}]}
    assert script().main(setup(tmp_path, ["synthetic/flat"], catalog)) == 1
    assert not list((tmp_path / "prices").iterdir())


def write_roster(tmp_path: Path, **skipped: str) -> Path:
    """A roster pricing ``synthetic/flat`` (chat) and ``synthetic/decider`` (decisions), and listing
    each model of ``skipped`` (``model=reason``; pass ids with ``**{...}``) as skipped."""
    roster = {
        "schema": "mailroom.evaluated-models/v1",
        "source": "synthetic",
        "checked": "2026-12-07",
        "models": {
            model: {
                "endpoint": endpoint,
                "roles": ["api_model"],
                "named_in": ["config/a.yaml"],
                "named_in_count": 1,
                "status": "priced",
            }
            for model, endpoint in (("synthetic/flat", "chat"), ("synthetic/decider", "decisions"))
        },
    }
    for model, reason in skipped.items():
        roster["models"][model] = {
            "endpoint": "chat",
            "roles": ["configured"],
            "named_in": ["config/b.yaml"],
            "named_in_count": 1,
            "status": "skipped",
            "reason": reason,
        }
    (tmp_path / "roster.yaml").write_text(yaml.safe_dump(roster), encoding="utf-8")
    load_evaluated_models(tmp_path / "roster.yaml")
    return tmp_path / "roster.yaml"


def test_check_reports_a_roster_model_that_left_the_catalog(tmp_path, capsys):
    """--check --roster is clean while each roster status holds, and exits 1 naming a priced roster
    model the catalogs no longer list (it must be flagged not_in_catalog, never dropped)."""
    args = [*setup(tmp_path, ["synthetic/flat"]), "--all"]
    assert script().main(args) == 0
    checked = [*args, "--check", "--roster", str(write_roster(tmp_path))]
    assert script().main(checked) == 0
    setup(tmp_path, ["synthetic/flat"], decisions={"data": DECISIONS["data"][1:]})
    capsys.readouterr()
    assert script().main(checked) == 1
    out = capsys.readouterr().out
    assert "drift: synthetic/decider: roster says priced, the catalogs say not_in_catalog" in out


@pytest.mark.parametrize("check", [True, False], ids=["check", "write"])
def test_a_roster_without_all_is_refused(tmp_path, capsys, check):
    """Regression (D5 part 2a review): without --all only the profile's named models are classified,
    so --roster read every other roster model as not_in_catalog, a false drift. --roster needs
    --all: bad input, exit 2, nothing written."""
    args = setup(tmp_path, ["synthetic/flat"])
    assert script().main(args) == 0
    roster = ["--roster", str(write_roster(tmp_path))]
    assert script().main([*args, *roster, *(["--check"] if check else [])]) == 2
    assert "--roster needs --all" in capsys.readouterr().err
    assert [p.name for p in (tmp_path / "prices").iterdir()] == ["token-prices.v1.yaml"]


#: Catalog prices that broke the whole build or were misread before the D5 part 2a review.
HOSTILE: dict[str, Any] = {
    "data": [
        CATALOG["data"][1],
        {"id": "synthetic/inf", "pricing": {"prompt": "1e400", "completion": "0.000001"}},
        {"id": "synthetic/overflow", "pricing": {"prompt": "1e999999", "completion": "0.000001"}},
        {"id": "synthetic/underflow", "pricing": {"prompt": "1e-400", "completion": "1e-400"}},
        {"id": "synthetic/decimal-underflow", "pricing": {"prompt": "1e-1000100", "completion": "0.000001"}},
        {
            "id": "synthetic/inf-tier",
            "pricing": {
                "prompt": "0.000001",
                "completion": "0.000001",
                "overrides": [{"min_prompt_tokens": 1000, "prompt": "1e400"}],
            },
        },
        {
            "id": "synthetic/huge-threshold",
            "pricing": {
                "prompt": "0.000001",
                "completion": "0.000001",
                "overrides": [{"min_prompt_tokens": 2**53 + 1, "prompt": "0.000002"}],
            },
        },
        {
            "id": "synthetic/blank-overrides",
            "pricing": {"prompt": "0.000001", "completion": "0.000001", "overrides": ""},
        },
        {"id": "synthetic/zero-request", "pricing": {"prompt": "0", "completion": "0", "request": "0.0"}},
        {
            "id": "synthetic/huge-limit",
            "context_length": 10**400,
            "top_provider": {"max_completion_tokens": 2**60},
            "pricing": {"prompt": "0.000001", "completion": "0.000001"},
        },
        {
            "id": "synthetic/zero-search",
            "pricing": {"prompt": "0.000001", "completion": "0.000001", "web_search": "0.0"},
        },
    ]
}


def test_a_hostile_catalog_price_skips_that_model_and_the_rest_is_written(tmp_path):
    """Regression (D5 part 2a review): a price that overflows Decimal or becomes inf (or 0) as a
    float aborted the whole build, as did a limit above 2**53 and (second review) a tier threshold
    above 2**53; a price below Decimal's smallest exponent was priced at 0 (second review);
    overrides that are present but not a list were read as none; a "0.0" side price counted as a
    price. Each such model is now skipped as ``unreadable_price`` (a too-large limit is null, a zero
    side price is no price), and every other model is written."""
    args = [*setup(tmp_path, ["synthetic/flat"], HOSTILE, {"data": []}), "--all"]
    assert script().main(args) == 0
    sheet = load_price_sheet(tmp_path / "prices" / "token-prices.v1.yaml")
    assert set(sheet.models) == {"synthetic/flat", "synthetic/zero-search", "synthetic/huge-limit"}
    huge = sheet.info["synthetic/huge-limit"]
    assert (huge.context_length, huge.max_completion_tokens) == (None, None)
    assert dict(sheet.skipped) == {
        "synthetic/inf": "unreadable_price",
        "synthetic/overflow": "unreadable_price",
        "synthetic/underflow": "unreadable_price",
        "synthetic/decimal-underflow": "unreadable_price",
        "synthetic/inf-tier": "unreadable_price",
        "synthetic/huge-threshold": "unreadable_price",
        "synthetic/blank-overrides": "unreadable_price",
        "synthetic/zero-request": "free",
    }
    assert "not_applied" not in (tmp_path / "prices" / "token-prices.v1.yaml").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("newest", "message"),
    [
        ("models: [unclosed\n", "build_price_sheet: "),
        ("schema: mailroom.token-prices/v2\nmodels: [1]\n", "build_price_sheet: price sheet <root>"),
    ],
    ids=["not-yaml", "not-a-sheet"],
)
def test_check_against_a_broken_newest_sheet_is_bad_input(tmp_path, capsys, newest, message):
    """Regression (D5 part 2a review): --check read the newest sheet outside its error handling, so
    a broken sheet crashed the script; it is bad input now, exit 2, and a sheet that is YAML but
    not a valid sheet is named by the sheet loader's own message."""
    args = setup(tmp_path, ["synthetic/flat"])
    (tmp_path / "prices" / "token-prices.v1.yaml").write_text(newest, encoding="utf-8")
    assert script().main([*args, "--check"]) == 2
    assert message in capsys.readouterr().err


@pytest.mark.parametrize(
    "unsafe",
    ["https://example.invalid/model", "x@example.com", "a/b/../../c", "synthetic/a..b", "bad id; with text"],
    ids=["url", "email", "path-traversal", "double-dot", "free-text"],
)
def test_an_id_that_is_not_provider_slash_model_is_never_written(tmp_path, capsys, unsafe):
    """Regression (D5 part 2a review): the plain-token rule let a URL, an email address and a path
    with ``..`` through as a model id. An id, slug or side-price name must be ``provider/model`` in
    plain characters (a slug like it, a side-price name a lowercase word); anything else is never
    written, and is counted."""
    price = {"prompt": "0.000001", "completion": "0.000001"}
    catalog = {
        "data": [
            {"id": unsafe, "pricing": price},
            {"id": "synthetic/slugged", "canonical_slug": unsafe, "pricing": {**price, unsafe: "0.01"}},
        ]
    }
    args = [*setup(tmp_path, ["synthetic/slugged"], catalog, {"data": []}), "--all"]
    assert script().main(args) == 0
    path = tmp_path / "prices" / "token-prices.v1.yaml"
    sheet = load_price_sheet(path)
    assert (
        set(sheet.models) == {"synthetic/slugged"} and sheet.info["synthetic/slugged"].canonical_slug is None
    )
    assert unsafe not in path.read_text(encoding="utf-8")
    assert "unsafe ids 1" in capsys.readouterr().out


def _router_turns_free(chat: dict[str, Any], decisions: dict[str, Any]) -> None:
    next(row for row in chat["data"] if row["id"] == "synthetic/router")["pricing"] = {
        "prompt": "0",
        "completion": "0",
    }


def _free_gains_a_request_price(chat: dict[str, Any], decisions: dict[str, Any]) -> None:
    next(row for row in chat["data"] if row["id"] == "synthetic/free:free")["pricing"]["request"] = "0.01"


def _flat_moves_to_decisions(chat: dict[str, Any], decisions: dict[str, Any]) -> None:
    row = next(row for row in chat["data"] if row["id"] == "synthetic/flat")
    chat["data"].remove(row)
    decisions["data"].append({**row, "pricing": {**row["pricing"], "completion": "0"}})  # input only


@pytest.mark.parametrize(
    ("change", "alarm"),
    [
        (_router_turns_free, "drift: synthetic/router: skipped variable_price -> free"),
        (
            _free_gains_a_request_price,
            "drift: synthetic/free:free: roster says skipped, the catalogs say skipped per_request_price",
        ),
        (_flat_moves_to_decisions, "drift: synthetic/flat: roster endpoint chat, catalog decisions"),
    ],
    ids=["sheet-skip-reason", "roster-skip-reason", "roster-endpoint"],
)
def test_check_raises_each_drift_alarm(tmp_path, capsys, change, alarm):
    """D5 part 2a review, finding 4: each drift alarm no test guarded. --all --check --roster is
    clean on the sheet it built, and names a skipped model whose skip reason changed, a roster
    model whose skip reason the catalogs no longer bear out, and a roster model whose endpoint
    moved."""
    chat, decisions = json.loads(json.dumps(EVERY)), json.loads(json.dumps(DECISIONS))
    args = [*setup(tmp_path, ["synthetic/flat"], chat, decisions), "--all"]
    assert script().main(args) == 0
    roster = write_roster(tmp_path, **{"synthetic/free:free": "free"})
    checked = [*args, "--check", "--roster", str(roster)]
    assert script().main(checked) == 0
    change(chat, decisions)
    setup(tmp_path, ["synthetic/flat"], chat, decisions)
    capsys.readouterr()
    assert script().main(checked) == 1
    assert alarm in capsys.readouterr().out.splitlines()


def test_a_catalog_nested_too_deeply_is_bad_input(tmp_path, capsys):
    """Regression (D5 part 2a, second review): a catalog nested deeper than the parser's recursion
    limit raised ``RecursionError`` out of the script (exit 1, which reads as drift). It is bad
    input now: exit 2 with a one-line message naming the error type, nothing written."""
    args = setup(tmp_path, ["synthetic/flat"])
    deep = '{"data": ' + "[" * 100_000 + "]" * 100_000 + "}"
    (tmp_path / "catalog.json").write_text(deep, encoding="utf-8")
    capsys.readouterr()
    for extra in ([], ["--check"]):
        assert script().main([*args, *extra]) == 2
        err = capsys.readouterr().err
        assert "build_price_sheet: an input is nested too deeply or too large (RecursionError)" in err
    assert not list((tmp_path / "prices").iterdir())


@pytest.mark.parametrize(
    ("pricing", "cached_input"),
    [
        pytest.param({"input_cache_read": "0.0000005"}, 0.5, id="paid-cache-read"),
        pytest.param({"input_cache_read": "0.0"}, None, id="zero-cache-read"),
        pytest.param({"input_cache_write": "0.000001"}, None, id="paid-cache-write-only"),
        pytest.param(
            {"overrides": [{"min_prompt_tokens": 128000, "input_cache_write": "0.000001"}]},
            None,
            id="override-paid-cache-write-only",
        ),
    ],
)
def test_a_free_base_rate_with_a_paid_cache_read_is_priced(tmp_path, pricing, cached_input):
    """Regression (PR #124 bot review): a model whose prompt and completion rates are 0 but whose
    cached prompt tokens cost money was skipped as ``free``, so its cached calls got no estimate.
    It is priced, with its cache-read rate. Regression (PR #124 follow-up review): only rates the
    sheet applies count, so a paid cache-write rate alone (kept, never applied), at the base or in
    an override, leaves it ``free``; priced, it would cost exactly 0 per call. A zero cache-read
    rate leaves it ``free`` too (``cached_input`` None means skipped as ``free``)."""
    catalog = {
        "data": [
            {"id": "synthetic/anchor", "pricing": {"prompt": "0.000001", "completion": "0.000002"}},
            {"id": "synthetic/zero-base", "pricing": {"prompt": "0", "completion": "0", **pricing}},
        ]
    }
    args = setup(tmp_path, ["synthetic/anchor"], catalog, {"data": []})
    assert script().main([*args, "--all"]) == 0
    sheet = load_price_sheet(tmp_path / "prices" / "token-prices.v1.yaml")
    if cached_input is None:
        assert "synthetic/zero-base" not in sheet.models
        assert dict(sheet.skipped) == {"synthetic/zero-base": "free"}
    else:
        assert [(t.input, t.output, t.cached_input) for t in sheet.models["synthetic/zero-base"]] == [
            (0, 0, cached_input)
        ]
        assert dict(sheet.skipped) == {}
