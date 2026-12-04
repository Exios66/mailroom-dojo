---
title: Core extraction schemas
type: synthesis
created: '2026-12-04'
updated: '2026-12-04'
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
`558c8b0` and the MAUD and CUAD design (#22) as `35e744a`, each with generated pages; the
schema files themselves are not on `main` yet: those paths exist on the named branch at the named
head (as of 2026-12-04; branches move, so check the head first).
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
| Evidence rules and the field evidence report | `config/clients/mailroom-dataset/extraction-schema/evidence-rules.yaml`, `docs/reports/labels/field-evidence-2026-12-03.md` | `main` (`8a54d80`); [[src-reports-labels-field-evidence-2026-12-03]] |
| **v1 schema files** (5 cores, 55 subclasses) | `config/clients/mailroom-dataset/extraction-schema/<class>/core.v1.yaml` and `<class>/<subclass>.v1.yaml` | `claude/project-thread-tujkjj` (`5477cbc`), no PR yet; its pre-PR review fixes are in. The v1 files were rewritten in place on this unmerged branch at `af91808` and `3f77dd1` (provenance `class_sha256`, `family:` keys) and three family files added; older pins such as `f806d8e` show the earlier content |
| Selection, derivation rules, admission log | `schema-selection.yaml`, `derivation-rules.yaml`, `admission-log.jsonl` in the same folder | `claude/project-thread-tujkjj` |
| Loader and derivation script | `packages/labels/src/mailroom_labels/extraction_schema.py`, `packages/labels/scripts/derive_schemas.py` (`--check` verifies the committed files) | `claude/project-thread-tujkjj` |
| Hand-off with the v1 field lists | `docs/handoff/2026-12-04-schema-lineages.md` | `claude/project-thread-tujkjj` |
| Merger and contract design from MAUD and CUAD | `docs/plans/2026-12-04-merger-and-contract-schemas-from-maud-cuad-design.md` | `main` (`35e744a`, from #22); [[src-plans-2026-12-04-merger-and-contract-schemas-from-maud-cuad-design]] |
| Field contracts | `config/clients/mailroom-dataset/extraction-schema/contracts.yaml` (45 provisional contracts), `packages/labels/src/mailroom_labels/contracts.py` | `main` (`558c8b0`, from #24); [[src-handoff-2026-12-04-field-contracts]] |

To try a schema on the full pipeline, read the files at the pinned head, for example
`git show 5477cbc:config/clients/mailroom-dataset/extraction-schema/insurance_claim/core.v1.yaml`
after fetching that branch; `Lineages.effective_schema` gives a subclass its fields.

## The v1 field lists (from the G2 hand-off)

| Class | Core v1 | Status |
|:---|:---|:---|
| insurance_claim | claim_number, policy_number, insured_party, date_of_loss, claimed_amount | confirmed |
| correspondence | sender, recipient, communication_date | provisional |
| corporate_record | entity_name (confirmed); jurisdiction, effective_date (provisional) | mixed |
| contract | parties, agreement_date, signatories | provisional; placeholder until the CUAD-grounded design |
| merger_agreement | parties, agreement_date, per_share_cash_amount, target_termination_fee, outside_date | provisional; placeholder until the MAUD-grounded design |

A **provisional** field fails only the rule that it has no gold or ground-truth label (an
owner ruling of 2026-12-04); the gold gate later confirms or evicts it. No subclass has an
`add` yet: every candidate waits on its field contract.

## Rollout: done and ahead

Done on `main` (#20, `8a54d80`): the three designs approved on 2026-12-03 and ADR-0009 to
ADR-0012; core plan steps 0.1 to 2 (the near-gold import as r4, split sets, merger
`agreement_date`, the field evidence report, the provisional evidence rules); gold gate G1
(label tiers and the `staged` rank). Done on `main` since: G5 part 1 (field contracts, #24, `558c8b0`) and the MAUD and CUAD design
(#22, `35e744a`). Done on branches: G2 (the v1 lineages and the family layer, at `5477cbc`
after its review fixes; PR not opened yet); threshold method task 1, the registry
(`claude/affectionate-noether-h53ah7-thresholds` at `8d52d05`, in review fixes).

Ahead, in the plans' order: the evidence rules counting only `pool`, `calibration` and `dev`;
G3 (the Dojo enforces subclass schemas and reports tiers); G4 (the rc.19 staged import); G5
part 2 (generated labeler and reviewer prompts); G6 to G9 (gate rounds, the labeling
benchmark, admission on gold, round one); threshold method tasks 2 to 6 (task 1 is on its branch)
(`config/thresholds.yaml`); core plan steps 4 to 7; the MAUD and CUAD build plan and build,
which replace the merger and contract placeholders. The full checklist is in tracking issue
#21.

PR #20 also lists the sandbox's own steps (S1 to S6); they are tracked in
`local-mailroom-sandbox` and are not verified from here.
