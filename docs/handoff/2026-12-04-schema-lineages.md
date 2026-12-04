# Hand-off: schema lineages (gold gate plan, step G2)

Branch `claude/project-thread-tujkjj`, built on `main` after #20 (core plan steps 0.1 to 2 and
G1) squash-merged as `8a54d80`. Plan: `docs/plans/2026-12-03-gold-gate-and-subclass-schemas-plan.md`, step G2.

## What is here

- `config/clients/mailroom-dataset/extraction-schema/schema-selection.yaml`: the proposed core
  fields per class and the subclass add candidates, each with a reason (hand-written).
- `derivation-rules.yaml` beside it: `subclass_exclude_valued_share` 0.10,
  `subclass_min_docs` 10, `subclass_max_adds` 1 and `provisional_rules: [unconfirmed_by_truth]`,
  all provisional until the threshold method moves them into `config/thresholds.yaml`
  (threshold method task 1, not on main yet).
- 63 lineage files, version 1 (5 cores, 3 families, 55 subclasses), and `admission-log.jsonl` with one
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
- Every core file records the sha256 of each input (its class's slice of the selection, both rule
  files, contracts file, report), each family file its core file's sha256 and each subclass file
  its base's sha256, so any byte change to a rule file, the contracts file or the report, a
  comment included, writes a new version of every lineage it reaches, even when no field list
  moves. Nothing changes silently, at the price of version churn. The selection is hashed per
  class from its parsed data, so a comment in it, or an edit to another class, moves no lineage;
  the calibration report records the whole selection file's sha256, so any byte change to it
  does change that report.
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

## The family layer (2026-12-04)

Built on the approved family layer (merger and contract design, section 2, after PR #22 merges),
with the shape agreed with that design's thread.

- `schema_families.py` holds the family rules and the subclass-add checks over the report's
  per-subclass counts, and the bootstrap resamples; `schema_calibration.py` sweeps the policy.
  `derive_schemas.py` writes `<class>/families/<family>.v<N>.yaml`; a member subclass's base is
  its family. `derive_schemas.py --calibrate --date D` writes
  `docs/reports/labels/schema-calibration-D.json` and `.md`.
- Families: insurance `medicare` (carrier, inpatient, outpatient, pde); corporate
  `certified_records` (bylaws, officer_certificate); correspondence none (no field separates its
  subclasses); merger and contract are left to the PR #22 thread. A family needs at least two
  members, and a family add must reach the member share in at least two members
  (`family_min_members_reaching: 2`), so a one-member family cannot bypass the subclass-add bar.
  The earlier `property_casualty` family (auto, property) was dropped: `adjuster` is valued only
  for auto, so it is a subclass add of auto and needs the owner's sign-off.
- No family add today: every field that unites a family lacks a field contract on this branch.
  The G5 contracts are in draft PR #24; once it merges, rewrite the evidence report and re-derive.
- A family add must also keep `min_stability` (0.80) over the bootstrap resamples; an unstable
  one is blocked `unstable` and nothing backfills its slot.
- Subclass adds stay `proposed` until they replicate on the held-out set, keep 0.80 stability,
  fail their family's rules, have a contract and carry a rationale the owner signed off (owner
  ruling, 2026-12-04). Family adds are picked by the script; only a selection `rulings` entry
  lets one enter `provisional`, failing only `family_ruling_rules`.
- Calibration: 972 settings, 200 resamples. On today's report every setting gives the same 7
  distinct effective schemas, so the current policy is kept; the sweep cannot tell settings
  apart until contracts unblock adds.
- The v1 lineage files and the log were regenerated before the first pull request (nothing had
  merged): the core files now record their class's slice of the selection, not the whole file.

Calls made without the owner (correct if wrong): the families above; members are eligible for
the quorum by documents, a member the field is not offered for counting at share zero; a family
exclude needs every member with enough labelled documents to lack the field; subclass excludes
apply to family adds too; held-out shares are valued over labelled documents of the set, estimated by
spreading a subclass's labelled documents over its sets by their documents (the report counts
labelled documents per set only for a class; a `labelled_by_set` on a subclass row is used when
present), so the held-out check is an estimate until the evidence report carries that count; with two
members the two-member floor, not the quorum, is what binds.

## After #20 merged (2026-12-04)

This branch merged #20's final head (`08de873`) and `main` (`8a54d80`). #20's r4 re-import
changed only the label set's manifest hash in the field evidence report, so every lineage
re-derived. Nothing from this branch had merged, so v1 was regenerated rather than released as a
v2 that differs only in provenance (the same call as before the first pull request, above): the
63 lineage files and the 63 log entries are identical to the previous ones once sha256 values
are masked; only `derived_from.evidence_report.sha256` and `base.sha256` changed. The
calibration report was rewritten by `--calibrate` (one line: its input hash) and still chooses
the current policy. The family-layer review fixes that followed dropped the `property_casualty`
family, so the lineage count is now 62, and re-derived v1 once more for the same reason.
