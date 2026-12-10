"""Shared helpers for the launcher's tests: a registry file of the test's own, in ``tmp_path``."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from mailroom_common.yamlio import load_yaml, loads_yaml
from mailroom_launcher import cli, registry
from mailroom_launcher.registry import default_registry_path

__all__ = ["committed_registry_data", "use_registry", "write_registry"]


def committed_registry_data() -> dict[str, object]:
    """The committed registry as plain data, to copy and change in a test."""
    data = load_yaml(default_registry_path())
    assert isinstance(data, dict)
    return data


def write_registry(root: Path, data: dict[str, object]) -> Path:
    """Write ``data`` as ``<root>/config/commands/registry.v1.yaml`` (JSON is valid YAML)."""
    import json

    path = root / "config" / "commands" / "registry.v1.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1), encoding="utf-8")
    assert loads_yaml(path.read_text(encoding="utf-8")) == data
    return path


@pytest.fixture
def use_registry(monkeypatch: pytest.MonkeyPatch) -> Iterator[object]:
    """Point the launcher at a registry file; the cached registry is dropped before and after."""

    def point(path: Path) -> None:
        monkeypatch.setattr(registry, "default_registry_path", lambda: path)
        monkeypatch.setattr(cli, "default_registry_path", lambda: path)
        cli._registry.cache_clear()

    cli._registry.cache_clear()
    yield point
    cli._registry.cache_clear()
