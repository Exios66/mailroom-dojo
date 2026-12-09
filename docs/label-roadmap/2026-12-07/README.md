# Phrase grounding cut-off for the Dojo audit, 2026-12-07

The one-off fit behind `audit.phrase_cutoff` in `config/clients/mailroom-dataset/scoring.yaml`
(owner ruling 2026-12-07: an entity name is grounded only when the document holds it as a phrase,
not when 70% of its words appear anywhere). The scripts here build grounding pairs from the
labels this repository already pins, score them with the Dojo's own `phrase_support` and with the
old token rule, and fit the cut-off. **No file here holds a label value or document text**: the
pairs the scripts write (which carry values) go outside the repository; `phrase_calibration.json`
holds counts and rates only.

## Pinned inputs

| Input | Pin |
|:--|:--|
| Document text | Hub dataset `Lucius-Morningstar/mailroom-dataset`, revision `ccd040f6a1b6b414bdefd161cdc622b68f6dacf8`, the `default` parquet. Its rows carry no document id: each row is joined to `labels/hub-ccd040f6/documents.jsonl` by the sha256 of its text, which is also the integrity check (3,302 rows, 0 unmatched). |
| Ground truth | `labels/hub-ccd040f6/documents.jsonl` (the Hub's published values) |
| Silver | `labels/near-gold-2026-11-30-r4/` (pool and dev only) |
| Splits | `config/clients/mailroom-dataset/splits/runbook-v2/assignments.jsonl` |
| Name fields | `schema_map.json`: the 22 effective schema fields per class with their types; the 10 typed `name` or `entity_list:name` are paired |
| Code | this repository at commit `dcff062f` (`phrase_support` in `packages/dojo/src/mailroom_dojo/normalization/text.py`). The later 256-character bound (`PHRASE_MAX_CHARS`, PR #113's review fixes) makes a longer value exact-only; the fit was not re-run after it (it needs the Hub download), and an entity name that long is not expected |

## Splits and tiers read

- **calibration**: ground truth only. `build_pairs.py` refuses `--sets calibration` unless
  `--tiers ground_truth`, and then never opens the silver snapshot; `calibrate_phrase.py` refuses a
  calibration row of another tier. The cut-off is fitted here.
- **pool and dev**: ground truth and silver, for the report only.
- **held-out and retired held-out**: never read. `pairs.check_sets` raises on either,
  `calibrate_phrase.py` and `build_swaps.py` refuse a held-out row, and
  `tests/test_grounding_fit_refuses_heldout.py` checks the refusals. That test imports and runs
  these dated scripts because `.claude/rules/label-work.md` requires every sampling or fit script to
  carry a test that a held-out document is refused, and these scripts are not in a package.

## Commands (from the repository root, `.venv` from `make install`; no model, no network beyond the download)

```bash
hf download Lucius-Morningstar/mailroom-dataset --repo-type dataset \
  --revision ccd040f6a1b6b414bdefd161cdc622b68f6dacf8 --include "parquet/default/*" --local-dir <hub>
D=docs/label-roadmap/2026-12-07; R=ccd040f6a1b6b414bdefd161cdc622b68f6dacf8; P=<hub>/parquet/default
.venv/bin/python -I $D/build_pairs.py --repo . --parquet-dir $P --revision $R --sets pool,dev --out <work>/pairs.jsonl
.venv/bin/python -I $D/build_pairs.py --repo . --parquet-dir $P --revision $R --sets calibration \
  --tiers ground_truth --out <work>/pairs_cal.jsonl
.venv/bin/python -I $D/build_swaps.py <work>/pairs.jsonl <work>/swaps.jsonl
.venv/bin/python -I $D/build_swaps.py <work>/pairs_cal.jsonl <work>/swaps_cal.jsonl
.venv/bin/python -I $D/calibrate_phrase.py --parquet-dir $P --hub-index labels/hub-ccd040f6/documents.jsonl \
  --pairs <work>/pairs_cal.jsonl <work>/swaps_cal.jsonl <work>/pairs.jsonl <work>/swaps.jsonl \
  --out $D/phrase_calibration.json
```

`<work>` is any folder outside the repository: the pair files carry label values.

## The pairs

Positives are populated values on the name fields: Hub ground truth, and silver near-gold values
with an evidence span. Three kinds of negatives are built from each positive, each checked so its
normalized value is not a phrase of the document (except role swaps, which are):

- **near miss**: the true value with one word swapped for a word of another document's value;
- **cross document**: the same field's value from another document of the class;
- **role swap** (`build_swaps.py`): another name field's value from the same document, such as the
  insured party given as the insurer.

## Result

The cut-off is the lowest `phrase_support` value whose precision on calibration ground truth
(role swaps left out) reaches 98%: **0.9398**, set as 0.94 in the profile; the rows below are
measured at 0.9398, as `phrase_calibration.json` records them. Per set, tier and field, recall and
the share of each negative kind accepted, from that file:

| Set and tier | Rule | Pairs | True | Kept | Near miss accepted | Cross doc accepted | Role swap accepted |
|:--|:--|--:|--:|--:|--:|--:|--:|
| calibration, ground truth (fit) | 70% tokens | 3,337 | 880 | 96.8% | 17.3% | 0.8% | 100% |
| calibration, ground truth (fit) | phrase >= 0.9398 | 3,337 | 880 | 95.7% | 1.8% | 0.0% | 100% |
| dev, ground truth | 70% tokens | 2,347 | 604 | 93.4% | 19.1% | 0.7% | 100% |
| dev, ground truth | phrase >= 0.9398 | 2,347 | 604 | 90.6% | 1.2% | 0.0% | 100% |
| dev, silver | 70% tokens | 5,143 | 1,482 | 87.7% | 15.7% | 3.0% | 81.6% |
| dev, silver | phrase >= 0.9398 | 5,143 | 1,482 | 85.2% | 0.3% | 0.0% | 76.7% |

Read with care:

- The pair counts include role swaps; "True" counts positives.
- Ground truth covers 3 of the 7 phrase fields: `phrase_calibration.json` has ground-truth groups
  only for `corporate_record.entity_name`, `insurance_claim.insured_party` and
  `insurance_claim.insurer`, so the fitted cut-off rests on those three. `parties`, `signatories`,
  `sender` and `recipient` have silver groups only (dev, and pool for `sender` and `recipient`).
- The recall drop on ground truth is `corporate_record.entity_name` (dev: 61.0% kept against
  74.7%), whose Hub values are often not written verbatim in the text; the token rule's extra
  recall there comes with 24.8% of near misses accepted.
- Silver recall below 100% is `correspondence.sender` and `recipient`: at `ccd040f6` the email
  headers are not in the document text, so those labels name people the text does not hold. The
  Hub's header re-pin (`bac8d66d`) restores them. Every other silver name field keeps 100%.
- Role swaps are a real name from the same document, so any document-level rule accepts them. Only
  a check against the value's own cited span catches them; the Dojo's predictions carry no spans
  yet, so that half of the ruling is a follow-up.
- Precision depends on the 1:2 mix of synthetic negatives; the accepted shares do not.
