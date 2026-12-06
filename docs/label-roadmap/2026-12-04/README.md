# Silver-label gap catalog, 2026-12-04

`silver_gap_catalog.csv` has one row for each class, subclass and field that the sandbox's
subclass schemas offer (942 rows). For each one it counts the labelled and valued documents in the
staged label overlay rc.19, the tier of each value, how well its silver values are corroborated,
and how many gold values the provisional evidence rules still need. It holds counts, field names
and types only, never values or document text.

## Inputs (read-only)

| Input | Source | sha256 (first 12) |
|:--|:--|:--|
| rc.19 cell provenance and label table | mailroom-issues `d78b29b7`, `mailroom_cache/v9.3.0/pre-release/v9.3.1-rc.19/master/` | `fd31b6a84206`, `315aadb41099` |
| Subclass schemas (which fields each subclass offers) | local-mailroom-sandbox, the sandbox's staging branch at `12c5528`, `config/extraction/subclass_schemas.json` | see `inputs` in that file |
| Core fields v1 (core, subclass add and exclude) | local-mailroom-sandbox PR #603, `config/extraction/core_fields_v1.json` | `cfba06133372` |
| Runbook-v2 split sets | local-mailroom-sandbox, the sandbox's staging branch, `config/splits/runbook-v2/assignments.jsonl` | `9fa6fa5b4c57` |
| Field types | this repository's client profile, `config/clients/mailroom-dataset/profile.yaml` | none recorded |
| Bars and thresholds | `config/clients/mailroom-dataset/extraction-schema/evidence-rules.yaml`, version `2026-12-03.2` | copied into the script, see below |

The field types came from the profile on #20's branch at build time; no hash was recorded then.
All 942 field types recompute exactly from the profile on `main` at `8a54d80` (sha256 first 12
`5d1f895089c6`), so that is the pinned profile for this catalog. The bars, the simple types, the descriptive fields and the 0.90 near-constant
threshold are copied into the script from `evidence-rules.yaml` version `2026-12-03.2`, not read
from it: a rebuild after that file changes must update them in the script first.

Built with `python3 -I silver_catalog.py <subclass_schemas.json> <core_fields_v1.json>
<provenance.csv> <labels.csv> <assignments.jsonl> <profile.yaml> <out_dir>`. Contract subclasses
are folded from the dataset's folder names (`Joint Venture _ Filing` to `joint_venture`) to the
schema keys; the script stops if any document's subclass is not a schema key or its class is not a
schema class. `out_dir` must be outside every git repository: the script refuses one inside.

The script writes a second file, `silver_promotion_queue.csv`, one row per promotion candidate. It
holds document ids and the raw label value of each cell, which is document content. It is a local
working file that also holds held-out rows: never commit it (`.gitignore` lists it as a
backstop). It is kept in the project's shared files (`core-labels-rc19/silver_promotion_queue.csv`,
9,575 rows, sha256 first 12 `2682d9d607b1`). What is committed from it is the copy below, with the
held-out rows left out.

## The promotion queue, held-out left out

`silver_promotion_queue_without_heldout.csv` is the work list for the label repair and promotion
campaign (#25): one row per promotion candidate in `pool`, `calibration` or `dev`, 7,474 rows,
each with its rc.19 label `value`. The owner ruled on 2026-12-05 that this queue is committed
with its values, so the campaign can judge each candidate from the repository
(`.claude/rules/label-work.md`). The values are raw label cells: they include people's names
and, in correspondence, e-mail addresses and phone numbers, as the source dataset carries them.
`doc_id` and `field` together are unique.

Built with `python3 -I docs/label-roadmap/2026-12-04/promotion_queue_without_heldout.py <silver_promotion_queue.csv>
config/clients/mailroom-dataset/splits/runbook-v2 config/clients/mailroom-dataset/extraction-schema
<out.csv>` from the repository root, on `main` at `13ae2229`. The script:

- keeps every column of the queue, the `value` included, row for row (checked: 0 value
  differences on the 7,474 rows);
- leaves out the 2,101 rows on held-out documents (2,078 in `heldout`, 23 in
  `heldout-retired`), reading the split from the committed runbook-v2 files, and stops if the
  queue's own set column disagrees with them (it agrees on every row), or if a held-out row would
  reach the output. A held-out row must never feed a promotion (`.claude/rules/label-work.md`),
  so the campaign works from this file only;
- renames the queue's `core_role` to `core_role_v1` (the sandbox's core fields v1, PR #603) and
  adds the field's role in the newest lineage file of its subclass on `main`:
  `schema_role` (`core`, `family_add`, `subclass_add`, `candidate` or `not_in_schema`),
  `schema_status` (`confirmed`, `provisional` or `proposed`), `schema_lineage` (the lineage
  id, for example `contract/affiliate@v3`) and `selection_status` (`selected`, or
  `placeholder` where `schema-selection.yaml` holds the class's selection until another design
  replaces it: `contract` and `merger_agreement` today).

| `schema_role` | `schema_status` | Rows |
|:--|:--|--:|
| `core` | `provisional` | 2,728 |
| `core` | `confirmed` | 23 |
| `family_add` | `provisional` | 540 |
| `candidate` | `proposed` | 272 |
| `not_in_schema` | | 3,911 |

By set: 3,458 `dev`, 2,918 `calibration`, 1,098 `pool`. The rows for the core extraction fields
are the 2,784 with `schema_role` `core` or `family_add` and `selection_status` `selected`
(2,221 correspondence, 563 corporate_record). Another 507 such rows (344 contract, 163
merger_agreement) sit on placeholder selections: do not put them forward for promotion until
those selections are replaced. The 272 `candidate` rows are proposed subclass adds, and
`not_in_schema` rows are admission candidates at most (#25, section 3).
Every row is still silver: a candidate becomes gold only through a signed gold gate round
(ADR-0011), and the promotion rule itself is pending an owner ruling (#25). This file is a dated
record: it is never rebuilt in place. A queue from a later label cut or lineage version goes in a
new dated folder, and committing its values needs a new owner ruling (`.claude/rules/label-work.md`).

## Tiers and the promotion rule

- **ground truth:** chosen source `hub_v9.3`. **gold:** this catalog counts `owner_review` cells
  as gold. Everything else is **silver** (near-gold, interim, generated or rule-derived, other
  reviews).
- Under ADR-0011 only a signed gold gate round makes gold, plus the profile's pinned legacy
  `r2` decisions (`legacy_gold_reviews`). Counting every `owner_review` cell as gold is this
  catalog's own simplification. Its effect: 7 gold values in 5 rows, no `gap_status` changes, and
  5 `gold_needed_to_confirm` values that would rise if those cells were counted as silver.
- A silver value is a **promotion candidate** when it has no conflict, is not flagged for a
  person, and either two or more sources agree on it unanimously or it is a near-gold label
  (reviewed, or two independent passes that agreed). Candidates still need the gold gate.
  This rule is pending an owner ruling (#25), so every candidate count here rests on a
  provisional rule (`.claude/rules/label-work.md`: promotion rules are owner decisions).

## Columns that decide the gap

- `bar_valued`, `bar_dev`, `bar_confirming`: the provisional subclass bars of
  `config/clients/mailroom-dataset/extraction-schema/evidence-rules.yaml` (on `main` since #20),
  scaled to the subclass's documents. The numbers (0.3 of the documents, clamped to 6 to 15 for
  valued; 0.3 of the dev documents, 3 to 8; 0.1 of the documents, 5 to 10 for confirming) are
  copied into the script from that file's version `2026-12-03.2`; update them there if the file
  changes. `gold_needed_to_confirm` is the confirming bar minus the gold and ground truth values
  it already has.
- `gap_status`, first match wins: `no_documents`; `out_of_scope_type` (the field is not a simple
  type, that is free text, `entity_list`, or `unknown` when neither the schema nor the profile
  gives a type, or it is a descriptive field); `confirmed_by_truth`; `near_constant` (one value,
  often empty, at 0.90 or more); `promote_ready` (promotion candidates meet the valued and dev
  bars); `silver_thin` (some candidates, under the bars); `silver_unvetted` (silver values, none
  corroborated); `no_values`.
- `core_role`: `core`, `subclass_add`, `core_excluded_here` or `not_in_schema`, from core fields v1.

- `labelled` counts every cell present in the overlay except `unlabeled`, including
  `disputed_unresolved`, and `dominant_share` compares values as lowercased strings. Both differ
  from the measures of the same names in `mailroom_labels.evidence` (scorable labels in counted
  tiers; canonical JSON with lists as multisets), so this catalog's counts will not match the
  field-evidence report exactly.

## Known limits (fix in the next dated rebuild)

- **Tuning copied into code.** The bars, simple types, descriptive fields, the 0.90 threshold and
  the source-to-tier map are copied into `silver_catalog.py`, against the rule that tuning lives in
  `config/`. The next rebuild should read `evidence-rules.yaml` and assert its `version`.
- **Field contracts not applied.** `gap_status` ignores the evidence rules' `needs_contract`
  requirement. `correspondence/*/urgency` is `promote_ready` in four subclasses (email,
  meeting_request, memo, notice). Its field contract reached `main` after this catalog was built
  (#24, `558c8b0`, in `extraction-schema/contracts.yaml`), but the rc.19 silver values predate it,
  so check them against the contract's four-level scale before a gate round targets them.
- **Input pins not checked.** The script does not compare its inputs' sha256 with the pins in the
  inputs table above, so a rebuild on changed files would run without warning. The next rebuild
  should check each pin and stop on a mismatch.
- **Unverified documents not filtered (unchecked).** The script takes every document in the label
  table, whatever its verification status, so values from unverified documents may count toward
  corroboration. The rc.19 table is not in this repository, so whether any such documents exist
  was not checked; the next rebuild should filter on the table's verification status if it has one.
- **Rounding before the threshold.** `dominant_share` is rounded to three places before the
  `>= 0.90` test, so a true share in [0.8995, 0.90) would count as `near_constant`. No row in this
  catalog is affected (the rows at 0.9 are exactly 18/20 and 9/10).

The rules and bars are provisional (threshold method design). The owner removed
`instrument_kind` from the rights_instrument add-ons on 2026-12-04; PR #603 still lists it. The
CSV row `corporate_record/rights_instrument/instrument_kind` (`subclass_add`, `promote_ready`) is
stale and must be ignored.
