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

The loader refuses an owner-set entry without a reason, an unknown section, an incomplete
fitted entry, a value that is not a finite number (or a non-empty list of them; a cost is one
number), a whole number beyond +/- 2**53, a provisional cost without a sweep, a reason of more
than one line and a ``source`` or ``source_doc`` that is not a relative POSIX path inside the root,
each as a :class:`~mailroom_common.errors.ConfigError` naming the entry. This module is
domain-free: it knows nothing of classes, clients or the fit itself.

Values and sweeps are tuples and every model is frozen, but the sections are plain dicts: the
registry is not deep-frozen, so callers read it and never change it. The design's per-entry
``date`` (when an owner set a value) is deferred; no entry carries one yet.

Schema ``mailroom.thresholds/v2`` (judge band design, section 5) lets a fitted entry be fitted
``per: subclass`` with ``fit: cost_min_band``; a ``v1`` file is refused, so a registry written
for the one-cutoff fit is never read as a band registry.
"""

from __future__ import annotations

import math
import re
from pathlib import Path, PurePosixPath
from typing import Annotated, Any, Literal

from pydantic import BeforeValidator, Field, field_validator, model_validator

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

SCHEMA = "mailroom.thresholds/v2"
OWNER_SECTIONS = ("costs", "method", "measures", "policy", "targets")

_DOTTED = re.compile(r"^[a-z0-9_]+(\.[a-z0-9_]+)*$")


# A whole number stays an int (a seed or a count reads back exactly), within the range a float
# holds exactly; any other number is a finite float. Strict mode refuses ``true`` for either.
_EXACT = 2**53
WholeNumber = Annotated[int, Field(ge=-_EXACT, le=_EXACT)]
FiniteFloat = Annotated[float, Field(allow_inf_nan=False)]


def _whole_number_in_range(value: Any) -> Any:
    """Refuse a whole number a float cannot hold exactly, before it is turned into a float."""
    if isinstance(value, int) and not isinstance(value, bool) and not -_EXACT <= value <= _EXACT:
        raise ValueError("a whole number must lie within +/- 2**53, the range a float holds exactly")
    return value


Number = Annotated[WholeNumber | FiniteFloat, BeforeValidator(_whole_number_in_range)]
Values = Annotated[tuple[Number, ...], Field(min_length=1)]


def _relative_path(text: str, what: str) -> str:
    """A non-empty relative POSIX path that never climbs out of its root and holds no NUL."""
    parts = PurePosixPath(text).parts
    if not text or "\\" in text or "\x00" in text or PurePosixPath(text).is_absolute() or ".." in parts:
        raise ValueError(f"{what} {text!r} must be a non-empty relative POSIX path without '..' or NUL")
    return text


def _list_to_tuple(value: Any) -> Any:
    """YAML gives lists; values and sweeps are stored as tuples so nobody can change them."""
    return tuple(value) if isinstance(value, list) else value


def _dotted_key(text: str, what: str) -> str:
    if not _DOTTED.fullmatch(text):
        raise ValueError(f"{what} {text!r} is not a dotted key (lowercase words joined by dots)")
    return text


class OwnerEntry(ConfigModel):
    """An owner-set number: its value, why it is what it is, and where else it lives."""

    value: Number | Values
    reason: str = ""
    provisional: bool = False
    source: str | None = None
    key: str | None = None
    source_doc: str | None = None

    @field_validator("value", mode="before")
    @classmethod
    def _value_as_tuple(cls, value: Any) -> Any:
        return _list_to_tuple(value)

    @field_validator("key")
    @classmethod
    def _key_is_dotted(cls, value: str | None) -> str | None:
        return None if value is None else _dotted_key(value, "key")

    @field_validator("source", "source_doc")
    @classmethod
    def _path_is_relative(cls, value: str | None) -> str | None:
        return None if value is None else _relative_path(value, "path")

    @model_validator(mode="after")
    def _one_kind_of_source(self) -> OwnerEntry:
        if (self.source is None) != (self.key is None):
            raise ValueError("source and key go together: a source file needs the dotted key of the value")
        if self.source is not None and self.source_doc is not None:
            raise ValueError("name either a source file and key or a source_doc, not both")
        return self


class CostEntry(OwnerEntry):
    """A cost in review units (one number), with the values the fit's sweep tries."""

    value: Number
    sweep: tuple[Number, ...] = ()

    @field_validator("sweep", mode="before")
    @classmethod
    def _sweep_as_tuple(cls, value: Any) -> Any:
        return _list_to_tuple(value)

    @model_validator(mode="after")
    def _provisional_cost_has_a_sweep(self) -> CostEntry:
        if self.provisional and not self.sweep:
            raise ValueError(
                "a provisional cost needs a non-empty sweep: the fit tries every provisional cost"
            )
        return self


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
    """A number the fit command produces: per what, by which fit, from which score.

    ``per: class`` with ``fit: cost_min`` is one cutoff per class; ``per: subclass`` with
    ``fit: cost_min_band`` is a two-sided band per class and subclass (judge band design). Which
    pairings the fit accepts is the fit's business; this module only checks the words.
    """

    per: Literal["class", "subclass"]
    fit: Literal["cost_min", "cost_min_band"]
    score: str = Field(min_length=1)
    reason: str = ""


class Registry(ConfigModel):
    """``config/thresholds.yaml``, validated. Every entry id is ``<section>.<key>``."""

    schema_: Literal["mailroom.thresholds/v2"] = Field(alias="schema")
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
        missing = [
            entry_id
            for entry_id, entry in self.owner_entries().items()
            if not entry.reason.strip() or "\n" in entry.reason or "\r" in entry.reason
        ]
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
        """Every owner-set entry by full id, sorted by id."""
        sections = self._owner_sections()
        entries = {f"{section}.{key}": entry for section, items in sections for key, entry in items.items()}
        return dict(sorted(entries.items()))

    def fitted_ids(self) -> list[str]:
        """The full ids of the fitted entries, sorted."""
        return sorted(f"fitted.{key}" for key in self.fitted)

    def value(self, entry_id: str) -> int | float | list[int | float]:
        """The value of an owner-set entry (a list for a list of numbers). A whole number in the
        file reads back as an ``int``, any other as a ``float``.

        A fitted id, a section's ``units`` word or an id the registry does not hold is a
        :class:`ConfigError`: a decision number nobody registered is never read.
        """
        entry = self.owner_entries().get(entry_id)
        if entry is None:
            raise ConfigError("no owner-set entry with this id in the threshold registry", entry=entry_id)
        return list(entry.value) if isinstance(entry.value, tuple) else entry.value

    def provisional_ids(self) -> list[str]:
        """The ids of every entry marked ``provisional: true``, sorted (``owner_entries`` order)."""
        return [entry_id for entry_id, entry in self.owner_entries().items() if entry.provisional]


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
    except (OSError, UnicodeDecodeError, RecursionError, ValueError, ConfigError):
        # ValueError: the YAML loader's int() refuses an integer past Python's digit limit
        return _UNREADABLE


def _lookup(data: Any, key: str) -> tuple[bool, Any]:
    """Follow a dotted key through nested mappings. A mapping key may itself hold dots (the
    field contracts are keyed ``<class>.<field>``), so the longest matching name is tried first
    at each level, then shorter ones."""
    parts = key.split(".")

    def walk(node: Any, start: int) -> tuple[bool, Any]:
        if start == len(parts):
            return True, node
        if not isinstance(node, dict):
            return False, None
        for end in range(len(parts), start, -1):
            name = ".".join(parts[start:end])
            if name in node:
                found, value = walk(node[name], end)
                if found:
                    return True, value
        return False, None

    return walk(data, 0)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _finite(value: Any) -> int | float | None:
    """A file number as the registry would hold it: an exact int, a finite float, or None."""
    if not _is_number(value):
        return None
    if isinstance(value, int):
        return value if -_EXACT <= value <= _EXACT else None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def _as_value(value: Any) -> int | float | list[int | float] | None:
    """A file value in the registry's shape, or None unless it is a finite number or a
    non-empty list of them."""
    if not isinstance(value, list):
        return _finite(value)
    numbers = [_finite(item) for item in value]
    if not numbers or any(number is None for number in numbers):
        return None
    return [number for number in numbers if number is not None]


def check_sources(registry: Registry, root: Path) -> list[str]:
    """One message per ``source`` entry whose file value differs from the registry's.

    ``root`` is the directory the ``source`` paths are relative to (the workspace root). A
    file that cannot be read, a path that resolves outside ``root`` (through a link), a missing
    key or a value that is not a finite number (or a list of them) is reported as well, by the
    value's type name, never its text; nothing is raised. An empty list means every source agrees.
    """
    top = root.resolve()
    files: dict[str, Any] = {}
    messages: list[str] = []
    for entry_id, entry in registry.owner_entries().items():
        if entry.source is None or entry.key is None:
            continue
        try:
            path = (root / entry.source).resolve()
        except (OSError, RuntimeError, ValueError):  # a link loop (RuntimeError before 3.13), a NUL
            messages.append(f"{entry_id}: cannot read {entry.source}")
            continue
        if not path.is_relative_to(top):
            messages.append(f"{entry_id}: {entry.source} resolves outside the root")
            continue
        if entry.source not in files:
            files[entry.source] = _read_source(path)
        data = files[entry.source]
        if data is _UNREADABLE:
            messages.append(f"{entry_id}: cannot read {entry.source}")
            continue
        try:
            found, raw = _lookup(data, entry.key)
        except RecursionError:  # a key of about 1000 dotted segments; the lookup recurses per segment
            messages.append(f"{entry_id}: {entry.source} {entry.key} is nested too deeply to look up")
            continue
        if not found:
            messages.append(f"{entry_id}: {entry.source} has no key {entry.key}")
            continue
        in_file = _as_value(raw)
        if in_file is None:
            messages.append(
                f"{entry_id}: {entry.source} {entry.key} is not a finite number: {type(raw).__name__}"
            )
            continue
        registered = registry.value(entry_id)
        if in_file != registered:
            where = f"{entry.source} {entry.key}"
            messages.append(f"{entry_id}: registry value {registered!r} differs from {where} = {in_file!r}")
    return messages
