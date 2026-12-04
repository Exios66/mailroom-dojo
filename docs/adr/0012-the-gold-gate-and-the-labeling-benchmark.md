# ADR-0012: The gold gate: model review, a person on every disagreement, a stratified blind audit, and a published benchmark

**Status:** Accepted
**Date:** 2026-12-03
**Deciders:** JJB (owner decisions of 2026-12-03)
**Design:** `docs/plans/2026-12-03-gold-gate-and-subclass-schemas-design.md`
**Related:** [`2026-11-18-review-desk-plan.md`](../plans/2026-11-18-review-desk-plan.md), [`2026-11-18-dojo-d2-measures-plan.md`](../plans/2026-11-18-dojo-d2-measures-plan.md), [`2026-12-03-threshold-method-design.md`](../plans/2026-12-03-threshold-method-design.md) (the gate's numbers are registry entries); gate rounds in `docs/gold-gate/`

## Context

A label has to earn gold (ADR-0011). A person reviewing every label is the strictest gate and
the slowest. Model agreement alone is the fastest and can make wrong gold silently. Future
labeling runs also need a standard to be compared and calibrated against.

## Decision

- A gate round covers every dev-split document crossed with every field of its effective schema,
  starting from rc.19's value.
- A model reviews every cell in a fresh context, blind to where the label came from. Round one
  uses Claude agent sessions in the sandbox's labeling workflow, after that workflow and its
  skill are diagnosed with the skill doctor and repaired from a catalogue of known mislabels.
- A person decides every cell the model did not accept, and a random audit sample of the accepted
  ones: 10% or 59 per class, whichever is larger, spread over subclass and field strata. The
  person does not see the model's verdict or which queue a cell came from.
- A class's model-accepted cells become gold only if the audit's wrong-accept rate has a 95%
  upper bound of at most 5%, and a person signs the round with initials. Otherwise they stay
  silver and the failing strata are re-audited at a higher rate.
- Every round writes a labeling benchmark by script: agreement, distance (one minus the Dojo's
  field score), wrong-accept rate, over-correction rate, kappa and confidence calibration, with
  sample sizes and intervals, per class, subclass and field. Future labeling runs are scored
  against it with the same code.
- Every number here is a policy entry in the threshold registry, not a constant in code.

## Consequences

- About 380 audit reviews plus the disagreements for the first dev round.
- The benchmark is unbiased because the accepted labels are sampled, not only the disputed ones.
- Round one's reviewer is the same model family as the original labelers; the audit measures
  what they get wrong together. A different family on a paid provider is a later round.

## Alternatives considered

- A person reviews every label: strictest, about ten times the reviews.
- Model agreement alone: breaks the rule that gold carries a person's initials.
- 10% with a minimum of 20: cannot pass a 5% bar even with a perfect model.
