# Hand-off: core extraction schema inputs (plan steps 0.1 to 2)

Plan: `docs/plans/2026-12-03-core-extraction-schema-plan.md`, steps 0.1, 0.2, 0.3, 1 and 2, as
amended by `docs/plans/2026-12-03-gold-gate-and-subclass-schemas-design.md` (labels carry tiers;
near-gold and interim labels are silver). These are the inputs gold gate step G2 (schema
lineages) reads. Nothing here builds a schema file, a lineage or an admission.

## Step 0.3: merger `agreement_date` in the scoring profile (Dojo)

`config/clients/mailroom-dataset/scoring.yaml` declares `merger_agreement.agreement_date: date`
(version `2026-12-03`). The frozen old registry stays unedited; the addition is listed in
`packages/dojo/tests/fixtures/intended_field_additions.json` and recorded in
`packages/dojo/docs/score-changelog.md` ("Intended additions (core extraction schema, step 0.3)").

## Step 0.1: the 2026-11-30 near-gold labels

- `labels/near-gold-2026-11-30/`: the sandbox's `data/labels/gold-overlay` at
  `df4dfd1abdf40df875454a04371a83ac3d35a831`, imported with `import-near-gold` (command in
  `packages/labels/README.md`, "Rebuild the committed snapshots"). 1,922 rows: contract 413,
  corporate_record 447, correspondence 1,000, merger_agreement 62. 31 rows name another subclass
  than the Hub index; they are known warnings with reasons (`known-warnings.yaml`) and those
  documents are unverified, never scored.
- `config/clients/mailroom-dataset/profile-extensions.yaml`: the generator input for fields the
  EDA registry lacks (today merger `agreement_date`). `build_profile.py` refuses an extension a
  source already defines and records the file's sha256 in the profile header. The profile was
  rebuilt from the full sources (EDA `aed84818`, Hub `ccd040f6`); its only changes are that
  header line and the field.
- `config/clients/mailroom-dataset/label-sets.yaml`: `current` (the new near-gold snapshot in
  place of `near-gold-2026-11-17`) and `2026-11-18` (the set behind the committed reports).
  `labels/near-gold-2026-11-17/` is unchanged.
- The committed `coverage-2026-11-18` report was rewritten by `labels_report.py`: its only change
  is one all-zero row for the new profile field (the report lists every profile field). Every
  count is unchanged, and `test_committed_reports_match_a_fresh_build` still pins it byte for
  byte.

## Step 0.2: the runbook-v2 split assignments

- `config/clients/mailroom-dataset/splits/runbook-v2/`: `assignments.jsonl`, a byte copy of the
  sandbox's `config/splits/runbook-v2/assignments.jsonl` at `df4dfd1` (3,302 rows: pool 402,
  calibration 1,000, dev 900, heldout 1,000; seed 20261118; drawn on dataset revision
  `ff4ca546`), and `manifest.json` (file hash, sets, source commit and hashes, both dataset
  revisions, the index check: 3,302 of 3,302 indexed documents assigned once, 0 class and 0
  subclass disagreements).
- `mailroom_labels.splits.load_splits(directory, index)` is the loader the evidence report uses;
  `mailroom-labels import-splits` wrote the folder (command in `packages/labels/README.md`).

## Step 1: the field evidence report

- `docs/reports/labels/field-evidence-2026-12-03.json` and `.md`, written by
  `python packages/labels/scripts/field_evidence_report.py --date 2026-12-03` (`--check`
  compares). Library: `mailroom_labels.evidence.evidence_from_files(...)` (and
  `field_evidence(...)` over resolved documents); CLI: `mailroom-labels evidence`.
- It reads the `current` label set strictly, the runbook-v2 split and the scoring profile, over
  verified documents only, and counts every tier (gold, ground truth and silver: the gold gate
  design lets field evidence count silver) with a per-tier breakdown of every count.
- Scope (class or subclass) comes from the scoring profile's per-field `subclasses`, the only
  per-subclass applicability the workspace holds before G2; G2's lineages replace it.

## Step 2: the evidence rules

- `config/clients/mailroom-dataset/extraction-schema/evidence-rules.yaml`: the design's section 2
  table as data, `status: provisional` with a pointer to the threshold method design (whose plan
  moves these values into `config/thresholds.yaml` as `policy.core_extraction` entries), and
  `count_tiers` (every tier today). Read by `mailroom_labels.evidence_rules.load_evidence_rules`.
- `judge_report(report, rules)` gives every field `pass` or `fail` with its failing rules from
  `free_text`, `descriptive`, `no_truth`, `too_little_truth`, `near_constant` and
  `fixed_by_subclass`; a subclass-scoped field is judged per offering subclass.
  `judged_evidence_from_files(rules=..., ...)` builds the report on the rules' `count_tiers` and
  judges it; `field_evidence_report.py` and `mailroom-labels evidence --rules` use it.
- The committed `field-evidence-2026-12-03` report is judged by the rules: its header carries
  their sha256 and `provisional` status, and each class lists `passing_fields`. Step 3 and G2 read
  verdicts from there; neither the rules nor the report picks a schema field.
