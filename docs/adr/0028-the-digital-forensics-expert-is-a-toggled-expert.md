# ADR-0028: The Digital Forensics Expert is a toggled expert that adds to the claim pipeline and owns the `other` bin

**Status:** Proposed
**Date:** 2026-12-06
**Deciders:** the owner (the toggle, the client-declared `other` class and routing by document role were asked for on 2026-12-06; the record itself awaits the owner's ruling)
**Design:** `docs/plans/2026-12-06-digital-forensics-expert-design.md`
**Related:** [ADR-0027](0027-synthetic-claims-are-ground-truth-reported-by-source-corpus.md) (claim files are read by document role; this record adds to that reading and never changes it), [ADR-0026](0026-label-tier-is-a-key-of-each-result.md) (extended here: the expert's toggle state is a key of each result), [ADR-0011](0011-label-tiers-gold-ground-truth-silver.md) (calibration reads gold and ground truth), [ADR-0014](0014-no-patch-layer.md) (narrowed here, pending the owner: its G5 expiry does not apply to this switch, Decision 2), [ADR-0005](0005-schema-versions-and-read-time-upgrades.md) (a scorecard written before the toggle reads as every expert off), [ADR-0018](0018-specialist-prompts-are-generated-from-the-core-schemas-and-field-contracts.md) and [ADR-0019](0019-one-specialist-prompt-per-subclass-with-the-core-prompt-as-fallback.md) (the expert's prompts are generated, once its schemas have lineages)

## Context

The `ideal-claims-machine` generator now writes, labelled by construction, more than the claim
fields ADR-0027 admits: the expected classification and key facts of every claim attachment
(20 attachment kinds), forensic flags on claim files (amount, identity and date conflicts,
strays, duplicates, foreign mail in a claim's envelope), the archive package each claim file
should become (the claim as parent, its attachments as nested relations), an `other` bin of
documents that fit no named class (invoices first, statements, junk mail, phishing-style email,
blank pages) with an expected triage action, and correspondence threads with `other` documents
seeded among them.

Nothing in this workspace reads those expectations. `unknown_label: other` is the residual
subclass token, not a class: it has no definition, fields or owner, and the classifier's weak
band cannot be calibrated against it. A sixth reader is wanted, but the five specialists' scores
and the profile files they rest on must not move while it is built: a change to any input the
field evidence report pins (among them `scoring.yaml`, `profile.yaml` and `contracts.yaml`)
re-versions all 62 lineages, and an evaluation run compared with an earlier one must count and
score the same documents the same way.

## Decision

1. **A sixth agent, `digital_forensics_expert` (the DFE), with four duties.**
   - **Attachment triage.** For each document in the `attachment` group of its class (the
     client's `document-roles.yaml`, ADR-0027) except the cover letter, the DFE states its
     attachment kind, its key facts (verbatim, each naming the claim field it bears on) and any
     forensic flag with a disposition. **The claim form, every claim-level document and the cover
     letter stay with the insurance claims specialist** (the cover letter is the claimant's
     correspondence, filed beside the claim; design, section 3).
   - **Archive packaging.** The claim form is the parent of an archive package and each
     attachment a nested relation under it; the other claim-level documents (the determination
     letter, the adjuster's report, a reservation of rights letter) and the cover letter sit
     beside it, and foreign mail is detached. (An *archive package* is not a *package* in
     ADR-0027's sense, which is several documents read as one input.)
   - **The `other` bin.** `other` becomes a class the client declares (a client `doc_classes`
     override keeps every shipped class and adds its own, `packages/dictionaries/README.md`),
     chosen only when a document fails the definition of every named class, last in
     `classification.match_order`. The DFE classifies, extracts and triages what lands there.
     The class takes the name the residual token already gives such documents; no subclass of
     it, and no value of its vocabularies, may be `other`, so a declared document is never
     confused with a folded unknown (design, 2.2).
   - **Idle panning and backup triage.** When idle, the DFE pans the bin and reclaims misroutes;
     after a longer idle threshold the core specialists may triage it with the DFE's template
     catalog, scored on rows of their own, while the bin's scores stay the DFE's.
2. **The DFE is a toggle, off by default.** The client's `experts.yaml` switches it. Its class,
   fields, vocabularies, specialist and role assignments live in an overlay file that the profile
   loaders compose only when it is on.
   - **Off:** the same documents are counted and scored with the same values as without the
     DFE, and the profile files the evidence report pins do not change. Documents of the `other`
     class are out of scope: counted in a bucket of their own (`out_of_scope_expert_off`), never
     scored as errors, never in a denominator. No DFE row exists.
   - **One-time format changes, whatever the toggle.** Building the DFE changes three things a
     result already records, once each, each announced in the score changelog: the threshold
     registry gains the expert's idle entries (a fit records the registry's hash), the metric
     table gains the expert's rows (its version and hash change), and the scorecard gains the
     new bucket and the toggle key (its format number is bumped). A scorecard written before
     reads as every expert off (ADR-0005); its numbers stay comparable.
   - **On:** the `other` class joins the classifier's label set, last; its documents and the
     DFE's rows enter the run.
   - **ADR-0014's G5 is narrowed for this switch, pending the owner.** G5 asks every toggle for
     an owner, a test and an expiry. This switch is the client's scope, as its class list is,
     not an experiment that ends in promotion or removal, so it has no expiry; it keeps the
     owner (each entry names one and a reason) and the test (both states run).
3. **The DFE adds, it never removes.** With the toggle on or off, an attachment routes and is
   scored exactly as ADR-0027 rules: class `insurance_claim`, the claim's subclass, extraction
   against the subclass schema with its absences labelled. Turning the DFE on adds the DFE's
   rows over those documents; it takes no document or field from the insurance claims
   specialist.
4. **The toggle state is a key of each result**, beside the tier slice (ADR-0026) and the source
   corpus (ADR-0027): a result says which experts were on, and a comparison between runs of
   different toggle states is refused, as one across tiers is.
5. **Schemas and prompts follow the existing rules.** The `other` class and the attachment
   triage schema are admitted from evidence and get lineages through `derive_schemas.py` in the
   schema round that registers ADR-0027's subclass tokens (the synthetic-claims design, step S4),
   so the lineage cascade runs once; the DFE's prompts are then generated (ADR-0018, ADR-0019).
   Its labels are synthetic ground truth under ADR-0027 and are reported by source corpus.

## Consequences

- An evaluation run with the DFE off counts and scores the documents it counts today, the same
  way; the new synthetic claims and correspondence are processed and scored without it. No
  `other`-class document enters a label set or a run before the overlay and the scoring scope
  exist (design, plan), so none can fail a run while the expert is off.
- The overlay must refuse to redefine a shipped class or to use the residual token as a
  subclass or a vocabulary value, and the classifier must keep `other` last (its pattern is the
  word itself). The generator's `other_kind` value `other` is renamed on its side.
- The metric table gains a status for rows that exist only while their expert is on, so the
  live roster and the frozen agent families do not change.
- Role tokens the generator emits beyond those `document-roles.yaml` lists today are a
  configuration change, not code: the design lists them.
- The runtime parts (live routing, idle rotation, archive nesting) wait for the engine's steps;
  this record fixes their contracts, not their code.

## Alternatives considered

- **Register `other` in `scoring.yaml` and the generated profile now.** It re-versions every
  lineage before any `other` evidence exists, and with no evidence the class core is empty.
- **Leave attachments out of scope while the DFE is off.** It would undo ADR-0027's ruling that
  attachments are scored under the insurance schema; the DFE's rows are an addition instead.
- **Give attachments to the insurance claims specialist.** One prompt would carry the claim's
  fields and every attachment kind, and a conflict between the form and an attachment would
  have no owner.
- **Let the core specialists own the bin in rotation.** No one would be accountable for its
  scores; backup triage with the DFE's ownership keeps the idle capacity without that cost.
