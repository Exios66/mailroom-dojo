# ADR-0017: Transformed labels from expert label sets: two status words, two ranks and a traced layer

**Status:** Accepted (the decisions of the owner-approved design of 2026-12-04; this record writes them down with the plan's Task 1)
**Date:** 2026-12-08
**Deciders:** the owner (design approved 2026-12-04, with its post-approval answers of the same day)
**Design:** [`2026-12-04-merger-and-contract-schemas-from-maud-cuad-design.md`](../plans/2026-12-04-merger-and-contract-schemas-from-maud-cuad-design.md), section 1; built by [`2026-12-04-merger-and-contract-schemas-from-maud-cuad-plan.md`](../plans/2026-12-04-merger-and-contract-schemas-from-maud-cuad-plan.md), Task 1
**Related:** [ADR-0011](0011-label-tiers-gold-ground-truth-silver.md) (adds two status words to its tiers and two ranks to its precedence), [ADR-0010](0010-core-schema-per-class-and-derived-schema-per-subclass.md) (the merger and contract lineages the transformed labels feed), [ADR-0026](0026-label-tier-is-a-key-of-each-result.md) (a heuristic label stays in the silver slice), [`2026-12-03-gold-gate-and-subclass-schemas-design.md`](../plans/2026-12-03-gold-gate-and-subclass-schemas-design.md) (section 2, precedence and tiers), [the master design](../specs/2026-11-18-lean-rewrite-design.md) (R6; the amendment is listed in the design's "Amendment to the master design")

## Context

The pinned Hub dataset publishes two expert label sets beside its own fields: the MAUD answers
of the merger agreements (`maud_clause_labels`) and the CUAD clause annotations of the contracts
(`cuad_clause_labels`). They hold expert truth for fields the merger and contract schemas need
(agreement and effective dates, governing law, parties, deal-point answers, clause presence), but
in the source's own shape, not as schema fields. The owner chose to turn them into labels through
a versioned, deterministic transform that writes a label snapshot of its own (design, approach A),
so every value can be rebuilt byte for byte and traced back to the answer or annotation it came
from, and a gold gate round can later replace any cell.

Some of those values follow from the expert label with no judgement (a closed map of a MAUD
answer, a CUAD presence flag, a date span that is one date); others need a parser's judgement (a
party name cut out of a span with defined terms, a date inside a longer clause). A tier is a fixed
map from status word to tier (ADR-0011), so the two kinds cannot share one status word.

## Decision

1. **Two status words.** `transformed_exact` (tier ground truth): the rule needs no judgement.
   `transformed_heuristic` (tier silver, a gold gate candidate): anything else a parser
   produces. Both are scorable; a heuristic label never reaches a headline, a fit or a default
   view (ADR-0026), and a field with both kinds of cell reports the label status `mixed`.
2. **One new layer and snapshot kind, `transformed`**, layer schema
   `mailroom-labels/transformed/v1`, read by its own reader (an unknown kind no longer falls
   through to the review reader). One row per (document, field): `doc_id`, `doc_class`, `field`,
   `value`, `presence`, `status` and `trace`. A row carries no tier (the client profile's tier map
   gives it), and a row of any other status, or whose trace grade contradicts its status, is a
   `malformed_record`. A label set holds at most one `transformed` snapshot.
3. **Two ranks.** `transformed:exact` sits just below `interim:correction` and just above
   `staged`: an expert answer outranks the rc.19 vote on the same cell, while the 32 interim
   `parties` corrections already made from CUAD spans keep their place. `transformed:heuristic`
   is the lowest rank, below `near_gold`: it fills cells no other layer labels and changes no
   existing silver value, until the rank evaluation (design section 1e) and the owner's decision
   move it; such a move is recorded as an amendment to this record.
4. **The absence rule.** An annotated CUAD contract with no span for a field is an exact
   documented absence (`schema_documented_absence`), and it keeps the exact rank: a CUAD absence
   is an exhaustive expert annotation, so it outranks a populated silver value, unlike a Hub
   absence (`hub:absent`). An unannotated contract or an unanswered MAUD deal point yields no
   label at all.
5. **The trace.** Every row's `trace` names its source cell by hashes and offsets only, never its
   text: the Hub snapshot id and manifest hash, the document's content hash, the source field and
   key, the span offsets and span hashes (CUAD) or the `label_idx` and answer hash (MAUD), the
   rule, its grade and the sha256 of the transform file the rule came from. The reader checks the
   grade against the status and uses the content hash for the staleness check; the importer
   (plan Task 6) checks that every trace resolves to its Hub row.
6. **Every copy changes together.** The status words, ranks and layer kinds are copied into the
   labels models, the client profile's code tables (`build_profile.py`: precedence, scorable
   statuses, tiers), the `label_statuses` dictionary (ranks: gold 1, transformed_exact 2, staged
   3, hub 4, interim 5, near_gold 6, transformed_heuristic 7) and the glossary, and the Dojo's
   `LABEL_STATUS_WORDS`, `STATUS_TIER`, `LABEL_LAYERS`, `LABEL_STATUSES`, its labels-interface
   docstring and its README. Tests pin each copy to the labels models
   (`packages/labels/tests/test_status_copies.py`, the Dojo's `test_measure.py`,
   `test_metric_table.py` and `test_labels_interface.py`).

## Consequences

- Transformed labels can be scored and traced as soon as a transformed snapshot exists (plan
  Tasks 4 to 6), but no deciding reader (a selection, a lineage derivation, a calibration, a fit or
  a headline) reads a class's transformed rows until a signed `dev` audit round passes for that
  class (the plan's approval condition C). Plan Task 8a enforces this; until then no label set
  names a transformed snapshot.
- Exact transformed cells are ground truth without a gate round; their error rate is measured by
  that audit round, not assumed. Heuristic cells stay silver until a gate decision makes them gold.
- Changing the profile's code tables changes the profile's hash, which the field evidence report
  pins, which every schema lineage pins: this change re-versions every lineage with no field
  moved (the plan's report step).
- The coverage report gains a column per new status word and rank.
- Schema fields, contracts and prompts never mention MAUD or CUAD (design section 1f): replacing
  the source changes labels, never the schema.
