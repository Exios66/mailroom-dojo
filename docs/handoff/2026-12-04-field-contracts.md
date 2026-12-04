# Hand-off: field contracts (gold gate plan step G5, part one)

Plan: `docs/plans/2026-12-03-gold-gate-and-subclass-schemas-plan.md`, step G5. This part writes
the field contracts and their loader. The generated labeler and reviewer prompts (the rest of
G5) wait for G2's effective schemas.

## What exists

- `config/clients/mailroom-dataset/extraction-schema/contracts.yaml` (schema
  `mailroom-labels/field-contracts/v1`, `status: provisional`): 46 contracts, keyed
  `<class>.<field>`. They cover every field the approved designs propose for a class core or as
  a subclass add-on, and every field the field evidence report passes or fails only on
  `unconfirmed_by_truth`. Each gives what the field is, where the value comes from (per subclass
  for the insurance templates), what empty means, normalisation, lessons that each name a
  declared source, and the questions still open.
- `mailroom_labels.contracts`: `load_contracts(path, profile)` checks every field, type and
  subclass against the client profile and refuses a blank part, an unknown key, a lesson without
  a declared source, or a scale that is not the field's whole vocabulary in order.
- Correspondence `urgency` has its ordered scale (routine, time-sensitive, urgent, critical),
  a definition and flags per level, one rating method and an ordinal scoring rule. The
  committed field evidence report was rewritten by its script: urgency now fails only
  `unconfirmed_by_truth`, so it is a gold gate candidate.

Sandbox lessons were read, never copied, from `Exios66/local-mailroom-sandbox` at
`efb11c55dea497bb1a402ab3201395f3fd945b68`: the labeling guide, the near-gold playbook, the
extraction gate vetting note, the gate's v1.3.0 field rules, the scoring hotfix table and the
subclass registry. The sandbox's mislabel catalogue (its step S2) did not exist yet; its
patterns become lessons when it lands.

## The owner's rulings (2026-12-04)

1. **Urgency near misses earn partial credit** that falls with distance on the scale, set by
   the scale's design and calibrated. The contract holds the credits per distance (1, 0.667,
   0.333, 0) as `provisional`, with the calibration plan: recalibrate from gold urgency labels
   once a gate round has them, then move the numbers to the threshold registry. The Dojo scores
   urgency as an exact label until it implements this.
2. **Which automobile template prints the adjuster** is not known. The contract records the
   guess (the decision letter, not the claim record extract) and the Hub evidence that agrees
   with it, as an open question.
3. **Correspondence `action_items` is not an add-on** for now: its values look too ambiguous to
   predict consistently. It is reconsidered only when verified label coverage and quality
   justify it and the definition is refined.
4. **Corporate `instrument_kind` becomes a closed label** when that makes sense and verified
   label coverage can benchmark it. Today it has 29 silver values and no gold, and 10 of them
   hold a full title rather than the kind, so it stays a name. The contract lists the proposed
   vocabulary and normalises to the kind alone.

## Next

- G5 part two: `prompts.py`, `scripts/build_prompts.py --check` and the generated prompts per
  effective schema, on G2's `effective_schema()`. Add a test that every effective-schema field
  has a contract.
- The Dojo's ordinal scorer for urgency (a scoring change, with a score-changelog entry).
- The owner approves the contract wording; `status` then moves to `approved`.
