# Silver-label gap catalog, 2026-12-04

`silver_gap_catalog.csv` has one row for each class, subclass and field that the sandbox's
subclass schemas offer (942 rows). For each one it counts the labelled and valued documents in the
staged label overlay rc.19, the tier of each value, how well its silver values are corroborated,
and how many gold values the provisional evidence rules still need. It holds counts, field names
and types only, never values or document text.

## Inputs (read-only, pinned)

| Input | Source | sha256 (first 12) |
|:--|:--|:--|
| rc.19 cell provenance and label table | mailroom-issues `d78b29b7`, `mailroom_cache/v9.3.0/pre-release/v9.3.1-rc.19/master/` | `fd31b6a84206`, `315aadb41099` |
| Subclass schemas (which fields each subclass offers) | local-mailroom-sandbox `jjb-staging` `12c5528`, `config/extraction/subclass_schemas.json` | see `inputs` in that file |
| Core fields v1 (core, subclass add and exclude) | local-mailroom-sandbox PR #603, `config/extraction/core_fields_v1.json` | `cfba06133372` |
| Runbook-v2 split sets | local-mailroom-sandbox `jjb-staging`, `config/splits/runbook-v2/assignments.jsonl` | `9fa6fa5b4c57` |
| Field types | this repository's client profile, `config/clients/mailroom-dataset/profile.yaml` (on `main` since #20) | |

Built with `python3 -I silver_catalog.py <subclass_schemas.json> <core_fields_v1.json>
<provenance.csv> <labels.csv> <assignments.jsonl> <profile.yaml> <out_dir>`. Contract subclasses
are folded from the dataset's folder names (`Joint Venture _ Filing` to `joint_venture`) to the
schema keys; the script stops if any document's subclass is not a schema key.

## Tiers and the promotion rule

- **ground truth:** chosen source `hub_v9.3`. **gold:** `owner_review`. Everything else is
  **silver** (near-gold, interim, generated or rule-derived, other reviews).
- A silver value is a **promotion candidate** when it has no conflict, is not flagged for a
  person, and either two or more sources agree on it unanimously or it is a near-gold label
  (reviewed, or two independent passes that agreed). Candidates still need the gold gate.

## Columns that decide the gap

- `bar_valued`, `bar_dev`, `bar_confirming`: the provisional subclass bars of
  `config/clients/mailroom-dataset/extraction-schema/evidence-rules.yaml` (on `main` since #20), scaled to the
  subclass's documents. `gold_needed_to_confirm` is the confirming bar minus the gold and ground
  truth values it already has.
- `gap_status`, first match wins: `no_documents`; `out_of_scope_type` (free text or a
  descriptive field); `confirmed_by_truth`; `near_constant` (one value, often empty, at 0.90 or
  more); `promote_ready` (promotion candidates meet the valued and dev bars); `silver_thin`
  (some candidates, under the bars); `silver_unvetted` (silver values, none corroborated);
  `no_values`.
- `core_role`: `core`, `subclass_add`, `core_excluded_here` or `not_in_schema`, from core fields v1.

The rules and bars are provisional (threshold method design). The owner removed
`instrument_kind` from the rights_instrument add-ons on 2026-12-04; PR #603 still lists it.
