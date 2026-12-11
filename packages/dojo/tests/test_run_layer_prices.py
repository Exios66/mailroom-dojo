"""Issue #49 (D5): the v2 price sheet, the one OpenRouter price log for chat and decision models,
and the one rule every run-layer config loader keeps: a malformed file fails with ``ConfigError``.

Sheets are built here from dicts, apart from the test of the committed ``config/prices/`` files
in ``test_run_layer_backends.py``. No model call, no network, no real price.
"""

from __future__ import annotations

import datetime
from typing import Any

import pytest
import yaml
from hypothesis import assume, given
from hypothesis import strategies as st

from mailroom_common.errors import ConfigError
from mailroom_common.yamlio import loads_yaml
from mailroom_dojo.run_layer import parse_backend_profile, parse_evaluated_models, parse_price_sheet
from mailroom_dojo.run_layer.prices import unreadable

MODEL = "synthetic/model-a"


#: The per-model keys a v2 sheet needs besides ``tiers``.
V2_DETAILS: dict[str, Any] = {
    "endpoint": "chat",
    "billing": "input_output",
    "canonical_slug": None,
    "context_length": None,
    "max_completion_tokens": None,
    "source": "catalog",
    "checked": "2026-12-07",
}


def _v2(**change: Any) -> dict[str, Any]:
    tier = {"from_tokens_in": 0, "input": 1.0, "output": 2.0, "cache_write": 1.25}
    sheet = {
        "schema": "mailroom.token-prices/v2",
        "version": 2,
        "currency": "USD",
        "per_tokens": 1_000_000,
        "source": "synthetic catalog",
        "checked": "2026-12-07",
        "models": {MODEL: {**V2_DETAILS, "tiers": [tier]}},
    }
    sheet.update(change)
    return sheet


@pytest.mark.parametrize(
    ("sheet", "path"),
    [
        (_v2(checked="7 Dec 2026"), "checked"),
        (_v2(models={MODEL: {"tiers": [{"from_tokens_in": 0, "input": 1, "output": 1}]}}), f"models.{MODEL}"),
        (
            _v2(
                models={
                    MODEL: {
                        **V2_DETAILS,
                        "tiers": [{"from_tokens_in": 0, "input": 1, "output": 1, "cache_write": -1}],
                    }
                }
            ),
            "cache_write",
        ),
        ({**_v2(), "schema": "mailroom.token-prices/v1"}, "unknown keys"),
        (_v2(skipped={"synthetic/router": "too_expensive"}), "skipped.synthetic/router"),
        (_v2(skipped={MODEL: "free"}), "also priced"),
        (
            _v2(
                models={
                    MODEL: {
                        **V2_DETAILS,
                        "endpoint": "embeddings",
                        "tiers": [{"from_tokens_in": 0, "input": 1, "output": 0}],
                    }
                }
            ),
            "endpoint",
        ),
        (
            _v2(
                models={
                    MODEL: {
                        **V2_DETAILS,
                        "billing": "input_only",
                        "tiers": [{"from_tokens_in": 0, "input": 1, "output": 2}],
                    }
                }
            ),
            "input_only",
        ),
        (
            _v2(
                models={
                    MODEL: {
                        **V2_DETAILS,
                        "endpoint": "decisions",
                        "tiers": [{"from_tokens_in": 0, "input": 1, "output": 0}],
                    }
                }
            ),
            r"billing: the decisions endpoint bills input_only, got 'input_output'",
        ),
        (
            _v2(
                models={
                    MODEL: {
                        **V2_DETAILS,
                        "context_length": 0,
                        "tiers": [{"from_tokens_in": 0, "input": 1, "output": 0}],
                    }
                }
            ),
            "context_length",
        ),
        (_v2(checked="2026-99-99"), "checked: must be an ISO date"),
        (_v2(checked="2026-13-45"), "checked: must be an ISO date"),
        (_v2(skipped={" ": "free"}), "skipped: a model id must not be blank"),
        (_v2(source="catalog \ud800"), "source: does not encode as UTF-8"),
        (_v2(currency=10**5000), r"currency: .*2\*\*53"),
    ],
    ids=[
        "date",
        "model-without-source",
        "negative-cache-write",
        "v1-with-v2-keys",
        "skip-reason",
        "priced-and-skipped",
        "unknown-endpoint",
        "input-only-charging-output",
        "decisions-billed-on-output",
        "zero-context",
        "date-out-of-range",
        "month-out-of-range",
        "blank-skipped-id",
        "surrogate-in-a-source",
        "number-too-long-to-show",
    ],
)
def test_a_v2_sheet_states_its_sources_and_v1_stays_strict(sheet, path):
    """v2 needs a source and an ISO check date on the sheet and each model, a known endpoint and
    billing (an input-only model charges no output), positive limits, and a skipped model a known
    reason and no price; v1 takes no v2 key. Regression (D5 part 2a review): a lone surrogate in a
    value and a number too long to show escaped as a raw ``UnicodeEncodeError`` or ``ValueError``."""
    with pytest.raises(ConfigError, match=path) as raised:
        parse_price_sheet(sheet)
    str(raised.value).encode("utf-8")


def test_a_v2_cache_write_rate_and_unapplied_prices_are_kept_but_not_applied():
    """The record has no cache-write count, so the rate is read but never changes a price; the
    catalog prices the sheet does not apply (``not_applied``) are kept on the model's info for the
    reader and the spend gate (D5 part 2a review), empty when the sheet lists none."""
    sheet = parse_price_sheet(_v2())
    assert sheet.info[MODEL].not_applied == ()
    tier = {"from_tokens_in": 0, "input": 1.0, "output": 2.0, "cache_write": 1.25}
    listed = parse_price_sheet(
        _v2(models={MODEL: {**V2_DETAILS, "not_applied": ["image", "web_search"], "tiers": [tier]}})
    )
    assert listed.info[MODEL].not_applied == ("image", "web_search")
    assert sheet.models[MODEL][0].cache_write == 1.25
    assert sheet.price(MODEL, 1000, 100, None) == (pytest.approx((1000 * 1.0 + 100 * 2.0) / 1e6), None)
    assert sheet.provenance()["schema"] == "mailroom.token-prices/v2"


def test_a_decisions_model_is_priced_on_its_input_tokens_only():
    """An ``input_only`` model (the Decisions API) costs its prompt tokens alone: the output count
    is not charged and need not be reported; a chat model still needs both counts."""
    decisions = {**V2_DETAILS, "endpoint": "decisions", "billing": "input_only"}
    sheet = parse_price_sheet(
        _v2(
            models={
                MODEL: {**V2_DETAILS, "tiers": [{"from_tokens_in": 0, "input": 1.0, "output": 2.0}]},
                "synthetic/decider": {
                    **decisions,
                    "tiers": [{"from_tokens_in": 0, "input": 0.1, "output": 0}],
                },
            }
        )
    )
    assert sheet.info["synthetic/decider"].billing == "input_only"
    assert sheet.price("synthetic/decider", 10_000, 500, None) == (pytest.approx(10_000 * 0.1 / 1e6), None)
    assert sheet.price("synthetic/decider", 10_000, None, None) == (pytest.approx(10_000 * 0.1 / 1e6), None)
    assert sheet.price("synthetic/decider", None, 500, None) == (None, "not_reported_by_backend")
    assert sheet.price(MODEL, 10_000, None, None) == (None, "not_reported_by_backend")


_V1: dict[str, Any] = {
    "schema": "mailroom.token-prices/v1",
    "version": 1,
    "currency": "USD",
    "per_tokens": 1_000_000,
    "models": {MODEL: {"tiers": [{"from_tokens_in": 0, "input": 1.0, "output": 2.0}]}},
}


@pytest.mark.parametrize("raw", [_V1, _v2()], ids=["v1", "v2-chat"])
@pytest.mark.parametrize("model", ["x/y", None], ids=["unlisted-model", "no-model"])
def test_a_missing_output_count_is_named_before_an_unknown_model(raw, model):
    """Regression (D5 part 2a, second review): with no output count and a model the sheet does not
    list (or none recorded), ``price`` said ``no_price_for_model`` where develop said
    ``not_reported_by_backend``, against ``MISSING_REASON_PRIORITY``. An unreported count is named
    first unless the model is priced ``input_only``, as before v2."""
    assert parse_price_sheet(raw).price(model, 10, None, 0) == (None, "not_reported_by_backend")


# --- every config loader of the run layer fails only with ConfigError (D5 part 2a review) -------

#: Values a hand-edited or hostile YAML file can put anywhere: wrong types, a lone surrogate,
#: numbers too large to show or to become a float, non-finite floats, a date, nested shapes.
_HOSTILE: list[Any] = [
    None, True, 0, -1, 10**400, -(10**400), float("nan"), float("inf"), "", " ", "\ud800",
    "chat", ["chat"], [], {}, {1: "x"}, {"\ud800": 1}, datetime.date(2026, 12, 7),
]  # fmt: skip
_TIER = {"from_tokens_in": 0, "input": 0.1, "output": 0, "cached_input": 0.01, "cache_write": 0.2}
_VALID: dict[str, Any] = {
    "sheet": _v2(
        models={MODEL: {**V2_DETAILS, "not_applied": ["web_search"], "tiers": [_TIER]}},
        skipped={"synthetic/free": "free"},
    ),
    "profile": {
        "schema": "mailroom.backend-profile/v1",
        "name": "p",
        "description": "synthetic",
        "provider": "p",
        "base_url": "https://example.invalid/api",
        "base_url_env": "P_BASE_URL",
        "api_key_env": "P_KEY",
        "default_model": "m",
        "judge_model": None,
        "api_models": ["m"],
        "sandbox_considered": ["m"],
        "endpoints": {"chat": {"path": "/x", "billing": "input_output"}},
        "role_models": {"default": {"model": "m", "endpoint": "chat", "source": "s", "candidates": ["n"]}},
        "price_sheet": None,
    },
    "roster": {
        "schema": "mailroom.evaluated-models/v1",
        "source": "synthetic",
        "checked": "2026-12-07",
        "models": {
            "s/gone": {
                "endpoint": "chat",
                "roles": ["api_model"],
                "named_in": ["config/a.yaml"],
                "named_in_count": 1,
                "status": "not_in_catalog",
                "last_known": {"input": 1, "output": 2.5, "source": "s", "checked": "2026-01-01"},
            },
            "s/free": {
                "endpoint": "chat",
                "roles": ["judge"],
                "named_in": ["config/b.yaml"],
                "named_in_count": 2,
                "status": "skipped",
                "reason": "free",
            },
        },
    },
}
_PARSERS = {"sheet": parse_price_sheet, "profile": parse_backend_profile, "roster": parse_evaluated_models}


def _slots(value: Any, path: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    """Every path to a value (a mapping key or a list index) inside ``value``."""
    found = []
    children = (
        value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()
    )
    for key, child in children:
        found.append((*path, key))
        found.extend(_slots(child, (*path, key)))
    return found


def _changed(raw: Any, path: tuple[Any, ...], hostile: Any, rename: bool) -> Any:
    """A deep copy of ``raw`` with the value at ``path`` replaced (or its key renamed) by ``hostile``."""
    if not path:
        return hostile
    head, rest = path[0], path[1:]
    if isinstance(raw, list):
        return [
            _changed(item, rest, hostile, rename) if index == head else item for index, item in enumerate(raw)
        ]
    if rename and not rest and isinstance(raw, dict) and not isinstance(hostile, (list, dict)):
        return {(hostile if key == head else key): item for key, item in raw.items()}
    return {key: _changed(item, rest, hostile, rename) if key == head else item for key, item in raw.items()}


@pytest.mark.parametrize("kind", sorted(_VALID))
@given(data=st.data())
def test_a_config_loader_fails_only_with_a_config_error(kind, data):
    """Property (regression, D5 part 2a review): whatever single value or key of a valid sheet,
    profile or roster is replaced by a hostile one, its loader returns or raises ``ConfigError``
    with a message that encodes as UTF-8; never a raw ``TypeError``, ``UnicodeEncodeError``,
    ``OverflowError`` or ``ValueError``."""
    raw = _VALID[kind]
    _PARSERS[kind](raw)
    path = data.draw(st.sampled_from(_slots(raw)), label="path")
    hostile = data.draw(st.sampled_from(_HOSTILE), label="hostile")
    changed = _changed(raw, path, hostile, data.draw(st.booleans(), label="rename"))
    # A draw that puts a value back in its own place tests nothing; repr, not ==, so True for 1
    # counts as a change. If no edit ever changed the file, Hypothesis fails its health check.
    assume(repr(changed) != repr(raw))
    try:
        _PARSERS[kind](changed)
    except ConfigError as error:
        str(error).encode("utf-8")


@pytest.mark.parametrize("kind", sorted(_VALID))
def test_the_hostile_edits_reach_the_loader(kind):
    """Positive control for the property above (D5 part 2a, second review): an edit made by
    ``_changed`` is one the loader sees and refuses. A number for the schema, and the schema key
    renamed to a number, are each refused with ``ConfigError``; the valid file loads."""
    raw = _VALID[kind]
    _PARSERS[kind](raw)
    for rename in (False, True):
        changed = _changed(raw, ("schema",), 0, rename)
        assert repr(changed) != repr(raw)
        with pytest.raises(ConfigError):
            _PARSERS[kind](changed)


def _self_containing(shape: str) -> Any:
    """A list that holds itself, directly (``&x [*x]``) or through a mapping inside it
    (``&x [{again: *x}]``), as a YAML anchor and alias can make one. A mapping that holds itself
    directly (``&x {again: *x}``) is not built: the YAML loader refuses it as an unconstructable
    recursive node. ``yaml-text`` is the mapping-in-list shape parsed from YAML text, the input
    a loader really meets."""
    if shape == "yaml-text":
        return loads_yaml("loop: &x [{again: *x}]\n")["loop"]
    loop: list[Any] = []
    loop.append(loop if shape == "list" else {"again": loop})
    return loop


@pytest.mark.parametrize("shape", ["list", "mapping-in-list", "yaml-text"])
@pytest.mark.parametrize("kind", sorted(_VALID))
def test_a_config_that_contains_itself_is_refused(kind, shape):
    """Regression (PR #124 bot review): the loaders' plain-YAML check walked a list or mapping
    that holds itself forever, so one alias loop in a sheet, profile or roster hung every load.
    It is refused with ``ConfigError``; a timer stops the walk, so a regression fails, not hangs."""
    import signal

    def stop(signum: int, frame: Any) -> None:
        raise TimeoutError("the loader never finished on a config that holds itself")

    changed = _changed(_VALID[kind], ("schema",), _self_containing(shape), False)
    previous = signal.signal(signal.SIGALRM, stop)
    signal.setitimer(signal.ITIMER_REAL, 2)
    try:
        with pytest.raises(ConfigError, match="itself"):
            _PARSERS[kind](changed)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def _alias_bomb() -> str:
    """YAML text of under 500 bytes whose aliases reuse each list ten times, nine levels deep: a
    walk that follows every alias meets about 10**9 values, though the parsed file holds 9 lists."""
    lines = ["a0: &a0 [1,1,1,1,1,1,1,1,1,1]"]
    lines += [f"a{i}: &a{i} [" + ",".join([f"*a{i - 1}"] * 10) + "]" for i in range(1, 9)]
    return "\n".join(lines) + "\n"


@pytest.mark.parametrize("kind", sorted(_VALID))
def test_a_config_that_expands_too_far_is_refused(kind):
    """Regression (PR #124 follow-up review): the plain-YAML check walked an alias each time it
    was reused, so a 463-byte alias bomb hung every sheet, profile and roster load. Past a budget
    of values walked it is refused with ``ConfigError``; a timer turns a regression into a failure."""
    import signal

    text = yaml.safe_dump(_VALID[kind], sort_keys=False) + _alias_bomb()
    assert len(_alias_bomb()) < 500
    raw = loads_yaml(text)

    def stop(signum: int, frame: Any) -> None:
        raise TimeoutError("the loader never finished on an alias bomb")

    previous = signal.signal(signal.SIGALRM, stop)
    signal.setitimer(signal.ITIMER_REAL, 5)
    try:
        with pytest.raises(ConfigError, match="more than 100000 values"):
            _PARSERS[kind](raw)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def test_the_same_mapping_twice_is_not_a_loop():
    """Positive control for the test above: a YAML alias may reuse one mapping in two places
    (``a: &x {...}`` then ``b: *x``) without a loop; only a value inside its own walk is refused."""
    shared = {"input": 1.0}
    assert unreadable({"a": shared, "b": [shared, shared]}) is None


def test_a_node_too_wide_to_walk_is_refused_before_its_items_are_queued():
    """Regression (PR #127 review): the walk queued every item of a mapping or list before it
    counted them against the budget, so one very wide node filled the queue first. A node whose
    items would pass the budget is refused at its own path, before any item is queued."""
    found = unreadable({"wide": [0] * 100_001})
    assert found is not None
    assert found[0] == "wide"
    assert "more than 100000 values" in found[1]
