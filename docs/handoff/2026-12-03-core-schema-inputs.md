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

- `labels/near-gold-2026-11-30-r4/`: the sandbox's `data/labels/gold-overlay` at
  `df4dfd1abdf40df875454a04371a83ac3d35a831`, imported with `import-near-gold` (command in
  `packages/labels/README.md`, "Rebuild the committed snapshots"). 1,922 rows: contract 413,
  corporate_record 447, correspondence 1,000, merger_agreement 62. It replaces two imports of the
  same overlay that were never merged: `near-gold-2026-11-30` (its 31 known-warning reasons said
  "stale: never truth", which was wrong), `near-gold-2026-11-30-r2` (head-cut excerpts, no
  pointer to the full span) and `near-gold-2026-11-30-r3` (the same rows, byte for byte, but its
  manifest also pointed at a branch commit holding the full excerpts, which a squash merge drops;
  r4 drops that pointer).
- The 31 rows that name another subclass than the Hub index are documents whose Hub subclass a
  sandbox review corrected (`data/labels/review/subclass_corrections.jsonl` at `df4dfd1`, verdict
  `correct`). `labels/subclass-corrections-df4dfd1/` (kind `subclass_correction`, 67 decisions:
  66 correct, 1 rejected; decisions only, never the review's quoted evidence or notes) is in the
  `current` set, and `resolve` gives such a document its corrected subclass, so these rows are
  no longer stale. Restored by the ruling: corporate_record 415 to 444 verified documents (+293
  valued labels), merger_agreement 150 to 152 (+18; `per_share_cash_amount` 29 to 31 valued);
  contract documents move between subclasses. The 31 warnings stay known, with that reason.
- Evidence excerpts longer than 240 characters (`overlay-import.yaml`) are replaced by a concise
  excerpt centred on the label value, which is the evidence of record; a `full_span` pointer
  (no text) names the full excerpt at `df4dfd1` and the window's offsets in it; the sandbox at
  that commit is where the full excerpts live. Of 13,570 excerpts, 646
  were shortened: value inside the window 123, list partly inside 148, value not found in the
  full excerpt either 335, value longer than the cap 40. `mailroom-labels check-full-spans`
  re-derived all 646 from the sandbox files at `df4dfd1` (646 agree).
- `config/clients/mailroom-dataset/profile-extensions.yaml`: the generator input for fields the
  EDA registry lacks (today merger `agreement_date`). `build_profile.py` refuses an extension a
  source already defines and records the file's sha256 in the profile header. The profile was
  rebuilt from the full sources (EDA `aed84818`, Hub `ccd040f6`); its only changes are that
  header line and the field.
- `config/clients/mailroom-dataset/label-sets.yaml`: `current` (the new near-gold snapshot in
  place of `near-gold-2026-11-17`, plus the subclass corrections) and `2026-11-18` (the set behind the committed reports).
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
- `heldout-retired.ids` beside it: the sandbox's 10 retired held-out documents (listed in its
  split manifest). The split manifest (schema `mailroom-labels/splits/v2`) records the list's
  sha256 and count; `SplitAssignments.is_retired(doc)` and `.retired()` expose it, and the
  evidence report counts those documents in their own `heldout-retired` bucket, never in
  `heldout`.
- `mailroom_labels.splits.load_splits(directory)` is the loader the evidence report uses (it
  passes no index; `load_splits(directory, index)` also checks that every indexed document has
  exactly one set). `mailroom-labels import-splits` wrote the folder (command in
  `packages/labels/README.md`).

## Step 1: the field evidence report

- `docs/reports/labels/field-evidence-2026-12-03.json` and `.md`, written by
  `python packages/labels/scripts/field_evidence_report.py --date 2026-12-03` (`--check`
  compares). Library: `mailroom_labels.evidence.evidence_from_files(...)` (and
  `field_evidence(...)` over resolved documents); CLI: `mailroom-labels evidence`.
- It reads the `current` label set strictly, the runbook-v2 split and the scoring profile, over
  verified documents only, and counts every tier (gold, ground truth and silver: the gold gate
  design lets field evidence count silver). Every count has a per-tier breakdown: the class-wide
  counts, the counts per set (`valued_by_set_by_tier`) and every `by_subclass` row.
- Scope (class or subclass) comes from the scoring profile's per-field `subclasses`, the only
  per-subclass applicability the workspace holds before G2; G2's lineages replace it.

## Step 2: the evidence rules

- `config/clients/mailroom-dataset/extraction-schema/evidence-rules.yaml` (schema
  `mailroom-labels/evidence-rules/v2`, version `2026-12-03.2`, `status: provisional`, pointing to
  the threshold method design, whose plan moves these values into `config/thresholds.yaml` as
  `policy.core_extraction` entries). Read by `mailroom_labels.evidence_rules.load_evidence_rules`.
  The owner's rulings of 2026-12-03 are in it as data:
  - **Scaled bars.** Each `too_little_truth` bar is `clamp(ceil(share_of_documents x documents),
    floor, cap)` over the scope's verified documents (the class, or the subclass for a
    subclass-scoped field; a dev bar over the scope's dev documents). Class: 0.07, 10 to 30
    (dev 0.07, 4 to 10). Subclass: 0.3, 6 to 15 (dev 0.3, 3 to 8).
  - **Tier weights.** gold 1.0, ground truth 1.0, silver 0.5, applied to the counts
    `too_little_truth` reads. `unconfirmed_by_truth` counts gold and ground truth only,
    unweighted, against its own scaled bar (class 0.02, 10 to 20; subclass 0.1, 5 to 10): a
    field short of it fails, however much silver it has.
  - **Contracts.** `needs_contract` fails each field listed in `requires_contract` (today
    `correspondence.urgency`) until the contracts file the rules name (`contracts.yaml`, not
    written yet) defines its ordered scale.
- `judge_report(report, rules)` gives every field `pass` or `fail` with its failing rules from
  `free_text`, `descriptive`, `needs_contract`, `no_truth`, `too_little_truth`,
  `unconfirmed_by_truth`, `near_constant` and `fixed_by_subclass`, and the measures and bars the
  verdict rests on (unweighted, weighted, confirming); a subclass-scoped field is judged per
  offering subclass. Each class lists `passing_fields` and `unconfirmed_only_fields` (fields
  failing `unconfirmed_by_truth` alone: candidates for the gold gate, or for the gold gate
  design's section 4c route, which stays separate and explicit).
  `judged_evidence_from_files(rules=..., ...)` builds the report on the rules' `count_tiers` and
  judges it; `field_evidence_report.py` and `mailroom-labels evidence --rules` use it.
- The committed `field-evidence-2026-12-03` report is judged by these rules (header: their
  sha256, `provisional`, the contracts file with a null sha256). Step 3 and G2 read verdicts from
  there; neither the rules nor the report picks a schema field.

### Verdicts per class

| Class | Verified documents (dev) | Bars: valued / dev / confirming | Pass | Fail only `unconfirmed_by_truth` | Passed at `da6b4fd` |
| --- | ---: | --- | --- | --- | --- |
| contract | 600 (247) | 30 / 10 / 12 | none | agreement_date, contract_value, dispute_forum, parties, signatories | 7 |
| corporate_record | 444 (160) | 30 / 10 / 10 | entity_name | attorneys_in_fact, effective_date, jurisdiction, principal, signatories, subsidiaries, subsidiary_jurisdictions, trustee | 15 |
| correspondence | 1000 (201) | 30 / 10 / 20 | none | communication_date, recipient, sender | 4 |
| insurance_claim | 1100 (229) | 30 / 10 / 20 | adjuster, claim_number, claimed_amount, date_filed, date_of_loss, insured_party, insurer, policy_number | none | 8 |
| merger_agreement | 152 (59) | 11 / 5 / 10 | none | acquirer, agreement_date, document_name, effective_date, financial_advisors, governing_law, legal_counsel, merger_sub, outside_date, parties, per_share_cash_amount, signatories, target, target_termination_fee | 10 |

Gold and ground-truth values exist today only for the Hub's own fields (most
insurance_claim fields, corporate_record `entity_name`, the clause labels and the classification
outputs) and in 8 gold labels (corporate_record `effective_date` 2 and `signatories` 5 valued,
one documented absence): every other entity field is silver only, so the confirming rule fails it. Against `da6b4fd` (v1 rules, every tier counted
unweighted), merger `per_share_cash_amount` moved from fail (29 valued, under 30) to failing only
`unconfirmed_by_truth` (31 valued, 15.5 weighted against a bar of 11), and correspondence
`urgency` moved from pass to `needs_contract` and `unconfirmed_by_truth`.

Failing fields and their rules (fields failing only `unconfirmed_by_truth` are in the table):

- **contract**: free_text: cuad_clause_labels; free_text, no_truth, too_little_truth, unconfirmed_by_truth: cuad_clauses; free_text, too_little_truth, unconfirmed_by_truth: renewal_terms, term_length; free_text, unconfirmed_by_truth: party_roles, payment_terms, termination_notice_period, territory; no_truth, too_little_truth, unconfirmed_by_truth: cuad_family; too_little_truth, unconfirmed_by_truth: document_name, effective_date, governing_law; too_little_truth, unconfirmed_by_truth, near_constant, fixed_by_subclass: expiration_date.
- **corporate_record**: descriptive: keywords; descriptive, fixed_by_subclass: intent; fixed_by_subclass: record_type; free_text, descriptive: subject_matter; free_text, too_little_truth, unconfirmed_by_truth: securities_covered; free_text, too_little_truth, unconfirmed_by_truth, near_constant: action_approved, resolutions; free_text, unconfirmed_by_truth: amended_provisions, authority_scope, authorized_capital, certified_matter; no_truth, too_little_truth, unconfirmed_by_truth: organizers, registered_agent; no_truth, too_little_truth, unconfirmed_by_truth, near_constant: addressee, expiration_date; too_little_truth, unconfirmed_by_truth: certifying_officer, exercise_price, filing_number, guarantors, holder, incorporators, instrument_kind, last_amended_date, maturity_date, officer_title, principal_amount, prior_entity_name, securities_series; too_little_truth, unconfirmed_by_truth, near_constant: acting_body, approval_date, rights_agent.
- **correspondence**: descriptive: intent, keywords; free_text: content_topic, sentiment_label; free_text, descriptive: subject_matter; free_text, unconfirmed_by_truth: action_items, additional_recipients; needs_contract, unconfirmed_by_truth: urgency; no_truth, too_little_truth, unconfirmed_by_truth, near_constant, fixed_by_subclass: demand_amount; unconfirmed_by_truth, fixed_by_subclass: communication_type.
- **insurance_claim**: descriptive: intent, keywords; fixed_by_subclass: claim_type, coverage_determination; free_text: damages_description, supporting_documents; free_text, descriptive: subject_matter; free_text, no_truth, too_little_truth, unconfirmed_by_truth: claim_checklist; free_text, too_little_truth, near_constant, fixed_by_subclass: denial_reasons; free_text, unconfirmed_by_truth, fixed_by_subclass: cms_source_table.
- **merger_agreement**: descriptive, no_truth, too_little_truth, unconfirmed_by_truth: intent, keywords; free_text: maud_clause_labels; free_text, descriptive, no_truth, too_little_truth, unconfirmed_by_truth: subject_matter; free_text, no_truth, too_little_truth, unconfirmed_by_truth: maud_clauses; free_text, too_little_truth, unconfirmed_by_truth: exchange_ratio; free_text, unconfirmed_by_truth: effective_time; no_truth, too_little_truth, unconfirmed_by_truth: merger_consideration; too_little_truth, unconfirmed_by_truth: parent_termination_fee.

### Sensitivity of the scaled bars

Three settings of `too_little_truth` (class share / subclass share; floors 10, 4, 6 and 3; caps
30, 10, 15 and 8; tier weights and the confirming bar as committed). Each cell: the number of
fields that pass every rule but `unconfirmed_by_truth`, and the fields gained (+) or lost (-)
against the fields that passed at `da6b4fd`. S2 is committed: it keeps 30/10 for every class of
400 or more documents and 15/8 for subclasses of 50 or more, and gives merger_agreement 11/5.
Most losses come from the silver weight (a field with 49 silver values counts 24.5).

| Class | S1 (0.05 / 0.25) | S2 (0.07 / 0.30), committed | S3 (0.10 / 0.35) |
| --- | --- | --- | --- |
| contract | 5: -document_name, -effective_date | 5: -document_name, -effective_date | 5: -document_name, -effective_date |
| corporate_record | 10: -certifying_officer, -holder, -officer_title, -registered_agent, -securities_series | 9: -certifying_officer, -holder, -instrument_kind, -officer_title, -registered_agent, -securities_series | 7: -attorneys_in_fact, -certifying_officer, -holder, -instrument_kind, -officer_title, -principal, -registered_agent, -securities_series |
| correspondence | 3: -urgency | 3: -urgency | 3: -urgency |
| insurance_claim | 8: no change | 8: no change | 8: no change |
| merger_agreement | 14: +acquirer, +effective_date, +per_share_cash_amount, +target | 14: +acquirer, +effective_date, +per_share_cash_amount, +target | 8: -legal_counsel, -outside_date |

### Correspondence `urgency` needs a field contract

The rules fail `urgency` until `contracts.yaml` holds a contract for `correspondence.urgency`.
The gate reads only its `scale`; the contract must also hold, for the owner to approve:

- an ordered scale of levels (lowest to highest);
- a definition of each level and concrete flags that put a letter at that level;
- one rating method that labelers and scorers both follow;
- ordinal scoring (a near miss on the scale scores higher than a far miss).

Today's values (1,000 verified documents, all silver), as tokens: 876 of a 7-character string
(`82f552a6a429`), 99 of a 14-character string (`d1dab6b6b60b`), 22 of a 6-character string
(`7466b39fcda6`) and 3 of an 8-character string (`d354ec5a6f40`) (type, size and short sha256,
as the evidence report prints values).
