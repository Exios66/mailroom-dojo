"""The label EDA digest: every analysis of ``mailroom_labels.eda`` for every class of one
revision, as one JSON-safe dict, and its Markdown rendering.

``eda_inputs(root, revision)`` loads what the analyses read (the revision through
``load_revision``, the EDA config, the evidence and derivation rules, the schema selection, the
schema lineages and the newest committed field evidence report); ``build_digest(inputs, date)``
runs them; ``render_digest_markdown`` renders the result. The digest header names every input
by id and hash, the counted tiers, the sets counted and the sets excluded (with the number of
documents left out), never a local path.

**Two header shapes under one schema id.** A ``mailroom-labels/label-eda-digest/v1`` digest
names the scoring profile by ``scoring_profile`` (the file name and its whole-file sha256) up to
the digests dated 2026-12-08, and by ``scoring_fields`` (the same
``mailroom_labels.evidence.scoring_fields_ref`` hash as the field evidence report) from
2026-12-09 (owner ruling 2026-12-09). The id stays ``v1``: dated digests are never rewritten,
and nothing reads either key back.

Per class:

- ``overview``, ``segments`` and the field ``profile`` (``mailroom_labels.eda.profiling``),
  with the fields per completeness band and per quality flag;
- ``schema``: the latest effective schema lineages (core, families, subclass schemas) checked
  against the counted labels: each core field's status, its verdict in the committed field
  evidence report and the core test on document-level field presence; each family add's
  uniting check;
- ``cooccurrence``: field presence pairs (phi, lift) over document-level presence, descriptive
  fields and the clause field left out, the average-linkage clusters, and for the strongest
  pairs the phi inside each large subclass;
- ``families`` and ``subclass_adds``: the selection's or the hypotheses' families scanned with
  the derivation's rules, and each proposed subclass add checked against the rest of the class;
- ``clauses`` (CUAD classes): annotated and unlabelled documents, every category's share, the
  clause pairs and clusters, the clause core test and the subclass profiles;
- ``deal_points`` (MAUD classes): the deal-point table.

``follow_ups`` lists what the numbers say to look at next, derived from the flags and checks by
fixed rules. Everything is counts, shares, names, ids, hashes and value tokens.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mailroom_labels.eda.clauses import (
    clause_rows,
    core_test,
    deal_points,
    item_shares,
    presence_rows_of_fields,
    subclass_profiles,
)
from mailroom_labels.eda.config import EdaConfig, load_eda_config
from mailroom_labels.eda.cooccurrence import average_linkage, pair_stats, within_subclass_phi
from mailroom_labels.eda.data import EdaData, client_paths, file_ref, load_revision, schema_subclasses
from mailroom_labels.eda.families import families_of, family_check, family_scan, subclass_add_check
from mailroom_labels.eda.profiling import class_overview, field_profile, flag_summary, segments
from mailroom_labels.evidence_rules import EvidenceRules
from mailroom_labels.extraction_schema import DerivationRules, Lineages, Selection

__all__ = [
    "DIGEST_SCHEMA",
    "EdaInputs",
    "build_digest",
    "eda_inputs",
    "latest_evidence_report",
    "render_digest_markdown",
]

DIGEST_SCHEMA = "mailroom-labels/label-eda-digest/v1"
_PASSING_SHOWN = 6


@dataclass(frozen=True)
class EdaInputs:
    data: EdaData
    config: EdaConfig
    rules: EvidenceRules
    derivation: DerivationRules
    selection: Selection
    lineages: Lineages
    evidence_report: Mapping[str, Any]
    evidence_report_ref: Mapping[str, str]
    selection_ref: Mapping[str, str]
    lineage_dir_ref: Mapping[str, Any]


def latest_evidence_report(reports: Path) -> Path:
    """The newest committed ``field-evidence-<date>.json`` (by date in its name)."""
    found = sorted(reports.glob("field-evidence-*.json"))
    if not found:
        raise FileNotFoundError("no committed field evidence report")
    return found[-1]


def eda_inputs(
    root: Path | str,
    revision: str | Sequence[str] = "current",
    *,
    client: str = "mailroom-dataset",
    sets: Sequence[str] | None = None,
    strict: bool = True,
    evidence_report: Path | None = None,
) -> EdaInputs:
    """Load every input of the digest from the committed configuration under ``root``."""
    from mailroom_labels.evidence_rules import load_evidence_rules
    from mailroom_labels.extraction_schema import load_derivation_rules, load_lineages, load_selection
    from mailroom_labels.profile import load_profile

    paths = client_paths(root, client)
    data = load_revision(revision, root=root, client=client, sets=sets, strict=strict)
    report_path = evidence_report or latest_evidence_report(paths.reports)
    lineages = load_lineages(paths.schema_dir)
    lineage_files = sorted(
        lf.rel_path
        for cls in lineages.files.values()
        for versions in cls.values()
        for lf in versions.values()
    )
    return EdaInputs(
        data=data,
        config=load_eda_config(paths.eda_config, subclasses=schema_subclasses(paths)),
        rules=load_evidence_rules(paths.evidence_rules),
        derivation=load_derivation_rules(paths.derivation_rules),
        selection=load_selection(paths.selection, load_profile(paths.profile)),
        lineages=lineages,
        evidence_report=json.loads(report_path.read_text(encoding="utf-8")),
        evidence_report_ref=file_ref(report_path),
        selection_ref=file_ref(paths.selection),
        lineage_dir_ref={"files": len(lineage_files)},
    )


def _verdicts(report: Mapping[str, Any], cls: str) -> dict[str, list[str] | None]:
    fields = report.get("classes", {}).get(cls, {}).get("fields", {})
    return {f: (row.get("evidence") or {}).get("failing") for f, row in fields.items()}


def _schema_view(inputs: EdaInputs, cls: str, field_core: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    lin = inputs.lineages
    if cls not in lin.files:
        return {"lineages": False}
    core = lin.core(cls)
    verdicts = _verdicts(inputs.evidence_report, cls)
    core_rows = []
    for f in core.schema.fields:
        test = field_core.get(f.name, {})
        core_rows.append(
            {
                "field": f.name,
                "status": f.status,
                "evidence_failing": verdicts.get(f.name),
                "core_test_passes": test.get("passes"),
                "min_share": test.get("min_share"),
                "min_subclass": test.get("min_subclass"),
                "below": test.get("below", []),
            }
        )
    subclasses: dict[str, Any] = {}
    family_members: dict[str, list[str]] = {}
    for name in sorted(lin.files[cls]):
        if name == "core" or name.startswith("families/"):
            continue
        lf = lin.latest(cls, name)
        if lf is None or lf.subclass is None:
            continue
        s = lf.schema
        subclasses[lf.subclass] = {
            "id": s.id,
            "family": s.family,
            "fields": len(s.fields),
            "adds": [f.name for f in s.fields if f.origin == "add"],
            "family_adds": [f.name for f in s.fields if f.origin == "family"],
            "core_excluded": sorted({f.name for f in core.schema.fields} - set(s.field_names)),
        }
        if s.family:
            family_members.setdefault(s.family, []).append(lf.subclass)
    # Only the families the current selection names: an older family lineage file (one the
    # selection dropped) stays on disk as history and is never shown as current.
    selected = inputs.selection.classes.get(cls)
    families = {}
    for fam in sorted(selected.families if selected else ()):
        lf = lin.latest(cls, f"families/{fam}")
        if lf is None:
            continue
        members = sorted(family_members.get(fam, []))
        adds = [f.name for f in lf.schema.fields if f.origin == "family"]
        checks = [family_check(inputs.data, cls, members, item, inputs.derivation.policy) for item in adds]
        families[fam] = {"id": lf.schema.id, "members": members, "adds": checks}
    hashes = {core.schema.hash}
    for name in lin.files[cls]:
        latest = lin.latest(cls, name)
        if latest is not None and not name.startswith("families/"):
            hashes.add(latest.schema.hash)
    return {
        "lineages": True,
        "core_id": core.schema.id,
        "selection_status": core.schema.selection_status,
        "core": core_rows,
        "families": families,
        "subclasses": subclasses,
        "distinct_effective_schemas": len(hashes),
    }


def _cooc(rows: Sequence[Any], items: Sequence[str], config: EdaConfig) -> dict[str, Any]:
    pairs = pair_stats(rows, items, min_share=config.cooc_min_share, max_share=config.cooc_max_share)
    eligible = sorted({p["a"] for p in pairs} | {p["b"] for p in pairs})
    top = pairs[: config.top_pairs]
    within = {
        f"{p['a']} + {p['b']}": within_subclass_phi(
            rows, p["a"], p["b"], min_docs=config.within_subclass_min_docs
        )
        for p in top[:3]
    }
    return {
        "items_paired": len(eligible),
        "pairs": len(pairs),
        "top_pairs": top,
        "clusters": average_linkage(pairs, min_mean_phi=config.cluster_min_mean_phi),
        "within_subclass_phi": within,
    }


def _class_digest(inputs: EdaInputs, cls: str) -> dict[str, Any]:
    data, config, rules = inputs.data, inputs.config, inputs.rules
    clause = config.clause_fields.get(cls)
    profile = field_profile(
        data,
        cls,
        bands=config.completeness_bands,
        placeholders=config.placeholder_values,
        near_constant=float(rules.near_constant.value),
        format_min_dominant_shape=config.format_min_dominant_shape,
        format_types=config.format_types,
    )
    skip = set(rules.descriptive_fields) | ({clause.field} if clause else set())
    doc_rows, names = presence_rows_of_fields(data, cls, exclude=skip)
    field_core = {
        r["item"]: r
        for r in core_test(
            doc_rows, names, min_subclass_docs=config.core_min_subclass_docs, min_share=config.core_min_share
        )
    }
    bands: dict[str, int] = {}
    for row in profile:
        key = row["band"] or "no documents"
        bands[key] = bands.get(key, 0) + 1
    out: dict[str, Any] = {
        "overview": class_overview(data)[cls],
        "segments": segments(data)[cls],
        "profile": [
            {
                k: row[k]
                for k in (
                    "field",
                    "type",
                    "scope",
                    "valued",
                    "completeness",
                    "band",
                    "distinct_values",
                    "dominant_share",
                    "flags",
                )
            }
            for row in profile
        ],
        "fields_by_band": dict(sorted(bands.items())),
        "flags": flag_summary(profile),
        "schema": _schema_view(inputs, cls, field_core),
        "field_core_test": [r for r in field_core.values() if r["passes"]],
        "cooccurrence": _cooc(doc_rows, names, config),
    }
    # Families and subclass adds: clauses for a CUAD class, fields otherwise.
    selection = inputs.selection.classes.get(cls)
    sel_families = {k: v.members for k, v in selection.families.items()} if selection else {}
    hyp = config.family_hypotheses.get(cls)
    families = families_of(sel_families, hyp)
    cuad = clause.field if clause and clause.kind == "cuad" else None
    if cuad:
        c_rows, cats, unlabelled = clause_rows(data, cls, cuad)
        items: list[str] = cats
    else:
        items = names
    policy = inputs.derivation.policy
    fam_out = {}
    for fam, members in families.items():
        scan = family_scan(data, cls, members, items, policy, clause_field=cuad)
        named = list(hyp.adds.get(fam, ())) if hyp and not sel_families else []
        fam_out[fam] = {
            "members": list(members),
            "source": "schema-selection.yaml" if sel_families else (hyp.source if hyp else None),
            "member_documents": scan[0]["member_documents"] if scan else 0,
            "passing": [
                {k: r[k] for k in ("item", "share", "outside", "lift", "unbounded_lift")}
                for r in scan
                if r["passes"]
            ][:_PASSING_SHOWN],
            "passing_count": sum(r["passes"] for r in scan),
            "named_adds": [r for r in scan if r["item"] in named],
        }
    out["families"] = fam_out
    candidates: list[tuple[str, str]] = []
    if selection:
        for sub, ss in sorted(selection.subclasses.items()):
            candidates += [(sub, p.field) for p in (*ss.add, *ss.candidates)]
    if hyp:
        candidates += sorted(hyp.subclass_adds.items())
    out["subclass_adds"] = [
        subclass_add_check(data, cls, sub, item, policy, clause_field=cuad) for sub, item in candidates
    ]
    if cuad:
        out["clauses"] = {
            "field": cuad,
            "annotated": len(c_rows),
            "unlabelled": unlabelled,
            "categories": len(cats),
            "shares": item_shares(c_rows, cats),
            "core_test": core_test(
                c_rows, cats, min_subclass_docs=config.core_min_subclass_docs, min_share=config.core_min_share
            )[:10],
            "cooccurrence": _cooc(c_rows, cats, config),
            "subclass_profiles": subclass_profiles(
                c_rows,
                cats,
                min_docs=config.profile_min_docs,
                min_present=config.profile_min_present,
                min_gap=float(policy.min_share_gap),
                min_lift=float(policy.min_lift),
                top=config.profile_top,
            ),
        }
    if clause and clause.kind == "maud":
        out["deal_points"] = deal_points(
            data,
            cls,
            clause.field,
            unknown_subclasses=config.maud_unknown_subclasses,
            small_cell_expected=config.small_cell_expected,
            small_cell_max_share=config.small_cell_max_share,
        )
    return out


def _follow_ups(classes: Mapping[str, Mapping[str, Any]]) -> list[str]:
    out = []
    for cls, c in classes.items():
        for flag in ("presence_contradiction", "placeholder", "format_inconsistent"):
            for f in c["flags"].get(flag, []):
                out.append(f"{cls}.{f}: {flag.replace('_', ' ')}; review its cells")
        for row in c["schema"].get("core", []):
            if row["core_test_passes"] is False:
                subs = ", ".join(f"{s} {v}" for s, v, _ in row["below"][:4])
                out.append(f"{cls} core field {row['field']}: under the core share in {subs}")
        for fam, body in c["schema"].get("families", {}).items():
            for add in body["adds"]:
                if not add["passes"]:
                    out.append(f"{cls} family {fam} add {add['item']}: fails {', '.join(add['failing'])}")
        for fam, body in c["families"].items():
            for add in body["named_adds"]:
                if not add["passes"]:
                    out.append(
                        f"{cls} family hypothesis {fam} add {add['item']}: fails {', '.join(add['failing'])}"
                        f" (lift {add['lift']})"
                    )
        if "clauses" in c and c["clauses"]["unlabelled"]:
            out.append(
                f"{cls}: {c['clauses']['unlabelled']} documents carry no CUAD annotation "
                "(unlabelled, not absent)"
            )
        if "deal_points" in c:
            small = [p["deal_point"] for p in c["deal_points"]["deal_points"] if p["small_cell"]]
            if small:
                out.append(
                    f"{cls}: Cramer's V of {len(small)} deal points rests on small cells; "
                    "not evidence for a family"
                )
    return out


def build_digest(inputs: EdaInputs, date: str) -> dict[str, Any]:
    """The digest (see the module docstring)."""
    classes = {cls: _class_digest(inputs, cls) for cls in inputs.data.classes}
    return {
        "report": DIGEST_SCHEMA,
        "date": date,
        **dict(inputs.data.header),
        "eda_config": inputs.config.header(),
        "derivation_rules": inputs.derivation.header(),
        "schema_selection": dict(inputs.selection_ref),
        "field_evidence_report": dict(inputs.evidence_report_ref),
        "schema_lineage_files": dict(inputs.lineage_dir_ref),
        "classes": classes,
        "follow_ups": _follow_ups(classes),
    }


# --------------------------------------------------------------------------------------------
# Markdown


def _f(x: Any) -> str:
    if x is None:
        return "-"
    if isinstance(x, bool):
        return "yes" if x else "no"
    if isinstance(x, float):
        return f"{x:.2f}"
    if isinstance(x, list):
        return ", ".join(_f(v) for v in x) or "-"
    return str(x).replace("|", "\\|")


def _table(head: Sequence[str], rows: Sequence[Sequence[Any]]) -> list[str]:
    lines = ["| " + " | ".join(head) + " |", "| " + " | ".join("---" for _ in head) + " |"]
    lines += ["| " + " | ".join(_f(v) for v in r) + " |" for r in rows]
    return [*lines, ""]


def _lift(row: Mapping[str, Any]) -> str:
    return "unbounded" if row.get("unbounded_lift") else _f(row.get("lift"))


def render_digest_markdown(digest: Mapping[str, Any]) -> str:
    """A Markdown rendering of ``build_digest``: the header, then per class its tables."""
    lines = [
        f"# Label EDA digest: {digest['date']}",
        "",
        "Written by `packages/labels/scripts/label_eda_report.py`; never edit by hand. Counts, shares, "
        "field names, ids and hashes only. Every count leaves out the documents of the excluded sets.",
        "",
    ]
    for key in (
        "revision",
        "split",
        "profile",
        "scoring_fields",
        "evidence_rules",
        "subclass_names",
        "eda_config",
        "derivation_rules",
        "schema_selection",
        "field_evidence_report",
        "schema_lineage_files",
    ):
        lines.append(f"- {key}: `{json.dumps(digest[key], sort_keys=True)}`")
    lines += [
        f"- counted tiers: {', '.join(digest['counted_tiers'])}",
        f"- counted sets: {', '.join(digest['counted_sets'])}",
        f"- excluded sets: {', '.join(digest['excluded_sets'])} "
        f"({digest['excluded_documents']} documents left out of every count)",
        "",
    ]
    for cls, c in digest["classes"].items():
        o = c["overview"]
        lines += [
            f"## {cls}",
            "",
            f"Documents: {o['documents']} "
            f"({', '.join(f'{s} {n}' for s, n in o['documents_by_set'].items())}); "
            f"subclasses {o['subclasses']}; profile fields {o['profile_fields']}; unverified, not used: "
            f"{o['unverified_documents']}; duplicate ids: {o['duplicate_ids']}. Valued cells by tier: "
            + ", ".join(f"{t} {n}" for t, n in o["valued_cells_by_tier"].items())
            + ".",
            "",
            "Fields by completeness band: "
            + ", ".join(f"{b} {n}" for b, n in c["fields_by_band"].items())
            + ".",
            "",
        ]
        lines += _table(
            [
                "Field",
                "Type",
                "Scope",
                "Valued",
                "Completeness",
                "Band",
                "Distinct",
                "Dominant share",
                "Flags",
            ],
            [
                [
                    r["field"],
                    r["type"],
                    r["scope"],
                    r["valued"],
                    r["completeness"],
                    r["band"],
                    r["distinct_values"],
                    r["dominant_share"],
                    r["flags"],
                ]
                for r in c["profile"]
            ],
        )
        s = c["schema"]
        if s.get("lineages"):
            lines += [f"### {cls}: schema {s['core_id']} ({s['selection_status']}) against the labels", ""]
            lines += _table(
                [
                    "Core field",
                    "Status",
                    "Evidence failing",
                    "Core test",
                    "Lowest subclass share",
                    "Below the core share",
                ],
                [
                    [
                        r["field"],
                        r["status"],
                        r["evidence_failing"],
                        r["core_test_passes"],
                        f"{_f(r['min_share'])} ({_f(r['min_subclass'])})",
                        [f"{b[0]} {b[1]}" for b in r["below"]],
                    ]
                    for r in s["core"]
                ],
            )
            for fam, body in s["families"].items():
                lines += [f"Family {fam} ({body['id']}; members {_f(body['members'])}):", ""]
                lines += _table(
                    ["Add", "Share", "Outside", "Lift", "Members reaching", "Failing"],
                    [
                        [
                            a["item"],
                            a["share"],
                            a["outside"],
                            _lift(a),
                            f"{a['members_reaching']}/{a['members_eligible']}",
                            a["failing"],
                        ]
                        for a in body["adds"]
                    ],
                )
            lines += [f"Distinct effective schemas: {s['distinct_effective_schemas']}.", ""]
        co = c["cooccurrence"]
        lines += [
            f"### {cls}: field co-occurrence ({co['items_paired']} fields paired, {co['pairs']} pairs)",
            "",
        ]
        lines += _table(
            ["Field", "Field", "Both", "Phi", "Lift"],
            [[p["a"], p["b"], p["both"], p["phi"], p["lift"]] for p in co["top_pairs"]],
        )
        lines += ["Clusters: " + ("; ".join(" + ".join(cl) for cl in co["clusters"]) or "none") + ".", ""]
        if c["families"]:
            lines += [f"### {cls}: families", ""]
            lines += _table(
                ["Family", "Source", "Members", "Documents", "Passing items", "Top passing"],
                [
                    [
                        f,
                        b["source"],
                        b["members"],
                        b["member_documents"],
                        b["passing_count"],
                        [f"{p['item']} ({_lift(p)})" for p in b["passing"]],
                    ]
                    for f, b in c["families"].items()
                ],
            )
            named = [(f, a) for f, b in c["families"].items() for a in b["named_adds"]]
            if named:
                lines += _table(
                    ["Family", "Named add", "Share", "Outside", "Gap", "Lift", "Members reaching", "Failing"],
                    [
                        [
                            f,
                            a["item"],
                            a["share"],
                            a["outside"],
                            a["gap"],
                            _lift(a),
                            f"{a['members_reaching']}/{a['members_eligible']}",
                            a["failing"],
                        ]
                        for f, a in named
                    ],
                )
        if c["subclass_adds"]:
            lines += [
                f"### {cls}: proposed subclass adds (uniting rules only; replication is the derivation's)",
                "",
            ]
            lines += _table(
                ["Subclass", "Item", "Valued/labelled", "Outside", "Lift", "Failing"],
                [
                    [
                        a["subclass"],
                        a["item"],
                        f"{a['valued']}/{a['labelled']}",
                        a["outside"],
                        _lift(a),
                        a["failing"],
                    ]
                    for a in c["subclass_adds"]
                ],
            )
        if "clauses" in c:
            cl = c["clauses"]
            lines += [
                f"### {cls}: CUAD clauses ({cl['annotated']} annotated, {cl['unlabelled']} unlabelled, "
                f"{cl['categories']} categories)",
                "",
            ]
            lines += _table(
                ["Clause", "Present", "Share"], [[r["item"], r["present"], r["share"]] for r in cl["shares"]]
            )
            lines += _table(
                [
                    "Clause (top 10 by share)",
                    "Share",
                    "Subclasses tested",
                    "Lowest",
                    "Below the core share",
                    "Core",
                ],
                [
                    [
                        r["item"],
                        r["share"],
                        r["subclasses_tested"],
                        f"{_f(r['min_share'])} ({_f(r['min_subclass'])})",
                        [f"{b[0]} {b[1]}" for b in r["below"]],
                        r["passes"],
                    ]
                    for r in cl["core_test"]
                ],
            )
            cc = cl["cooccurrence"]
            lines += _table(
                ["Clause", "Clause", "Both", "Phi", "Lift"],
                [[p["a"], p["b"], p["both"], p["phi"], p["lift"]] for p in cc["top_pairs"]],
            )
            lines += [
                "Clause clusters: " + ("; ".join(" + ".join(x) for x in cc["clusters"]) or "none") + ".",
                "",
            ]
            lines += _table(
                ["Subclass", "Documents", "Distinguishing clauses (share / rest)"],
                [
                    [
                        sub,
                        p["documents"],
                        "too few"
                        if p["too_few"]
                        else [f"{i['item']} {i['share']:.2f}/{i['rest']:.2f}" for i in p["items"]],
                    ]
                    for sub, p in cl["subclass_profiles"].items()
                ],
            )
        if "deal_points" in c:
            dp = c["deal_points"]
            lines += [
                f"### {cls}: MAUD deal points ({dp['documents_answered']} documents answered; "
                f"by subclass {json.dumps(dp['documents_by_subclass'], sort_keys=True)})",
                "",
            ]
            lines += _table(
                [
                    "Deal point",
                    "Answered",
                    "Forms",
                    "Dominant share",
                    "Known consideration",
                    "Cramer's V",
                    "Small cells",
                ],
                [
                    [
                        p["deal_point"],
                        p["answered"],
                        p["forms"],
                        p["dominant_share"],
                        p["known_consideration"],
                        p["cramers_v"],
                        p["small_cell"],
                    ]
                    for p in dp["deal_points"]
                ],
            )
    lines += ["## Recommended follow-ups", ""]
    lines += [f"- {x}" for x in digest["follow_ups"]] or ["- none"]
    return "\n".join(lines) + "\n"
