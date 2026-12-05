"""The label EDA settings (``config/clients/<client>/label-eda.yaml``), read and checked.

The file holds only what shapes an exploration (completeness bands, which pairs and clusters
are listed, the small-cell flag) and the family hypotheses for classes whose schema selection
names none yet. Every decision number the EDA applies (the excluded sets, the counted tiers,
the near-constant bar, the family thresholds, and the share gap and lift a subclass profile
needs) is read from the evidence rules and derivation rules instead, so no number lives in two
places.

``load_eda_config(path, subclasses=...)`` returns an ``EdaConfig`` or raises ``ConfigError``
listing every problem it finds, including a family hypothesis member or subclass add that is not
a schema subclass of its class (``subclass-names.yaml`` applied to the client profile).
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from typing import Any

import yaml

from mailroom_labels.errors import ConfigError
from mailroom_labels.profile import load_unique_yaml

__all__ = [
    "EDA_CONFIG_SCHEMA",
    "CLAUSE_KINDS",
    "ClauseField",
    "EdaConfig",
    "FamilyHypotheses",
    "load_eda_config",
]

EDA_CONFIG_SCHEMA = "mailroom-labels/label-eda/v1"
#: The clause-label shapes the EDA reads: CUAD category spans and MAUD deal-point answers.
CLAUSE_KINDS = ("cuad", "maud")
_TOP_KEYS = {
    "schema",
    "version",
    "completeness_bands",
    "placeholder_values",
    "format_min_dominant_shape",
    "format_types",
    "cooccurrence",
    "core_test",
    "subclass_profile",
    "clause_fields",
    "maud",
    "family_hypotheses",
}


@dataclass(frozen=True)
class ClauseField:
    """The field of a class that holds its expert clause labels, and their shape."""

    field: str
    kind: str


@dataclass(frozen=True)
class FamilyHypotheses:
    """A class's family hypotheses: ``{family: members}``, the adds each is expected to carry,
    the proposed subclass adds (``{subclass: item}``) and the document they come from."""

    source: str
    families: Mapping[str, tuple[str, ...]]
    adds: Mapping[str, tuple[str, ...]]
    subclass_adds: Mapping[str, str]


@dataclass(frozen=True)
class EdaConfig:
    name: str
    sha256: str
    version: str
    completeness_bands: tuple[float, ...]
    placeholder_values: frozenset[str]
    format_min_dominant_shape: float
    format_types: frozenset[str]
    cooc_min_share: float
    cooc_max_share: float
    cluster_min_mean_phi: float
    top_pairs: int
    within_subclass_min_docs: int
    core_min_subclass_docs: int
    core_min_share: float
    profile_min_docs: int
    profile_min_present: int
    profile_top: int
    clause_fields: Mapping[str, ClauseField]
    maud_unknown_subclasses: frozenset[str]
    small_cell_expected: float
    small_cell_max_share: float
    family_hypotheses: Mapping[str, FamilyHypotheses] = field(default_factory=dict)

    def header(self) -> dict[str, str]:
        return {"name": self.name, "sha256": self.sha256, "version": self.version}


def _share(raw: Any, where: str, problems: list[str]) -> float:
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not 0 <= raw <= 1:
        problems.append(f"{where}: must be a share between 0 and 1")
        return 0.0
    return float(raw)


def _count(raw: Any, where: str, problems: list[str]) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 1:
        problems.append(f"{where}: must be a whole number of at least 1")
        return 1
    return raw


def _positive(raw: Any, where: str, problems: list[str]) -> float:
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or raw <= 0:
        problems.append(f"{where}: must be a positive number")
        return 1.0
    return float(raw)


def _block(raw: Mapping[str, Any], key: str, keys: set[str], problems: list[str]) -> Mapping[str, Any]:
    body = raw.get(key)
    if not isinstance(body, dict) or set(body) != keys:
        problems.append(f"{key}: must hold exactly {sorted(keys)}")
        return {}
    return body


def _names(raw: Any, where: str, problems: list[str]) -> tuple[str, ...]:
    if not isinstance(raw, list) or not all(isinstance(x, str) and x.strip() for x in raw):
        problems.append(f"{where}: must be a list of names")
        return ()
    if len(set(raw)) != len(raw):
        problems.append(f"{where}: a name is listed twice")
    return tuple(raw)


def _check_subclass_names(
    hypotheses: Mapping[str, FamilyHypotheses],
    subclasses: Mapping[str, Collection[str]],
    problems: list[str],
) -> None:
    """Every class a hypothesis names is a profile class, and every member and subclass add
    names one of its schema subclasses, so a typo errors instead of matching no document."""
    for cls, hyp in hypotheses.items():
        where = f"family_hypotheses.{cls}"
        if cls not in subclasses:
            problems.append(f"{where}: not a class of the client profile")
            continue
        known = set(subclasses[cls])
        for fam, members in hyp.families.items():
            for m in members:
                if m not in known:
                    problems.append(f"{where}.families.{fam}: {m!r} is not a schema subclass of {cls}")
        for sub in hyp.subclass_adds:
            if sub not in known:
                problems.append(f"{where}.subclass_adds: {sub!r} is not a schema subclass of {cls}")


def _hypotheses(raw: Any, problems: list[str]) -> dict[str, FamilyHypotheses]:
    if not isinstance(raw, dict):
        problems.append("family_hypotheses: must map a class to its hypotheses")
        return {}
    out: dict[str, FamilyHypotheses] = {}
    for cls, body in raw.items():
        where = f"family_hypotheses.{cls}"
        if not isinstance(body, dict) or set(body) != {"source", "families", "subclass_adds"}:
            problems.append(f"{where}: must hold exactly source, families and subclass_adds")
            continue
        families: dict[str, tuple[str, ...]] = {}
        adds: dict[str, tuple[str, ...]] = {}
        seen: dict[str, str] = {}
        fams = body["families"]
        if not isinstance(fams, dict):
            problems.append(f"{where}.families: must map a family to its members and adds")
            fams = {}
        for name, spec in fams.items():
            if not isinstance(spec, dict) or set(spec) != {"members", "adds"}:
                problems.append(f"{where}.families.{name}: must hold exactly members and adds")
                continue
            members = _names(spec["members"], f"{where}.families.{name}.members", problems)
            if not members:
                problems.append(f"{where}.families.{name}: has no members")
            for m in members:
                if m in seen:
                    problems.append(f"{where}: {m} is in two families ({seen[m]}, {name})")
                seen[m] = str(name)
            families[str(name)] = members
            adds[str(name)] = (
                _names(spec["adds"], f"{where}.families.{name}.adds", problems) if spec["adds"] else ()
            )
        subs = body["subclass_adds"]
        if not isinstance(subs, dict) or not all(isinstance(v, str) and v for v in subs.values()):
            problems.append(f"{where}.subclass_adds: must map a subclass to one item")
            subs = {}
        out[str(cls)] = FamilyHypotheses(
            source=str(body["source"]),
            families=families,
            adds=adds,
            subclass_adds={str(k): str(v) for k, v in subs.items()},
        )
    return out


def parse_eda_config(
    raw: Any,
    *,
    name: str,
    digest: str,
    subclasses: Mapping[str, Collection[str]],
    path: Path | None = None,
) -> EdaConfig:
    """Check a parsed settings file; ``ConfigError`` lists every problem. ``subclasses`` is
    each profile class's schema subclass names (``subclass-names.yaml`` applied to the
    profile): every family hypothesis member and subclass add must be one of them."""
    if not isinstance(raw, dict):
        raise ConfigError(path, ["the file must be a mapping"])
    problems: list[str] = []
    if raw.get("schema") != EDA_CONFIG_SCHEMA:
        problems.append(f"schema must be {EDA_CONFIG_SCHEMA!r}")
    unknown = sorted(set(raw) - _TOP_KEYS)
    missing = sorted(_TOP_KEYS - set(raw))
    if unknown:
        problems.append(f"unknown keys: {unknown}")
    if missing:
        raise ConfigError(path, [*problems, f"missing keys: {missing}"])
    bands_raw = raw["completeness_bands"]
    bands = (
        tuple(_share(b, "completeness_bands", problems) for b in bands_raw)
        if isinstance(bands_raw, list)
        else ()
    )
    if not bands or list(bands) != sorted(set(bands), reverse=True):
        problems.append("completeness_bands: must be distinct shares, highest first")
    placeholders = _names(raw["placeholder_values"], "placeholder_values", problems)
    cooc = _block(
        raw,
        "cooccurrence",
        {"min_share", "max_share", "cluster_min_mean_phi", "top_pairs", "within_subclass_min_docs"},
        problems,
    )
    core = _block(raw, "core_test", {"min_subclass_docs", "min_share"}, problems)
    prof = _block(raw, "subclass_profile", {"min_docs", "min_present", "top"}, problems)
    maud = _block(
        raw, "maud", {"unknown_subclasses", "small_cell_expected", "small_cell_max_share"}, problems
    )
    clause_fields: dict[str, ClauseField] = {}
    cf = raw["clause_fields"]
    if not isinstance(cf, dict):
        problems.append("clause_fields: must map a class to {field, kind}")
        cf = {}
    for cls, spec in cf.items():
        if (
            not isinstance(spec, dict)
            or set(spec) != {"field", "kind"}
            or spec.get("kind") not in CLAUSE_KINDS
        ):
            problems.append(
                f"clause_fields.{cls}: must be {{field, kind}} with kind one of {list(CLAUSE_KINDS)}"
            )
            continue
        clause_fields[str(cls)] = ClauseField(field=str(spec["field"]), kind=str(spec["kind"]))
    if problems:
        raise ConfigError(path, problems)
    config = EdaConfig(
        name=name,
        sha256=digest,
        version=str(raw.get("version")),
        completeness_bands=bands,
        placeholder_values=frozenset(p.strip().lower() for p in placeholders),
        format_min_dominant_shape=_share(
            raw["format_min_dominant_shape"], "format_min_dominant_shape", problems
        ),
        format_types=frozenset(_names(raw["format_types"], "format_types", problems)),
        cooc_min_share=_share(cooc["min_share"], "cooccurrence.min_share", problems),
        cooc_max_share=_share(cooc["max_share"], "cooccurrence.max_share", problems),
        cluster_min_mean_phi=_share(
            cooc["cluster_min_mean_phi"], "cooccurrence.cluster_min_mean_phi", problems
        ),
        top_pairs=_count(cooc["top_pairs"], "cooccurrence.top_pairs", problems),
        within_subclass_min_docs=_count(
            cooc["within_subclass_min_docs"], "cooccurrence.within_subclass_min_docs", problems
        ),
        core_min_subclass_docs=_count(core["min_subclass_docs"], "core_test.min_subclass_docs", problems),
        core_min_share=_share(core["min_share"], "core_test.min_share", problems),
        profile_min_docs=_count(prof["min_docs"], "subclass_profile.min_docs", problems),
        profile_min_present=_count(prof["min_present"], "subclass_profile.min_present", problems),
        profile_top=_count(prof["top"], "subclass_profile.top", problems),
        clause_fields=clause_fields,
        maud_unknown_subclasses=frozenset(
            _names(maud["unknown_subclasses"], "maud.unknown_subclasses", problems)
        ),
        small_cell_expected=_positive(maud["small_cell_expected"], "maud.small_cell_expected", problems),
        small_cell_max_share=_share(maud["small_cell_max_share"], "maud.small_cell_max_share", problems),
        family_hypotheses=_hypotheses(raw["family_hypotheses"], problems),
    )
    if config.cooc_min_share >= config.cooc_max_share:
        problems.append("cooccurrence: min_share must be below max_share")
    _check_subclass_names(config.family_hypotheses, subclasses, problems)
    if problems:
        raise ConfigError(path, problems)
    return config


def load_eda_config(path: Path | str, *, subclasses: Mapping[str, Collection[str]]) -> EdaConfig:
    """Read and check ``label-eda.yaml`` (``subclasses``: see ``parse_eda_config``)."""
    path = Path(path)
    try:
        data = path.read_bytes()
        raw = load_unique_yaml(data.decode("utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError, RecursionError) as exc:
        raise ConfigError(path, [f"cannot read: {exc.__class__.__name__}"]) from exc
    return parse_eda_config(
        raw, name=path.name, digest=sha256(data).hexdigest(), subclasses=subclasses, path=path
    )
