# Hand-off: schema lineages (gold gate plan, step G2)

Branch `claude/project-thread-tujkjj`, built on `claude/gallant-knuth-pt23ag` (core plan steps 0.1
to 2 and G1). Plan: `docs/plans/2026-12-03-gold-gate-and-subclass-schemas-plan.md`, step G2.

## What is here

- `config/clients/mailroom-dataset/extraction-schema/schema-selection.yaml`: the proposed core
  fields per class and the subclass add candidates, each with a reason (hand-written).
- `derivation-rules.yaml` beside it: `subclass_exclude_valued_share` 0.10,
  `subclass_min_docs` 10, `subclass_max_adds` 1 and `provisional_rules: [unconfirmed_by_truth]`,
  all provisional until the threshold method moves them into `config/thresholds.yaml`.
- 62 lineage files, version 1 (5 cores, 3 families, 54 subclasses), and `admission-log.jsonl`
  with one `derive` entry each, written by `python packages/labels/scripts/derive_schemas.py
  --date 2026-12-04` from the committed `field-evidence-2026-12-04` report (see "Second pass"
  below for why they were derived afresh).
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
- A subclass's file and id use a slug of its schema name (`subclass-names.yaml`; see "Second
  pass" below); the file keeps the exact name.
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

## The family layer (2026-12-04)

Built on the approved family layer (merger and contract design, section 2, after PR #22 merges),
with the shape agreed with that design's thread.

- `schema_families.py` holds the family rules and the subclass-add checks over the report's
  per-subclass counts, and the bootstrap resamples; `schema_calibration.py` sweeps the policy.
  `derive_schemas.py` writes `<class>/families/<family>.v<N>.yaml`; a member subclass's base is
  its family. `derive_schemas.py --calibrate --date D` writes
  `docs/reports/labels/schema-calibration-D.json` and `.md`.
- Families: insurance `property_casualty` (auto, property) and `medicare` (carrier, inpatient,
  outpatient, pde); corporate `certified_records` (bylaws, officer_certificate); correspondence
  none (no field separates its subclasses); merger and contract are left to the PR #22 thread.
- No family add today: every field that unites a family lacks a field contract on this branch.
  With one, `adjuster` would join `property_casualty` (stability 1.0 in the calibration) and
  `property` would exclude it, so auto would carry it. The G5 contracts are in draft PR #24; once
  it merges, rewrite the evidence report and re-derive.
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
apply to family adds too; held-out shares are valued over labelled documents of the set, read from
the subclass row's `labelled_by_set` (counted since the second pass); with two members, "at least half" is met by one
member, which a quorum of 0.67 would close.

## Second pass (2026-12-04): main merged, the subclass-add bar re-checked, contract names

Branch `claude/project-thread-rlxgeh`, which continues this branch with `origin/main` merged in
twice: PR #20 had squash-merged the G1 groundwork (main's review fixes and the r4 near-gold
snapshot replace this branch's copies, and r3 is gone), then the field contracts (PR #24) and the
MAUD and CUAD design (PR #22) merged.

- **Held-out dilution (bug).** The evidence report gave no labelled count per set in a subclass
  row, so the held-out check spread a subclass's labelled documents over its sets by document
  count. The held-out set is mostly unlabelled, so every corporate add-on failed
  `heldout_share_gap` on that alone (indenture `trustee`: 1 labelled held-out document, read as
  about 13). Each `by_subclass` row now counts `labelled_by_set`, and resamples draw from it.
- **Held-out minimum (new provisional rule).** `derivation-rules.yaml` `heldout_min_labelled: 10`
  (equal to `subclass_min_docs`): an add with fewer labelled held-out documents is
  `heldout_too_few`, not judged on one or two documents.
- **Candidates show the whole bar.** A subclass candidate now lists every check it fails, as an
  add does (evidence rules, held-out, family, contract, stability, rationale, sign-off), with its
  stability and held-out counts.
- **Schema subclass names.** `extraction-schema/subclass-names.yaml` maps each dataset subclass
  name to its schema name. Contracts map the 26 CUAD folder spellings onto the scoring profile's
  25 catalog keys (`Joint Venture _ Filing` folds into `joint_venture`), as the merger and
  contract design (PR #22, section 4b) names them. The evidence report counts by schema name, the
  lineages are filed by schema name, and `Lineages.effective_schema` accepts either spelling. The
  profile and the label snapshots keep the dataset's names.
- **Field contracts.** With `contracts.yaml` on main, `load_contract_keys` reads it through
  the validating loader (`mailroom_labels.contracts.load_contracts`) when given the profile, as
  `derive_schemas.py` now does, so a contract for a field the profile lacks fails.
- **Calibration.** Once the contracts unblocked `adjuster`, the sweep chose
  `family_member_quorum` 0.67 over 0.5, and it was copied into `derivation-rules.yaml`
  (version `2026-12-04.3`). At 0.5, `adjuster` (valued on auto, never on property) entered the
  two-member `property_casualty` family as a family add and property excluded it again; at 0.67 a
  family add needs both members, so `adjuster` is an auto subclass candidate. The effective
  schemas differ only in that auto no longer carries `adjuster` until its add is signed off.
- **Fresh v1.** The report was rewritten under a new date (`field-evidence-2026-12-04`, with the
  contracts; the 2026-12-03 report is left as PR #24 wrote it) and every lineage was derived
  afresh as v1 with a new log. The earlier v1 files never reached main and named the dropped r3
  snapshot and the folder spellings.

The four-check re-check of the corporate add-ons (merger and contract design, section 2, "What
each level must show"), on the fresh files:

| Subclass | Candidate | Labelled / valued held-out | Fails besides stability, rationale and sign-off |
| --- | --- | --- | --- |
| subsidiary_list | subsidiaries, subsidiary_jurisdictions | 8 / 8 | unconfirmed_by_truth, heldout_too_few |
| articles_of_incorporation | registered_agent | 3 / 2 | unconfirmed_by_truth, heldout_too_few |
| indenture | trustee | 1 / 1 | unconfirmed_by_truth, heldout_too_few |
| indenture | securities_series | 1 / 1 | too_little_truth, unconfirmed_by_truth, heldout_too_few |
| rights_instrument | instrument_kind | 1 / 1 | too_little_truth, unconfirmed_by_truth, heldout_too_few, no_contract |
| powers_of_attorney | principal | 0 / 0 | unconfirmed_by_truth, heldout_too_few |
| officer_certificate | certifying_officer | 0 / 0 | too_little_truth, unconfirmed_by_truth, heldout_too_few, unites_family |

None passes check 2 (held-out replication), because the held-out set holds almost no labels for
these subclasses: a labeling pass on held-out corporate records (at least 10 labelled per subclass)
is what would let the check run. `certifying_officer` also fails check 3: it unites its family
(`certified_records`), so it belongs there, not in `officer_certificate`. No candidate has a
rationale or sign-off (check 4), and stability (check 1) is 0 for all of them because each fails
`unconfirmed_by_truth` in every resample.

Outside corporate records, insurance auto `adjuster` now passes checks 1 to 3 (stability 1.0;
38 of 76 labelled held-out claims valued; it does not unite `property_casualty`) and has a
contract: only a written rationale and the owner's sign-off (check 4) keep it out of the auto
schema. It is the first subclass add ready for that decision.

Next, in order:

- The owner's call on `adjuster`: a `rationale` and `signed_off` on an `add` entry under
  `insurance_claim.subclasses.auto` in `schema-selection.yaml`, then re-derive (v2).
- Label held-out documents for the corporate subclasses above, and for the contract subclasses
  once the CUAD transform lands, before any subclass add can be signed off.
- Sign-off format: the build plan for PR #22 asks for the owner's initials and the date in
  `signed_off`; the code takes a date only. Left for the owner to settle.
- The knowledge wiki pages for the schemas (`syn-core-extraction-schemas.md`,
  `syn-work-in-progress.md`) were not touched: PR #26 is rewriting them now. Update them after it
  merges.
