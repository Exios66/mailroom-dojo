"""Evidence rules: the gate a field must pass before it can enter a core extraction schema or be
admitted to one (core extraction schema design, section 2; plan, step 2).

The rules live in a client's ``extraction-schema/evidence-rules.yaml`` (schema
``mailroom-labels/evidence-rules/v1``). Every threshold, every simple type and every descriptive
field name is read from that file; this module holds only the closed set of rule names and what
each one measures:

- ``free_text``: the field's Dojo type (the scoring profile's) is not a simple type; a field the
  scoring profile does not declare has no Dojo type and fails it.
- ``descriptive``: the field is a classification or summary output (named in the file).
- ``no_truth``: no non-empty truth at all.
- ``too_little_truth``: too few valued documents overall or in a named set (``dev``), with one
  bar for class-scoped fields and one for subclass-scoped fields.
- ``near_constant``: the most common value's share is too high.
- ``fixed_by_subclass``: the within-subclass dominant share is too high (class-scoped fields).

``judge_report`` applies the rules to a field evidence report (``mailroom_labels.evidence``).
A class-scoped field is judged on its class-wide numbers; a subclass-scoped field (offered by
named subclasses in the scoring profile) is judged per offering subclass, and it passes when at
least one offering subclass passes (its ``failing`` list is then empty; otherwise it is the
union of the subclasses' failing rules). Every failing rule is named, in the closed-set order.

The report's counted tiers must be the file's ``count_tiers``, so a verdict never rests on tiers
the rules did not name. The header carries the file's name, sha256, version and status: while
the file says ``provisional``, so does every report judged by it.
"""

from __future__ import annotations

import copy
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any

import yaml

from mailroom_labels.errors import ConfigError
from mailroom_labels.models import TIERS
from mailroom_labels.profile import load_unique_yaml

EVIDENCE_RULES_SCHEMA = "mailroom-labels/evidence-rules/v1"
#: The closed set of rule names, in the order failing rules are listed.
RULE_NAMES = (
    "free_text",
    "descriptive",
    "no_truth",
    "too_little_truth",
    "near_constant",
    "fixed_by_subclass",
)
SCOPES = ("class", "subclass")
STATUSES = ("provisional", "approved")
OPERATORS = ("fail_below", "fail_at_or_above", "fail_at_or_below")
PASS, FAIL = "pass", "fail"

_TOP_KEYS = {"schema", "version", "status", "source", "threshold_method", "count_tiers", "rules"}
_RULE_KEYS: dict[str, set[str]] = {
    "free_text": {"description", "applies_to", "simple_types"},
    "descriptive": {"description", "applies_to", "fields"},
    "no_truth": {"description", "applies_to", "valued"},
    "too_little_truth": {"description", "applies_to"},  # plus one key per scope it applies to
    "near_constant": {"description", "applies_to", "dominant_share"},
    "fixed_by_subclass": {"description", "applies_to", "within_subclass_dominant_share"},
}


@dataclass(frozen=True)
class Bar:
    """One threshold: ``operator`` (one of ``OPERATORS``) and its ``value``."""

    operator: str
    value: float

    def fails(self, measured: float) -> bool:
        if self.operator == "fail_below":
            return measured < self.value
        if self.operator == "fail_at_or_above":
            return measured >= self.value
        return measured <= self.value


@dataclass(frozen=True)
class TruthBars:
    """``too_little_truth`` for one scope: the overall bar and one bar per named set."""

    valued: Bar
    valued_in_set: Mapping[str, Bar]


@dataclass(frozen=True)
class EvidenceRules:
    name: str
    sha256: str
    version: str
    status: str
    source: str
    threshold_method: str
    count_tiers: tuple[str, ...]
    applies_to: Mapping[str, frozenset[str]]
    simple_types: frozenset[str]
    descriptive_fields: frozenset[str]
    no_truth: Bar
    truth: Mapping[str, TruthBars]
    near_constant: Bar
    fixed_by_subclass: Bar

    def header(self) -> dict[str, str]:
        """How a report names the rules: file name and hash, version and status; no path."""
        return {
            "name": self.name,
            "sha256": self.sha256,
            "version": self.version,
            "status": self.status,
            "source": self.source,
            "threshold_method": self.threshold_method,
        }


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
    if kind == "count":
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            problems.append(f"{where}.{op}: must be an integer >= 0, got {value!r}")
            return None
    elif (
        isinstance(value, bool)
        or not isinstance(value, int | float)
        or not math.isfinite(value)
        or not 0 <= value <= 1
    ):
        problems.append(f"{where}.{op}: must be a share in [0, 1], got {value!r}")
        return None
    return Bar(op, float(value) if kind == "share" else int(value))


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


def _truth(raw: Any, where: str, problems: list[str]) -> TruthBars | None:
    if not isinstance(raw, dict) or not set(raw) <= {"valued", "valued_in_set"} or "valued" not in raw:
        problems.append(f"{where}: keys must be valued and optionally valued_in_set")
        return None
    valued = _bar(raw["valued"], f"{where}.valued", "count", problems)
    per_set_raw = raw.get("valued_in_set", {})
    per_set: dict[str, Bar] = {}
    if not isinstance(per_set_raw, dict):
        problems.append(f"{where}.valued_in_set: must map a set name to a bar")
    else:
        for set_name, bar_raw in per_set_raw.items():
            bar = _bar(bar_raw, f"{where}.valued_in_set.{set_name}", "count", problems)
            if bar is not None:
                per_set[str(set_name)] = bar
    return TruthBars(valued, dict(sorted(per_set.items()))) if valued is not None else None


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
    tiers = raw["count_tiers"]
    if (
        not isinstance(tiers, list)
        or not tiers
        or not all(isinstance(t, str) for t in tiers)
        or len(set(tiers)) != len(tiers)
        or not set(tiers) <= set(TIERS)
    ):
        problems.append(f"count_tiers: must be a non-empty list of distinct tiers of {list(TIERS)}")
        tiers = []
    rules = raw["rules"]
    if not isinstance(rules, dict) or set(rules) != set(RULE_NAMES):
        got = sorted(rules) if isinstance(rules, dict) else rules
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
        expected = _RULE_KEYS[rule] | (set(scopes) if rule == "too_little_truth" else set())
        if set(body) != expected:
            problems.append(f"rules.{rule}: keys must be {sorted(expected)}, got {sorted(body)}")
        if not isinstance(body.get("description"), str) or not body.get("description", "").strip():
            problems.append(f"rules.{rule}.description: must be a non-empty string")
    if problems:
        raise ConfigError(path, problems)

    simple = _names(rules["free_text"]["simple_types"], "rules.free_text.simple_types", problems)
    descriptive = _names(rules["descriptive"]["fields"], "rules.descriptive.fields", problems)
    no_truth = _bar(rules["no_truth"]["valued"], "rules.no_truth.valued", "count", problems)
    truth = {
        scope: _truth(rules["too_little_truth"][scope], f"rules.too_little_truth.{scope}", problems)
        for scope in sorted(applies["too_little_truth"])
    }
    near_raw = rules["near_constant"]["dominant_share"]
    near = _bar(near_raw, "rules.near_constant.dominant_share", "share", problems)
    fixed = _bar(
        rules["fixed_by_subclass"]["within_subclass_dominant_share"],
        "rules.fixed_by_subclass.within_subclass_dominant_share",
        "share",
        problems,
    )
    if "subclass" in applies["fixed_by_subclass"]:
        problems.append(
            "rules.fixed_by_subclass.applies_to: a subclass-scoped field has no within-subclass share"
        )
    if problems:
        raise ConfigError(path, problems)
    assert simple is not None and descriptive is not None and no_truth is not None
    assert near is not None and fixed is not None and all(t is not None for t in truth.values())
    return EvidenceRules(
        name=name,
        sha256=digest,
        version=raw["version"],
        status=raw["status"],
        source=raw["source"],
        threshold_method=raw["threshold_method"],
        count_tiers=tuple(t for t in TIERS if t in tiers),
        applies_to=applies,
        simple_types=simple,
        descriptive_fields=descriptive,
        no_truth=no_truth,
        truth={k: v for k, v in truth.items() if v is not None},
        near_constant=near,
        fixed_by_subclass=fixed,
    )


def load_evidence_rules(path: Path | str) -> EvidenceRules:
    """Read and validate an ``evidence-rules.yaml``; raises ``ConfigError`` on any problem."""
    path = Path(path)
    try:
        data = path.read_bytes()
        raw = load_unique_yaml(data.decode("utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise ConfigError(path, [f"cannot read: {exc}"]) from exc
    return parse_evidence_rules(raw, name=path.name, digest=sha256(data).hexdigest(), path=path)


def failing_rules(
    measures: Mapping[str, Any],
    *,
    field: str,
    field_type: str | None,
    scope: str,
    rules: EvidenceRules,
) -> list[str]:
    """The rules a field fails at one scope, in ``RULE_NAMES`` order. ``measures`` holds
    ``valued``, ``valued_by_set``, ``dominant_share`` and, for the class scope,
    ``within_subclass_dominant_share`` (a share of ``None``, from no labels, fails no share
    rule; ``no_truth`` covers it)."""
    if scope not in SCOPES:
        raise ValueError(f"scope must be one of {SCOPES}, got {scope!r}")
    failing: list[str] = []
    for rule in RULE_NAMES:
        if scope not in rules.applies_to[rule]:
            continue
        if rule == "free_text":
            failed = field_type not in rules.simple_types
        elif rule == "descriptive":
            failed = field in rules.descriptive_fields
        elif rule == "no_truth":
            failed = rules.no_truth.fails(measures["valued"])
        elif rule == "too_little_truth":
            bars = rules.truth[scope]
            failed = bars.valued.fails(measures["valued"]) or any(
                bar.fails(measures["valued_by_set"][set_name]) for set_name, bar in bars.valued_in_set.items()
            )
        elif rule == "near_constant":
            share = measures["dominant_share"]
            failed = share is not None and rules.near_constant.fails(share)
        else:
            share = measures.get("within_subclass_dominant_share")
            failed = share is not None and rules.fixed_by_subclass.fails(share)
        if failed:
            failing.append(rule)
    return failing


def _verdict(failing: Sequence[str]) -> dict[str, Any]:
    return {"verdict": FAIL if failing else PASS, "failing": list(failing)}


def judge_report(report: Mapping[str, Any], rules: EvidenceRules) -> dict[str, Any]:
    """A copy of a field evidence report with the rules applied: ``evidence_rules`` in the
    header, an ``evidence`` verdict on every field (and on every offering subclass of a
    subclass-scoped field), and per class the sorted ``passing_fields``. Raises ``ConfigError``
    when the report's counted tiers are not the rules' ``count_tiers`` or a set the rules name
    is not one of the report's sets."""
    if list(report["counted_tiers"]) != list(rules.count_tiers):
        raise ConfigError(
            None,
            [
                f"the report counts tiers {list(report['counted_tiers'])} but the rules "
                f"{rules.name} count {list(rules.count_tiers)}"
            ],
        )
    named_sets = {s for bars in rules.truth.values() for s in bars.valued_in_set}
    unknown = sorted(named_sets - set(report["sets"]))
    if unknown:
        raise ConfigError(None, [f"rules {rules.name} name sets the report lacks: {unknown}"])

    out = copy.deepcopy(dict(report))
    out["evidence_rules"] = rules.header()
    for c in out["classes"].values():
        passing = []
        for name, f in c["fields"].items():
            field_type = f["scoring_type"]
            if f["scope"] == "class":
                failing = failing_rules(f, field=name, field_type=field_type, scope="class", rules=rules)
            else:
                union: set[str] = set()
                any_pass = False
                for sub in f["offered_by"]:
                    s = f["by_subclass"][sub]
                    sub_failing = failing_rules(
                        s, field=name, field_type=field_type, scope="subclass", rules=rules
                    )
                    s["evidence"] = _verdict(sub_failing)
                    any_pass = any_pass or not sub_failing
                    union.update(sub_failing)
                failing = [] if any_pass else [r for r in RULE_NAMES if r in union]
            f["evidence"] = _verdict(failing)
            if not failing:
                passing.append(name)
        c["passing_fields"] = sorted(passing)
    return out


def judged_evidence_from_files(*, rules: Path | str, **inputs: Any) -> dict[str, Any]:
    """``mailroom_labels.evidence.evidence_from_files(**inputs)`` counted on the rules'
    ``count_tiers``, then ``judge_report``: the report the script commits."""
    from mailroom_labels.evidence import evidence_from_files

    loaded = load_evidence_rules(rules)
    return judge_report(evidence_from_files(counted_tiers=loaded.count_tiers, **inputs), loaded)
