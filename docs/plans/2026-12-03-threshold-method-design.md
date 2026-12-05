# Threshold method: design

**Decision records:** [ADR-0011](../adr/0011-label-tiers-gold-ground-truth-silver.md) (limits fitting to gold and ground truth), [ADR-0012](../adr/0012-the-gold-gate-and-the-labeling-benchmark.md) (adds the gate's numbers to the registry as policy entries). The registry and fit method have no decision record of their own yet.

> **Amended 2026-12-03.** `2026-12-03-gold-gate-and-subclass-schemas-design.md` adds policy entries to the registry: the audit rate and minimum, the gate's wrong-accept bar and the subclass derivation limits. `dojo fit` reads gold and ground truth labels only (ADR-0011). See `docs/plans/README.md` for what is current.

> **Amended 2026-12-04 (owner ruling Q3, design integration).** Every "dev" below that names where
> the fit reads means the `calibration` set (1,000 documents in runbook-v2): cutoffs and bands are
> fitted and cross-fitted on calibration only. Dev stays for admission arms; held-out (the
> "test split" below) is read only at a release sign-off. `FIT_SPLIT` in `mailroom_dojo.fit` and
> the split cross-check enforce it.

Status: approved by the owner (2026-12-03). The cost values in it are provisional by the
owner's decision; they are chosen after the first baseline run (section 4). The build plan is
`2026-12-03-threshold-method-plan.md`. It proposes an
amendment to the master design (`docs/specs/2026-11-18-lean-rewrite-design.md`); see "Amendment to
the master design".

**Update 2026-12-03 (owner decision, after approval):** `mailroom-dojo fit` reads the `calibration`
set of the runbook-v2 split, cross-fitted as below, instead of `dev`; field admissions keep reading
`dev`, and `heldout` is this design's "test". The baseline run calls every optional verifier so the
internal bands can be fitted. See `docs/plans/2026-12-03-design-integration.md`, Q2 and Q3.

**Update 2026-12-04:** `docs/plans/2026-12-03-design-integration.md`, section 11, lists what
the scoring side added after approval. For this design: the registry file and loader arrive with
PR #61 (on `main` as `b325bb7`), including the gold gate's `gold_gate.*` entries; `route.judge_band` becomes a band
(`low`, `high`) fitted per class and subclass, with a judge quality bar per subclass, a small
subclass borrowing its own class's band, review-all where the score has no signal, and a review
ceiling that is reported only (PR #67 on `main` as `fcb8a0e`; PR #68 open; `docs/plans/2026-12-04-judge-band-per-class-design.md`
after PR #68 merges); a document an `integrity` contract rule excludes yields no fit row, and an
`output` failure stays in as a row. Decided 2026-12-04: the fit reads `calibration`, as the update above
says: the fit on `main` reads it (#67, `fcb8a0e`), and PR #68 reads it too at `548f11e` (integration, section 11).

## Intent and why

Every number the system decides with must be easy to explain, easy to reproduce and refreshed as
the approach improves: not only routing cutoffs but confidence bands, gate cutoffs, matching
thresholds, sampling rates and the admission bars of the core extraction design. The previous
pipeline and the sandbox set such numbers by hand, in many files, and some (the 2% per-class
wrong-archive bar, the 0.90 quality bar, the 5% review budget) were never formally calibrated.
They cost a great deal of rework. This workspace replaces them with one method.

The owner's decisions (2026-12-03):

1. **Fresh targets.** No sandbox target carries over as a starting value; they were never
   formally calibrated.
2. **Costs fit the cutoffs; targets come from a measured baseline** (approaches A and B
   together). A cutoff is never chosen by hand: a script picks it to minimise expected cost. A
   target is set by the owner only after a measured baseline, with a written reason.
3. **Provisional costs with a sweep.** The costs ship as marked placeholders; the fit reports how
   each one moves the cutoffs and rates, and the owner picks the real values later.
4. **Cross-fitting on dev.** Cutoffs are fitted and their rates reported out of fold on the dev
   split. The test split is read only at a release sign-off.
5. **One registry and one fit command.** Every decision number lives in one registry; one
   command refits the fitted ones and writes a hashed, versioned file that runs pin.

## Goals

1. A registry, `config/thresholds.yaml`, listing every number the system decides with, each
   either owner-set (value, reason, date, provisional or not) or fitted (which fit produces it).
2. A fit command, `dojo fit`, that reads stored dev runs, the costs and a label snapshot and
   writes `config/thresholds-fitted.yaml`: values, out-of-fold rates with bounds, the cost sweep
   and the sha256 of every input. Same inputs give the same bytes.
3. A staleness check, `dojo fit --check`, that fails when any input hash has moved (new runs,
   labels, costs, policy or code), so a stale fit cannot be used unnoticed.
4. Run specs pin the fitted file's hash; the engine refuses any decision number that is not in
   the registry, and the record stores the hash so every decision is traceable to its fit.
5. A baseline report that the owner sets targets from, and a paired check that holds every later
   change to them.

## Non-goals

- The sandbox. It keeps its current framework (owner decision); this design is for the
  workspace only.
- Choosing the cost values. The design ships placeholders and the sweep; the owner chooses.
- The archive integration (the replicated copy of the record, owner decision 2026-12-03). It is
  the next design.
- Online or per-document adaptive thresholds. Cutoffs change only by a refit and a new hash.

## Anti-goals (a failure even if it works)

- A decision number that appears only in code, or in two places.
- A fitted value whose inputs cannot be named, or a fit whose rerun gives different bytes.
- A reported rate measured on the same documents that set the cutoff.
- A target written before any baseline was measured, or without a reason.
- A class fitted on so few documents that its cutoff is noise, presented as calibrated.

## 1. Kinds of number

| Kind | Who sets it | Example | Changes by |
|:--|:--|:--|:--|
| Cost | Owner, provisional until chosen | wrong archive = 20 reviews | registry edit with reason |
| Target | Owner, only after a baseline | wrong-archive rate at most x for contracts | registry edit with reason and the baseline it rests on |
| Fitted cutoff | `dojo fit` | specialist confidence cutoff for archiving contracts | refit |
| Measure definition | Owner, with reason | list items pair at similarity 0.6 | registry edit; a change re-scores stored runs |
| Method parameter | Owner, with reason | 5 folds, seed, 95% bounds, minimum documents per fit | registry edit |
| Policy limit | Owner, with reason | a decision slot's override cap, the spot-check sample rate | registry edit |

A measure definition decides what "correct" means; it is never fitted to make a run look
better. Fitting one against the gold-review decisions is a possible later step and would be its
own change.

## 2. The registry

`config/thresholds.yaml`, one entry per number, keyed by a stable dotted id:

```yaml
schema: mailroom.thresholds/v1
costs:
  units: review            # one human review = 1
  wrong_archive:     {value: 20,  provisional: true, sweep: [5, 10, 20, 50, 100], reason: "placeholder until the baseline sweep"}
  missed_key_field:  {value: 2,   provisional: true, sweep: [0.5, 1, 2, 5],      reason: "placeholder until the baseline sweep"}
  dollars_per_review: {value: 1.5, provisional: true, sweep: [0.5, 1, 1.5, 3, 5], reason: "placeholder until the baseline sweep"}
method:
  folds:          {value: 5,    reason: "..."}
  seed:           {value: 42,   reason: "..."}
  confidence:     {value: 0.95, reason: "..."}
  min_documents:  {value: 60,   provisional: true, reason: "below this a class is not fitted on its own"}
fitted:
  route.archive_cutoff:   {per: class, fit: cost_min, score: specialist_confidence}
  route.judge_band:       {per: class, fit: cost_min, score: specialist_confidence}
  # one entry per decision point the engine has; new decision points add an entry
measures:
  scoring.list_match_threshold: {value: 0.6, reason: "...", source: config/clients/mailroom-dataset/scoring.yaml}
policy:
  desk.sample.rate: {value: 0.02, reason: "...", source: config/review/default.yaml}
targets: {}                 # empty until the owner sets them from the baseline (section 5)
```

- Every entry carries a reason; the loader refuses an owner-set entry without one, and a
  `provisional: true` entry is printed as provisional in every report that uses it.
- Numbers that live in another config file today (scoring profile, review policy, the core
  extraction design's admission bars) stay there; the registry names them with `source`, and a
  test checks that each named value matches its source file, so there is one list to read without
  moving every file.
- Library defaults (for example `cross_fit_cutoffs(target=0.95, folds=5, seed=42)`) stay as
  library defaults; callers that decide pass registry values explicitly, and a test checks that no
  decision path relies on a default.

## 3. The fit

`dojo fit --runs <run ids> --labels <snapshot> [--registry config/thresholds.yaml]`

1. Read the stored dev runs through the record (never a trace sink) and the label snapshot. Each
   document contributes, per decision point, its score (for example the specialist's confidence)
   and its outcome under each action: archive correct, archive wrong, key field missed, review.
2. **Cost-minimising cutoff.** For a decision point and class, the cutoff is the score value that
   minimises mean cost per document: wrong archives times their cost, missed key fields times
   theirs, reviews at 1, model spend at its dollars-per-review rate. Ties go to the higher cutoff
   (more review, the safer side). This is a new function beside the existing
   `cutoff_at_target` in `mailroom_dojo.statistics.calibration`.
3. **Cross-fitting.** Documents are split into `folds` folds with the registry's seed. Each fold's
   cutoff is fitted on the other folds and applied to it; the reported wrong-archive rate, review
   rate, missed-field rate and cost come only from those held-out applications, with 95%
   Clopper-Pearson bounds on the rates. The final cutoff is then fitted once on all of dev.
4. **Too few documents.** A class with fewer than `min_documents` scorable documents is not
   fitted on its own: it takes the pooled cutoff across classes and is marked `pooled` in the
   output. A class whose pooled cutoff still archives nothing correct is marked `review_all`.
5. **The sweep.** For each provisional cost, the fit repeats step 2 and 3 at every sweep value
   (others held at their current values) and records, per class, the cutoff and the out-of-fold
   rates and cost. This is the chart the owner picks the costs from.
6. **Output.** `config/thresholds-fitted.yaml` (written only by `dojo fit`; never edited by
   hand): per fitted id and class, the value, `fitted` or `pooled` or `review_all`, the
   out-of-fold rates with bounds and n, plus the sweep, and an `inputs` block with the sha256 of
   the registry, the label snapshot manifest, each run's sealed hash, the policy and the fit code
   version. A rendered summary goes to `docs/reports/` by the same script.

`dojo fit --check` recomputes the input hashes and fails if any differ from the file's `inputs`,
naming which. It does not refit.

## 4. Choosing the costs (after the first baseline)

The first baseline run on dev uses the provisional costs. The owner reads the sweep in its fit
report: for each cost, how the cutoffs and the wrong-archive, review and missed-field rates move.
The owner then sets each cost in the registry with a one-line reason and `provisional: false`,
and the fit is rerun. From then on a cost changes only by a registry edit with a new reason.

## 5. Targets from the baseline

Targets are owner-set, never fitted, and only after a measured baseline:

1. **Baseline report.** After the costs are chosen, the fit report on dev gives, per class, the
   out-of-fold wrong-archive, review and missed-field rates with 95% bounds and n, and the
   number of scorable archives needed to certify a candidate rate (the exact binomial rule
   already in the master design's sizing table).
2. **Setting a target.** The owner writes each target into `targets` with the baseline run ids
   and fit hash it rests on and a one-line reason. A class may have no target (reported, not
   gated).
3. **Holding it.** Every later change (prompt, model, policy, labels) is compared with the
   baseline by the existing paired statistics (`mailroom_dojo.statistics.paired`: paired
   bootstrap and McNemar) on the same documents. A change passes when no targeted rate is worse
   beyond the paired interval; a change that is worse needs the owner's sign-off with a reason,
   recorded beside the target.
4. **Release.** At a release sign-off, the final fit is applied once to the test split and its
   rates are reported beside the dev rates. The test split never feeds a fit.

## 6. How runs use it

- A run spec names the fitted file and pins its sha256; the engine refuses a run whose pin does
  not match, or whose fitted file fails `--check`, unless the spec says `thresholds: unfitted`
  (allowed only for a baseline run, which then archives nothing and routes everything by policy to
  measurement).
- The engine reads every decision number through the registry. A decision point with no registry
  entry is refused at start-up, so a new hand-set number cannot slip in.
- Each run's record stores the registry and fitted-file hashes, so every archive or review
  decision traces to the fit and the costs that made it.

## 7. Why this is more efficient than the previous pipeline

| Before | Now |
|:--|:--|
| Numbers set by hand in many files and code defaults | One registry; a test fails on an unlisted decision number |
| Cutoffs tuned by trial runs | Cutoffs fitted from stored runs, no model call |
| Rates reported on the data that set them | Out-of-fold rates only |
| Targets chosen before measurement | Targets set from a baseline with bounds and n |
| A change to labels or prompts silently invalidated old cutoffs | `--check` names the stale input |
| Per-class numbers for classes with a handful of documents | Pooled or review-all below `min_documents`, marked as such |

## Amendment to the master design

The master design states two targets that this design removes as starting values:

- R1, "Success criteria for AmFam", Fewer wrong archives: "at most 2% per class where the class can
  reach it (the Set F rule)" becomes "at or below the target set from the baseline
  (threshold method design), per class".
- "Requirements, stated as numbers", Wrong-archive rate: "At most 2% of scorable archives, per
  class" with basis "Budget plan bar" becomes "Per class, the target set from the baseline" with
  basis "Threshold method design".

The sizing question "How many to certify the 2% bar?" becomes "How many to certify a wrong-archive
target?", keeping 2% as its worked example. The approved answer to open question 5 ("Set F
confirms") is left as approved: its part (c) already makes the 2% figure a reported, non-gating
per-class result; under this design that report uses the baseline target once one is set.

The comparison against the current pipeline at the same review rate stays. The exact-binomial
sizing table stays as the way to state how many documents a target needs. The owner approved
this design on 2026-12-03, and the amendment is applied to `docs/specs/` in the same change.

The core extraction design's numbers (evidence rules and admission bars) enter the registry as
owner-set and provisional, with that design as their source; their values are chosen by the
same baseline step.

## Testing

- The cost-minimising cutoff on synthetic rows with a known answer, including ties (higher
  cutoff wins) and a class where no cutoff archives anything correct.
- Determinism: the same inputs twice give byte-identical fitted files; a changed seed changes the
  folds and is recorded.
- Out-of-fold honesty: a planted row that would move the in-sample cutoff does not appear in its
  own fold's rate.
- `--check` fails for each kind of moved input and names it.
- The registry loader refuses an owner-set entry without a reason; a `source` value that differs
  from its file fails.
- The engine refuses an unregistered decision point and a pin mismatch (once the engine exists).
- One deliberate mutation (ignore the fold split) turns the out-of-fold test red.

## Calls made without the owner (correct if wrong)

- The cost list (wrong archive, missed key field, review, dollars per review) and the provisional
  values and sweep ranges.
- Ties go to the higher cutoff; below `min_documents` (provisionally 60) a class takes the pooled
  cutoff.
- Measure definitions are owner-set, not fitted, in this version.
- Numbers stay in their current files and the registry points at them with `source`.
- A baseline run may run `unfitted`, archiving nothing.
