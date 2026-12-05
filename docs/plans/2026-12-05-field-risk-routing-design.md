# Field risk score for routing and review: design

**Decision records:** [ADR-0011](../adr/0011-label-tiers-gold-ground-truth-silver.md) (fits read
gold and ground truth only). No record of its own yet.

Status: approved by the owner (2026-12-05); plan `2026-12-05-field-risk-routing-plan.md`. It adds a score for the approved
threshold method (`2026-12-03-threshold-method-design.md`) and judge band
(`2026-12-04-judge-band-per-class-design.md`) fits to use, and answers the predecessor lessons
design's L3 ("a policy must route that point by a different signal",
`2026-12-04-predecessor-lessons-design.md`). It changes neither fit's method.

## Intent and why

The owner wants complex multi-field extraction routed to human review only where a person is
needed, and, when a person is needed, for as few of their minutes as possible. The owner's
inputs (2026-12-05):

1. **The cost of a review is the reviewer's time on it** (billable hours and queue saturation),
   not only the count of documents a person opens. Extraction, classification and routing
   correctness come first.
2. **Build in stages, minutes first** (owner's choice on a decision card): measurement in the
   Dojo, then a field risk score from signals the pipeline already records, then a paid
   agreement call only if the evidence asks for it.
3. Standing targets: cost at about 20 million documents and a small review backlog; no paid
   run without the owner's approval.

### The problem today

Every fitted routing cutoff reads one score, `specialist_confidence` (`config/thresholds.yaml`,
`fitted.route.archive_cutoff` and `fitted.route.judge_band`). That number is self-reported: the
prompts define it as "the share of the requested fields you found, lowered by any doubt about a
value" (`config/prompts/core_v1/insurance_claim/core.txt`, the output rules). The predecessor's
self-reported scores did not rank errors: 122 of the sorter's 127 wrong classes sat at 0.95 or
above, and an extraction gate ranked correct archives at AUROC 0.41 (predecessor lessons design,
1b). The L3 signal check (`packages/dojo/src/mailroom_dojo/statistics/signal_check.py`) turns
such a score into `no_signal`, which reviews the whole (sub)class. That is the right protection,
but at 20 million documents it is also the largest possible backlog.

### What the source paper shows

"Beyond Logprobs: A Multi-Signal Confidence Engine for LLM-Based Document Field
Extraction", arXiv 2606.24420 (RobustifAI workshop, IJCAI-ECAI 2026). One backbone (GPT-4o),
DocILE invoices (267 test fields) and a zero-shot check on CORD receipts (828 fields).

- Single self-reported signals rank errors poorly as routers: mean logprob AURC 0.145, verbalised
  confidence 0.146, five-sample self-consistency 0.138 (Table 1; lower is better). Five samples
  raise AUROC by 3.9 points over mean logprob but barely move AURC (section 5, point 1).
- A small model over about 40 cheap per-field signals reaches AURC 0.043 (Table 1, M6). The
  strongest single group is "is the value found where the document says it is" (OCR value-region
  features, section 6.1); a second, structurally different call that lists what the document
  holds, compared with the field-by-field answer, is the largest single gain (AURC 0.065 to
  0.043, section 5, point 2).
- Isotonic or logistic recalibration of that model's output cuts calibration error by 83 to
  89% at almost no ranking cost (Table 1, M7 and M8; Table 2).
- At 80% of fields automated, 99.1% of them were right against a 73.3% base rate (section 6.2).

Caveats: one workshop paper, one model, a small test set, and internal inconsistencies (the
call count per document is described two ways, sections 2 and 3.1). Everything below is a
hypothesis to test on our calibration set, not a result we import.

## Goals

1. **Stage 1, measure routing quality.** The Dojo reports, for any score and decision point, per
   class and subclass: the risk-coverage curve, AURC, and the calibration error and Brier score
   it already computes. The first report covers today's `specialist_confidence`, which becomes
   the baseline.
2. **Stage 2, a field risk score from free signals.** For each field of a document's effective
   core and subclass schema, a calibrated probability that the extracted value is correct,
   built only from what a run already records (no new model call). A document score derived
   from it is offered to the existing fits as a second score, `field_risk`.
3. **Stage 2, fewer reviewer minutes.** The review desk shows a case's fields ordered by risk,
   with the doubtful ones marked, and the Dojo measures reviewer minutes per case.
4. **Stage 3, only if needed.** A measured, owner-approved test of one extra cheap call per
   document whose answers are compared with the specialist's (the paper's second call).

## Non-goals

- Changing the fit's method: costs, cross-fitting, the signal check, the judge's bar and the
  small-subclass pooling stay as built (#67, #68).
- Field-only routing (archive a document while a person checks one field). The desk resolves
  whole cases today; this is a later design once stage 2's numbers exist.
- Image, layout and OCR-geometry signals (paper groups G4 and part of G2): our transcription does
  not record word boxes or word confidences (to be confirmed in stage 2; if it does, they become
  candidate features).
- Self-consistency sampling (paper baseline B3): five times the calls for almost no routing gain.
- A gradient-boosted model (paper section 3.3, CatBoost, depth 8): our subclasses can be fitted
  alone from 60 rows (`method.min_documents`), far too few for it.
- A fixed cutoff such as 0.5 or a fixed coverage such as 80%: the cost-minimising fits choose.

## Anti-goals (a failure even if it works)

- More wrong archives or missed key fields for fewer reviews. The fits' costs still decide; a
  stage that lowers review by raising wrong archives past the fitted cost is rejected.
- Reviewers who stop reading the unmarked fields. The QA spot check (2%, `config/review/default.yaml`)
  keeps sampling whole cases, and the Dojo reports misses found in unmarked fields.
- A score fitted on silver labels, on the dev split or on held-out documents.
- Any new paid model call at 20 million documents that has not shown it removes more review
  minutes than it costs.
- Document text in any feature file, report or event payload: features are numbers and tokens.

## Approaches considered

| Approach | Trade-off | Outcome |
|:--|:--|:--|
| A. Staged, minutes first: measure, then a free field risk score that also guides reviewers, then a paid agreement test if needed | Free and offline until the evidence asks for spend; the first minute savings come from the desk view, before any routing change | **Chosen by the owner, 2026-12-05** |
| B. Field routing first: per-field routing in the engine, the fit and the desk at once | The most minutes saved on paper, but the largest change, and it needs more field-level gold than exists | Not chosen |
| C. Paid agreement test first | Tests the paper's largest single gain directly, but spends before knowing whether free signals are enough | Not chosen; it is stage 3 of A |

## Design

### Stage 1: routing-quality measures (Dojo)

- Add to `mailroom_dojo.statistics` the risk-coverage curve (sort by score, descending; at each
  coverage, the error rate of what is automated) and AURC (its area), over the same
  `(score, correct)` pairs `statistics/calibration.py` already takes (as built: Python int or
  float scores, as `signal_check` takes; NumPy scalars are refused, so a caller converts them). Pure and deterministic,
  like the module it joins. Amended 2026-12-05 (PR #92): the fitted file records each AURC with the
  counts it rests on (n, safe and not safe) and a perfect ranking's AURC, but no interval. The
  interval that decides anything is the paired document bootstrap of the difference between
  two scores on the same documents, which the stage 2a study reports (plan, Task 7); a lone
  AURC interval in the fit would decide nothing, since no cutoff reads it.
- The fit report (`fit_report.py`) prints AURC beside each decision point's AUROC and signal
  check result. Report only: the signal check's gate is unchanged.
- Planned Measure rows in `measures/metrics.yaml` (per decision point, class and subclass; label
  tiers as for every headline: gold and ground truth, silver in its own rows).
- Evidence: on the stored calibration rows that the fit reads today, the baseline AURC of
  `specialist_confidence`, per class.

### Stage 2: the field risk score

**Unit and label.** One row per (document, field of its effective schema). The label is the
Dojo's field verdict for that field (`field_scoring`), correct or not. Fitting reads gold and
ground truth on the calibration split only, exactly as the threshold fit does; silver is
reported in its own rows. A (class, subclass) with fewer than `method.min_documents`
labelled documents borrows its class's model (below); a class below it gets no model and keeps
`specialist_confidence`, reported as `too_few`.

**What it predicts, and key fields.** The fitted routing points call a document safe when it is
not a wrong archive and misses no key field (judge band design, sections 2 and 3). `field_risk`
covers the second half only: it says nothing about a wrong class, which the sorter, the
reviewer and the specialist's refusal (HF-028) guard upstream. So stage 1 reports its AURC
twice, against "every key field right" and against the full "safe" outcome, and stage 2b offers
it to `route.archive_cutoff` and `route.judge_band` only for classes where it wins on the full
outcome. Key fields are the ones the judge band design names: the document's effective core and
subclass schema decides which fields are key. The owner confirmed (2026-12-05) that the
schemas in this workspace are already condensed to the core fields with the strongest label
evidence (the class core, admitted on evidence, and at most one evidenced subclass add,
ADR-0010), so every field of the effective schema is a key field; no separate key marking is
needed.

**Features.** All computed from what a run records, deterministic, numbers or tokens only:

| Group | Features | Paper analogue |
|:--|:--|:--|
| Grounding | the value (normalised by the field's contract) occurs in the transcribed text: exact, and a similarity score; the number of places it occurs | G2 value-in-OCR, candidate competition |
| Cited line | the specialist names a line for the field (the prompts ask it to, in `reasoning`), and the value occurs on that line | G4 neighbourhood match |
| Checks | the field passes its contract, vocabulary and schema checks; the extraction-level causes already raised (`unsupported_extraction`, `hollow_extraction`) | none (ours) |
| Windows | for a document read in several windows: how many windows returned the field, and whether they agree (each window is kept, HF-008 in the engine plan) | G3 cross-call agreement, at no extra cost |
| Field | field type from the field contract; present or absent; value length | G5 field type |
| Document | class, subclass, token count, window count, and `specialist_confidence` as one feature among many | G1 (self-report as a feature, not the router) |
| Optional | token logprob summaries where the provider returns them; missing otherwise, and the model must handle missing | G1 |

**Model.** Per primary class, an L2-regularised logistic regression over the features, with
the subclass as a feature, so a small subclass borrows its own class's weights and never
another class's (the same pooling rule as the judge band). Out-of-fold scores come from the
fit's folds (`method.folds`, `method.seed`), then an isotonic recalibration fitted out of fold
(paper M7). The fitted coefficients and calibration steps are written to a hashed config file
(`config/field-risk-fitted.yaml`, never by hand), because tuning is configuration; applying
them at run time is arithmetic, with no model library in the engine.

**Document score.** `field_risk` for a document is the probability that every key field is
right: the product of its key fields' calibrated probabilities. The report also shows the
minimum over key fields, and the fit keeps whichever has the lower out-of-fold AURC per class,
recording the choice (the product assumes fields err independently, which is likely false).

**Use in routing.** `field_risk` is a new `score:` value in the registry. A registry change, by
the owner, switches a decision point to it for a class only when stage 1's report shows it
beats `specialist_confidence` out of fold for that class. The signal check, the costs, the
judge's bar and the pooling are untouched. Projections per million documents (reviews, spend
and, new, reviewer minutes) come from the same fit report.

**Use at the desk.** A case carries each field's risk as numbers keyed by field token (the desk
still names no class or field itself). The case view lists fields by risk, marks those below a
registered cutoff (`policy.field_risk.mark_below`, owner-set, provisional), and lets the
reviewer approve the unmarked fields in one action. Reviewer minutes are measured from the
claim event's time to the resolve event's time; a lapsed lease is counted apart. The desk change
moves no document between routes, so it can ship on the provisional cutoff; the first weeks of
minutes per case, and misses that the QA spot check finds in unmarked fields, are the baseline
the owner sets the cutoff and any minutes target from (threshold method design: targets only
from a measured baseline).

**Where the rows come from.** The engine is not built yet (`packages/engine` is an empty
package) and the Dojo's run reader that will produce fit rows from sealed records (D6) does not
exist. Stage 2's offline study therefore uses sandbox runs of calibration documents, imported
as records (ADR-0006). An import keeps the document text and the final extraction but not
per-window extractions, and it drops model free text, so the **Cited line** and **Windows**
groups are not available offline: step 2a fits the Grounding, Checks, Field and Document groups
only, and the other two join once the engine records them (each window as a blob, HF-008). The
sandbox run folders and the dataset text are not reachable from cloud threads (Hugging Face is
blocked there), so feature extraction runs on the owner's computer and writes only numbers and
tokens. When D6 lands it produces the same rows from the record.

**Engine contract.** Step 2b writes the contract (which recorded values the score reads, and
the fitted file it applies) and a reference implementation in the Dojo that the engine's own
tests will later compare against; no engine code is written before the engine exists.

### Stage 3: the agreement call (only if needed, owner-approved)

If, after stage 2, a class's fitted review rate is still above the owner's target, test one
extra call per document: a short "list the values you can see" prompt to a cheap model, its
answers compared with the specialist's per field and added as features. Before any run: a cost
estimate per million documents, the calibration sample, and the owner's approval with their
initials at the spend gate. Kept only if the removed reviewer minutes are worth more than the
call at 20 million documents.

## Constraints

- Calibration split only for every fit; dev for admissions; held-out never.
- No real model call in any test; stages 1 and 2 make none at all.
- No document text in features, reports, events or the repository.
- No provider or model named in any policy or prompt; logprob features are optional because
  not every provider returns them.

## Testing

- Stage 1: AURC and the curve against hand-computed small cases; a mutation (a reversed sort)
  turns a test red; the parity style of `test_differential_statistics_parity.py` where the old
  Dojo had the same number.
- Stage 2: each feature on synthetic documents, including a planted value that occurs twice;
  a fit on synthetic rows where one feature carries the label recovers it and a shuffled label
  gives `no_signal`; the fitted file is byte-identical across runs; the desk shows no field
  text it was not given and orders by risk.

## Issue and pull request plan (after approval)

| Step | What | Tracker |
|:--|:--|:--|
| 0 | This design, with its row in `docs/plans/README.md` | #54 (new item L6, the signal L3 asks for) |
| 1 | Stage 1 statistics, fit report rows and planned Measures | #54 (L6, issue #91; #52 is not used: the step changes no scoring refactor item) |
| 2a | Feature extractor and the offline study on imported calibration runs; a report with the AURC of `field_risk` against `specialist_confidence` per class | #54 |
| 2b | `field_risk` fit, fitted file, registry score; the engine contract and a Dojo reference implementation | #54 |
| 2c | Desk: risk order, marks, one-action approve, minutes measure | #54 and the desk plan |
| 3 | Agreement-call test, only with the owner's approval | #54 |

Each step gets its own detailed issue linked from #54 and #45, closed only with the evidence of
its merged pull request.

## Calls made without the owner (correct if wrong)

- Logistic regression with isotonic recalibration, not the paper's CatBoost (size of our
  subclasses).
- Per-class models with the subclass as a feature (mirrors the judge band's pooling rule).
- `field_risk` as product over key fields, with the minimum reported and chosen when better.
- The desk change ships behind a registered cutoff and keeps the 2% QA spot check on whole
  cases.
- `field_risk` is offered to a class's routing only where it beats `specialist_confidence` on
  the full "safe" outcome, not only on field correctness.
