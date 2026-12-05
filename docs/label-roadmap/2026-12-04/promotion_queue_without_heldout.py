"""Write the committed copy of the rc.19 silver promotion queue, held-out documents left out.

One-off build, kept beside its output for provenance (`README.md` in this folder). It reads the
full `silver_promotion_queue.csv` that `silver_catalog.py` writes (kept in the project's shared
files; it holds held-out rows, so it is never committed), leaves out every held-out and
held-out-retired document, and adds each field's role in the newest extraction schema lineage
of its subclass. The label values are kept (owner ruling, 2026-12-05, `.claude/rules/label-work.md`).

Run from the repository root:

    python3 -I docs/label-roadmap/2026-12-04/promotion_queue_without_heldout.py \
        <silver_promotion_queue.csv> config/clients/mailroom-dataset/splits/runbook-v2 \
        config/clients/mailroom-dataset/extraction-schema <out.csv>

It reads the split sets from the committed runbook-v2 files and stops if the queue's own set
column disagrees with them. It draws from `pool`, `calibration` and `dev` only and stops if a
held-out or held-out-retired row would reach the output (`.claude/rules/label-work.md`).
"""

import collections
import csv
import json
import os
import re
import sys

import yaml

KEPT_SETS = {"pool", "calibration", "dev"}
COLUMNS = [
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
    "reason",
    "core_role_v1",
    "schema_role",
    "schema_status",
    "schema_lineage",
    "selection_status",
]


def newest_lineage(folder: str, stem: str) -> str:
    versions = [
        int(m.group(1))
        for name in os.listdir(folder)
        if (m := re.fullmatch(re.escape(stem) + r"\.v(\d+)\.yaml", name))
    ]
    if not versions:
        raise SystemExit(f"no lineage file for {stem} in {folder}")
    return os.path.join(folder, f"{stem}.v{max(versions)}.yaml")


def schema_roles(schema_dir: str, cls: str, sub: str) -> tuple[str, str, dict[str, tuple[str, str]]]:
    with open(newest_lineage(os.path.join(schema_dir, cls), sub), encoding="utf-8") as fh:
        doc = yaml.safe_load(fh)
    roles = {}
    for f in doc.get("candidates") or []:
        roles[f["field"]] = ("candidate", "proposed")
    origin_role = {"core": "core", "family": "family_add", "subclass": "subclass_add"}
    for f in doc.get("effective") or []:
        roles[f["name"]] = (origin_role[f["origin"]], f["status"])
    return doc["id"], doc["selection_status"], roles


def main(queue_csv: str, splits_dir: str, schema_dir: str, out_csv: str) -> None:
    with open(os.path.join(splits_dir, "assignments.jsonl"), encoding="utf-8") as fh:
        sets = {j["id"]: j["set"] for j in map(json.loads, fh)}
    with open(os.path.join(splits_dir, "heldout-retired.ids"), encoding="utf-8") as fh:
        retired = {line.strip() for line in fh if line.strip() and not line.startswith("#")}

    with open(queue_csv, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    mismatched = [r["doc_id"] for r in rows if sets.get(r["doc_id"]) != r["runbook_v2_set"]]
    if mismatched:
        raise SystemExit(f"{len(mismatched)} rows disagree with the committed split sets")

    lineages: dict[tuple[str, str], tuple[str, str, dict[str, tuple[str, str]]]] = {}
    out, dropped = [], collections.Counter()
    for r in rows:
        if r["doc_id"] in retired:
            dropped["heldout-retired"] += 1
            continue
        if r["runbook_v2_set"] not in KEPT_SETS:
            dropped[r["runbook_v2_set"]] += 1
            continue
        key = (r["doc_class"], r["subclass"])
        if key not in lineages:
            lineages[key] = schema_roles(schema_dir, *key)
        lineage_id, selection_status, roles = lineages[key]
        role, status = roles.get(r["field"], ("not_in_schema", ""))
        row = dict(r)
        row["core_role_v1"] = row.pop("core_role")
        row.update(
            schema_role=role,
            schema_status=status,
            schema_lineage=lineage_id,
            selection_status=selection_status,
        )
        out.append(row)

    if any(set(r) != set(COLUMNS) for r in out):
        raise SystemExit("the queue's columns are not the expected ones")
    if any(sets[r["doc_id"]] == "heldout" or r["doc_id"] in retired for r in out):
        raise SystemExit("a held-out row reached the output")
    with open(out_csv, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(out)

    print("queue rows", len(rows), "written", len(out), "left out", dict(dropped))
    print("by set", dict(collections.Counter(r["runbook_v2_set"] for r in out)))
    print("by schema role", dict(collections.Counter(r["schema_role"] for r in out)))
    print(
        "core rows by selection status",
        dict(
            collections.Counter(
                r["selection_status"] for r in out if r["schema_role"] in ("core", "family_add")
            )
        ),
    )
    print(
        "by role and status",
        dict(collections.Counter((r["schema_role"], r["schema_status"]) for r in out)),
    )


if __name__ == "__main__":
    if len(sys.argv) != 5:
        raise SystemExit(
            "usage: promotion_queue_without_heldout.py <queue.csv> <splits dir> <schema dir> <out.csv>"
        )
    main(*sys.argv[1:5])
