---
title: Core extraction schemas
type: synthesis
created: '2026-12-04'
updated: '2026-12-09'
status: draft
author: llm
summary: The core and subclass extraction schemas per document class, where each version lives, and the rollout steps still ahead.
tags:
- schema
- labels
- roadmap
sources:
- "[[src-specs-2026-11-18-lean-rewrite-design]]"
- "[[src-plans-2026-12-03-core-extraction-schema-design]]"
- "[[src-plans-2026-12-03-gold-gate-and-subclass-schemas-design]]"
- "[[src-adr-0010-core-schema-per-class-and-derived-schema-per-subclass]]"
- "[[src-handoff-2026-12-03-core-schema-inputs]]"
- "[[src-plans-2026-11-18-labels-plan]]"
- "[[src-packages-labels-readme]]"
---

# Core extraction schemas

Drafted by an agent on 2026-12-04 from `main` and the branches named below; not reviewed by
a person. The groundwork (#20) is on `main` as `8a54d80`, the field contracts (#24) as
`558c8b0`, the MAUD and CUAD design (#22) as `35e744a`, and the v1 schema lineages (G2, #29) as
`5b481c0`, each with generated pages. Work still on a branch is named with its head (as of
2026-12-04; branches move, so check the head first).
**Tracking issue #21** is the authoritative roadmap and holds a pinned link to each finished
schema version for the sandbox maintainers; this page is the wiki's summary of it. When the work merges, the generated pages take over and
this page points at them instead (see [[syn-work-in-progress]]).

## What a core schema is

Each document class has one **core**: the few fields every subclass shares, admitted only
on label evidence. Each subclass has a schema **derived** from its class core by `exclude`
(a core field the subclass rarely has) and `add` (at most one field of its own, which needs
passing evidence and a field contract). Every version is a file with its own hash, written
by a script and recorded in a hash-chained admission log; no version is ever edited. The
engine asks for exactly the fields of a document's effective schema, and the Dojo scores
exactly those. The designs are [[src-plans-2026-12-03-core-extraction-schema-design]] and
[[src-plans-2026-12-03-gold-gate-and-subclass-schemas-design]], with the inputs in
[[src-handoff-2026-12-03-core-schema-inputs]]. The decisions are ADR-0009 to ADR-0012 ([[src-adr-0009-this-workspace-is-the-source-of-truth-for-schemas-and-scoring]], [[src-adr-0010-core-schema-per-class-and-derived-schema-per-subclass]], [[src-adr-0011-label-tiers-gold-ground-truth-silver]], [[src-adr-0012-the-gold-gate-and-the-labeling-benchmark]]). Related terms on
`main`: [[term-client-profile]], [[term-scorable-field]], [[term-label-snapshot]],
[[term-gold]], [[term-near-gold]]; the client profile is under
[[cfg-clients-mailroom-dataset]] and the label code is [[pkg-labels]].

## Where the schemas live

| What | Path | Branch (head) |
|:---|:---|:---|
| Designs and plans (read `docs/plans/README.md` first) | `docs/plans/2026-12-03-core-extraction-schema-design.md`, `...-gold-gate-and-subclass-schemas-design.md`, `...-threshold-method-design.md` and their `-plan.md` files | `main` (`8a54d80`, from #20); [[src-plans-readme]] |
| Evidence rules and the field evidence report | `config/clients/mailroom-dataset/extraction-schema/evidence-rules.yaml` (rules version `2026-12-05.2`; `2026-12-05.1` added `pooled_exclude_sets: [heldout, heldout-retired]`), `docs/reports/labels/field-evidence-2026-12-05.md` (supersedes `field-evidence-2026-12-04.md`) | `main` (`463aea1`, #78, the MAUD and CUAD plan's Task 0): rules `2026-12-05.1` and `field-evidence-2026-12-05.md`, whose pooled counts leave held-out and retired held-out out (their per-set columns stay); a report whose `pooled_exclude_sets` is missing or differs from the rules is refused (#84, merged into #78). Before it: rules `2026-12-03.2` and `field-evidence-2026-12-04.md` (`5b481c0`, from #29), [[src-reports-labels-field-evidence-2026-12-04]]; it supersedes [[src-reports-labels-field-evidence-2026-12-03]]. On `main` since #93 (`fbabda0`): rules `2026-12-05.2` size every scaled bar and the family `member_min_docs` eligibility on the pooled sets' documents too, which lowers the class bars (contract 25 valued and 10 confirming, corporate_record 20 valued, correspondence 16 and insurance_claim 17 confirming, merger_agreement 10 valued; the owner accepted them on 2026-12-05) and clears four corporate subclass `too_little_truth` verdicts: rights_instrument `instrument_kind` and `securities_covered`, officer_certificate `officer_title`, indenture `securities_series`; its rewritten lineages change no field; the report's Markdown subclass tables add a pooled-documents column |
| **Schema files** (5 cores, 3 families, 54 subclasses) | `config/clients/mailroom-dataset/extraction-schema/<class>/core.v<N>.yaml`, `<class>/families/<family>.v<N>.yaml` and `<class>/<subclass>.v<N>.yaml`, each beside the older versions it supersedes | On `main` (`fbabda0`, #93, the evidence bars sized on the pooled sets): the 62 lineages re-derived as **v3** for `contract`, `correspondence` and `merger_agreement` and as **v4** for `insurance_claim` and `corporate_record` (`governing_records` to v3), with no field added, removed or changed. Before it, #78 (`463aea1`, the MAUD and CUAD plan's Task 0) re-derived them from `field-evidence-2026-12-05` as v2 and v3 (over #76's v2, `9245565`, the owner rulings below). No field added, removed or changed status in either; recorded counts and input hashes moved. The v1 files (`5b481c0`, from #29) stay beside them; the older `claude/project-thread-tujkjj` files never reached `main` and are superseded |
| Selection, derivation rules, admission log, subclass names | `schema-selection.yaml`, `derivation-rules.yaml` (`heldout_min_labelled` 10 and `family_member_quorum` 0.67, both open defaults for the owner to keep or change), `admission-log.jsonl`, `subclass-names.yaml` (the 26 CUAD folder spellings onto 25 contract schema names) in the same folder | `main` (`5b481c0`); `schema-selection.yaml` version `2026-12-05.1` (the owner rulings below) and the v2 admission log entries from #76 (`9245565`). Since #93 (`fbabda0`): `derivation-rules.yaml` version `2026-12-05.1` (its comment says `family_member_min_docs` counts documents in the pooled sets; no number changes) |
| Loader, family rules, calibration and derivation script | `packages/labels/src/mailroom_labels/extraction_schema.py`, `schema_families.py`, `schema_calibration.py`, `subclass_names.py`, `packages/labels/scripts/derive_schemas.py` (`--check` verifies the committed files; `--calibrate` writes `docs/reports/labels/schema-calibration-<date>.md`) | `main` (`5b481c0`); [[src-reports-labels-schema-calibration-2026-12-04]]. Since #78 (`463aea1`): `schema-calibration-2026-12-05.md` (chosen values unchanged, policy matches; the bootstrap pools and counts as the report does; under #76's selection the `governing_records` family adds its three fields) |
| Label EDA module, digest and review notebook (every class: field profile, schemas against the labels, field and CUAD clause co-occurrence, families, MAUD deal points, revision diff and new label set planning; held-out refused) | `packages/labels/src/mailroom_labels/eda/`, `packages/labels/scripts/label_eda_report.py`, `config/clients/mailroom-dataset/label-eda.yaml`, `docs/reports/labels/label-eda-2026-12-05.md`, `docs/notebooks/label-eda/label-eda.ipynb` | `main` (`6393a42`, #90). Reusable per class for the insurance, correspondence and corporate-record schema work |
| Hand-off with the v1 field lists and the four-check table | `docs/handoff/2026-12-04-schema-lineages.md` | `main` (`5b481c0`); [[src-handoff-2026-12-04-schema-lineages]] |
| Merger and contract design from MAUD and CUAD | `docs/plans/2026-12-04-merger-and-contract-schemas-from-maud-cuad-design.md` | `main` (`35e744a`, from #22); [[src-plans-2026-12-04-merger-and-contract-schemas-from-maud-cuad-design]] |
| Merger and contract build plan from MAUD and CUAD (13 tasks, Task 0 first; approved on three conditions) | `docs/plans/2026-12-04-merger-and-contract-schemas-from-maud-cuad-plan.md` | `main` (`2b94334`, from #35); [[src-plans-2026-12-04-merger-and-contract-schemas-from-maud-cuad-plan]] |
| Field contracts | `config/clients/mailroom-dataset/extraction-schema/contracts.yaml` (46 provisional contracts since #93; 45 before), `packages/labels/src/mailroom_labels/contracts.py` | `main` (`558c8b0`, from #24); [[src-handoff-2026-12-04-field-contracts]]. On `main` since #93 (`fbabda0`): version `2026-12-05.2`, 46 contracts (a provisional `corporate_record.officer_title`), and a `withheld` record naming `instrument_kind` under the owner's ruling 4 of 2026-12-04, which the coverage check (`uncovered_fields`; `missing_contracts` stays the keys with no contract) honours |

To try a schema on the full pipeline, read the files on `main`, for example
`git show 5b481c0:config/clients/mailroom-dataset/extraction-schema/insurance_claim/core.v1.yaml`; `Lineages.effective_schema` gives a subclass its fields.

## The v1 field lists (from the G2 hand-off)

| Class | Core v1 | Status |
|:---|:---|:---|
| insurance_claim | claim_number, policy_number, insured_party, date_of_loss, claimed_amount | confirmed |
| correspondence | sender, recipient, communication_date | provisional |
| corporate_record | entity_name (confirmed); jurisdiction, effective_date (provisional) | mixed |
| contract | parties, agreement_date, signatories | provisional; placeholder until the MAUD and CUAD plan's Task 10 |
| merger_agreement | parties, agreement_date, per_share_cash_amount, target_termination_fee, outside_date | provisional; placeholder until the MAUD and CUAD plan's Task 10, which moves `per_share_cash_amount` out of the core (owner, 2026-12-04: no consideration field in the merger core) |

**v2, on `main` (#76, `9245565`).** Owner rulings of
2026-12-05 on held-out-free evidence: the insurance core adds `insurer` and `date_filed`
(confirmed; every claim of every subclass is valued); the corporate core keeps only
`entity_name`, and a new `governing_records` family (every corporate subclass except
`subsidiary_list` and `other`) adds `jurisdiction`, `effective_date` and `signatories` as
provisional, replacing `certified_records`. `property_casualty` stays, as a grouping by
insurance type. Correspondence is unchanged. Task 0 (#78, `463aea1`) re-derived
these as v3, and #93 (`fbabda0`) as v4, with the same fields (counts from the held-out-free
pooled evidence).

A **provisional** field fails only the rule that it has no gold or ground-truth label (an
owner ruling of 2026-12-04); the gold gate later confirms or evicts it. No subclass has an
`add` yet: no corporate candidate passes held-out replication (0 to 8 labelled
held-out documents per subclass against the minimum of 10), and insurance auto `adjuster`
passes checks 1 to 3 with a contract, so it waits only on the owner's signed-off rationale.
Four defaults from #29 stay open for the owner: `heldout_min_labelled` 10,
`family_member_quorum` 0.67, the auto `adjuster` sign-off, and the sign-off format.

## Rollout: done and ahead

Done on `main` (#20, `8a54d80`): the three designs approved on 2026-12-03 and ADR-0009 to
ADR-0012; core plan steps 0.1 to 2 (the near-gold import as r4, split sets, merger
`agreement_date`, the field evidence report, the provisional evidence rules); gold gate G1
(label tiers and the `staged` rank). Done on `main` since: G5 part 1 (field contracts, #24, `558c8b0`) and the MAUD and CUAD design
(#22, `35e744a`), and G2 (the v1 lineages, the family layer and the calibration, #29,
`5b481c0`), and G3 (the Dojo scores on the effective subclass schemas and reports label
tiers, #53, `abc20b2`), and the MAUD and CUAD build plan (#35, `2b94334`; no task started). The G9 round-one review packet is drafted on `main` (#28, `b56b57e`,
`docs/gold-gate/2026-12-04-round-1/`), not run. Threshold method task 1, the registry, is on
`main` (#61, `b325bb7`), and tasks 2 to 6, the fit on the `calibration` set (#67, `fcb8a0e`); the
core specialist prompts generated from the v1 cores and field contracts are on `main` (#32,
`7b5cdef`, ADR-0018 and ADR-0019, `config/prompts/`). The judge band per class and
subclass (#68, `bb8414b`, registry schema `mailroom.thresholds/v2`) is on `main` too. Released in v0.1.0 (merge commit `47e5f17`, 2026-12-07): synthetic claims step S1, the Hub layer v2 with `source_corpus`, `group_role` and `matter_id` on the corpus index (#104, `36e9a49`, ADR-0027), step S2, the per-client `document-roles.yaml` and its quality checks (#105, `9ce9d14`), and DFE-1, ADR-0028 and the Digital Forensics Expert design (#109, `14391aa`).

The evidence rules count only `pool`, `calibration` and `dev` since #78 (`463aea1`, the MAUD
and CUAD plan's Task 0), and the evidence bars are sized on those sets too since #93 (`fbabda0`,
the owner's 2026-12-05 decision), with the re-derived lineages above. Ahead, in the plans' order:
G4 (the rc.19 staged import); G5
part 2 (generated labeler and reviewer prompts); G6 to G9 (gate rounds, the labeling
benchmark, admission on gold, round one); core plan steps 4 to 7; the MAUD and CUAD build,
which replace the merger and contract placeholders. The full checklist is in tracking issue
#21.

On `develop` since #121 (`882d85c`): the MAUD and CUAD
build's Task 1 (the `transformed_exact` and `transformed_heuristic` status words, ADR-0017). Its
report step writes the 2026-12-08 field evidence, label EDA and schema calibration reports and
re-versions 62 lineages with no field changed (only the profile hash moved).

In flight on branch `claude/evidence-report-scoring-types-hash`, not on `develop` yet (owner
ruling 2026-12-09): the field evidence report records `scoring_fields`, the sha256 of only the
scoring field types and offering subclasses it reads (`mailroom_labels.evidence.scoring_fields_ref`,
form `mailroom-labels/scoring-fields/v1`), and the label EDA digest records the same hash, in
place of the scoring profile's whole-file sha256 (`scoring_profile`, which reports before
2026-12-09 keep). A scoring edit that changes no field type then leaves the report, and every
lineage that pins it, unchanged. Its report step writes the 2026-12-09 field evidence, label
EDA and schema calibration reports (the calibration's chosen policy unchanged) and re-versions the 62 lineages once with no field changed (5 cores pin the report,
57 family and subclass files their base), the last re-version a scoring-only edit causes.

PR #20 also lists the sandbox's own steps (S1 to S6); they are tracked in
`local-mailroom-sandbox` and are not verified from here.
