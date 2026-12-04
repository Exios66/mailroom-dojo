"""Catalog silver-label coverage gaps per class, subclass and field, from rc.19 cell provenance.

Read-only. Writes two files into out_dir:

- silver_gap_catalog.csv (one row per class x subclass x applicable field): counts, field names and
  types only, no values and no document text. This is the file to commit.
- silver_promotion_queue.csv (one row per silver cell that meets the promotion-candidate rule): a
  local working file. It holds document ids and the raw label value of each cell, which is document
  content, so it must never be committed. The script refuses an out_dir inside a git repository.

No evidence text or document previews are copied.
"""

import collections
import csv
import json
import math
import os
import re
import sys

import yaml

USAGE = (
    "usage: python3 -I silver_catalog.py <subclass_schemas.json> <core_fields_v1.json>"
    " <provenance.csv> <labels.csv> <assignments.jsonl> <profile.yaml> <out_dir>"
)
if len(sys.argv) != 8:
    sys.exit(USAGE)
ss_json, core_json, prov_csv, labels_csv, splits_jsonl, profile_yaml, out = sys.argv[1:8]
csv.field_size_limit(10**9)


def git_root(start):
    """The nearest folder at or above `start` that holds a .git entry, or None."""
    here = os.path.realpath(start)
    while True:
        if os.path.exists(os.path.join(here, ".git")):
            return here
        parent = os.path.dirname(here)
        if parent == here:
            return None
        here = parent


def inside(path, root):
    return os.path.commonpath([os.path.realpath(path), root]) == root


# The queue file holds raw label values (document content), so the output folder must be outside
# every git repository: the one this script sits in and any one that contains out_dir.
for root in {git_root(os.path.dirname(os.path.abspath(__file__))), git_root(out)} - {None}:
    if inside(out, root):
        sys.exit(
            f"refusing out_dir {out!r}: it is inside a git repository. The promotion queue holds"
            " label values and must stay out of version control. Use a folder outside the"
            " repository, then copy only silver_gap_catalog.csv in."
        )


def read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


ss = read_json(ss_json)
core = read_json(core_json)
with open(profile_yaml, encoding="utf-8") as fh:
    prof = yaml.safe_load(fh)
# Copied from config/clients/mailroom-dataset/extraction-schema/evidence-rules.yaml, version
# 2026-12-03.2: the simple types, the descriptive fields, the bars (clamp calls below) and the
# 0.90 near-constant threshold. Update them by hand if that file changes, then rebuild.
SIMPLE = {"name", "date", "money", "id", "label", "entity_list:name"}
DESCRIPTIVE = {"intent", "keywords", "subject_matter"}
TRUTH = {"hub_v9.3": "ground_truth", "owner_review": "gold"}


def clamp(share, n, lo, hi):
    return max(lo, min(hi, math.ceil(share * n)))


def fold_sub(cls, sub):
    if cls != "contract":
        return sub
    k = re.sub(r"[^a-z]+", "_", sub.lower()).strip("_")
    k = re.sub(r"_agreements?$", "", k)
    k = {"joint_venture_filing": "joint_venture", "non_compete_non_solicit": "non_compete_no_solicit"}.get(
        k, k
    )
    return k


docs = {
    r["document_id"]: (r["doc_class"], fold_sub(r["doc_class"], r["subclass"])) for r in read_csv(labels_csv)
}
unknown = sorted(
    {v for v in docs.values() if v[0] not in ss["classes"] or v[1] not in ss["classes"][v[0]]["subclasses"]}
)
if unknown:
    sys.exit(f"documents with a class or subclass that is not in the subclass schemas: {unknown}")
with open(splits_jsonl, encoding="utf-8") as fh:
    sets = {row["id"]: row["set"] for row in map(json.loads, fh)}
ndocs = collections.Counter(docs.values())
ndev = collections.Counter(v for d, v in docs.items() if sets.get(d) == "dev")


def core_role(cls, sub, f):
    c = core["classes"].get(cls, {})
    sc = c.get("subclasses", {}).get(sub, {})
    if f in sc.get("exclude", []):
        return "core_excluded_here"
    if f in sc.get("add", []):
        return "subclass_add"
    if f in c.get("core", {}):
        return "core"
    return "not_in_schema"


applic = {}
for cls, cv in ss["classes"].items():
    nsub = len(cv["subclasses"])
    offered = collections.Counter(f for s in cv["subclasses"].values() for f in s["fields"])
    for sub, sv in cv["subclasses"].items():
        for f, fv in sv["fields"].items():
            t = (
                fv.get("type")
                or (prof["classes"].get(cls, {}).get("fields", {}).get(f, {}) or {}).get("type")
                or "unknown"
            )
            applic[(cls, sub, f)] = {
                "type": t,
                "scope": "class" if offered[f] == nsub else "subclass_only",
                "subclasses_offering": offered[f],
            }


def valued(r):
    return r["presence"] == "populated" and r["value"].strip() not in ("", "[]", "None", "null")


agg = collections.defaultdict(collections.Counter)
vals = collections.defaultdict(collections.Counter)
queue = []
for r in read_csv(prov_csv):
    d = r["document_id"]
    if d not in docs:
        continue
    cls, sub = docs[d]
    k = (cls, sub, r["field"])
    if k not in applic:
        continue
    a = agg[k]
    st = sets.get(d)
    a["labelled"] += r["presence"] != "unlabeled"
    if r["presence"] == "documented_absence":
        a["documented_absent"] += 1
    if r["presence"] == "disputed_unresolved":
        a["disputed"] += 1
    if r["presence"] in ("populated", "documented_absence"):
        vals[k][r["value"].strip().lower() if valued(r) else "<empty>"] += 1
    if not valued(r):
        continue
    src = r["chosen_source"]
    tier = TRUTH.get(src, "silver")
    a["valued"] += 1
    a["valued_" + tier] += 1
    if tier != "silver":
        a["truth_valued"] += 1
        continue
    a[
        "silver_"
        + (
            "near_gold"
            if src.startswith("near_gold")
            else "interim"
            if src.startswith("interim")
            else "generated"
            if src.startswith("generated") or src in ("validation_rule", "cuad_span")
            else "other_review"
        )
    ] += 1
    multi = int(r["n_sources"] or 0) >= 2
    if multi and r["agreement"] == "unanimous":
        a["silver_multi_unanimous"] += 1
    elif multi:
        a["silver_multi_split"] += 1
    else:
        a["silver_single_source"] += 1
    if r["conflict"] == "True":
        a["silver_conflict"] += 1
    if r["needs_human"] == "True":
        a["silver_needs_human"] += 1
    promo = (
        r["conflict"] != "True"
        and r["needs_human"] != "True"
        and ((multi and r["agreement"] == "unanimous") or src in ("near_gold_reviewed", "near_gold_two_pass"))
    )
    if promo:
        a["promotable"] += 1
        a["promotable_" + str(st)] += 1
        queue.append(
            {
                "doc_id": d,
                "doc_class": cls,
                "subclass": sub,
                "field": r["field"],
                "runbook_v2_set": st,
                "value": r["value"],
                "chosen_source": src,
                "agreeing_sources": r["agreeing_sources"],
                "agreement": r["agreement"],
                "n_sources": r["n_sources"],
                "core_role": core_role(cls, sub, r["field"]),
                "reason": "multi_source_unanimous" if multi and r["agreement"] == "unanimous" else src,
            }
        )

rows = []
for (cls, sub, f), ap in sorted(applic.items()):
    a = agg[(cls, sub, f)]
    v = vals[(cls, sub, f)]
    n, nd = ndocs[(cls, sub)], ndev[(cls, sub)]
    tot = sum(v.values())
    dom = round(v.most_common(1)[0][1] / tot, 3) if tot else None
    # Bars and threshold: see the note at SIMPLE (evidence-rules.yaml, version 2026-12-03.2).
    bar_v = clamp(0.3, n, 6, 15)
    bar_dev = clamp(0.3, nd, 3, 8)
    bar_conf = clamp(0.1, n, 5, 10)
    simple = ap["type"] in SIMPLE and f not in DESCRIPTIVE
    if n == 0:
        status = "no_documents"
    elif not simple:
        status = "out_of_scope_type"
    elif a["truth_valued"] >= bar_conf:
        status = "confirmed_by_truth"
    elif dom is not None and dom >= 0.90:
        status = "near_constant"
    elif a["promotable"] >= bar_v and a["promotable_dev"] >= bar_dev:
        status = "promote_ready"
    elif a["promotable"] > 0:
        status = "silver_thin"
    elif a["valued_silver"] > 0:
        status = "silver_unvetted"
    else:
        status = "no_values"
    rows.append(
        {
            "doc_class": cls,
            "subclass": sub,
            "field": f,
            "type": ap["type"],
            "scope": ap["scope"],
            "subclasses_offering": ap["subclasses_offering"],
            "core_role": core_role(cls, sub, f),
            "documents": n,
            "dev_documents": nd,
            "labelled": a["labelled"],
            "valued": a["valued"],
            "documented_absent": a["documented_absent"],
            "disputed": a["disputed"],
            "dominant_share": dom,
            "valued_ground_truth": a["valued_ground_truth"],
            "valued_gold": a["valued_gold"],
            "valued_silver": a["valued_silver"],
            "silver_near_gold": a["silver_near_gold"],
            "silver_interim": a["silver_interim"],
            "silver_generated": a["silver_generated"],
            "silver_other_review": a["silver_other_review"],
            "silver_multi_unanimous": a["silver_multi_unanimous"],
            "silver_multi_split": a["silver_multi_split"],
            "silver_single_source": a["silver_single_source"],
            "silver_conflict": a["silver_conflict"],
            "silver_needs_human": a["silver_needs_human"],
            "promotable": a["promotable"],
            "promotable_dev": a["promotable_dev"],
            "promotable_calibration": a["promotable_calibration"],
            "promotable_heldout": a["promotable_heldout"],
            "promotable_pool": a["promotable_pool"],
            "bar_valued": bar_v,
            "bar_dev": bar_dev,
            "bar_confirming": bar_conf,
            "gold_needed_to_confirm": max(0, bar_conf - a["truth_valued"]),
            "gap_status": status,
        }
    )
os.makedirs(out, exist_ok=True)
with open(os.path.join(out, "silver_gap_catalog.csv"), "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, list(rows[0]))
    w.writeheader()
    w.writerows(rows)
QUEUE_FIELDS = [
    "doc_id",
    "doc_class",
    "subclass",
    "field",
    "runbook_v2_set",
    "value",
    "chosen_source",
    "agreeing_sources",
    "agreement",
    "n_sources",
    "core_role",
    "reason",
]
with open(os.path.join(out, "silver_promotion_queue.csv"), "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, QUEUE_FIELDS)
    w.writeheader()
    w.writerows(sorted(queue, key=lambda q: (q["doc_class"], q["subclass"], q["field"], q["doc_id"])))

print("rows", len(rows), "queue", len(queue))
print(collections.Counter(r["gap_status"] for r in rows))
print(collections.Counter(q["reason"] for q in queue))
sub_only = [r for r in rows if r["scope"] == "subclass_only" and r["gap_status"] == "promote_ready"]
print(
    "subclass-only by status:",
    collections.Counter(r["gap_status"] for r in rows if r["scope"] == "subclass_only"),
)
print(
    "no_documents:",
    sorted({(r["doc_class"], r["subclass"]) for r in rows if r["gap_status"] == "no_documents"}),
)
print("subclass-only promote_ready:")
for r in sub_only:
    print(
        f"  {r['doc_class']}/{r['subclass']}.{r['field']} {r['type']} docs={r['documents']}"
        f" promo={r['promotable']} dev={r['promotable_dev']} ho={r['promotable_heldout']}"
        f" dom={r['dominant_share']} role={r['core_role']} gold_needed={r['gold_needed_to_confirm']}"
    )
cls_ready = collections.Counter(
    (r["doc_class"], r["field"])
    for r in rows
    if r["scope"] == "class" and r["gap_status"] == "promote_ready" and r["core_role"] == "not_in_schema"
)
print(
    "class fields not in schema, promote_ready in N subclasses:",
    sorted(cls_ready.items(), key=lambda x: -x[1])[:25],
)
