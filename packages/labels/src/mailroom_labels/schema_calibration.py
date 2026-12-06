"""The calibration sweep of the family policy (merger and contract design, section 2;
``derive_schemas.py --calibrate``).

For each setting of the policy grid in ``derivation-rules.yaml`` (every combination of the listed
values), the sweep derives every class's family adds, subclass excludes and would-be subclass
adds on the committed field evidence report, and counts the distinct effective schemas that
result. It then draws ``resamples`` bootstrap resamples of the report (documents drawn with
replacement within each subclass; ``schema_families.resample_row``) and measures each add's
stability: the share of resamples that select it under the same setting. The chosen setting is
the one with the fewest distinct effective schemas whose every add keeps ``min_stability``; ties
go to the setting nearest the current policy, so a sweep that cannot tell settings apart keeps
it.

What the sweep holds fixed, and so does not test: the class cores (hand-picked and gated by the
report's class verdicts), the family memberships, each field's dominant share (the report holds
no values to redraw it from), and the dependence between fields (each field resamples on its
own). A would-be subclass add is a selected ``add`` that passes every check the counts decide;
the owner's sign-off and the field contract are not counted, so the sweep shows what the
thresholds do before anyone signs. The rule "fewest distinct schemas" favours strict settings
whenever they remove adds; the report lists every setting so a reader can see that trade.
"""

from __future__ import annotations

import itertools
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

from mailroom_labels.extraction_schema import (
    DerivationInputs,
    DerivedCore,
    check_inputs_agree,
    derive_core,
    pooled_exclude_sets_of,
)
from mailroom_labels.schema_families import (
    POLICY_KEYS,
    FamilyEntry,
    FamilyPolicy,
    FieldMeta,
    choose_family_adds,
    family_evidence,
    family_excludes,
    family_numbers,
    field_meta,
    offered,
    resamples,
    subclass_add_failing,
)

REPORT_NAME = "schema-calibration"
SCRIPT = "packages/labels/scripts/derive_schemas.py --calibrate"


def settings(grid: Mapping[str, Sequence[Any]]) -> list[dict[str, Any]]:
    """Every combination of the grid's values, in ``POLICY_KEYS`` order."""
    keys = list(POLICY_KEYS)
    return [dict(zip(keys, combo, strict=True)) for combo in itertools.product(*(grid[k] for k in keys))]


@dataclass
class _Family:
    name: str
    members: tuple[str, ...]
    others: tuple[str, ...]
    ruled: frozenset[str]
    excluded: frozenset[str]
    #: entries[k]: the family's candidate entries on view k (0 observed, 1.. resamples).
    entries: list[list[FamilyEntry]]


@dataclass
class _Class:
    name: str
    subclasses: tuple[str, ...]
    core: DerivedCore
    families: dict[str, _Family]
    family_of: dict[str, str]
    metas: dict[str, FieldMeta]
    #: views[field][k]: the field's per-subclass rows on view k.
    views: dict[str, list[Mapping[str, Any]]]
    #: sub_excluded[sub]: fields the subclass excludes from any base (observed).
    sub_excluded: dict[str, frozenset[str]]
    #: adds[sub]: the selection's add picks for the subclass, in order.
    adds: dict[str, tuple[str, ...]]


def _model(inputs: DerivationInputs, cls: str) -> _Class:
    rules = inputs.derivation_rules
    cal = rules.calibration
    sel = inputs.selection.classes[cls]
    fields = inputs.report["classes"][cls]["fields"]
    subs = tuple(inputs.profile.classes[cls].subclasses)
    core = derive_core(inputs, cls)
    core_names = {f["name"] for f in core.fields}
    metas = {name: field_meta(cls, name, row) for name, row in fields.items()}
    views: dict[str, list[Mapping[str, Any]]] = {
        name: [
            row["by_subclass"],
            *resamples(
                cls,
                name,
                row["by_subclass"],
                cal.resamples,
                cal.seed,
                inputs.report["counted_tiers"],
                pooled_exclude_sets=pooled_exclude_sets_of(inputs),
            ),
        ]
        for name, row in sorted(fields.items())
    }
    families: dict[str, _Family] = {}
    family_of: dict[str, str] = {}
    for fam, fsel in sorted(sel.families.items()):
        members = fsel.members
        others = tuple(s for s in subs if s not in members)
        for m in members:
            family_of[m] = fam
        excluded = frozenset(
            f["name"]
            for f in core.fields
            if family_excludes(
                metas[f["name"]],
                fields[f["name"]]["by_subclass"],
                members,
                rules.exclude_valued_share,
                rules.min_docs,
            )
            is not None
        )
        entries: list[list[FamilyEntry]] = []
        for k in range(cal.resamples + 1):
            view_entries = []
            for name in sorted(fields):
                if name in core_names:
                    continue
                meta, by_sub = metas[name], views[name][k]
                view_entries.append(
                    FamilyEntry(
                        meta=meta,
                        numbers=family_numbers(
                            meta, by_sub, members, others, pooled_exclude_sets=pooled_exclude_sets_of(inputs)
                        ),
                        evidence_failing=tuple(
                            family_evidence(meta, by_sub, members, inputs.evidence_rules, inputs.contracts)
                        ),
                        has_contract=f"{cls}.{name}" in inputs.contracts,
                        ruled=name in fsel.rulings,
                    )
                )
            entries.append(view_entries)
        families[fam] = _Family(fam, members, others, frozenset(fsel.rulings), excluded, entries)
    sub_excluded: dict[str, frozenset[str]] = {}
    for sub in subs:
        out = set()
        for name, meta in metas.items():
            if not offered(meta, sub):
                out.add(name)
                continue
            r = fields[name]["by_subclass"].get(sub)
            if (
                r is not None
                and r["labelled"] >= rules.min_docs
                and Fraction(r["valued"], r["labelled"]) < rules.exclude_valued_share
            ):
                out.add(name)
        sub_excluded[sub] = frozenset(out)
    adds = {sub: tuple(p.field for p in sel.subclasses[sub].add) for sub in subs if sub in sel.subclasses}
    return _Class(cls, subs, core, families, family_of, metas, views, sub_excluded, adds)


def _family_adds(fam: _Family, k: int, policy: FamilyPolicy, ruling_rules: frozenset[str]) -> list[str]:
    return [e.meta.name for e, _ in choose_family_adds(fam.entries[k], policy, ruling_rules).adds]


def _subclass_adds(
    inputs: DerivationInputs, model: _Class, sub: str, k: int, policy: FamilyPolicy
) -> list[str]:
    rules = inputs.derivation_rules
    fam = model.family_of.get(sub)
    members = model.families[fam].members if fam else None
    out: list[str] = []
    for name in model.adds.get(sub, ()):
        if len(out) >= policy.subclass_max_adds:
            break
        if name not in model.metas:
            continue
        failing = subclass_add_failing(
            model.metas[name],
            model.views[name][k],
            sub,
            model.subclasses,
            members,
            policy,
            inputs.evidence_rules,
            inputs.contracts,
            rules.heldout_set,
            rules.heldout_min_labelled,
        )
        if not failing:
            out.append(name)
    return out


def _outcome(
    inputs: DerivationInputs, model: _Class, policy: FamilyPolicy
) -> tuple[dict[str, list[str]], dict[str, list[str]], dict[str, tuple[str, ...]]]:
    """On the observed report: each family's adds, each subclass's would-be adds, and each
    subclass's effective field names."""
    ruling_rules = inputs.derivation_rules.family_ruling_rules
    fam_adds = {f: _family_adds(fam, 0, policy, ruling_rules) for f, fam in model.families.items()}
    sub_adds: dict[str, list[str]] = {}
    effective: dict[str, tuple[str, ...]] = {}
    core_names = [f["name"] for f in model.core.fields]
    for sub in model.subclasses:
        fam = model.family_of.get(sub)
        base = [n for n in core_names if fam is None or n not in model.families[fam].excluded]
        if fam is not None:
            base += fam_adds[fam]
        own = _subclass_adds(inputs, model, sub, 0, policy)
        sub_adds[sub] = own
        effective[sub] = tuple([n for n in base if n not in model.sub_excluded[sub]] + own)
    return fam_adds, sub_adds, effective


def _stabilities(
    inputs: DerivationInputs,
    model: _Class,
    policy: FamilyPolicy,
    fam_adds: Mapping[str, list[str]],
    sub_adds: Mapping[str, list[str]],
) -> tuple[dict[str, dict[str, Fraction]], dict[str, dict[str, Fraction]]]:
    n = inputs.derivation_rules.calibration.resamples
    ruling_rules = inputs.derivation_rules.family_ruling_rules
    fam_stab: dict[str, dict[str, Fraction]] = {}
    for f, names in fam_adds.items():
        if not names:
            continue
        hits = dict.fromkeys(names, 0)
        for k in range(1, n + 1):
            chosen = set(_family_adds(model.families[f], k, policy, ruling_rules))
            for name in names:
                hits[name] += name in chosen
        fam_stab[f] = {name: Fraction(h, n) for name, h in hits.items()}
    sub_stab: dict[str, dict[str, Fraction]] = {}
    for sub, names in sub_adds.items():
        if not names:
            continue
        hits = dict.fromkeys(names, 0)
        for k in range(1, n + 1):
            chosen = set(_subclass_adds(inputs, model, sub, k, policy))
            for name in names:
                hits[name] += name in chosen
        sub_stab[sub] = {name: Fraction(h, n) for name, h in hits.items()}
    return fam_stab, sub_stab


def _f(x: Fraction | None) -> float | None:
    return None if x is None else round(float(x), 6)


def _distance(
    values: Mapping[str, Any], current: Mapping[str, Any], grid: Mapping[str, Sequence[Any]]
) -> int:
    return sum(abs(list(grid[k]).index(values[k]) - list(grid[k]).index(current[k])) for k in POLICY_KEYS)


def calibrate(inputs: DerivationInputs, *, date: str) -> dict[str, Any]:
    """Run the sweep and return the calibration report (counts, shares and field names only)."""
    check_inputs_agree(inputs)
    rules = inputs.derivation_rules
    cal = rules.calibration
    current = rules.policy.values()
    models = [_model(inputs, cls) for cls in sorted(inputs.selection.classes)]
    rows: list[dict[str, Any]] = []
    for values in settings(cal.grid):
        policy = rules.policy.with_values(values)
        by_class: dict[str, int] = {}
        n_fam = n_sub = 0
        stabilities: list[Fraction] = []
        for model in models:
            fam_adds, sub_adds, effective = _outcome(inputs, model, policy)
            by_class[model.name] = len(set(effective.values()))
            n_fam += sum(len(v) for v in fam_adds.values())
            n_sub += sum(len(v) for v in sub_adds.values())
            fam_stab, sub_stab = _stabilities(inputs, model, policy, fam_adds, sub_adds)
            stabilities += [s for d in fam_stab.values() for s in d.values()]
            stabilities += [s for d in sub_stab.values() for s in d.values()]
        low = min(stabilities) if stabilities else None
        rows.append(
            {
                "values": dict(values),
                "distinct_schemas": sum(by_class.values()),
                "by_class": by_class,
                "family_adds": n_fam,
                "subclass_adds": n_sub,
                "min_stability": _f(low),
                "stable": low is None or low >= cal.min_stability,
                "distance_from_current": _distance(values, current, cal.grid),
            }
        )
    eligible = [i for i, r in enumerate(rows) if r["stable"]]
    chosen_i = (
        min(eligible, key=lambda i: (rows[i]["distinct_schemas"], rows[i]["distance_from_current"], i))
        if eligible
        else None
    )
    detail = (
        _detail(inputs, models, rules.policy.with_values(rows[chosen_i]["values"]))
        if chosen_i is not None
        else {}
    )
    return {
        "report": {"name": REPORT_NAME, "date": date, "written_by": SCRIPT},
        "inputs": {
            "selection": {"name": inputs.selection.name, "sha256": inputs.selection.sha256},
            "derivation_rules": rules.header(),
            "evidence_rules": {"name": inputs.evidence_rules.name, "sha256": inputs.evidence_rules.sha256},
            "contracts": dict(inputs.contracts_ref),
            "evidence_report": dict(inputs.report_ref),
        },
        "method": {
            "resamples": cal.resamples,
            "min_stability": _f(cal.min_stability),
            "seed": cal.seed,
            "grid": {k: list(v) for k, v in cal.grid.items()},
            "bootstrap": "documents drawn with replacement within each subclass, per field",
            "choice": "fewest distinct effective schemas with every add at or above min_stability; "
            "ties to the setting nearest the current policy",
            "held_fixed": [
                "class cores",
                "family memberships",
                "dominant shares",
                "dependence between fields",
            ],
        },
        "classes": {
            m.name: {
                "subclasses": len(m.subclasses),
                "families": {f: list(fam.members) for f, fam in m.families.items()},
            }
            for m in models
        },
        "current": current,
        "chosen": None
        if chosen_i is None
        else {
            "index": chosen_i,
            "values": rows[chosen_i]["values"],
            "distinct_schemas": rows[chosen_i]["distinct_schemas"],
        },
        "current_matches_chosen": chosen_i is not None and rows[chosen_i]["values"] == current,
        "chosen_detail": detail,
        "settings": rows,
    }


def _detail(inputs: DerivationInputs, models: Sequence[_Class], policy: FamilyPolicy) -> dict[str, Any]:
    """At the chosen setting: each family's adds with their stability, every field that unites a
    family on the observed report with what blocks it and how stable it would be with a field
    contract, and each subclass's would-be adds and effective field names."""
    n = inputs.derivation_rules.calibration.resamples
    ruling_rules = inputs.derivation_rules.family_ruling_rules
    out: dict[str, Any] = {}
    for model in models:
        fam_adds, sub_adds, effective = _outcome(inputs, model, policy)
        fam_stab, sub_stab = _stabilities(inputs, model, policy, fam_adds, sub_adds)
        families: dict[str, Any] = {}
        for f, fam in model.families.items():
            observed = choose_family_adds(fam.entries[0], policy, ruling_rules)

            # The same choice with every field given a contract: how stable the fields that
            # unite the family would be once G5 writes their contracts.
            def with_contract(entries: Sequence[FamilyEntry]) -> list[str]:
                return [
                    e.meta.name
                    for e, _ in choose_family_adds(
                        [FamilyEntry(e.meta, e.numbers, e.evidence_failing, True, e.ruled) for e in entries],
                        policy,
                        ruling_rules,
                    ).adds
                ]

            would = with_contract(fam.entries[0])
            hits = dict.fromkeys(would, 0)
            for k in range(1, n + 1):
                chosen = set(with_contract(fam.entries[k]))
                for name in would:
                    hits[name] += name in chosen
            uniting = []
            for e, blocked in observed.candidates:
                uniting.append(
                    {
                        "field": e.meta.name,
                        "blocked_by": list(blocked),
                        "share": _f(e.numbers.share),
                        "share_outside": _f(e.numbers.outside),
                        "lift": _f(e.numbers.lift),
                        "stability_with_contract": _f(Fraction(hits[e.meta.name], n))
                        if e.meta.name in hits
                        else None,
                    }
                )
            families[f] = {
                "members": list(fam.members),
                "excluded": sorted(fam.excluded),
                "adds": [{"field": a, "stability": _f(fam_stab.get(f, {}).get(a))} for a in fam_adds[f]],
                "candidates": uniting,
            }
        out[model.name] = {
            "families": families,
            "subclass_adds": [
                {"subclass": s, "field": a, "stability": _f(sub_stab.get(s, {}).get(a))}
                for s, names in sub_adds.items()
                for a in names
            ],
            "effective_schemas": {s: list(v) for s, v in effective.items()},
        }
    return out


def to_json(report: Mapping[str, Any]) -> str:
    """The report as JSON. The settings are a table (``columns`` and one line per row: the policy
    values in ``POLICY_KEYS`` order, then the outcome) so the file stays small and diffable."""
    head = {k: v for k, v in report.items() if k != "settings"}
    classes = sorted(report["classes"])
    columns = [
        *POLICY_KEYS,
        "distinct_schemas",
        *(f"distinct_schemas.{c}" for c in classes),
        "family_adds",
        "subclass_adds",
        "min_stability",
        "stable",
        "distance_from_current",
    ]
    rows = []
    for r in report["settings"]:
        row = [
            *(r["values"][k] for k in POLICY_KEYS),
            r["distinct_schemas"],
            *(r["by_class"][c] for c in classes),
            r["family_adds"],
            r["subclass_adds"],
            r["min_stability"],
            r["stable"],
            r["distance_from_current"],
        ]
        rows.append("   " + json.dumps(row, separators=(",", ":")))
    text = json.dumps(head, indent=1, ensure_ascii=True)
    table = ' "settings": {\n  "columns": ' + json.dumps(columns) + ',\n  "rows": [\n' + ",\n".join(rows)
    return text[:-2] + ",\n" + table + "\n  ]\n }\n}\n"


def to_markdown(report: Mapping[str, Any]) -> str:
    """A short human summary of the calibration report; the JSON beside it is the record."""
    m = report["method"]
    lines = [
        f"# Schema calibration, {report['report']['date']}",
        "",
        f"Written by `{report['report']['written_by']}`; do not edit by hand. The JSON file of the "
        "same name holds every setting.",
        "",
        "## Method",
        "",
        f"- {len(report['settings'])} settings of the family policy (every combination of the grid "
        "in `derivation-rules.yaml`).",
        f"- {m['resamples']} bootstrap resamples ({m['bootstrap']}), seed {m['seed']}.",
        f"- Choice: {m['choice']}; an add is stable at {m['min_stability']} or more.",
        f"- Held fixed: {', '.join(m['held_fixed'])}.",
        "- Fewest distinct schemas favours strict settings whenever they remove adds: read the "
        "settings table before copying a choice.",
        "",
        "## Choice",
        "",
    ]
    chosen = report["chosen"]
    if chosen is None:
        lines.append("No setting keeps every add stable; the policy is left as it is.")
    else:
        lines.append("| key | current | chosen |")
        lines.append("|:--|--:|--:|")
        for k, v in chosen["values"].items():
            lines.append(f"| {k} | {report['current'][k]} | {v} |")
        lines += [
            "",
            f"Distinct effective schemas at the choice: {chosen['distinct_schemas']}. "
            f"The current policy {'matches' if report['current_matches_chosen'] else 'does not match'} "
            "the choice.",
        ]
    lines += ["", "## At the choice", ""]
    for cls, d in report["chosen_detail"].items():
        n_sub = report["classes"][cls]["subclasses"]
        distinct = len({tuple(v) for v in d["effective_schemas"].values()})
        lines.append(f"### {cls}")
        lines.append("")
        lines.append(f"{n_sub} subclasses, {distinct} distinct effective schemas.")
        lines.append("")
        if not d["families"]:
            lines.append("No families.")
        for f, fam in d["families"].items():
            adds = ", ".join(f"{a['field']} ({a['stability']})" for a in fam["adds"]) or "none"
            lines.append(f"- Family `{f}` ({', '.join(fam['members'])}): adds {adds}.")
            if fam["excluded"]:
                lines.append(f"  Excludes {', '.join(fam['excluded'])}.")
            for c in fam["candidates"]:
                stab = c["stability_with_contract"]
                lines.append(
                    f"  - candidate `{c['field']}`: share {c['share']} against {c['share_outside']}, "
                    f"blocked by {', '.join(c['blocked_by'])}"
                    + (f"; stability with a contract {stab}" if stab is not None else "")
                    + "."
                )
        for a in d["subclass_adds"]:
            lines.append(
                f"- Would-be subclass add `{a['subclass']}`/`{a['field']}`: stability {a['stability']}."
            )
        lines.append("")
    lines += ["## Settings with the fewest distinct schemas", ""]
    lines.append("| distinct | family adds | subclass adds | min stability | stable | distance | values |")
    lines.append("|--:|--:|--:|--:|:--|--:|:--|")
    ranked = sorted(
        report["settings"], key=lambda r: (not r["stable"], r["distinct_schemas"], r["distance_from_current"])
    )
    for r in ranked[:10]:
        vals = ", ".join(f"{k}={v}" for k, v in r["values"].items())
        lines.append(
            f"| {r['distinct_schemas']} | {r['family_adds']} | {r['subclass_adds']} | {r['min_stability']} "
            f"| {'yes' if r['stable'] else 'no'} | {r['distance_from_current']} | {vals} |"
        )
    spread = sorted({r["distinct_schemas"] for r in report["settings"]})
    lines += ["", f"Distinct schema counts over all settings: {spread}.", ""]
    return "\n".join(lines)
