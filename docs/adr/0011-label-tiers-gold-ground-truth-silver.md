# ADR-0011: Labels carry a tier: gold, ground truth or silver; rc.19 is a staged layer above the Hub

**Status:** Accepted
**Date:** 2026-12-03
**Deciders:** JJB (owner decisions of 2026-12-03)
**Design:** `docs/plans/2026-12-03-gold-gate-and-subclass-schemas-design.md`
**Related:** [the master design](../specs/2026-11-18-lean-rewrite-design.md) (amends R6, "precedence does not change"), [`2026-12-03-core-extraction-schema-design.md`](../plans/2026-12-03-core-extraction-schema-design.md), [`2026-12-03-threshold-method-design.md`](../plans/2026-12-03-threshold-method-design.md), [`2026-11-18-labels-plan.md`](../plans/2026-11-18-labels-plan.md), [`2026-11-18-dojo-d2-measures-plan.md`](../plans/2026-11-18-dojo-d2-measures-plan.md), [`2026-11-18-review-desk-plan.md`](../plans/2026-11-18-review-desk-plan.md), [`2026-12-04-merger-and-contract-schemas-from-maud-cuad-design.md`](../plans/2026-12-04-merger-and-contract-schemas-from-maud-cuad-design.md) (adds status words for the transformed snapshot)

## Context

Until now every label layer counted toward scoring, and "gold" meant any decision a person
made. Most labels were made or reviewed by a model only. The owner wants a strict standard: gold
only after a real review, everything else silver and treated as such. The sandbox's staged
overlay rc.19 is the most reviewed body of dev-set labels, and its builder cannot be reproduced
from the source layers.

## Decision

- Every resolved label carries a **tier**, declared in the client profile as a grouping of
  statuses: `gold` (passed a signed gold gate round, not yet merged into the dataset),
  `ground_truth` (the published Hub value) and `silver` (everything else: rc.19, interim,
  near-gold, model-only reviews, a person's review outside a gate, and anything imported later
  that has not passed a gate).
- A signed gate round is the only route to gold. A Hub value found correct stays ground truth; one
  a person corrects becomes gold.
- rc.19's dev-set values for the schema fields are imported as a new snapshot kind, `staged`, with
  one new rank just above `hub`. The older ranks keep their order. This amends the master
  design's "precedence does not change", with the owner's approval.
- Headline scores, fitted thresholds and calibration read gold and ground truth only. Silver is
  scored and reported in its own rows, never pooled into a headline. Every measure states its
  tier.
- A field admission uses silver only by a recorded consensus (the report shows coverage by tier
  and a person agrees, with initials and a comment) or a recorded bypass (rule, numbers, reason,
  initials, comment and a revisit condition). `dojo admission history` and a script-written
  report show every such decision; a revision is a new entry, never an edit.
- This replaces the 2026-11-18 decision that gold comes from every layer.

## Consequences

- Most labels are silver on day one. Gold grows with each gate round.
- A document whose Hub value rc.19 repaired is scored in the silver rows, never in a headline
  built on a value known to be wrong.
- "Silver" is a tier, not a status word. The one new status word is `staged`.

## Alternatives considered

- Rebuild rc.19 from its source layers: not possible, its builder votes over sources no layer
  holds.
- Keep the Hub value until gated: the ranking stays untouched, but headline scores would rest on
  values known to be wrong.
