# Lessons from the predecessor pipeline: design

**Decision records:** none of its own yet. It builds on the master design
(`docs/specs/2026-11-18-lean-rewrite-design.md`), the threshold method
(`2026-12-03-threshold-method-design.md`) and the engine plan
(`docs/plans/2026-12-02-engine-plan.md`, on `main` since #16), and amends none of them.

Status: **approved by the owner (2026-12-04)**, the three questions at the end answered the same
day. Section 3, L1 is built in the same pull request; L2 to L5 each have an issue on tracker #54.

## Intent and why

The owner asked that the new pipeline learn from the predecessor's worst pain points:
unnecessary nodes, routing failures and over-saturated human review. The master design and the
engine plan already carry many fixes, mostly as hotfixes ported to their native homes. What was
missing is one place that measures each pain point from the predecessor's own records, says which
fix the new workspace already has, and names what is still open. This document is that place.

The headline finding changes where the effort should go. **The predecessor's review overload
was mostly not misrouting.** Classification with a decision-model reviewer misrouted well under
1% of documents. The review rate was driven by an unreliable judge, archive floors that a weak
extraction could not reach, outage parks and a sorter whose confidence carried no signal. So the
fixes are mainly about which signals may park a document and how their cutoffs are set, and only
secondarily about the graph's shape. The open routing problem is the archive decision, not the
class: wrong-archive rates of 0.559 to 0.727 (1a) come from archiving extractions whose quality
no trusted signal vouched for, which L3 addresses.

## 1. Evidence

All numbers are read from committed files in `local-mailroom-sandbox` (at `efb11c5`, dated
2026-12-01, its `main` as fetched on 2026-12-04) or from the bodies of its pull requests, named
"sandbox PR N" (open ones are marked). Each row gives the denominator where its source does. Nothing here was recomputed from per-document data, which is not in this checkout or
the project files; rows marked *single run* come from one run and identify causes but do not
estimate rates (sandbox PR 577: run-to-run judge verdicts differ on 28% of documents).

### 1a. Human review saturation

| When | What | Number | Source |
|:--|:--|:--|:--|
| 2026-11-16 | slice-100 r2: review rate and wrong-archive rate | review 9 of 95; wrong archive 40 of 55 scorable (0.727) | `docs/runbooks/production-readiness-handoff.md` lines 25 and 26 |
| 2026-11-28 | rc.11 live smoke, 50 documents | review 0.292, wrong archive 0.559 | `docs/audits/2026-11-28-rc11-live-smokes.md` |
| 2026-11-30 | slice-0100-r3 on rc.14, 95 gated documents (the source gives no per-class n) | pooled review 0.400; contract 0.833, merger 0.800 | `docs/audits/2026-11-30-hf038-hf039-offline-validation.md` |
| 2026-12-01 | park diagnosis, three rc.18 dev arms (*single runs*) | 34 of 91 parks avoidable, 33 of them judge false alarms (labels score the extraction at 0.9 or more) | sandbox PR 577 |
| 2026-12-01 | judge field precision on those arms | 54 of the 408 fields the judge named are wrong by the labels; 144 right; 210 unlabelled | sandbox PR 577 |
| 2026-12-02 | 76 paired rc.18 dev documents, at-base to best prompts | parked 28 to 23; avoidable parks 9 to 9; misarchives 9 to 11 | sandbox PR 589 |
| 2026-12-02 | a local DNS outage during the rc.18 dev run | 60 of 78 documents parked as human review and scored as `unnecessary_review` | sandbox PR 585 |
| 2026-11-24 | sorter alone (no reviewer), 500 documents | parked 122 (24.4%), of which 120 had the right class | `reports/sorter-vs-decision-500/qwen3.7-flash-vs-luna-decisions.md` |

The bars were review at most 5% and wrong archive at most 2%; none of the runs above met both. The
threshold design already drops those bars as starting values because they were never calibrated.

### 1b. Routing

| What | Number | Source |
|:--|:--|:--|
| Sorter alone, class accuracy | 2,852 of 2,979 train and 309 of 323 test (95.7% each) | `reports/sorter-handoff/sorter-qwen3.7-flash-audit.md` |
| Sorter confidence as a signal | 122 of its 127 wrong classes sit at confidence 0.95 or above; median 0.95, the same as its right answers | same file |
| Sorter with a decision-model reviewer | 2 misroutes in 1,400 unattended train documents (0.14%); 90 of 1,491 parked (6.04%) | `reports/reviewer-calibration/reviewer-calibration-luna-decisions-v3.1.0-train-half.routing.json` |
| Classification arbiter | 55 insurance claims parked on an `accept_sorter` at 0.95 against a 0.98 cutoff; the sorter was right on all 55 | sandbox PR 570 |
| A decision-model archive gate (the extraction gate) | it ranks correct archives at AUROC 0.41 over 910 documents | `reports/decisions/01-executive-summary.md`, "Extraction gate" row |

### 1c. Nodes that cost calls without changing outcomes

| Node or loop | Number | Source |
|:--|:--|:--|
| Arbiter retry loop | 76 of 161 calls in the rf diagnosis of the rc.17 review stack; lifted no document over the bar; let 2 wrong archives through | sandbox PR 549 |
| Judge on above-band documents (HF-007) | caught 1 of 6 wrong archives; sent 2 correct and 3 unscorable documents to review | sandbox PR 502 |
| Judge `complete` verdicts | good (quality 0.9 or more) for 27 of 63 correspondence documents and 0 of 10 contracts | sandbox PR 565 (open) |
| Re-reads after a `partial` verdict | 6 of 12 scored lower, 2 higher | `docs/critical-regressions.md` (row 41) |
| Whole graph | 536 model calls for 100 documents (5.4 each) in production-slice-0100-r3 | sandbox PR 502 |
| `retry_classify` | no measurement of what it changes was found; given 1b, a second sorter call on the same confidence cannot help (inferred) | none |

The sandbox's own response was to switch the loops off: sandbox PR 552 made one judge pass and no
arbiter retry the production default (`judge_max_passes: 1`, `arbiter_retry_max: 0`).

### 1d. A cause list that mixes judgement, faults and labels

The predecessor's `collect_review_causes` (llm-mailroom `src/pipeline/reconsideration.py`)
attaches every cause to the same list. Four of them read the ground-truth labels: `class_miss`,
`subclass_miss`, `extraction_miss` and `needs_judge_review` (the last from the label-scored field
result, `src/graph/build_graph.py`, the `score_and_log_extraction` call). One is a provider fault,
`transient_exhausted`, the cause an outage leaves. A review rate built from that list counts
outages as reviews (1a, sandbox PR 585) and, in evaluation runs, cannot tell a cause the live
pipeline knows from one only the labels know. (The first draft of this design also called
`parse_error`, `reviewer_unavailable`, `judge_error` and `chunk_failed` operational. The review
desk's catalog, `config/review/default.yaml`, already queues three of them for a person
(`parse_error` is not in it yet), and a document whose window or judge failed does need one, so
they count as defective output, section 3.)

### 1e. What these rates mean at 20 million documents

The owner's targets (2026-12-04) are cost at about 20 million documents and a small human-review
backlog. The rows below scale the measured rates linearly to that volume. They are projections,
not measurements: one run's prices and document mix, no bounds, and no queueing effects.

| Quantity | Measured | At 20 million documents | Source of the measured rate |
|:--|:--|:--|:--|
| Model spend | $0.483 for 100 documents (5.4 calls each) | about $96,600 | slice-0100-r3, `docs/audits/2026-11-30-hf038-hf039-offline-validation.md`; sandbox PR 502 |
| Reviews at the r3 pooled rate | 0.400 of 95 gated documents | about 8,000,000 | same audit |
| Reviews at 5% (the old, uncalibrated bar) | 0.05 | about 1,000,000 | `config/production/bars.yaml` in the sandbox |
| Reviews at 1% | 0.01 | about 200,000 | illustration only |
| Estimated review hours | 20.1 per 100 documents, 11.0 to 38.2 at half to double the time per review (74 paired rc.18 dev documents, at-base arm) | about 4,000,000 hours (2,200,000 to 7,600,000) | sandbox PR 576 |

What follows from it:

- **Review volume, not model spend, sets the cost at this scale.** Even at 1% review, 200,000
  documents reach a person; at the measured rates, millions do. A model call that removes one
  avoidable park pays for itself many times over, and a call that changes no route (1c) is pure
  cost multiplied by 20 million.
- **Avoidable parks are the first lever.** At the measured share (34 of 91 parks, single runs),
  roughly a third of all reviews would be avoidable; L2 (judge as a fitted signal) and L3 (no
  cutoff on a signal-free score) target exactly those.
- **Long documents dominate spend.** Seventeen merger agreements, 5% of the test documents, were
  53% of the sorter-model bill, and that model's price triples above 32,000 tokens
  (`reports/decisions/01-executive-summary.md`). Per-class budgets and windowing matter more than
  per-call price.
- **The fit needs a review-capacity input.** The threshold fit minimises cost with a review cost
  of 1 unit; at 20 million documents the owner will also want a hard ceiling on reviews per day or
  per million documents. Proposed for L3: the fit reports projected reviews and spend per million
  documents with bounds, and accepts an owner-set review ceiling as a constraint.

## 2. What the new workspace already does

| Pain point | Already decided | Where |
|:--|:--|:--|
| Outage parks | A provider breaker; documents wait in the queue, never park for an outage; dead-letter after N attempts | master design, "Failure handling" |
| Hand-set cutoffs | One registry; cutoffs fitted to minimise cost out of fold; targets only from a baseline | threshold method design |
| Retry loops and call blow-ups | Per-document budgets in the policy (HF-018); arbiter allowed decisions from the remaining budget (HF-015); no verification on a settled park (HF-040) | engine plan, section 1 |
| Judge parse failures read as verdicts | A parse failure is never a verdict (HF-002, HF-013) | engine plan, section 1 |
| Wrong hand-offs | The specialist may refuse a wrong class (HF-028) | engine plan, section 1 |
| Graph shape | The policy file is the graph; `legacy` reproduces today, other policies are experiment arms | ADR-0013 and the engine plan (both on `main` since #16) |
| Measuring parks | Document outcomes, the archive gate and oversight behaviour | scoring tracker #52, step #50 |

## 3. What is still open, and the proposed fixes

Each fix is one step on the tracker opened with this design, with its own issue. L1 is built
here; the others wait for the work they depend on.

### L1. Review cause families (built in this pull request)

A new dictionary, `review_cause_families`, and a `family` on every `review_causes` entry:

| Family | Counts as review | Production route | Causes |
|:--|:--|:--|:--|
| `uncertainty` | yes | yes | judge miss, partial or incomplete; sorter and reviewer low confidence; reviewer disagreement; boss conflict; arbiter and classification arbiter escalated; low extraction confidence; retries exhausted |
| `defective_output` | yes | yes | schema invalid, hollow extraction, out of vocabulary, reporting incomplete, guardrail, parse error, chunk failed, judge error, reviewer unavailable |
| `out_of_scope` | yes | yes | unknown class, empty document, unsupported extraction, reviewer no text, reviewer ineligible label |
| `operational` | no (an error or dead-letter row) | yes | transient exhausted |
| `oracle` | no | **no** | class miss, subclass miss, extraction miss, needs judge review |

The loader refuses a review cause without a known family, so a new cause has to say what it is.
A workspace test checks the desk's catalog against the families: every cause it queues counts as
a review, and the cause it refuses for an outage does not. The guard covers the shipped
dictionaries; a client profile could still override them (the loader fixes only
`label_statuses`), which the engine's policy compiler must refuse when it is built (L5).
What it gives the rest of the workspace: the Dojo (#50) reports the review rate on the three
counted families only, with each family as its own row, so an outage can no longer raise it and
no real uncertainty is hidden in it; the engine's policy compiler can refuse a production policy
that parks on an `oracle` cause; the desk can sort its queue by family.

**One disposition per parked document.** A park usually carries several causes, so the families
alone do not say how a document counts. `mailroom_dictionaries.park_disposition` is the one rule
every reader uses: any `operational` cause makes the document an **error** row (the predecessor's
outage park with an empty extraction carried `hollow_extraction` beside `transient_exhausted`);
otherwise any counted cause, or a `decision_point:<slot>:<cause>` token, makes it a **review**;
a park whose causes all read labels is **oracle_only**, its own visible row, never dropped. That
last row matters for imported predecessor runs: `collect_review_causes` adds
`sorter_low_confidence` only when no other cause is present, so in a labelled run a `class_miss`
could stand alone and hide it. Cause lists imported from the predecessor are therefore marked
suppression-biased wherever they are reported. The sandbox ranked causes the same way for its gate
(`src/mailroom_sandbox/job/gate_causes.py`, "mechanism" first); this rule keeps that order and
adds the oracle row.

**Three counted causes the desk cannot queue yet.** `low_extraction_confidence`, `parse_error`
and `guardrail` count as reviews, but the desk catalog does not list them, so `Desk.enqueue`
refuses them. A desk change must add each with a priority and an SLA (an owner's choice); until
then a workspace test names them as known gaps, and fails if a gap stops counting or a new one
appears unnamed.

Two calls made without the owner (correct if wrong): `operational` holds only
`transient_exhausted`, the one cause a later retry can clear and the one the desk already
refuses; and `guardrail` is `defective_output`, because it fires from the extraction guard (a
parse error, a schema failure, an empty extraction or no specialist; llm-mailroom
`src/pipeline/reconsideration.py`, `_state_derived_causes`). `retries_exhausted` stays
`uncertainty`, although the source also sets it after schema-invalid retries; it counts either
way. `below_archive_floor` (HF-036) is not added: the dictionary keeps to llm-mailroom's
tokens, checked by `test_sources.py`; the engine's `legacy` policy adds it with E7.

### L2. A `lean` policy arm with fewer nodes

A first experiment policy beside `legacy` (engine plan: the policy compiler and toggle registry in
E2, with each switch a G5 toggle carrying an owner, a test and an expiry; router replay in E7),
each change a measured policy diff, never a code fork:

1. **No `retry_classify`.** The sorter's confidence carries no signal (1b), so a medium band
   goes straight to the sorter reviewer slot.
2. **Fold the classification arbiter into the sorter reviewer slot**, whose cutoffs come from the
   fit (1b: 55 false parks at a hand-set 0.98).
3. **One judge pass, no arbiter retry loop**, as the sandbox's production default already does
   (1c).
4. **The judge's verdict is a fit signal, not a hard park.** It parks only where the fit shows
   it ranks quality per class (1a: 33 of 34 avoidable parks; 1c: 27 of 63 and 0 of 10).
5. **The boss only on a matter conflict, after the queue's content-hash claim dedupes.** No clean
   measure of the boss's value exists: its counts in the sandbox floor run were inflated by the
   same documents re-ingested across attempts (`reports/dashboard/FLOOR_RUN_REPORT.md`, caveats).

Proof: router replay keeps `legacy` exact; `lean` is compared on the same draws with the paired
statistics (threshold design, section 5): calls per document, review rate per counted family,
wrong-archive rate, cost. Kept only if no targeted rate is worse beyond the paired interval.

### L3. A signal check before any cutoff is fitted

The threshold fit picks a cost-minimising cutoff on any score it is given. On a score with no
ranking power (the sorter's confidence, the extraction gate's AUROC of 0.41) that cutoff is noise.
Proposed: `dojo fit` reports each score's ranking power (AUROC with its 95% bound) per decision
point and class, and marks a point `no_signal` when the lower bound is not above 0.5. A
`no_signal` point gets no fitted cutoff and is reported, so a policy must route that point by a
different signal (a decision model's probability, say) or review it. It belongs with the
threshold method work, whose branch had stalled; by the owner's decision this track finishes the
registry on a branch stacked on it, then adds this check.

### L4. Park quality as standing Dojo rows

So the review rate can be cut without hiding uncertainty, the Dojo reports, per class and per
counted family: the **avoidable-park rate** (parks whose extraction the gold and ground-truth
labels score at or above the quality bar), the **judge's field precision** (named fields wrong by
the labels, over named fields with a label), **review hours per 100 documents**, and per node
**calls per document and the share of documents whose route it changed**. These are interface
requirements for #50 (scoring tracker #52); the issue asks that thread to adopt them, not a
parallel build.

### L5. Routing reliability checks the engine must pass

Already decided (section 2), but not yet proven by a test. The engine's E-steps each get a test:
an outage leaves the document `waiting` and never adds a review cause; a document over its call
budget goes to dead-letter with its cause, counted as an error; two runs started together never share state
(sandbox PR 517: two arms in one checkout corrupted each other); a judge reply is never re-asked
except by the declared repair rule; and the policy compiler refuses a client profile that makes an
`oracle` cause routable or counted. These are to go on the engine plan: #16 has merged (`f96635c`), and the
engine plan does not carry them yet (a follow-up).

## Non-goals

- Changing `legacy`. It reproduces the old stack exactly; every fix here is a new arm or a
  measure.
- Choosing costs, targets or cutoffs. The threshold method does that from a baseline.
- Any paid or live run. Every proof above uses stored or imported runs, mocks or router replay.

## Owner decisions (2026-12-04)

1. The L1 families are agreed as built, including the two calls in L1.
2. The `lean` arm's five changes (L2) are the first experiment policy after `legacy`.
3. This track finishes the threshold registry, on a new branch stacked on its stalled branch
   (never pushing to that branch), and then adds the L3 signal check.
