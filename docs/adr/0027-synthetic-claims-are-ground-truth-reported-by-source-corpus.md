# ADR-0027: Synthetic claims are ground truth, reported by source corpus; claim files are read by document role

**Status:** Accepted
**Date:** 2026-12-06
**Deciders:** the owner (three rulings of 2026-12-06, asked in the work thread that wrote this record)
**Design:** `docs/plans/2026-12-06-synthetic-claims-source-design.md`
**Related:** [ADR-0009](0009-this-workspace-is-the-source-of-truth-for-schemas-and-scoring.md) (this workspace stays the source of truth; the generator reads its contract from here), [ADR-0011](0011-label-tiers-gold-ground-truth-silver.md) (amended here: a second source of ground truth), [ADR-0026](0026-label-tier-is-a-key-of-each-result.md) (extended here: the source corpus is a key beside the tier), [ADR-0019](0019-one-specialist-prompt-per-subclass-with-the-core-prompt-as-fallback.md) (new subclasses get prompts once they have lineages)

## Context

The `ideal-claims-machine` repository generates synthetic insurance claims to fill the gaps of
the Hub dataset: liability, workers' compensation, life and travel lines; denied and partial
determinations with stated reasons; adjuster's reports; and claim files in which a claim form
travels with a cover letter, police reports, medical bills, estimates, receipts and carrier
letters. Every value is printed by the same code that writes its label and is checked verbatim
against the text, so no label is pending annotation. Each claim is also exported as two
packages (the claimant's submission and the whole file), each read as one input.

ADR-0011 knows three tiers: gold (a signed gate round), ground truth (the published Hub value)
and silver (everything else). Headline scores and calibration read gold and ground truth only.
The synthetic labels fit none of these by name, and the Hub's claims carry no attachments, so
nothing in this workspace yet tells an attachment from a document that speaks for its claim.

## Decision

1. **Synthetic labels are ground truth.** They are the published value of their own dataset, as
   the Hub's are. A released synthetic dataset is imported as a `hub` snapshot of its own (its
   own repository, revision and pinned hashes), so its labels carry the status `hub` and the tier
   `ground_truth` through the profile's existing `tiers` map. They never enter an annotation queue
   or a gold gate round.
2. **They may feed calibration and schema evidence, and are always reported by source corpus.**
   Threshold fits, judge bands, field evidence, admission and subclass lineages may read them. Every
   score, count and fit input states its source corpus (the dataset's `source_corpus` column), so a
   synthetic share never hides inside a number: the source corpus is a key of each result beside
   the tier slice of ADR-0026, never pooled away in a headline.
3. **Claim files are read by document role; packages are their own revision.** Every document of
   a claim file routes as `insurance_claim`, with the claim's subclass, its place in the file in the
   dataset's `group_role` column and its siblings in `matter_id`. A document that speaks for the
   whole claim (a claim form, a determination letter, an adjuster's report, a reservation of
   rights letter) carries the class core; an attachment (a cover letter, a police report, a bill,
   an estimate, receipts) values only the fields it prints, and its absences are labelled, not
   guessed. **A document with no role is a standalone document and is read as speaking for its
   claim**: the Hub's claims and the CMS records have no role and are read exactly as before, so
   no claim is assumed to carry attachments. Which role tokens are claim-level, attachments or
   packages is client configuration, never code. Packages (`claim_submission`, `claim_file`) are a
   separate dataset revision, imported and scored apart and never in one label set with the
   documents they repeat. (This ruling adopts the generator's proposal for packages and adds the
   owner's requirement that attachments route by role and that no claim is assumed to carry them;
   the quality checks that enforce both are the design's steps S2 and S3.)

## Consequences

- The Hub layer gains the three routing keys (`hub/v2`); the committed v1 snapshot upgrades at
  read time with all three null, so every existing label and score is unchanged.
- Field evidence for a class core counts the documents that speak for their claim; attachments
  are counted in rows of their own (how, and in which step, is the design's proposal, S4, not a
  ruling of its own), so a police report that lacks a claim number never demotes
  `claim_number` from the core.
- The six subclass tokens the generator emits (`liability`, `workers_comp`, `life`, `travel`,
  `health_professional`, `health_institutional`) are to be registered in the scoring profile and
  the labels profile by the pull request that does the design's step S4 (planned; neither
  profile lists them yet). Until then each folds onto the unknown label, so two different new lines score
  as a subclass match. An edit to `scoring.yaml` changes an input hash the field evidence report
  pins and re-versions every lineage, so the registration lands with the first schema round that
  reads synthetic evidence (design, step S4).
- The synthetic set gets split assignments of its own, drawn by matter so every document of a
  claim and both its packages share one set; the held-out rules of `.claude/rules/label-work.md`
  apply to it unchanged.
- Synthetic rows never reach the frozen sandbox or the Hub dataset; the generator keeps reading
  its contract from this workspace and pins the commit it read.
