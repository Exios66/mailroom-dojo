"""Cut the rc.19 silver catalog and promotion queue down to each subclass's schema fields.

One-off build for the dated record in this folder (see its README). It reads the silver gap
catalog and the promotion queue of `docs/label-roadmap/2026-12-04/`, the runbook-v2 split, the
newest extraction schema lineage of every subclass and the two label snapshots that hold gold
today, and writes two files with ids, counts and provenance tokens only, never a label value:

- `core_field_catalog.csv`: one row per class, subclass and field the subclass's newest lineage
  takes from its class core or its family, with document, candidate and existing-gold counts
  per split (held-out never counted) and a review status;
- `core_field_review_queue.csv`: the queue's candidates on those fields, in review order.

Run from the repository root:

    .venv/bin/python -I docs/label-roadmap/2026-12-05/core_field_review.py \
        docs/label-roadmap/2026-12-04/silver_promotion_queue_without_heldout.csv \
        docs/label-roadmap/2026-12-04/silver_gap_catalog.csv \
        config/clients/mailroom-dataset/splits/runbook-v2 \
        config/clients/mailroom-dataset/extraction-schema labels docs/label-roadmap/2026-12-05
"""

from __future__ import annotations

import csv
import json
import os
import re
import sys
from collections import Counter

import yaml

HELD_OUT = {"heldout", "heldout-retired"}
SET_ORDER = {"dev": 1, "calibration": 2, "pool": 3}
STATUS_ORDER = {"review": 1, "optional": 2, "held_placeholder": 3}
REASON_ORDER = {"near_gold_reviewed": 1, "near_gold_two_pass": 2, "multi_source_unanimous": 3}
ORIGIN_ROLE = {"core": "core", "family": "family_add"}
# Per-split columns of the gap catalog; its pooled columns count held-out documents and stay there.
GAP_COLUMNS = ["promotable_dev", "promotable_calibration", "promotable_pool"]
QUEUE_COLUMNS = [
    "review_order",
    "review_batch",
    "review_status",
    "round_eligible",
    "doc_id",
    "doc_class",
    "subclass",
    "field",
    "field_origin",
    "runbook_v2_set",
    "chosen_source",
    "agreeing_sources",
    "agreement",
    "n_sources",
    "reason",
    "schema_status",
    "schema_lineage",
]
OWNER_REVIEW_SNAPSHOT = "near-gold-2026-11-30-r4"
LEGACY_REVIEW_SNAPSHOT = "gold-review-2026-11-18-r2"


def newest(folder: str, stem: str) -> str:
    found = [
        (int(m.group(1)), f)
        for f in os.listdir(folder)
        if (m := re.fullmatch(re.escape(stem) + r"\.v(\d+)\.yaml", f))
    ]
    if not found:
        raise SystemExit(f"no lineage file for {stem} in {folder}")
    return os.path.join(folder, max(found)[1])


def schema_fields(schema_dir: str) -> dict[tuple[str, str], dict]:
    """(class, subclass) -> lineage id, selection status, and each core or family field: status, origin."""
    out = {}
    for cls in sorted(os.listdir(schema_dir)):
        folder = os.path.join(schema_dir, cls)
        if not os.path.isdir(folder):
            continue
        stems = {re.sub(r"\.v\d+\.yaml$", "", f) for f in os.listdir(folder) if f.endswith(".yaml")}
        for sub in sorted(stems - {"core"}):
            with open(newest(folder, sub), encoding="utf-8") as fh:
                doc = yaml.safe_load(fh)
            fields = {
                f["name"]: (f["status"], f["origin"]) for f in doc["effective"] if f["origin"] in ORIGIN_ROLE
            }
            out[(cls, sub)] = {"lineage": doc["id"], "selection": doc["selection_status"], "fields": fields}
    return out


def splits(splits_dir: str, schema_dir: str) -> dict[str, tuple[str, str, str]]:
    """doc_id -> (set, class, schema subclass name)."""
    with open(os.path.join(schema_dir, "subclass-names.yaml"), encoding="utf-8") as fh:
        names = yaml.safe_load(fh)["classes"]
    docs = {}
    with open(os.path.join(splits_dir, "assignments.jsonl"), encoding="utf-8") as fh:
        for line in fh:
            row = json.loads(line)
            sub = names.get(row["doc_class"], {}).get(row["subclass"], row["subclass"])
            docs[row["id"]] = (row["set"], row["doc_class"], sub)
    with open(os.path.join(splits_dir, "heldout-retired.ids"), encoding="utf-8") as fh:
        for line in fh:
            if line.strip() in docs:
                docs[line.strip()] = ("heldout-retired", *docs[line.strip()][1:])
    return docs


def existing_gold(labels_dir: str) -> dict[tuple[str, str], str]:
    """(doc_id, field) -> basis of a cell a person decided: a legacy desk decision or the owner's review."""
    gold = {}
    with open(os.path.join(labels_dir, LEGACY_REVIEW_SNAPSHOT, "decisions.jsonl"), encoding="utf-8") as fh:
        for line in fh:
            row = json.loads(line)
            if (row.get("reviewer") or {}).get("model") == "human":
                gold[(row["doc_id"], row["field"])] = "legacy_human"
    folder = os.path.join(labels_dir, OWNER_REVIEW_SNAPSHOT)
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".jsonl"):
            continue
        with open(os.path.join(folder, name), encoding="utf-8") as fh:
            for line in fh:
                row = json.loads(line)
                for field, cell in (row.get("labels") or {}).items():
                    reviewer = cell.get("reviewer") or {}
                    if reviewer.get("model") == "human" and reviewer.get("role") == "owner_review_desk":
                        gold.setdefault((row["doc_id"], field), "owner_review")
    return gold


def status(selection: str, field_status: str) -> str:
    if selection == "placeholder":
        return "held_placeholder"
    return "review" if field_status == "provisional" else "optional"


def main(queue_csv, catalog_csv, splits_dir, schema_dir, labels_dir, out_dir) -> None:
    schema = schema_fields(schema_dir)
    docs = splits(splits_dir, schema_dir)
    for key in {(cls, sub) for _, cls, sub in docs.values()} - set(schema):
        raise SystemExit(f"a split subclass has no lineage: {key}")
    with open(catalog_csv, encoding="utf-8", newline="") as fh:
        gap = {(r["doc_class"], r["subclass"], r["field"]): r for r in csv.DictReader(fh)}
    with open(queue_csv, encoding="utf-8", newline="") as fh:
        queue = list(csv.DictReader(fh))

    documents = Counter((cls, sub, split) for split, cls, sub in docs.values() if split in SET_ORDER)
    gold_cells, gold_held_out = Counter(), 0
    for (doc_id, field), basis in existing_gold(labels_dir).items():
        split, cls, sub = docs[doc_id]
        if split in HELD_OUT:
            gold_held_out += 1  # dropped, never counted by field
        else:
            gold_cells[(cls, sub, field, split, basis)] += 1

    kept, per_cell = [], Counter()
    for row in queue:
        split = docs.get(row["doc_id"], (None,))[0]
        if split != row["runbook_v2_set"]:
            raise SystemExit(f"{row['doc_id']}: queue set {row['runbook_v2_set']}, split {split}")
        if split in HELD_OUT:
            raise SystemExit(f"{row['doc_id']}: a held-out row is in the queue")
        entry = schema.get((row["doc_class"], row["subclass"]))
        if entry is None:
            raise SystemExit(f"no lineage for {row['doc_class']}/{row['subclass']}")
        field = entry["fields"].get(row["field"])
        expected_role = ORIGIN_ROLE[field[1]] if field else None
        in_schema_roles = row["schema_role"] in ORIGIN_ROLE.values()
        if (field is not None) != in_schema_roles or (
            field and (expected_role != row["schema_role"] or entry["lineage"] != row["schema_lineage"])
        ):
            raise SystemExit(f"{row['doc_id']} {row['field']}: queue role disagrees with the lineage")
        if field is None:
            continue
        review = status(entry["selection"], field[0])
        kept.append(
            {
                **{k: row[k] for k in QUEUE_COLUMNS if k in row},
                "field_origin": field[1],
                "review_status": review,
                "round_eligible": "yes" if review == "review" and split == "dev" else "no",
                "review_batch": f"{STATUS_ORDER[review]}-{split}-{row['doc_class']}-{row['field']}",
            }
        )
        per_cell[(row["doc_class"], row["subclass"], row["field"], split)] += 1

    kept.sort(
        key=lambda r: (
            STATUS_ORDER[r["review_status"]],
            SET_ORDER[r["runbook_v2_set"]],
            r["doc_class"],
            r["field"],
            REASON_ORDER.get(r["reason"], 9),
            r["subclass"],
            r["doc_id"],
        )
    )
    for i, row in enumerate(kept, 1):
        row["review_order"] = i
    if any("value" in row for row in kept):
        raise SystemExit("a label value reached the output")

    catalog, missing = [], []
    for (cls, sub), entry in schema.items():
        for field, (field_status, origin) in entry["fields"].items():
            counts = gap.get((cls, sub, field))
            if counts is None:
                missing.append(f"{cls}/{sub}/{field}")
                counts = {}
            gold = {k: v for k, v in gold_cells.items() if k[:3] == (cls, sub, field)}
            catalog.append(
                {
                    "doc_class": cls,
                    "subclass": sub,
                    "field": field,
                    "field_origin": origin,
                    "schema_status": field_status,
                    "selection_status": entry["selection"],
                    "schema_lineage": entry["lineage"],
                    "review_status": status(entry["selection"], field_status),
                    **{f"documents_{s}": documents[(cls, sub, s)] for s in SET_ORDER},
                    **{k: counts.get(k, "") for k in GAP_COLUMNS},
                    **{f"queue_{s}": per_cell[(cls, sub, field, s)] for s in SET_ORDER},
                    **{f"gold_{s}": sum(v for k, v in gold.items() if k[3] == s) for s in SET_ORDER},
                    "gold_basis": "|".join(sorted({k[4] for k in gold})),
                }
            )
    catalog.sort(
        key=lambda r: (
            STATUS_ORDER[r["review_status"]],
            r["doc_class"],
            r["field_origin"],
            r["field"],
            r["subclass"],
        )
    )

    for name, rows, columns in (
        ("core_field_catalog.csv", catalog, list(catalog[0])),
        ("core_field_review_queue.csv", kept, QUEUE_COLUMNS),
    ):
        with open(os.path.join(out_dir, name), "w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=columns, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)

    print(
        f"queue rows {len(queue)} kept {len(kept)} catalog rows {len(catalog)} "
        f"missing from the gap catalog {len(missing)}"
    )
    by_set = Counter((r["review_status"], r["field_origin"], r["runbook_v2_set"]) for r in kept)
    print("by status, origin and set", dict(sorted(by_set.items())))
    gold_out = Counter((k[0], k[2], k[3], k[4]) for k, v in gold_cells.items() for _ in range(v))
    print(
        "round eligible",
        sum(r["round_eligible"] == "yes" for r in kept),
        "| existing gold outside held-out",
        dict(sorted(gold_out.items())),
        "| on held-out documents (not used)",
        gold_held_out,
    )
    if missing:
        print("missing:", ", ".join(missing[:20]))


if __name__ == "__main__":
    if len(sys.argv) != 7:
        raise SystemExit(
            "usage: core_field_review.py <queue.csv> <gap_catalog.csv> <splits dir> "
            "<schema dir> <labels dir> <out dir>"
        )
    main(*sys.argv[1:7])
