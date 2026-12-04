# Hand-off: schema lineages (gold gate plan, step G2)

Branch `claude/project-thread-tujkjj`, built on `claude/gallant-knuth-pt23ag` (core plan steps 0.1
to 2 and G1). Plan: `docs/plans/2026-12-03-gold-gate-and-subclass-schemas-plan.md`, step G2.

## What is here

- `config/clients/mailroom-dataset/extraction-schema/schema-selection.yaml`: the proposed core
  fields per class and the subclass add candidates, each with a reason (hand-written).
- `derivation-rules.yaml` beside it: `subclass_exclude_valued_share` 0.10,
  `subclass_min_docs` 10, `subclass_max_adds` 1 and `provisional_rules: [unconfirmed_by_truth]`,
  all provisional until the threshold method moves them into `config/thresholds.yaml`.
- 60 lineage files, version 1 (5 cores, 55 subclasses), and `admission-log.jsonl` with one
  `derive` entry each, written by `python packages/labels/scripts/derive_schemas.py --date
  2026-12-04` from the committed `field-evidence-2026-12-03` report.
- `mailroom_labels.extraction_schema`: `load_lineages`, `Lineages.effective_schema`,
  `applicability`, `plan_lineages`, `write_lineages`, `check_lineages`.

## Owner rulings

- 2026-12-04: a selected field that fails only `unconfirmed_by_truth` (silver labels, no gold or
  ground truth) enters as `provisional`; the gold gate confirms or evicts it.
- 2026-12-04: the merger and contract cores are placeholders (`status: placeholder`, carried as
  `selection_status` into every lineage file) until the MAUD- and CUAD-grounded designs replace
  them.

## The v1 field lists

| Class | Core v1 | Dropped | Subclass excludes |
| --- | --- | --- | --- |
| insurance_claim | claim_number, policy_number, insured_party, date_of_loss, claimed_amount (all confirmed) | none | none |
| correspondence | sender, recipient, communication_date (all provisional) | none | none |
| corporate_record | entity_name (confirmed), jurisdiction, effective_date (provisional) | none | subsidiary_list: jurisdiction (0 of 14), effective_date (2 of 53) |
| contract (placeholder) | parties, agreement_date, signatories (provisional) | document_name (too_little_truth, unconfirmed_by_truth) | none |
| merger_agreement (placeholder) | parties, agreement_date, per_share_cash_amount, target_termination_fee, outside_date (provisional) | none | all_stock: per_share_cash_amount (0 of 12) |

No subclass has an `add`: every candidate lacks a field contract (`contracts.yaml` is G5).
Candidates recorded with what blocks them: insurance auto `adjuster` (contract only); corporate
`subsidiaries`, `subsidiary_jurisdictions`, `trustee`, `principal`, `registered_agent`
(unconfirmed and contract), `securities_series`, `certifying_officer`, `instrument_kind` (also
too_little_truth); correspondence demand and meeting_request `action_items` (free_text,
too_little_truth, unconfirmed and contract). Class candidates: insurance `insurer`, `date_filed` (pass);
contract `contract_value`, `dispute_forum` (unconfirmed only), `effective_date`.

## Calls made without the owner (correct if wrong)

- The exclude share counts every tier, silver included, over labelled documents of the subclass
  (the design's examples, 0 of 12 and 2 of 53, are counted that way).
- A subclass's file and id use a slug of its name (`Joint Venture _ Filing` is
  `joint_venture_filing`); the file keeps the exact name.
- Per-subclass applicability is read through `Lineages.applicability()`, not written into
  `profile.yaml`: the profile's sha256 is in the evidence report's header and the report's
  sha256 is in every core file, so writing the schemas into the profile would make the three
  chase each other. G3 decides how the Dojo's scoring profile takes it.
- Every core file records the sha256 of each input (selection, both rule files, contracts file,
  report) and each subclass file its core file's sha256, so any byte change to an input, a
  comment included, writes a new version of every lineage it reaches, even when no field list
  moves. Nothing changes silently, at the price of version churn.
- The design writes `base: <class>/core@v<N>#<hash>`; the files write `base: {id, sha256}` with
  the core **file's** sha256 (not the schema hash), so any change to the core file, reasons and
  evidence included, is caught.
- An `add` must pass every subclass evidence rule; the provisional route is for core fields
  only (the owner's ruling named core fields). So the corporate add-ons that fail only
  `unconfirmed_by_truth` (trustee, subsidiaries, subsidiary_jurisdictions, principal,
  registered_agent) stay candidates until gold exists, even after G5's contracts land.

## Next

- G5 writes `contracts.yaml`; then the report is rewritten and a re-derivation (v2) can add
  `insurance_claim` auto `adjuster`, the only candidate blocked by a missing contract alone. Every
  other subclass candidate also fails `unconfirmed_by_truth` (some more) and needs gold first.
- After G5 lands, switch `load_contract_keys` (a key-only reader) to G5's validating
  contracts loader, so a contract for a field the profile lacks, or with another type, does not
  count.
- The MAUD and CUAD design threads replace the two placeholder selections; the re-derivation
  writes v2 of those lineages.
- G3 reads the effective schemas in the Dojo.

## Work in progress: the family layer (checkpoint, 2026-12-04)

This checkpoint commit is unfinished and does not pass the gates. State:

- New modules `packages/labels/src/mailroom_labels/schema_families.py` (family rules, subclass-add
  checks, bootstrap resamples) and `schema_calibration.py` (the policy sweep); the derivation in
  `extraction_schema.py` writes `<class>/families/<family>.v<N>.yaml` and bases member subclasses
  on their family. `derive_schemas.py --calibrate --date D` writes the calibration report.
- Selection gains families: insurance `property_casualty` (auto, property) and `medicare`
  (carrier, inpatient, outpatient, pde); corporate `certified_records` (bylaws,
  officer_certificate); correspondence none; merger and contract are left to the merger and
  contract thread (PR #22), which agreed this shape.
- Subclass adds stay `proposed` until stable, replicated on the held-out set, failing their
  family's rules, contracted and signed off (owner ruling, 2026-12-04).
- Not done: the lineage files and log are not regenerated (the committed v1 files are stale
  against this code; plan: regenerate v1 before the first PR), the tests in
  `packages/labels/tests/test_extraction_schema.py` are not updated (they fail on the new rule
  keys), no tests yet for the two new modules, ruff reports 22 findings, the calibration report is
  not committed, docs and READMEs not updated, no review run.
