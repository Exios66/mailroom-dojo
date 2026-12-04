# Judge band per class and subclass: design

**Decision records:** [ADR-0011](../adr/0011-label-tiers-gold-ground-truth-silver.md) (the fit reads gold and ground truth only). No record of its own yet.

Status: proposed (2026-12-04); the owner settled its open choices the same day (see "Owner decisions"), and the design as a whole awaits approval with PR #68. It extends the approved threshold
method design (`2026-12-03-threshold-method-design.md`, section 3) for one decision point,
`fitted.route.judge_band`, and leaves the archive cutoff (`fitted.route.archive_cutoff`) as it
is. Built on branch `claude/project-thread-36za03-judge-band`, stacked on the fit branch (#67).

## Intent and why

The owner does not want one judge band for every document: the primary classes (contract,
corporate record, correspondence, insurance claim, merger agreement) differ in size, in how
often they are wrong and in how much signal their core and subclass extraction schemas carry,
so one band is unfair to some and too loose for others. The predecessor pipeline flooded human
review: 33 of its 34 avoidable parks were judge false alarms. The owner's targets are the cost
at about 20 million documents and a small review backlog, without letting quality slip.

The threshold fit built so far fits `route.judge_band` as one cutoff per class, exactly like the
archive cutoff (threshold method plan, as-built notes). That cannot express a band, does not look
at subclasses and knows nothing of the judge's own errors.

## 1. The band

Per (class, subclass), two cutoffs on the decision point's score (the specialist's confidence):

| Score | Action |
|:--|:--|
| `score >= high` | archive |
| `low <= score < high` | the judge decides: its pass archives, its flag sends to review |
| `score < low` | human review |

`low <= high` always; `low == high` is an empty band (an archive cutoff alone, no judge step), and
`low` and `high` both absent is review-all. `high` absent with `low` set means the judge sees
everything at or above `low` and nothing is archived on the score alone.

## 2. Cost of a document

In review units, as in the threshold method design, with the costs of `config/thresholds.yaml`:

- archived: `wrong_archive` if it is a wrong archive, plus `missed_key_field` per missed key
  field (the document's effective core and subclass extraction schema decides which fields are
  key; the rows carry the count);
- judged: the judge's spend (`judge_spend_usd / dollars_per_review`), plus the archive cost
  above when the judge passes it, or 1 (a review) when it flags it;
- reviewed: 1;
- every document also carries its pipeline spend (`spend_usd / dollars_per_review`), which no
  band changes.

So a judge **miss** (it passes a document that is a wrong archive or misses a key field) costs
exactly what the archive costs; no separate `judge_miss` cost is added. A judge **false alarm**
(it flags a safe document) costs a review plus the judge's spend. Every cost, spend and count is
read as the exact decimal it is written as and compared as a fraction, so a tie is a tie.

## 3. The fit

1. **Rows.** A judge band row is a fit row with three more keys: `doc_subclass` (a token, the
   subclass schema name), `judge_pass` (the judge's verdict on the document, true when it would
   archive) and `judge_spend_usd`. They are required only at a decision point the registry fits
   as a band (`fit: cost_min_band`); archive cutoff rows stay valid without them. A row needs a
   judge verdict for every calibration document, not only those an earlier band sent to the judge (the
   measurement run asks the judge on every document). Every existing refusal holds: silver rows,
   any split but calibration (owner ruling Q3: dev is kept for admissions; held-out is never read), non-token ids, duplicate documents, numbers past
   the float range; a bad file exits 2.
2. **Search.** Candidate cutoffs are the distinct scores and "above every score". The mean cost
   of every pair `low <= high` is found in one sorted pass with prefix sums (for each `low`, the
   cheapest `high` at or above it). **Ties** go to more review (the higher `low`), then to fewer
   archives on the score alone (the higher `high`).
3. **Cross-fitting.** As for the archive cutoff: the scorable rows of the decision point are
   sorted by document id, shuffled with `method.seed` and dealt into `method.folds` folds; each
   fold is decided by the band fitted on the other folds, and every count, rate and cost comes
   only from those held-out decisions, with Clopper-Pearson upper bounds at
   `method.confidence`. The band a (sub)class finally gets is fitted once on all its fitting
   rows.
4. **Small subclasses.** A subclass with at least `method.min_documents` scorable rows is fitted
   on its own rows (`fitted`). A smaller one, when `policy.judge_band_class_pool` is 1, takes the
   band fitted on every row of **its own primary class** (`class_pooled`), never on another
   class's rows; when it is 0, or the class pool is also below `method.min_documents`, it gets no
   band and reviews everything (`too_few`). The owner chose 1 on 2026-12-04; switching is a
   registry edit. The class pool proves the judge's bar (item 6) for the pooled band, and a
   pooled subclass keeps the judge step only when its own out-of-fold record does not
   contradict it: its own misses per own pass, under the pool's fold bands, at most the bar (no
   own pass does not contradict). Otherwise it takes the pool's judge-free band with the basis
   `judge_unreliable` (owner decision, 2026-12-04, PR #68 review).
5. **Signal first** (predecessor lessons, L3). Before a band is fitted, the score's AUROC for
   "safe to archive" (not a wrong archive, no missed key field) is checked on the rows the band
   would be fitted on (the subclass's own or its class pool). No signal gives `no_signal` and
   review-all. A (sub)class with no correct document to archive is `review_all`. As built
   (PR #67 review): when that check fails every row is reviewed in every fold (a cautious
   direction, so those figures are not strictly out of fold); when it passes each fold is also
   gated on its own training rows, and a fold whose training rows fail it reviews its held-out
   rows.
6. **The judge's quality bar.** Out of fold, on the fitting rows the fold bands send to the
   judge, the judge's **miss rate** is the share of its passes that are unsafe, with its
   Clopper-Pearson upper bound. A band keeps its judge step only when that bound exists and is
   at most `policy.judge_max_miss_rate_upper` (as built, PR #68 review: the bar is applied only
   to a band that judges, `low != high`; a band with no judge zone, review-all included, keeps
   its basis). Otherwise the judge is not trusted there: the band
   collapses to no judge step (`low == high`, the cheapest archive cutoff alone, which may be
   review-all), with the basis `judge_unreliable` when the judge missed at least once and
   `judge_unproven` when it never missed but its passes are too few to prove the bar (no pass at
   all included). At the 0.10 bar and 95% confidence a clean judge needs at least 29 out-of-fold
   passes (the bound for 0 misses in 29 is 0.0981; in 28, 0.1015). As built (PR #68 review), as
   for the signal check: the bar is decided on all the fitting rows, so when it fails no fold
   judges (a cautious direction, so those figures are not strictly out of fold); when it passes,
   each fold keeps its judge step only when its own training rows prove the bar in an inner
   cross-fit (the same seed, folds and bar), and otherwise gets the judge-free band fitted on
   those rows. A held-out row's own label can take its fold's judge step away, never grant it.
7. **The judge's false-alarm rate** (the predecessor's pain point) is reported per band out of
   fold (flags among the judged safe documents) and per class over every scorable row (the judge
   is not fitted, so its verdicts are not tuned to these rows), beside its miss rate.

## 4. Output and report

- `fitted.route.judge_band` holds, per class and subclass: `low`, `high`, `basis`, the signal
  check, `n`, `unscorable` and `unscorable_reviewed` (the unscorable documents its final band
  reviews), the out-of-fold counts (archived on score, judged, judge passes,
  reviewed, wrong archives, missed key fields), the judge share and review share, the wrong rate
  per archive, the judge's miss and false-alarm rates, each with its upper bound, the mean cost
  and mean spend, and the quality bar's own figures on the fitting rows (the class pool's for a
  pooled subclass, which the report marks `pool:`, as it does the pooled AUROC) with the
  subclass's own share of them (`own_gate_passes`, `own_gate_misses`). As built (PR #67's review
  fixes merged in): also `missed_archives` and the missed-field rate per archive
  (`missed_rate`, on the score or passed by the judge) with its bound, as a cutoff class has;
  the band table and the band sweep show it.
- `rows_by_tier` counts gold and ground-truth rows per class and subclass.
- `judge_quality` gives the judge's miss and false-alarm rates per class over every scorable row.
- Projections per class and in total: reviews and judge calls per million documents (out of
  fold for scorable rows, the final band for unscorable ones), each with a Clopper-Pearson upper
  bound, and model spend per million (pipeline plus judge spend) with the seeded bootstrap bound.
  As built (PR #67's review fixes merged in): a band's reviews (below `low`, or flagged by the
  judge) go to a person, so the projection is `human_review: true`, `reviews_per_million` is the
  flagged reviews, and its archives (on the score, plus the judge's passes) add QA spot checks at
  `policy.desk.sample.rate`, giving human reviews per million with the flagged reviews' bound.
  Judge calls are not reviews. Each point counts its own rows, so with two or more fitted points
  the file carries `projection_overlap` and the report says the points' figures are not added up.
  The split cross-check and the body hash cover band rows and band points as they do cutoffs.
- The sweep reruns the band fit for each provisional cost; `ceiling_breaches` names each band
  whose out-of-fold review rate is above `policy.review_ceiling_share`. The ceiling does not
  constrain a band in this version (it is 1.0 today); see the open questions.
- The report gets a band table per class and subclass, the judge quality table, the
  projections with judge calls per million, and the review load of the subclasses with no band
  (each with its reviews and share of all reviews, largest first). As built (PR #68 review): a
  listed subclass's reviews are its out-of-fold reviews plus its unscorable documents, and the
  total counts every review at the decision point, unscorable ones included, as the projections
  do.
- The fitted YAML stays canonical: the same inputs give the same bytes. An archive-only fit
  differs from one made before the band only in its schema line (`v2`, section 5), its code
  and registry hashes and, since PR #67's `body_sha256`, its body hash (checked against #67's head
  `dd01d5f` on the testkit's synthetic rows): the band's registry entries are read, and listed, only when a band
  decision point has rows, and the rows hash leaves out absent judge keys.

## 5. Registry changes

- `fitted.route.judge_band`: `per: subclass`, `fit: cost_min_band` (the loader accepts these two
  values beside `class` and `cost_min`; the fit refuses any other pairing).
- `policy.judge_max_miss_rate_upper`: 0.10, the owner's choice (2026-12-04).
- `policy.judge_band_class_pool`: 1, the owner's choice (2026-12-04).
- No new cost: a judge miss costs what its archive costs, and judge spend is measured per row.
- No grid: the search is exact over the distinct scores.
- The registry's schema moves to `mailroom.thresholds/v2` (the owner's choice, 2026-12-04): the
  loader refuses a `v1` file, so a registry written for the one-cutoff fit is never read as one
  that fits bands. The fitted file moves to `mailroom.thresholds_fitted/v2` (as built, PR #68
  review): a band point holds `low` and `high` per class and subclass, not one `cutoff` per
  class, so a reader of `v1` must not take it for one.

## Testing

Synthetic rows only, no model call, never a held-out row. Each behaviour named, each shown red
under one deliberate mutation: the band minimises cost against a brute-force search
(property); `low <= high`; ties to more review; out-of-fold rates (a planted row); the fallback
never pools across classes; the quality bar collapses the band (an unreliable or unproven
judge); refusals of missing judge keys;
byte determinism; the archive cutoff's fitted output is unchanged.

## Owner decisions (2026-12-04)

- A small subclass takes the band fitted on its own class's rows, never another class's
  (`policy.judge_band_class_pool` 1).
- The judge's quality bar stays at 0.10, proven per subclass (`policy.judge_max_miss_rate_upper`).
  No evidence means no judge step: a judge with no out-of-fold pass, or too few to bring the
  miss-rate bound under the bar, loses its step (`judge_unproven`), as one that misses too often
  does (`judge_unreliable`). At the 0.10 bar and 95% confidence that takes at least 29 clean
  out-of-fold passes in the fitting rows.
- A pooled subclass: the class pool proves the bar, and a pooled subclass loses the judge step
  when its own out-of-fold record misses more than the bar (its own misses per own pass above
  0.10; no own pass does not contradict the pool). It then takes the pool's judge-free band,
  `judge_unreliable` (PR #68 review).
- A subclass whose score has no signal goes to human review, not to the judge. Those reviews
  must not saturate the queue and are to be kept as few as possible, so the report lists every
  subclass with no band (`no_signal`, `too_few`, `review_all`) with its reviews and its share of
  all reviews at the decision point, largest first: the list says which subclass's score or labels
  to fix first. As built (PR #68 review), the list holds every subclass whose final band has
  neither cutoff, whatever its basis, so a fitted band that reviews everything is listed too.
- The review ceiling is reported for bands and does not constrain them.

## Calls made without the owner (correct if wrong)

- A judge miss costs the archive costs; no separate cost entry.
- The miss rate is per judge pass (like the wrong rate per archive); the false-alarm rate is per
  judged safe document.
