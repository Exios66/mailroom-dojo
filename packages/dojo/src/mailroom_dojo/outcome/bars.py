"""The outcome bars: the quality bar, the scorable-field minimum and the utility of each outcome.

Every number here is read from the threshold registry (``config/thresholds.yaml``, section
``measures``, ids ``outcome.*``; :data:`REGISTRY_IDS`), never written in code (#50; threshold
method design, section 2). :meth:`OutcomeBars.from_registry` reads them and records which are
provisional, so a report built on them can say so.
"""

from __future__ import annotations

import math
import numbers
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from mailroom_common.errors import ConfigError
from mailroom_common.thresholds import Registry

from ..runs.scorecard import _FrozenMapping

__all__ = ["OUTCOMES", "REGISTRY_IDS", "OutcomeBars"]

#: Every document outcome, in report order (master design, "Document outcome").
OUTCOMES: tuple[str, ...] = ("correct", "review", "unscorable", "wrong", "crash")

#: The registry id behind each bar and each outcome's utility.
REGISTRY_IDS: Mapping[str, str] = MappingProxyType(
    {
        "quality_bar": "measures.outcome.quality_bar",
        "min_labelled_fields": "measures.outcome.min_labelled_fields",
        **{f"utility.{name}": f"measures.outcome.utility.{name}" for name in OUTCOMES},
    }
)


def _finite(value: Any, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, numbers.Real) or not math.isfinite(value):
        raise ValueError(f"{what} must be a finite number, got {value!r}")
    return float(value)


@dataclass(frozen=True)
class OutcomeBars:
    """The bars one grading uses (see the module doc).

    ``quality_bar`` lies in ``[0, 1]``; ``min_labelled_fields`` is a whole number of at least 1;
    ``utility`` names every outcome of :data:`OUTCOMES` with a finite number (a correct archive
    earns its weight times its document score); ``provisional`` lists the registry ids marked
    provisional (a tuple of strings, else ``TypeError``). ``utility`` is read only and pickles.
    """

    quality_bar: float
    min_labelled_fields: int
    utility: Mapping[str, float]
    provisional: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        bar = _finite(self.quality_bar, "quality_bar")
        if not 0.0 <= bar <= 1.0:
            raise ValueError(f"quality_bar must lie in [0, 1], got {bar!r}")
        object.__setattr__(self, "quality_bar", bar)
        fields = self.min_labelled_fields
        if isinstance(fields, bool) or not isinstance(fields, numbers.Integral) or fields < 1:
            raise ValueError(f"min_labelled_fields must be a whole number of at least 1, got {fields!r}")
        object.__setattr__(self, "min_labelled_fields", int(fields))
        if set(self.utility) != set(OUTCOMES):
            raise ValueError(f"utility must name exactly the outcomes {', '.join(OUTCOMES)}")
        weights = {name: _finite(self.utility[name], f"utility.{name}") for name in OUTCOMES}
        object.__setattr__(self, "utility", _FrozenMapping(weights))
        provisional = self.provisional
        if not isinstance(provisional, tuple) or not all(isinstance(item, str) for item in provisional):
            raise TypeError(f"provisional must be a tuple of registry ids (strings), got {provisional!r}")
        object.__setattr__(self, "provisional", tuple(sorted(provisional)))

    @classmethod
    def from_registry(cls, registry: Registry) -> OutcomeBars:
        """The bars the registry holds. A missing id is the registry's ``ConfigError``; a list
        where one number belongs, or a value out of range, is a ``ConfigError`` naming the id."""
        values: dict[str, Any] = {}
        for name, entry_id in REGISTRY_IDS.items():
            value = registry.value(entry_id)
            if isinstance(value, list):
                raise ConfigError("an outcome bar is one number, not a list", entry=entry_id)
            values[name] = value
        provisional = tuple(entry for entry in registry.provisional_ids() if entry in REGISTRY_IDS.values())
        try:
            return cls(
                quality_bar=values["quality_bar"],
                min_labelled_fields=values["min_labelled_fields"],
                utility={name: values[f"utility.{name}"] for name in OUTCOMES},
                provisional=provisional,
            )
        except ValueError as exc:
            raise ConfigError(f"outcome bars: {exc}", entry="measures.outcome") from exc

    def to_dict(self) -> dict[str, Any]:
        """A plain dict for the report's provenance."""
        return {
            "quality_bar": self.quality_bar,
            "min_labelled_fields": self.min_labelled_fields,
            "utility": dict(self.utility),
            "provisional": list(self.provisional),
        }
