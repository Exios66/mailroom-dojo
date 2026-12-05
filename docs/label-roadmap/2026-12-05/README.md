# Core-field silver review list, 2026-12-05

The silver catalog and promotion queue of `docs/label-roadmap/2026-12-04/`, cut down to the
fields each class's **core extraction schema** needs. The cut makes the review smaller: these
are the silver labels to check first, and the valid ones to put forward for gold. Both files
hold ids, counts and provenance tokens only. **Neither holds a label value**: to see a
candidate's value, look up its `doc_id` and `field` in
`../2026-12-04/silver_promotion_queue_without_heldout.csv`.

## What the cut keeps

A core field is a field that the subclass's newest extraction schema lineage file on this
branch lists in `effective` with `origin: core`, for example `correspondence/email@v3`. A core
field the subclass excludes is left out. Family adds, subclass adds and candidates are also
left out: 540 queue rows are family adds, and 272 are proposed subclass adds.

| File | Rows | What a row is |
|:--|--:|:--|
| `core_field_catalog.csv` | 175 | One class, subclass and core field. It has the lineage, the field's status, a review status, the counts of `silver_gap_catalog.csv`, and the queue's candidates in `dev`, `calibration` and `pool`. |
| `core_field_review_queue.csv` | 2,751 | One promotion candidate on a core field, in review order. It has its split, its provenance (chosen source, agreeing sources, agreement, reason), any gold label that already exists on that cell, and its batch. |

Each row has one review status:

- `review`: the class's selection is chosen and the field is `provisional`, so it needs gold
  to be confirmed. Today these are correspondence `sender`, `recipient` and
  `communication_date`.
- `optional`: the field is already `confirmed` by Hub ground truth, so promoting its silver
  values does not change its status. Today these are corporate_record `entity_name` and the
  seven insurance_claim fields.
- `held_placeholder`: `schema-selection.yaml` holds the class's selection until another
  design replaces it. Today that is contract and merger_agreement. Do not put these
  forward for promotion before then.

The rows below are summed over each field's subclasses. The queue columns count candidates in
`dev` / `calibration` / `pool`. Gold needed is the sum of `gold_needed_to_confirm`.

| Status | Class | Fields | Candidates (dev / calibration / pool) | Gold needed |
|:--|:--|:--|--:|--:|
| `review` | correspondence | `sender` | 200 / 355 / 194 | 58 |
| `review` | correspondence | `recipient` | 195 / 340 / 187 | 58 |
| `review` | correspondence | `communication_date` | 201 / 355 / 194 | 58 |
| `optional` | corporate_record | `entity_name` (368 of 434 valued are ground truth) | 16 / 7 / 0 | 8 |
| `optional` | insurance_claim | all 7 core fields (every valued cell is ground truth) | 0 / 0 / 0 | 0 |
| `held_placeholder` | contract | `parties`, `agreement_date`, `signatories` | 257 / 87 / 0 | 375 |
| `held_placeholder` | merger_agreement | 5 core fields | 162 / 1 / 0 | 130 |

**Round-eligible: 596 candidates** (`round_eligible = yes`). These are the `review`
candidates in `dev`, because the first gold gate rounds draw from `dev` only
(`.claude/rules/label-work.md`). Calibration and pool candidates wait for a round the owner
opens on those splits.

None of the 2,751 candidates sits on a cell that is already gold. The 8 legacy human
decisions and the 4 cells the owner reviewed are all corporate_record cells on `signatories`,
`effective_date` or `jurisdiction`. None of these is in corporate_record's newest core schema
(`core@v4` keeps only `entity_name`).

## Review order

`review_order` sorts the queue in this order:

1. review status (`review`, then `optional`, then `held_placeholder`);
2. split (`dev`, `calibration`, `pool`);
3. class and field;
4. corroboration strength: `near_gold_reviewed`, then `near_gold_two_pass`, then
   `multi_source_unanimous`;
5. subclass and `doc_id`.

`review_batch` names the first three of these (for example `1-dev-correspondence-sender`), so
one batch is one field in one split.

## Tiers and rules this rests on

- **Every candidate is silver.** A candidate becomes gold only through a signed gold gate round
  (ADR-0011, ADR-0012), plus the profile's pinned legacy decisions. The owner ruled on
  2026-12-05 that the owner's own review also counts as gold. That ruling is not yet recorded
  in an ADR (the next-stage plan's ADR-0027), so this list uses it only to mark existing gold.
- **The promotion-candidate rule is still pending an owner ruling** (#25, ruling 1). Every
  candidate here is a candidate under that provisional rule.
- **Held-out is never read for a decision.** The queue already leaves out held-out rows, and
  the script stops if any row's split is `heldout` or `heldout-retired`, or disagrees with the
  committed split. The catalog's `documents`, `valued` and tier counts come from the
  2026-12-04 gap catalog, which counts every split, held-out included. Those counts decide
  nothing here, and the held-out promotable column is not carried.
- Before a round targets correspondence `urgency`, check its field contract (the 2026-12-04
  README, "Known limits"). That field is not core, so it is not in this list.

## Inputs (read-only)

| Input | Path | sha256 (first 12) |
|:--|:--|:--|
| Promotion queue, held-out left out (#95) | `docs/label-roadmap/2026-12-04/silver_promotion_queue_without_heldout.csv` | `07aedc81ecf2` |
| Silver gap catalog | `docs/label-roadmap/2026-12-04/silver_gap_catalog.csv` | `bf8018d59307` |
| Runbook-v2 split | `config/clients/mailroom-dataset/splits/runbook-v2/` | `assignments.jsonl` `9fa6fa5b4c57` |
| Extraction schema lineages | `config/clients/mailroom-dataset/extraction-schema/` | the newest `<subclass>.v<N>.yaml` of each subclass, at `main` `13ae2229` |
| Existing gold | `labels/gold-review-2026-11-18-r2/` (human decisions) and `labels/near-gold-2026-11-30-r4/` (cells the owner reviewed) | committed snapshots |

The branch is stacked on #95, which adds the queue; `main` does not have it yet.

## Rebuild

Run from the repository root:

```bash
.venv/bin/python -I docs/label-roadmap/2026-12-05/core_field_review.py \
    docs/label-roadmap/2026-12-04/silver_promotion_queue_without_heldout.csv \
    docs/label-roadmap/2026-12-04/silver_gap_catalog.csv \
    config/clients/mailroom-dataset/splits/runbook-v2 \
    config/clients/mailroom-dataset/extraction-schema labels docs/label-roadmap/2026-12-05
```

It prints:

```text
queue rows 7474 core 2751 catalog rows 175 missing from the gap catalog 0
by status and set {('held_placeholder', 'calibration'): 88, ('held_placeholder', 'dev'): 419, ('optional', 'calibration'): 7, ('optional', 'dev'): 16, ('review', 'calibration'): 1050, ('review', 'dev'): 596, ('review', 'pool'): 575}
round eligible 596 existing gold {}
```

The script needs PyYAML, so use the workspace's `.venv`. It stops in these cases:

- a queue row's split disagrees with the committed split, or is held-out;
- the queue's `schema_role` or `schema_lineage` disagrees with the newest lineage;
- a label value would reach an output.

This folder is a dated record and is never rebuilt in place. A cut on a later lineage
version or label cut goes in a new dated folder.
