"""The evaluated-model roster: every model the sandbox evaluated is priced, skipped or flagged.

Guards ``mailroom_dojo.run_layer.evaluated_models`` and the committed
``config/prices/evaluated-models.yaml``: no evaluated chat or Decisions API model is silently left
out of the price log. Inputs other than the committed files are synthetic.
"""

from __future__ import annotations

from typing import Any

import pytest

from dojo_testkit import REPOSITORY_ROOT
from mailroom_common.errors import ConfigError
from mailroom_dojo.run_layer import (
    load_backend_profiles,
    load_evaluated_models,
    load_price_sheet,
    newest_price_sheet,
    parse_evaluated_models,
    parse_price_sheet,
)

CONFIG = REPOSITORY_ROOT / "config"


def roster(**models: dict[str, Any]) -> dict[str, Any]:
    """A synthetic roster holding ``models``."""
    return {
        "schema": "mailroom.evaluated-models/v1",
        "source": "synthetic sandbox at 0000",
        "checked": "2026-12-07",
        "models": models,
    }


def entry(status: str = "priced", endpoint: str = "chat", **extra: Any) -> dict[str, Any]:
    return {
        "endpoint": endpoint,
        "roles": ["api_model"],
        "named_in": ["config/a.yaml"],
        "named_in_count": 1,
        "status": status,
        **extra,
    }


def sheet() -> Any:
    """A v2 sheet pricing one chat and one decisions model and skipping one free model."""
    details = {
        "canonical_slug": None,
        "context_length": None,
        "max_completion_tokens": None,
        "source": "synthetic",
        "checked": "2026-12-07",
    }
    tier = {"from_tokens_in": 0, "input": 1.0, "output": 0.0}
    return parse_price_sheet(
        {
            "schema": "mailroom.token-prices/v2",
            "version": 2,
            "currency": "USD",
            "per_tokens": 1_000_000,
            "source": "synthetic",
            "checked": "2026-12-07",
            "models": {
                "s/chat": {**details, "endpoint": "chat", "billing": "input_output", "tiers": [tier]},
                "s/decider": {**details, "endpoint": "decisions", "billing": "input_only", "tiers": [tier]},
            },
            "skipped": {"s/free": "free"},
        }
    )


def test_every_committed_roster_model_is_priced_skipped_or_flagged():
    """Coverage: each evaluated or configured model has the status the newest sheet bears out, the
    roster holds chat and decision models, and each role default of the OpenRouter profile is in it."""
    evaluated = load_evaluated_models(CONFIG / "prices" / "evaluated-models.yaml")
    _, newest = newest_price_sheet(CONFIG / "prices")
    assert newest is not None
    prices = load_price_sheet(newest)
    assert evaluated.uncovered(prices) == []
    assert {model.endpoint for model in evaluated.models.values()} == {"chat", "decisions"}
    openrouter = load_backend_profiles(CONFIG / "backends").profiles["openrouter"]
    named = {model for role in openrouter.role_models.values() for model in (role.model, *role.candidates)}
    assert named | set(openrouter.sandbox_considered) <= set(evaluated.models)
    flagged = [m for m, e in evaluated.models.items() if e.status == "not_in_catalog"]
    assert all(m not in prices.models for m in flagged)


@pytest.mark.parametrize(
    ("models", "problem"),
    [
        ({"s/gone": entry()}, "s/gone: roster says priced, the sheet does not price it"),
        ({"s/decider": entry()}, "s/decider: roster endpoint chat, sheet decisions"),
        ({"s/free": entry("skipped", reason="per_request_price")}, "s/free: roster says skipped"),
        ({"s/chat": entry("not_in_catalog", last_known=None)}, "s/chat: roster says not_in_catalog"),
    ],
    ids=["priced-but-gone", "wrong-endpoint", "wrong-skip-reason", "flagged-but-listed"],
)
def test_a_roster_status_the_sheet_does_not_bear_out_is_reported(models, problem):
    """Each way a roster can disagree with a sheet is named; agreeing entries report nothing."""
    agreeing = {
        "s/chat": entry(),
        "s/decider": entry(endpoint="decisions"),
        "s/free": entry("skipped", reason="free"),
        "s/old": entry("not_in_catalog", last_known=None),
    }
    assert parse_evaluated_models(roster(**agreeing)).uncovered(sheet()) == []
    found = parse_evaluated_models(roster(**{**agreeing, **models})).uncovered(sheet())
    assert len(found) == 1 and found[0].startswith(problem)


@pytest.mark.parametrize(
    ("spec", "path"),
    [
        (entry("retired"), "status"),
        (entry("skipped"), "for status 'skipped'"),
        (entry("skipped", reason="too_dear"), "reason"),
        (entry("not_in_catalog"), "for status 'not_in_catalog'"),
        (
            entry(
                "not_in_catalog",
                last_known={"input": -1, "output": 0, "source": "s", "checked": "2026-01-01"},
            ),
            r"last_known\.input",
        ),
        ({**entry(), "roles": ["oracle"]}, "roles"),
        ({**entry(), "named_in": []}, "named_in"),
        ({**entry(), "named_in_count": 0}, "named_in_count"),
        ({**entry(), "status": ["priced"]}, "status"),
        ({**entry(), "roles": ["api_model", "judge", "api_model"]}, "roles: .*twice"),
        (
            entry(
                "not_in_catalog",
                last_known={"input": 1, "output": 0, "source": "s", "checked": "2026-13-45"},
            ),
            r"last_known\.checked: must be an ISO date",
        ),
        (
            entry(
                "not_in_catalog",
                last_known={"input": 10**400, "output": 0, "source": "s", "checked": "2026-01-01"},
            ),
            r"last_known\.input",
        ),
        ({**entry(), "named_in": ["config/a\ud800.yaml"]}, r"named_in\[0\]: does not encode as UTF-8"),
        ({**entry(), "named_in_count": 10**5000}, "named_in_count"),
    ],
    ids=[
        "unknown-status",
        "skipped-without-reason",
        "unknown-reason",
        "flagged-without-last-known",
        "negative-last-price",
        "unknown-role",
        "named-nowhere",
        "count-below-paths",
        "list-for-status",
        "role-twice",
        "impossible-date",
        "last-price-too-big-for-a-float",
        "surrogate-in-a-path",
        "count-too-long-to-show",
    ],
)
def test_the_roster_loader_refuses_a_broken_entry(spec, path):
    """A roster entry with an unknown status, role or reason, a flagged model without its last known
    price (null allowed), or a bad count is refused, naming its path; so is a list where a word
    belongs, a lone surrogate and a number too large for a float or for a message (regression, D5
    part 2a review: these escaped as a raw ``TypeError``, ``UnicodeEncodeError``,
    ``OverflowError`` or ``ValueError``)."""
    with pytest.raises(ConfigError, match=path) as raised:
        parse_evaluated_models(roster(**{"s/m": spec}))
    str(raised.value).encode("utf-8")


@pytest.mark.parametrize(
    ("models", "message"),
    [
        ({1: entry(), "s/a": entry()}, "models: every key must be a string, got 1"),
        ({"s/m\ud800": entry()}, "models: key .* does not encode as UTF-8"),
        ({" ": entry(), "s/a": entry()}, "models: a model id must not be blank"),
    ],
    ids=["mixed-ids", "surrogate-in-an-id", "blank-id"],
)
def test_the_roster_loader_refuses_an_unreadable_model_id(models, message):
    """Regression (D5 part 2a review): a lone surrogate in a model id escaped as a raw
    ``UnicodeEncodeError`` when the roster was hashed; ids that are not text, and a blank id, are
    refused too."""
    with pytest.raises(ConfigError, match=message) as raised:
        parse_evaluated_models({**roster(), "models": models})
    str(raised.value).encode("utf-8")
