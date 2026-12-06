"""Evidence rules: the gate a field must pass before it can enter a core extraction schema or be
admitted to one (core extraction schema design, section 2; plan, step 2; the owner's rulings of
2026-12-03 on bars scaled to class size, tier weights and field contracts).

The rules live in a client's ``extraction-schema/evidence-rules.yaml`` (schema
``mailroom-labels/evidence-rules/v2``). Every threshold, weight, simple type and field name is
read from that file; this module holds only the closed set of rule names and what each one
measures:

- ``free_text``: the field's Dojo type (the scoring profile's) is not a simple type; a field the
  scoring profile does not declare has no Dojo type and fails it.
- ``descriptive``: the field is a classification or summary output (named in the file).
- ``needs_contract``: the field (``<class>.<field>``) is listed under ``requires_contract`` and
  no field contract defines its ordered scale. The gate reads only the contracts file the rules
  name (``contracts.<class>.<field>.scale``: at least two distinct level names, in order); the
  rest of a contract is that file's business.
- ``no_truth``: no non-empty truth at all in the counted tiers (unweighted).
- ``too_little_truth``: the tier-weighted valued count (each counted tier's valued documents
  times its ``tier_weights`` entry) is below the scope's bar, overall or in a named set
  (``dev``). Each bar is scaled to the scope's documents, ``clamp(ceil(share_of_documents *
  documents), floor, cap)``: the class's verified documents for a class-scoped field, the
  subclass's for a subclass-scoped one, and for a set bar the scope's documents in that set.
  This code counts the scope's documents in the pooled sets only, ``pooled_exclude_sets`` left
  out, as in the valued counts (the owner's ruling of 2026-12-05); rules ``2026-12-05.2`` is the
  first rules file written for it. The rules file does not switch it: an older rules file read
  by this code gets the pooled bars too.
- ``unconfirmed_by_truth``: the unweighted valued count in the ``confirming_tiers`` (gold and
  ground truth) is below the scope's confirming bar, scaled the same way. Silver supports a
  field but never confirms it, however much there is.
- ``near_constant``: the most common value's share is too high.
- ``fixed_by_subclass``: the within-subclass dominant share is too high (class-scoped fields).

``judge_report`` applies the rules to a field evidence report (``mailroom_labels.evidence``).
A class-scoped field is judged on its class-wide numbers; a subclass-scoped field (offered by
named subclasses in the scoring profile) is judged per offering subclass, and it passes when at
least one offering subclass passes (its ``failing`` list is then empty; otherwise it is the
union of the subclasses' failing rules). Every failing rule is named, in the closed-set order,
and every verdict carries the measures and the scaled bars it was judged on. Per class the
report lists ``passing_fields`` and ``unconfirmed_only_fields``: the fields failing
``unconfirmed_by_truth`` and nothing else, the candidates for the gold gate (or for the gold gate
design's section 4c route, which stays separate and explicit).

The report's counted tiers must be the file's ``count_tiers``, so a verdict never rests on tiers
the rules did not name, and its ``pooled_exclude_sets`` must be the file's: the sets
(``heldout`` and ``heldout-retired`` for the committed client) whose documents stay out of every
pooled count a rule reads (``mailroom_labels.evidence``). A ``valued_in_set`` bar may not name
one of them. The header carries the file's name, sha256, version and status (while the file says
``provisional``, so does every report judged by it) and the contracts file's name and sha256
(null while that file does not exist).
"""

from __future__ import annotations

import copy
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from typing import Any

import yaml

from mailroom_labels.errors import ConfigError
from mailroom_labels.models import TIERS
from mailroom_labels.profile import load_unique_yaml

EVIDENCE_RULES_SCHEMA = "mailroom-labels/evidence-rules/v2"
#: The closed set of rule names, in the order failing rules are listed.
RULE_NAMES = (
    "free_text",
    "descriptive",
    "needs_contract",
    "no_truth",
    "too_little_truth",
    "unconfirmed_by_truth",
    "near_constant",
    "fixed_by_subclass",
)
SCOPES = ("class", "subclass")
STATUSES = ("provisional", "approved")
OPERATORS = ("fail_below", "fail_at_or_above", "fail_at_or_below")
PASS, FAIL = "pass", "fail"
#: A field failing this rule and no other is listed in ``unconfirmed_only_fields``.
UNCONFIRMED = "unconfirmed_by_truth"
#: Rules whose body holds one scaled bar per scope it applies to.
_SCOPED_RULES = ("too_little_truth", "unconfirmed_by_truth")

_TOP_KEYS = {
    "schema",
    "version",
    "status",
    "source",
    "threshold_method",
    "count_tiers",
    "pooled_exclude_sets",
    "tier_weights",
    "contracts",
    "rules",
}
_RULE_KEYS: dict[str, set[str]] = {
    "free_text": {"description", "applies_to", "simple_types"},
    "descriptive": {"description", "applies_to", "fields"},
    "needs_contract": {"description", "applies_to", "requires_contract"},
    "no_truth": {"description", "applies_to", "valued"},
    "too_little_truth": {"description", "applies_to"},  # plus one key per scope
    "unconfirmed_by_truth": {"description", "applies_to", "confirming_tiers"},  # plus scopes
    "near_constant": {"description", "applies_to", "dominant_share"},
    "fixed_by_subclass": {"description", "applies_to", "within_subclass_dominant_share"},
}
_SCALED_KEYS = {"share_of_documents", "floor", "cap"}


@dataclass(frozen=True)
class Bar:
    """One fixed threshold: ``operator`` (one of ``OPERATORS``) and its ``value``."""

    operator: str
    value: float

    def fails(self, measured: float) -> bool:
        if self.operator == "fail_below":
            return measured < self.value
        if self.operator == "fail_at_or_above":
            return measured >= self.value
        return measured <= self.value


@dataclass(frozen=True)
class ScaledBar:
    """A minimum count scaled to a scope's documents, ``clamp(ceil(share * documents), floor,
    cap)``; a count below it fails. ``share`` is exact (a ``Fraction`` of the written decimal),
    so the ceiling never moves on a binary rounding error."""

    share: Fraction
    floor: int
    cap: int

    def minimum(self, documents: int) -> int:
        return min(max(math.ceil(self.share * documents), self.floor), self.cap)


@dataclass(frozen=True)
class TruthBars:
    """One scope's ``too_little_truth`` bars: overall and one per named set."""

    valued: ScaledBar
    valued_in_set: Mapping[str, ScaledBar]


@dataclass(frozen=True)
class EvidenceRules:
    name: str
    sha256: str
    version: str
    status: str
    source: str
    threshold_method: str
    count_tiers: tuple[str, ...]
    pooled_exclude_sets: tuple[str, ...]
    tier_weights: Mapping[str, Fraction]
    contracts: str
    applies_to: Mapping[str, frozenset[str]]
    simple_types: frozenset[str]
    descriptive_fields: frozenset[str]
    requires_contract: frozenset[str]
    no_truth: Bar
    truth: Mapping[str, TruthBars]
    confirming_tiers: tuple[str, ...]
    confirming: Mapping[str, ScaledBar]
    near_constant: Bar
    fixed_by_subclass: Bar

    def header(self) -> dict[str, Any]:
        """How a report names the rules: file name and hash, version and status; no path."""
        return {
            "name": self.name,
            "sha256": self.sha256,
            "version": self.version,
            "status": self.status,
            "source": self.source,
            "threshold_method": self.threshold_method,
        }


def _is_share(value: Any) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, int | float)
        and math.isfinite(value)
        and 0 <= value <= 1
    )


def _is_count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _bar(raw: Any, where: str, kind: str, problems: list[str]) -> Bar | None:
    """A ``{operator: value}`` mapping; ``kind`` is ``count`` (an integer >= 0) or ``share`` (a
    number in [0, 1])."""
    if not isinstance(raw, dict) or len(raw) != 1:
        problems.append(f"{where}: must be one of {list(OPERATORS)} with a value")
        return None
    ((op, value),) = raw.items()
    if op not in OPERATORS:
        problems.append(f"{where}: unknown operator {op!r} (one of {list(OPERATORS)})")
        return None
    if kind == "count" and not _is_count(value):
        problems.append(f"{where}.{op}: must be an integer >= 0, got {value!r}")
        return None
    if kind == "share" and not _is_share(value):
        problems.append(f"{where}.{op}: must be a share in [0, 1], got {value!r}")
        return None
    return Bar(op, float(value) if kind == "share" else int(value))


def _scaled(raw: Any, where: str, problems: list[str]) -> ScaledBar | None:
    """``{share_of_documents, floor, cap}``: a share in [0, 1] and two counts, floor <= cap."""
    if not isinstance(raw, dict) or set(raw) != _SCALED_KEYS:
        problems.append(f"{where}: keys must be {sorted(_SCALED_KEYS)}")
        return None
    share, floor, cap = raw["share_of_documents"], raw["floor"], raw["cap"]
    before = len(problems)
    if not _is_share(share):
        problems.append(f"{where}.share_of_documents: must be a share in [0, 1], got {share!r}")
    if not _is_count(floor) or not _is_count(cap):
        problems.append(f"{where}: floor and cap must be integers >= 0, got {floor!r} and {cap!r}")
    elif floor > cap:
        problems.append(f"{where}: floor {floor} is above cap {cap}")
    if len(problems) > before:
        return None
    return ScaledBar(Fraction(str(share)), floor, cap)


def _names(raw: Any, where: str, problems: list[str]) -> frozenset[str] | None:
    if (
        not isinstance(raw, list)
        or not raw
        or not all(isinstance(x, str) and x for x in raw)
        or len(set(raw)) != len(raw)
    ):
        problems.append(f"{where}: must be a non-empty list of distinct names")
        return None
    return frozenset(raw)


def _tiers(raw: Any, where: str, problems: list[str]) -> tuple[str, ...]:
    if (
        not isinstance(raw, list)
        or not raw
        or not all(isinstance(t, str) for t in raw)
        or len(set(raw)) != len(raw)
        or not set(raw) <= set(TIERS)
    ):
        problems.append(f"{where}: must be a non-empty list of distinct tiers of {list(TIERS)}")
        return ()
    return tuple(t for t in TIERS if t in raw)


def _truth(raw: Any, where: str, problems: list[str]) -> TruthBars | None:
    if not isinstance(raw, dict) or not set(raw) <= {"valued", "valued_in_set"} or "valued" not in raw:
        problems.append(f"{where}: keys must be valued and optionally valued_in_set")
        return None
    valued = _scaled(raw["valued"], f"{where}.valued", problems)
    per_set_raw = raw.get("valued_in_set", {})
    per_set: dict[str, ScaledBar] = {}
    if not isinstance(per_set_raw, dict) or not all(isinstance(s, str) for s in per_set_raw):
        problems.append(f"{where}.valued_in_set: must map a set name to a bar")
    else:
        for set_name, bar_raw in per_set_raw.items():
            bar = _scaled(bar_raw, f"{where}.valued_in_set.{set_name}", problems)
            if bar is not None:
                per_set[set_name] = bar
    return TruthBars(valued, dict(sorted(per_set.items()))) if valued is not None else None


def _weights(raw: Any, counted: tuple[str, ...], problems: list[str]) -> dict[str, Fraction]:
    if not isinstance(raw, dict) or set(raw) != set(counted):
        problems.append(f"tier_weights: must give one weight to each counted tier {list(counted)}")
        return {}
    bad = sorted(str(t) for t, w in raw.items() if not _is_share(w) or w == 0)
    if bad:
        problems.append(f"tier_weights: each weight must be in (0, 1], not so for {bad}")
        return {}
    return {t: Fraction(str(raw[t])) for t in counted}


def _contract_keys(raw: Any, problems: list[str]) -> frozenset[str] | None:
    where = "rules.needs_contract.requires_contract"
    names = _names(raw, where, problems)
    if names is not None and not all(n.count(".") == 1 and all(n.split(".")) for n in names):
        problems.append(f"{where}: each entry must be <class>.<field>")
        return None
    return names


def parse_evidence_rules(raw: Any, *, name: str, digest: str, path: Path | None = None) -> EvidenceRules:
    """Validate a parsed rules file; raises ``ConfigError`` listing every problem."""
    if not isinstance(raw, dict) or set(raw) != _TOP_KEYS:
        raise ConfigError(path, [f"top-level keys must be {sorted(_TOP_KEYS)}"])
    problems: list[str] = []
    if raw["schema"] != EVIDENCE_RULES_SCHEMA:
        problems.append(f"schema must be {EVIDENCE_RULES_SCHEMA!r}, got {raw['schema']!r}")
    for key in ("version", "source", "threshold_method"):
        if not isinstance(raw[key], str) or not raw[key].strip():
            problems.append(f"{key}: must be a non-empty string")
    if raw["status"] not in STATUSES:
        problems.append(f"status: must be one of {list(STATUSES)}, got {raw['status']!r}")
    contracts = raw["contracts"]
    if not (isinstance(contracts, str) and contracts.strip() and Path(contracts).name == contracts):
        problems.append("contracts: must be a file name beside the rules file")
    if contracts in (".", ".."):
        problems.append("contracts: must be a file name beside the rules file")
    counted = _tiers(raw["count_tiers"], "count_tiers", problems)
    excluded = raw["pooled_exclude_sets"]
    if not (
        isinstance(excluded, list)
        and all(isinstance(x, str) and x.strip() for x in excluded)
        and len(set(excluded)) == len(excluded)
    ):
        problems.append("pooled_exclude_sets: must be a list of distinct set names (may be empty)")
        excluded = []
    weights = _weights(raw["tier_weights"], counted, problems) if counted else {}
    rules = raw["rules"]
    if not isinstance(rules, dict) or set(rules) != set(RULE_NAMES):
        got = sorted(map(str, rules)) if isinstance(rules, dict) else rules
        raise ConfigError(path, [*problems, f"rules: must define exactly {list(RULE_NAMES)}, got {got!r}"])

    applies: dict[str, frozenset[str]] = {}
    for rule in RULE_NAMES:
        body = rules[rule]
        if not isinstance(body, dict):
            problems.append(f"rules.{rule}: must be a mapping")
            continue
        scopes = body.get("applies_to")
        if (
            not isinstance(scopes, list)
            or not scopes
            or not all(isinstance(x, str) for x in scopes)
            or len(set(scopes)) != len(scopes)
            or not set(scopes) <= set(SCOPES)
        ):
            problems.append(f"rules.{rule}.applies_to: must be distinct scopes of {SCOPES}")
            scopes = []
        applies[rule] = frozenset(scopes)
        expected = _RULE_KEYS[rule] | (set(scopes) if rule in _SCOPED_RULES else set())
        if set(body) != expected:
            problems.append(f"rules.{rule}: keys must be {sorted(expected)}, got {sorted(map(str, body))}")
        description = body.get("description")
        if not isinstance(description, str) or not description.strip():
            problems.append(f"rules.{rule}.description: must be a non-empty string")
    if problems:
        raise ConfigError(path, problems)

    simple = _names(rules["free_text"]["simple_types"], "rules.free_text.simple_types", problems)
    descriptive = _names(rules["descriptive"]["fields"], "rules.descriptive.fields", problems)
    needs = _contract_keys(rules["needs_contract"]["requires_contract"], problems)
    no_truth = _bar(rules["no_truth"]["valued"], "rules.no_truth.valued", "count", problems)
    truth = {
        scope: _truth(rules["too_little_truth"][scope], f"rules.too_little_truth.{scope}", problems)
        for scope in sorted(applies["too_little_truth"])
    }
    unconfirmed = rules["unconfirmed_by_truth"]
    where = "rules.unconfirmed_by_truth"
    confirming_tiers = _tiers(unconfirmed["confirming_tiers"], f"{where}.confirming_tiers", problems)
    if confirming_tiers and not set(confirming_tiers) <= set(counted):
        problems.append(f"{where}.confirming_tiers: must be counted tiers")
    confirming = {
        scope: _scaled(unconfirmed[scope], f"{where}.{scope}", problems)
        for scope in sorted(applies["unconfirmed_by_truth"])
    }
    near = _bar(
        rules["near_constant"]["dominant_share"], "rules.near_constant.dominant_share", "share", problems
    )
    fixed = _bar(
        rules["fixed_by_subclass"]["within_subclass_dominant_share"],
        "rules.fixed_by_subclass.within_subclass_dominant_share",
        "share",
        problems,
    )
    in_excluded = sorted({s for bars in truth.values() if bars for s in bars.valued_in_set} & set(excluded))
    if in_excluded:
        problems.append(f"rules.too_little_truth: valued_in_set names excluded sets {in_excluded}")
    if "subclass" in applies["fixed_by_subclass"]:
        problems.append(
            "rules.fixed_by_subclass.applies_to: a subclass-scoped field has no within-subclass share"
        )
    if problems:
        raise ConfigError(path, problems)
    assert simple is not None and descriptive is not None and needs is not None
    assert no_truth is not None and near is not None and fixed is not None
    return EvidenceRules(
        name=name,
        sha256=digest,
        version=raw["version"],
        status=raw["status"],
        source=raw["source"],
        threshold_method=raw["threshold_method"],
        count_tiers=counted,
        pooled_exclude_sets=tuple(excluded),
        tier_weights=weights,
        contracts=contracts,
        applies_to=applies,
        simple_types=simple,
        descriptive_fields=descriptive,
        requires_contract=needs,
        no_truth=no_truth,
        truth={k: v for k, v in truth.items() if v is not None},
        confirming_tiers=confirming_tiers,
        confirming={k: v for k, v in confirming.items() if v is not None},
        near_constant=near,
        fixed_by_subclass=fixed,
    )


def load_evidence_rules(path: Path | str) -> EvidenceRules:
    """Read and validate an ``evidence-rules.yaml``; raises ``ConfigError`` on any problem."""
    path = Path(path)
    try:
        data = path.read_bytes()
        raw = load_unique_yaml(data.decode("utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError, RecursionError) as exc:
        raise ConfigError(path, [f"cannot read: {exc.__class__.__name__}"]) from exc
    return parse_evidence_rules(raw, name=path.name, digest=sha256(data).hexdigest(), path=path)


def load_contract_scales(path: Path | str) -> tuple[frozenset[str], dict[str, Any]]:
    """The ``<class>.<field>`` keys whose field contract defines an ordered scale, and how a
    report names the contracts file: its name and sha256, or a null sha256 when the file does not
    exist (no field has a contract yet). The gate reads only ``contracts.<class>.<field>.scale``:
    a list of at least two distinct, non-blank level names, in order; a contract without one
    defines no scale. Raises ``ConfigError`` on a file it cannot read."""
    path = Path(path)
    if not path.exists():
        return frozenset(), {"name": path.name, "sha256": None}
    try:
        data = path.read_bytes()
        raw = load_unique_yaml(data.decode("utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError, RecursionError) as exc:
        raise ConfigError(path, [f"cannot read: {exc.__class__.__name__}"]) from exc
    contracts = raw.get("contracts") if isinstance(raw, dict) else None
    if not isinstance(contracts, dict):
        raise ConfigError(path, ["contracts: must map <class>.<field> to a contract"])
    scaled = set()
    for key, contract in contracts.items():
        scale = contract.get("scale") if isinstance(contract, dict) else None
        if (
            isinstance(key, str)
            and isinstance(scale, list)
            and len(scale) > 1
            and all(isinstance(level, str) and level.strip() for level in scale)
            and len(set(scale)) == len(scale)
        ):
            scaled.add(key)
    return frozenset(scaled), {"name": path.name, "sha256": sha256(data).hexdigest()}


def _weighted(by_tier: Mapping[str, int], weights: Mapping[str, Fraction]) -> Fraction:
    return sum((w * by_tier.get(t, 0) for t, w in weights.items()), Fraction(0))


def _number(value: Fraction) -> int | float:
    """A weighted count as JSON: an integer when whole, else the float."""
    return int(value) if value.denominator == 1 else float(value)


def pooled_documents(documents: int, documents_by_set: Mapping[str, int], excluded: Iterable[str]) -> int:
    """A scope's documents in the pooled sets: ``documents`` less those of the ``excluded`` sets
    (the evidence rules' ``pooled_exclude_sets``), as the report's pooled valued and labelled
    counts leave them out (the owner's ruling of 2026-12-05). Raises ``ValueError`` when an
    excluded set's count is not a whole number of at least 0 (a negative one would raise the
    bar) or the excluded sets hold more documents than the scope."""
    counts = []
    for s in excluded:
        n = documents_by_set.get(s, 0)
        if isinstance(n, bool) or not isinstance(n, int) or n < 0:
            raise ValueError(f"set {s!r} holds {n!r} documents, which is not a count of at least 0")
        counts.append(n)
    out = documents - sum(counts)
    if out < 0:
        raise ValueError(
            f"the excluded sets hold more than the scope's {documents} documents: {documents_by_set}"
        )
    return out


def scope_measures(
    row: Mapping[str, Any],
    documents: int,
    documents_by_set: Mapping[str, int],
    scope: str,
    rules: EvidenceRules,
) -> dict[str, Any]:
    """What a verdict reads at one scope: ``documents``, the scope's documents in the pooled
    sets (``pooled_documents``: those of the rules' ``pooled_exclude_sets`` left out, as the
    valued counts leave them out); ``valued`` (unweighted, counted tiers); ``valued_weighted``
    and ``valued_in_set_weighted`` (tier weights applied); ``confirming`` (valued in the
    confirming tiers, unweighted); and the ``bars`` scaled to those pooled documents
    (``valued_min``, ``confirming_min``) or to the scope's documents in a named set
    (``<set>_min``). ``row`` is a field row or a subclass row of the evidence report;
    ``documents`` and ``documents_by_set`` are its scope's counts over every set."""
    documents = pooled_documents(documents, documents_by_set, rules.pooled_exclude_sets)
    weights = rules.tier_weights
    truth = rules.truth.get(scope)
    sets = sorted(truth.valued_in_set) if truth else []
    bars: dict[str, int] = {}
    if truth is not None:
        bars["valued_min"] = truth.valued.minimum(documents)
        for set_name in sets:
            bars[f"{set_name}_min"] = truth.valued_in_set[set_name].minimum(documents_by_set.get(set_name, 0))
    if scope in rules.confirming:
        bars["confirming_min"] = rules.confirming[scope].minimum(documents)
    by_set_tier = row["valued_by_set_by_tier"]
    return {
        "documents": documents,
        "valued": row["valued"],
        "valued_weighted": _number(_weighted(row["valued_by_tier"], weights)),
        "valued_in_set_weighted": {s: _number(_weighted(by_set_tier.get(s, {}), weights)) for s in sets},
        "confirming": sum(row["valued_by_tier"].get(t, 0) for t in rules.confirming_tiers),
        "bars": bars,
    }


def failing_rules(
    measures: Mapping[str, Any],
    *,
    field: str,
    doc_class: str,
    field_type: str | None,
    scope: str,
    rules: EvidenceRules,
    contracts: frozenset[str] = frozenset(),
) -> list[str]:
    """The rules a field fails at one scope, in ``RULE_NAMES`` order. ``measures`` is
    ``scope_measures(...)`` plus ``dominant_share`` and, at the class scope,
    ``within_subclass_dominant_share`` (a share of ``None``, from no labels, fails no share
    rule; ``no_truth`` covers it). ``contracts`` holds the ``<class>.<field>`` keys whose
    contract defines an ordered scale (``load_contract_scales``)."""
    if scope not in SCOPES:
        raise ValueError(f"scope must be one of {SCOPES}, got {scope!r}")
    bars = measures["bars"]
    failing: list[str] = []
    for rule in RULE_NAMES:
        if scope not in rules.applies_to[rule]:
            continue
        if rule == "free_text":
            failed = field_type not in rules.simple_types
        elif rule == "descriptive":
            failed = field in rules.descriptive_fields
        elif rule == "needs_contract":
            key = f"{doc_class}.{field}"
            failed = key in rules.requires_contract and key not in contracts
        elif rule == "no_truth":
            failed = rules.no_truth.fails(measures["valued"])
        elif rule == "too_little_truth":
            in_sets = measures["valued_in_set_weighted"]
            failed = measures["valued_weighted"] < bars["valued_min"] or any(
                in_sets[s] < bars[f"{s}_min"] for s in rules.truth[scope].valued_in_set
            )
        elif rule == "unconfirmed_by_truth":
            failed = measures["confirming"] < bars["confirming_min"]
        elif rule == "near_constant":
            share = measures["dominant_share"]
            failed = share is not None and rules.near_constant.fails(share)
        else:
            share = measures.get("within_subclass_dominant_share")
            failed = share is not None and rules.fixed_by_subclass.fails(share)
        if failed:
            failing.append(rule)
    return failing


def _shown(measures: Mapping[str, Any]) -> dict[str, Any]:
    """The measures a verdict shows; the shares are in the row already."""
    return {
        k: v for k, v in measures.items() if k not in ("dominant_share", "within_subclass_dominant_share")
    }


def _verdict(failing: Sequence[str], measures: Mapping[str, Any] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"verdict": FAIL if failing else PASS, "failing": list(failing)}
    if measures is not None:
        out["measures"] = _shown(measures)
    return out


def judge_report(
    report: Mapping[str, Any],
    rules: EvidenceRules,
    *,
    contracts: frozenset[str] = frozenset(),
    contracts_ref: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """A copy of a field evidence report with the rules applied: ``evidence_rules`` in the
    header (with ``contracts``: the contracts file's name and sha256, null when absent), an
    ``evidence`` verdict with its measures and bars on every class-scoped field and on every
    offering subclass of a subclass-scoped field, and per class the sorted ``passing_fields``
    and ``unconfirmed_only_fields``. Raises ``ConfigError`` when the report's counted tiers are
    not the rules' ``count_tiers``, its ``pooled_exclude_sets`` are not the rules', or a set the
    rules name is not one of the report's sets."""
    if list(report["counted_tiers"]) != list(rules.count_tiers):
        raise ConfigError(
            None,
            [
                f"the report counts tiers {list(report['counted_tiers'])} but the rules "
                f"{rules.name} count {list(rules.count_tiers)}"
            ],
        )
    if list(report.get("pooled_exclude_sets", [])) != sorted(rules.pooled_exclude_sets):
        raise ConfigError(
            None,
            [
                f"the report leaves {list(report.get('pooled_exclude_sets', []))} out of its pooled "
                f"counts but the rules {rules.name} leave out {sorted(rules.pooled_exclude_sets)}"
            ],
        )
    named_sets = {s for bars in rules.truth.values() for s in bars.valued_in_set}
    unknown = sorted(named_sets - set(report["sets"]))
    if unknown:
        raise ConfigError(None, [f"rules {rules.name} name sets the report lacks: {unknown}"])

    out = copy.deepcopy(dict(report))
    out["evidence_rules"] = {
        **rules.header(),
        "contracts": dict(contracts_ref or {"name": rules.contracts, "sha256": None}),
    }
    for cls, c in out["classes"].items():
        passing: list[str] = []
        unconfirmed_only: list[str] = []
        for name, f in c["fields"].items():
            kw: dict[str, Any] = {
                "field": name,
                "doc_class": cls,
                "field_type": f["scoring_type"],
                "rules": rules,
                "contracts": contracts,
            }
            if f["scope"] == "class":
                m = scope_measures(f, c["verified_documents"], c["verified_documents_by_set"], "class", rules)
                m["dominant_share"] = f["dominant_share"]
                m["within_subclass_dominant_share"] = f["within_subclass_dominant_share"]
                failing = failing_rules(m, scope="class", **kw)
                f["evidence"] = _verdict(failing, m)
            else:
                union: set[str] = set()
                any_pass = False
                for sub in f["offered_by"]:
                    s = f["by_subclass"][sub]
                    m = scope_measures(s, s["documents"], s["documents_by_set"], "subclass", rules)
                    m["dominant_share"] = s["dominant_share"]
                    sub_failing = failing_rules(m, scope="subclass", **kw)
                    s["evidence"] = _verdict(sub_failing, m)
                    any_pass = any_pass or not sub_failing
                    union.update(sub_failing)
                failing = [] if any_pass else [r for r in RULE_NAMES if r in union]
                f["evidence"] = _verdict(failing)
            if not failing:
                passing.append(name)
            elif failing == [UNCONFIRMED]:
                unconfirmed_only.append(name)
        c["passing_fields"] = sorted(passing)
        c["unconfirmed_only_fields"] = sorted(unconfirmed_only)
    return out


def judged_evidence_from_files(*, rules: Path | str, **inputs: Any) -> dict[str, Any]:
    """``mailroom_labels.evidence.evidence_from_files(**inputs)`` counted on the rules'
    ``count_tiers``, then ``judge_report`` with the contracts file the rules name (beside the
    rules file; while it does not exist, no field has a contract): the report the script
    commits."""
    from mailroom_labels.evidence import evidence_from_files

    loaded = load_evidence_rules(rules)
    scales, ref = load_contract_scales(Path(rules).parent / loaded.contracts)
    report = evidence_from_files(
        counted_tiers=loaded.count_tiers, pooled_exclude_sets=loaded.pooled_exclude_sets, **inputs
    )
    return judge_report(report, loaded, contracts=scales, contracts_ref=ref)
