"""The threshold registry: every number the workspace decides with, in one file.

``config/thresholds.yaml`` (threshold method design, section 2) lists each decision number
once, under a stable dotted id ``<section>.<key>``:

- **owner-set** entries (sections ``costs``, ``method``, ``measures``, ``policy`` and
  ``targets``) carry a ``value`` (a number or a list of numbers), a one-line ``reason`` and an
  optional ``provisional`` flag. A number that lives in another config file names it with
  ``source`` (a path from the workspace root) and ``key`` (a dotted key in that file), and
  :func:`check_sources` reports any drift; a number a design document sets, with no file
  holding it yet, names that document with ``source_doc``;
- **fitted** entries (section ``fitted``) name how a fit produces them (``per``, ``fit``,
  ``score``) and hold no value.

The loader refuses an owner-set entry without a reason, an unknown section and an incomplete
fitted entry, each as a :class:`~mailroom_common.errors.ConfigError` naming the entry. This
module is domain-free: it knows nothing of classes, clients or the fit itself.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator

from mailroom_common.config import ConfigModel, load_config
from mailroom_common.errors import ConfigError
from mailroom_common.hashing import sha256_file
from mailroom_common.yamlio import loads_yaml

__all__ = [
    "CostEntry",
    "Costs",
    "FittedEntry",
    "OwnerEntry",
    "Registry",
    "check_sources",
    "load_registry",
    "registry_sha256",
]

SCHEMA = "mailroom.thresholds/v1"
OWNER_SECTIONS = ("costs", "method", "measures", "policy", "targets")

_DOTTED = re.compile(r"^[a-z0-9_]+(\.[a-z0-9_]+)*$")


def _dotted_key(text: str, what: str) -> str:
    if not _DOTTED.fullmatch(text):
        raise ValueError(f"{what} {text!r} is not a dotted key (lowercase words joined by dots)")
    return text


class OwnerEntry(ConfigModel):
    """An owner-set number: its value, why it is what it is, and where else it lives."""

    value: float | list[float]
    reason: str = ""
    provisional: bool = False
    source: str | None = None
    key: str | None = None
    source_doc: str | None = None

    @field_validator("key")
    @classmethod
    def _key_is_dotted(cls, value: str | None) -> str | None:
        return None if value is None else _dotted_key(value, "key")

    @model_validator(mode="after")
    def _one_kind_of_source(self) -> OwnerEntry:
        if (self.source is None) != (self.key is None):
            raise ValueError("source and key go together: a source file needs the dotted key of the value")
        if self.source is not None and self.source_doc is not None:
            raise ValueError("name either a source file and key or a source_doc, not both")
        return self


class CostEntry(OwnerEntry):
    """A cost in review units, with the values the fit's sweep tries."""

    sweep: list[float] = Field(default_factory=list)


class Costs(ConfigModel):
    """The ``costs`` section: its ``units`` word and one entry per cost.

    In the file the entries sit beside ``units``; they are gathered into ``entries`` here.
    """

    units: Literal["review"]
    entries: dict[str, CostEntry] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _gather_entries(cls, data: Any) -> Any:
        if isinstance(data, dict) and "entries" not in data:
            rest = {key: value for key, value in data.items() if key != "units"}
            return {"units": data.get("units"), "entries": rest}
        return data


class FittedEntry(ConfigModel):
    """A number the fit command produces: per what, by which fit, from which score."""

    per: Literal["class"]
    fit: Literal["cost_min"]
    score: str = Field(min_length=1)
    reason: str = ""


class Registry(ConfigModel):
    """``config/thresholds.yaml``, validated. Every entry id is ``<section>.<key>``."""

    schema_: Literal["mailroom.thresholds/v1"] = Field(alias="schema")
    costs: Costs
    method: dict[str, OwnerEntry]
    fitted: dict[str, FittedEntry]
    measures: dict[str, OwnerEntry]
    policy: dict[str, OwnerEntry]
    targets: dict[str, OwnerEntry]

    @model_validator(mode="after")
    def _ids_and_reasons(self) -> Registry:
        keys = [(section, key) for section, entries in self._owner_sections() for key in entries]
        keys += [("fitted", key) for key in self.fitted]
        for section, key in keys:
            _dotted_key(key, f"{section} entry")
        missing = [entry_id for entry_id, entry in self.owner_entries().items() if not entry.reason.strip()]
        if missing:
            raise ValueError("owner-set entries need a one-line reason: " + ", ".join(missing))
        return self

    def _owner_sections(self) -> tuple[tuple[str, dict[str, OwnerEntry]], ...]:
        return (
            ("costs", dict(self.costs.entries)),
            ("method", self.method),
            ("measures", self.measures),
            ("policy", self.policy),
            ("targets", self.targets),
        )

    def owner_entries(self) -> dict[str, OwnerEntry]:
        """Every owner-set entry by full id, sections in file-format order, keys sorted within each."""
        sections = self._owner_sections()
        return {f"{section}.{key}": entry for section, entries in sections for key, entry in entries.items()}

    def fitted_ids(self) -> list[str]:
        """The full ids of the fitted entries, sorted."""
        return [f"fitted.{key}" for key in self.fitted]

    def value(self, entry_id: str) -> float | list[float]:
        """The value of an owner-set entry (a list for a list of numbers).

        A fitted id, a section's ``units`` word or an id the registry does not hold is a
        :class:`ConfigError`: a decision number nobody registered is never read.
        """
        entry = self.owner_entries().get(entry_id)
        if entry is None:
            raise ConfigError("no owner-set entry with this id in the threshold registry", entry=entry_id)
        return list(entry.value) if isinstance(entry.value, list) else entry.value

    def provisional_ids(self) -> list[str]:
        """The ids of every entry marked ``provisional: true``, sorted."""
        return sorted(entry_id for entry_id, entry in self.owner_entries().items() if entry.provisional)


def load_registry(path: str | Path) -> Registry:
    """Load and validate a threshold registry file (strict YAML or JSON)."""
    return load_config(path, Registry)


def registry_sha256(path: str | Path) -> str:
    """SHA-256 of the registry file's bytes, the hash a fit records as its input."""
    return sha256_file(path)


_UNREADABLE = object()


def _read_source(path: Path) -> Any:
    try:
        return loads_yaml(path.read_text(encoding="utf-8"), source=str(path))
    except (OSError, UnicodeDecodeError, ConfigError):
        return _UNREADABLE


def _lookup(data: Any, key: str) -> tuple[bool, Any]:
    for part in key.split("."):
        if not isinstance(data, dict) or part not in data:
            return False, None
        data = data[part]
    return True, data


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _as_value(value: Any) -> float | list[float] | None:
    """A file value in the registry's shape, or None when it is not a number or list of numbers."""
    if _is_number(value):
        return float(value)
    if isinstance(value, list) and value and all(_is_number(item) for item in value):
        return [float(item) for item in value]
    return None


def check_sources(registry: Registry, root: Path) -> list[str]:
    """One message per ``source`` entry whose file value differs from the registry's.

    ``root`` is the directory the ``source`` paths are relative to (the workspace root). A
    file that cannot be read, a missing key or a value that is not a number (or a list of
    numbers) is reported as well; nothing is raised. An empty list means every source agrees.
    """
    files: dict[str, Any] = {}
    messages: list[str] = []
    for entry_id, entry in registry.owner_entries().items():
        if entry.source is None or entry.key is None:
            continue
        if entry.source not in files:
            files[entry.source] = _read_source(root / entry.source)
        data = files[entry.source]
        if data is _UNREADABLE:
            messages.append(f"{entry_id}: cannot read {entry.source}")
            continue
        found, raw = _lookup(data, entry.key)
        if not found:
            messages.append(f"{entry_id}: {entry.source} has no key {entry.key}")
            continue
        in_file = _as_value(raw)
        if in_file is None:
            messages.append(f"{entry_id}: {entry.source} {entry.key} is not a number: {raw!r}")
            continue
        registered = registry.value(entry_id)
        if in_file != registered:
            where = f"{entry.source} {entry.key}"
            messages.append(f"{entry_id}: registry value {registered!r} differs from {where} = {in_file!r}")
    return messages
