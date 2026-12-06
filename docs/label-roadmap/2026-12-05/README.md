# Core-field silver review list, 2026-12-05

The silver catalog and promotion queue of `docs/label-roadmap/2026-12-04/`, cut down to the
fields that each document type's core extraction schema needs. The cut makes the review
smaller: these are the silver labels to check first, and the valid ones to put forward for gold.
Both files hold ids, counts and provenance tokens only. **Neither holds a label value**: to see
a candidate's value, look up its `doc_id` and `field` in
`../2026-12-04/silver_promotion_queue_without_heldout.csv`.

## What the cut keeps

A field is kept when the subclass's newest extraction schema lineage on this branch lists it in
`effective` with one of two origins:

- `origin: core`: from the class core, for example correspondence `sender`;
- `origin: family`: from the subclass's family, for example corporate_record `jurisdiction`.

This is the same scope as the 2026-12-04 README's "rows for the core extraction fields": queue
roles `core` and `family_add`. A core field the subclass excludes is left out, and so are the
272 proposed subclass adds and every field outside the schema. `field_origin` says which kind
each row is.

| File | Rows | What a row is |
|:--|--:|:--|
| `core_field_catalog.csv` | 199 | One class, subclass and kept field. It has the lineage, the field's status and origin, a review status, and three sets of counts per split (`dev`, `calibration`, `pool`): documents, queue candidates, and gold cells that already exist, with their basis. It also has the gap catalog's promotable counts per split. |
| `core_field_review_queue.csv` | 3,291 | One promotion candidate on a kept field, in review order. It has its split, its provenance (chosen source, agreeing sources, agreement, reason), its status and its batch. |

Each row has one review status:

- `review`: the class's selection is chosen and the field is `provisional`, so it needs gold to
  be confirmed.
- `optional`: Hub ground truth already confirms the field, so promoting its silver values does
  not change its status.
- `held_placeholder`: `schema-selection.yaml` holds the class's selection until another design
  replaces it (contract and merger_agreement). Do not put these forward for promotion before
  then.

Rows are summed over each field's subclasses. Candidates and gold are given as dev /
calibration / pool.

| Status | Class | Field (origin) | Subclasses | Candidates | Gold already |
|:--|:--|:--|--:|--:|--:|
| `review` | correspondence | `sender` (core) | 8 | 200 / 355 / 194 | 0 |
| `review` | correspondence | `recipient` (core) | 8 | 195 / 340 / 187 | 0 |
| `review` | correspondence | `communication_date` (core) | 8 | 201 / 355 / 194 | 0 |
| `review` | corporate_record | `jurisdiction` (family) | 8 | 128 / 97 / 0 | 1 / 0 / 0 |
| `review` | corporate_record | `effective_date` (family) | 8 | 94 / 70 / 0 | 2 / 0 / 0 |
| `review` | corporate_record | `signatories` (family) | 8 | 83 / 68 / 0 | 1 / 0 / 0 |
| `optional` | corporate_record | `entity_name` (core) | 10 | 16 / 7 / 0 | 0 |
| `optional` | insurance_claim | all 7 core fields | 6 each | 0 / 0 / 0 | 0 |
| `held_placeholder` | contract | `parties`, `agreement_date`, `signatories` (core) | 25 each | 257 / 87 / 0 | 0 |
| `held_placeholder` | merger_agreement | 5 core fields | 4 or 5 each | 162 / 1 / 0 | 0 |

**Round-eligible: 901 candidates** (`round_eligible = yes`). These are the `review` candidates
in `dev`: 596 on correspondence and 305 on corporate_record. The first gold gate rounds draw
from `dev` only (`.claude/rules/label-work.md`). Calibration and pool candidates wait for a
round the owner opens on those splits.

## Gold that already exists

The `gold_*` columns count the cells a person has already decided, per split. These are the
8 human desk decisions in `labels/gold-review-2026-11-18-r2/` (`basis: legacy_human`).

`labels/near-gold-2026-11-30-r4/` also has 4 cells the owner reviewed (`owner_review_desk`).
They are the same 4 cells as 4 of those desk decisions, so they add no cell.

4 of the 8 cells are on `dev` documents, all on corporate_record family fields, and the catalog
counts them. The other 4 are on held-out documents: the script drops them and counts them by
field nowhere. None of the 8 is a queue candidate: a join of the 8 cells with the queue on `doc_id` and
`field` finds none. Leaving these cells out of a round's packet, and keeping the gold value
where a silver value disagrees, is planned for the gate round builder; it is not built yet.

The owner ruled on 2026-12-05 that the owner's own review counts as a signed round. The
repository's rules (`CLAUDE.md`, `.claude/rules/label-work.md`) and tracker #25 record it in a
later change. It changes nothing here, because every cell the owner reviewed is already gold as
a desk decision.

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

## Tiers, splits and rules this rests on

- **Every candidate is silver.** A candidate becomes gold only through a signed gold gate round
  (ADR-0011, ADR-0012).
- **The promotion-candidate rule is still pending an owner ruling** (#25, ruling 1). Every
  candidate here is a candidate under that provisional rule.
- **Held-out is never counted.** The queue already leaves out held-out rows. The script stops
  if any row's split is `heldout` or `heldout-retired`, or disagrees with the committed split.
- **Document counts come from the committed split, per split.** Contract subclass names are
  folded with `subclass-names.yaml`.
- **Nothing pooled is carried.** The 2026-12-04 gap catalog's pooled columns (`documents`,
  `valued`, the tier counts, `promotable`, `gap_status`, the bars and `gold_needed_to_confirm`)
  count held-out documents too. Of its columns, only the per-split `promotable_dev`,
  `promotable_calibration` and `promotable_pool` are copied. Read the pooled figures in that
  catalog, knowing what they include.
- Before a round targets correspondence `urgency`, check its field contract (the 2026-12-04
  README, "Known limits"). That field is not kept here.

## Inputs (read-only)

| Input | Path | sha256 (first 12) |
|:--|:--|:--|
| Promotion queue, held-out left out (#95) | `docs/label-roadmap/2026-12-04/silver_promotion_queue_without_heldout.csv` | `07aedc81ecf2` |
| Silver gap catalog (per-split promotable counts) | `docs/label-roadmap/2026-12-04/silver_gap_catalog.csv` | `bf8018d59307` |
| Runbook-v2 split | `config/clients/mailroom-dataset/splits/runbook-v2/` | `assignments.jsonl` `9fa6fa5b4c57` |
| Extraction schema lineages and subclass names | `config/clients/mailroom-dataset/extraction-schema/` | the newest `<subclass>.v<N>.yaml` of each subclass, at `main` `13ae2229` |
| Gold that exists | `labels/gold-review-2026-11-18-r2/`, `labels/near-gold-2026-11-30-r4/` | committed snapshots |

This branch is stacked on #95, which adds the queue. `main` does not have the queue yet.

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
queue rows 7474 kept 3291 catalog rows 199 missing from the gap catalog 0
by status, origin and set {('held_placeholder', 'core', 'calibration'): 88, ('held_placeholder', 'core', 'dev'): 419, ('optional', 'core', 'calibration'): 7, ('optional', 'core', 'dev'): 16, ('review', 'core', 'calibration'): 1050, ('review', 'core', 'dev'): 596, ('review', 'core', 'pool'): 575, ('review', 'family', 'calibration'): 235, ('review', 'family', 'dev'): 305}
round eligible 901 | existing gold outside held-out {('corporate_record', 'effective_date', 'dev', 'legacy_human'): 2, ('corporate_record', 'jurisdiction', 'dev', 'legacy_human'): 1, ('corporate_record', 'signatories', 'dev', 'legacy_human'): 1} | on held-out documents (not used) 4
```

The script needs PyYAML, so use the workspace's `.venv`. It stops in these cases:

- a queue row's split disagrees with the committed split, or is held-out;
- the queue's `schema_role` or `schema_lineage` disagrees with the newest lineage;
- a split subclass has no lineage;
- a label value would reach an output.

This folder is a dated record and is never rebuilt in place. A cut on a later lineage version
or label cut goes in a new dated folder.
