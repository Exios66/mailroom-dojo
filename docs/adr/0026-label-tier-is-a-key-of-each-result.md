# ADR-0026: The label tier is a key of each result; views and gates read gold and ground truth

**Status:** Accepted
**Date:** 2026-12-05
**Deciders:** the owner (design consult of 2026-12-05, on issue #47 and PR #89)
**Design:** `docs/plans/2026-12-03-gold-gate-and-subclass-schemas-design.md` (section 2, "Dojo"; section 5)
**Related:** [ADR-0011](0011-label-tiers-gold-ground-truth-silver.md) (amended here: how silver is kept apart), [`2026-11-18-dojo-d2-measures-plan.md`](../plans/2026-11-18-dojo-d2-measures-plan.md) (the metric table), [`2026-12-04-mailroom-mcp-gateway-design.md`](../plans/2026-12-04-mailroom-mcp-gateway-design.md) (open question 1 answered: evidence checks), issues #47 (G3b) and #48 (`score_run`)

## Context

ADR-0011 says silver is "scored and reported in its own rows, never pooled into a headline".
The first build of G3b (#47) read "rows" as rows of the metric table: each restricted row got a
`<id>_vs_silver` twin. That leaves the old headline metrics (`extraction_overall_score`,
`f1_macro` and the rest) with nowhere to report silver, so `score_run` (#48) could not meet its
own closing test ("a run with silver-only labels: no headline value, a silver row present")
without a twin for every headline. Twins repeat their row's unit, direction and readers, and grow
the flat table each time a row is restricted.

## Decision

1. **The tier is a key of each result.** A result is keyed by (metric id, tier slice), with two
   slices: *trusted* (gold, ground truth, or both) and *silver*. A row's `tiers` lists every tier
   the metric may be computed on. No `_vs_silver` twin rows. A measure that pools silver with gold
   or ground truth is refused under every row: "never pooled" holds per result.
2. **Views and gates select the trusted slice.** A kept headline, the metric and guard of every
   default view, and every row the archive gate reads (`wrong_archive_rate`,
   `wrong_archive_upper95`) show gold and ground-truth results only. The silver slice of the same
   metric is reported beside them under its tier, never in their place.
3. **Some metrics are never computed on silver:** calibration (`confidence_calibration_error`,
   `reviewer_confidence_ece`; ADR-0011) reads gold and ground truth, and the labeling benchmark's
   `labeling_*` rows read gold only (ADR-0012).
4. **Every valued labelled measure states its tier**, under every row; one that does not is refused.
   A missing measure (no value, for example `Measure.missing`) may leave its tier unstated.
5. **Label ranking stays as ADR-0011 set it**, and the losing values become visible. Where a
   better-ranked label wins a cell (gold over a silver correction, a silver correction of a known
   Hub error over the Hub value, a Hub value over a lower silver layer), the label data records
   each losing value as overridden, and the Dojo reports how often silver agreed with the value
   that beat it. A known Hub error is still never scored as truth. This is a follow-up in the
   labels package and the Dojo's label layer, not part of #47.
6. **The evidence-span contract check runs only on request** in `score_run` (#48); a scorecard
   built without it says so. Default re-scoring stays within the master design's "any stored run
   re-scored in minutes on a laptop".

## Consequences

- The metric table stays flat: one row per metric, the tier a column of the result, as the
  backend is (master design, "The Dojo").
- `MetricTable.check` no longer refuses a silver result for being filed under a headline id: that
  is the metric's silver slice. The headline, view and gate checks refuse it instead. G3's
  headline tests move to that check unchanged in what they guard.
- `score_run` reports every metric on each tier slice it has labels for, and headlines read only
  the trusted slice; a silver-only run has silver results and no headline value.
- A comparison pairs results on the same slice only (G3 already refuses measures on different
  tiers).
- Overridden flags and the silver agreement report need a labels-package change and a planned
  metric row; until they land, losing values are not reported.

## Alternatives considered

- **Silver twin rows** (the first G3b build): explicit per id, but about fourteen more rows that
  repeat their twin's meaning, and old ids gain a design-style suffix.
- **Ground truth outranks every silver layer:** silver would only fill cells the Hub leaves empty,
  but headline scores would rest on Hub values known to be wrong until a gold round fixed them.
- **Hold disputed cells out of scoring until a gold round:** no wrong value scored, but coverage
  falls wherever silver and the Hub disagree, and the gate queue grows.
