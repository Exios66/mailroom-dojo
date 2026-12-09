"""Issue #49 (D5): backend profiles, the deployment defaults and the committed price log agree.

Profiles are built here from dicts, apart from the test of the committed ``config/backends/`` and
``config/prices/`` files. No model call, no network, no real price.
"""

from __future__ import annotations

from typing import Any

import pytest
import yaml

from dojo_testkit import REPOSITORY_ROOT
from mailroom_common.errors import ConfigError
from mailroom_dojo.run_layer import (
    load_backend_profiles,
    load_price_sheet,
    newest_price_sheet,
    parse_backend_profile,
)


def profile_raw(name: str) -> dict[str, Any]:
    return {
        "schema": "mailroom.backend-profile/v1",
        "name": name,
        "description": "synthetic",
        "provider": name,
        "base_url": None,
        "base_url_env": None,
        "api_key_env": "SYNTHETIC_KEY",
        "default_model": None,
        "judge_model": None,
        "api_models": ["s/model"],
        "price_sheet": None,
    }


@pytest.mark.parametrize(
    ("change", "path"),
    [
        ({"api_key_env": "sk-or-v1-0000"}, "api_key_env"),
        ({"default_model": 7}, "default_model"),
        ({"extra": 1}, "unknown keys"),
        ({"sandbox_considered": ["a", "a"]}, "sandbox_considered"),
        ({1: "x", "zz": "y"}, "<profile>: every key must be a string, got 1"),
        (
            {
                "endpoints": {"chat": {"path": "/x", "billing": "input_output"}},
                "role_models": {"r": {"model": "m", "endpoint": ["chat"], "source": "s"}},
            },
            r"role_models\.r\.endpoint",
        ),
        ({"name": "p\ud800"}, r"<profile>\.name: does not encode as UTF-8"),
        (
            {
                "endpoints": {"chat": {"path": "/x", "billing": "input_output"}},
                "role_models": {"r\ud800": {"model": "m", "endpoint": "chat", "source": "s"}},
            },
            r"role_models: key .* does not encode as UTF-8",
        ),
        ({"description": 10**5000}, r"<profile>\.description: .*2\*\*53"),
    ],
    ids=[
        "key-value-not-name",
        "model-not-text",
        "unknown-key",
        "considered-twice",
        "mixed-keys",
        "list-for-role-endpoint",
        "surrogate-in-name",
        "surrogate-in-role-key",
        "number-too-long-to-show",
    ],
)
def test_the_profile_loader_refuses_a_broken_profile(change, path):
    """A broken backend profile is refused with a ``ConfigError`` naming its path, never a raw
    ``TypeError``, ``UnicodeEncodeError`` or ``ValueError`` (regression, D5 part 2a review: mixed
    keys, a list for a role's endpoint, a lone surrogate and a huge number escaped raw); a key
    variable holds a name, never a key. The message itself encodes as UTF-8."""
    with pytest.raises(ConfigError, match=path) as raised:
        parse_backend_profile({**profile_raw("p"), **change})
    str(raised.value).encode("utf-8")


def test_a_profile_folder_is_checked_whole(tmp_path):
    """A profile named unlike its file and a default with no profile are refused, and so is a
    default that is not a profile name (regression, D5 part 2a second review: a list or mapping
    there escaped as a raw ``TypeError``)."""

    def write(name: str, data: Any) -> None:
        (tmp_path / name).write_text(yaml.safe_dump(data), encoding="utf-8")

    write("default.yaml", {"schema": "mailroom.backend-default/v1", "default": "a"})
    write("a.yaml", profile_raw("a"))
    assert load_backend_profiles(tmp_path).default == "a"
    write("b.yaml", profile_raw("not-b"))
    with pytest.raises(ConfigError, match="file name"):
        load_backend_profiles(tmp_path)
    write("b.yaml", profile_raw("b"))
    write("default.yaml", {"schema": "mailroom.backend-default/v1", "default": "openrouter"})
    with pytest.raises(ConfigError, match="names no profile"):
        load_backend_profiles(tmp_path)
    for default in (["a"], {"a": 1}):
        write("default.yaml", {"schema": "mailroom.backend-default/v1", "default": default})
        with pytest.raises(ConfigError, match=r"default\.yaml\.default: must be a profile name"):
            load_backend_profiles(tmp_path)


def test_a_profile_keeps_what_the_launcher_will_read_and_the_folder_finds_it_by_label(tmp_path):
    """A loaded profile keeps its key and base URL variable names, base URL, judge model and price
    sheet (the launcher will read them, project 6); ``get`` finds a profile by a run header's
    backend label (None for an unknown one) and ``provenance`` gives each profile's content hash,
    which changes when the file does."""
    raw = {
        **profile_raw("a"),
        "base_url": "https://example.invalid/api",
        "base_url_env": "A_BASE_URL",
        "judge_model": "s/judge",
        "api_models": ["s/model", "s/judge", "s/other"],
        "price_sheet": "config/prices/token-prices.v9.yaml",
    }
    (tmp_path / "default.yaml").write_text(
        yaml.safe_dump({"schema": "mailroom.backend-default/v1", "default": "a"}), encoding="utf-8"
    )
    (tmp_path / "a.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")
    (tmp_path / "b.yaml").write_text(yaml.safe_dump(profile_raw("b")), encoding="utf-8")
    backends = load_backend_profiles(tmp_path)
    found = backends.get("a")
    assert found is not None and backends.get("c") is None
    assert (found.api_key_env, found.base_url_env, found.base_url, found.judge_model, found.price_sheet) == (
        "SYNTHETIC_KEY",
        "A_BASE_URL",
        "https://example.invalid/api",
        "s/judge",
        "config/prices/token-prices.v9.yaml",
    )
    before = backends.provenance()
    assert list(before) == ["a", "b"] and before["a"] == found.content_hash != before["b"]
    (tmp_path / "a.yaml").write_text(yaml.safe_dump({**raw, "judge_model": "s/other"}), encoding="utf-8")
    after = load_backend_profiles(tmp_path).provenance()
    assert after["a"] != before["a"] and after["b"] == before["b"]


def test_a_profile_may_leave_its_models_open_and_name_the_considered_ones():
    """``api_models: null`` means any priced model; ``sandbox_considered`` is kept but never a limit."""
    profile = parse_backend_profile({**profile_raw("p"), "api_models": None, "sandbox_considered": ["m"]})
    assert (profile.api_models, profile.sandbox_considered) == (None, ("m",))


_CHAT = {"chat": {"path": "/x", "billing": "input_output"}}


@pytest.mark.parametrize(
    ("change", "path"),
    [
        ({"default_model": "s/other"}, r"<profile>\.default_model: .*not in api_models"),
        ({"judge_model": "s/other"}, r"<profile>\.judge_model: .*not in api_models"),
        (
            {
                "endpoints": _CHAT,
                "role_models": {"reviewer": {"model": "s/other", "endpoint": "chat", "source": "s"}},
            },
            r"<profile>\.role_models\.reviewer\.model: .*not in api_models",
        ),
    ],
    ids=["default-model", "judge-model", "role-model"],
)
def test_a_closed_model_list_must_allow_the_profiles_own_models(change, path):
    """Regression (PR #124 bot review): with ``api_models`` a closed list, a default, judge or role
    model outside it was accepted, so a profile could name a model it forbids. Each is refused with
    its path; the same models under ``api_models: null``, and listed ones, load."""
    with pytest.raises(ConfigError, match=path):
        parse_backend_profile({**profile_raw("p"), **change})
    assert parse_backend_profile({**profile_raw("p"), **change, "api_models": None}).api_models is None
    listed = parse_backend_profile({**profile_raw("p"), **change, "api_models": ["s/model", "s/other"]})
    assert listed.api_models == ("s/model", "s/other")


@pytest.mark.parametrize(
    ("change", "path"),
    [
        ({"endpoints": {"embeddings": {"path": "/x", "billing": "input_output"}}}, "endpoints"),
        ({"endpoints": {"chat": {"path": "/x", "billing": "per_request"}}}, r"chat\.billing"),
        (
            {"endpoints": {"decisions": {"path": "/x", "billing": "input_output"}}},
            r"decisions\.billing: the decisions endpoint bills input_only",
        ),
        ({"api_models": []}, r"api_models: an empty list allows no model"),
        (
            {"role_models": {"reviewer": {"model": "m", "endpoint": "decisions", "source": "s"}}},
            r"reviewer\.endpoint",
        ),
        (
            {
                "endpoints": {"chat": {"path": "/x", "billing": "input_output"}},
                "role_models": {"default": {"model": "other", "endpoint": "chat", "source": "s"}},
            },
            r"default\.model",
        ),
        (
            {
                "judge_model": "s/judge",
                "endpoints": {"chat": {"path": "/x", "billing": "input_output"}},
                "role_models": {"judge": {"model": "s/other", "endpoint": "chat", "source": "s"}},
            },
            r"judge\.model: must equal judge_model",
        ),
    ],
    ids=[
        "unknown-endpoint",
        "unknown-billing",
        "decisions-billed-on-output",
        "empty-model-list",
        "role-on-undeclared-endpoint",
        "default-disagrees",
        "judge-disagrees",
    ],
)
def test_the_profile_loader_refuses_a_broken_deployment_default(change, path):
    """Endpoints use the price sheet's vocabularies, a role routes only to a declared endpoint, and
    the default and judge roles agree with ``default_model`` and ``judge_model``."""
    with pytest.raises(ConfigError, match=path):
        parse_backend_profile({**profile_raw("p"), **change})


def test_the_committed_backends_and_newest_sheet_agree():
    """OpenRouter is the default and may call any priced model, not only the sandbox's 16; its
    profile is priced with the newest sheet in ``config/prices/`` (a new sheet the profile does not
    name is caught here); that sheet prices both catalogs with each price's source, the sandbox's
    16 included; each role's default model is priced on the endpoint the profile routes it to,
    billed as that endpoint bills."""
    config = REPOSITORY_ROOT / "config"
    backends = load_backend_profiles(config / "backends")
    assert backends.default == "openrouter"
    assert set(backends.profiles) == {"openrouter", "modal-vllm", "compose", "local"}
    openrouter = backends.profiles["openrouter"]
    number, newest = newest_price_sheet(config / "prices")
    assert newest is not None and openrouter.price_sheet == newest.relative_to(REPOSITORY_ROOT).as_posix()
    sheet = load_price_sheet(newest)
    assert (sheet.version, sheet.schema) == (number, "mailroom.token-prices/v2")
    assert openrouter.api_models is None and len(openrouter.sandbox_considered) == 16
    # PR #124 review: Compose calls the models its run spec names, so its list is open, not empty.
    assert backends.profiles["compose"].api_models is None
    assert set(openrouter.sandbox_considered) < set(sheet.models) and len(sheet.models) > 400
    assert {openrouter.default_model, "deepseek/deepseek-v4-flash"} <= set(sheet.models)
    assert dict(sheet.skipped) and not set(dict(sheet.skipped)) & set(sheet.models)
    assert set(sheet.info) == set(sheet.models) and all(found.source for found in sheet.info.values())
    assert openrouter.default_model is not None
    rates = sheet.tier(openrouter.default_model, 1000)  # the sheet's own rates, never a literal
    assert sheet.price(openrouter.default_model, 1000, 100, None) == (
        pytest.approx((1000 * rates.input + 100 * rates.output) / sheet.per_tokens),
        None,
    )
    assert load_price_sheet(config / "prices" / "token-prices.v1.yaml").version == 1
    assert {info.endpoint for info in sheet.info.values()} == {"chat", "decisions"}
    assert set(openrouter.role_models) >= {"default", "judge", "decision_reviewer", "extraction_gate"}
    for role in openrouter.role_models.values():
        for model in (role.model, *role.candidates):
            info = sheet.info[model]
            assert (info.endpoint, info.billing) == (
                role.endpoint,
                openrouter.endpoints[role.endpoint].billing,
            ), model
