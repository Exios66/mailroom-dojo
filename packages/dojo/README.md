# mailroom-dojo

The `mailroom_dojo` package: the pure scoring layers of the Mailroom Dojo, driven by a
per-client **scoring profile**. It decides what "correct" means for one extracted field,
one label or one document class. It holds no global state, reads no environment
variable or clock, and opens no network connection. It imports `mailroom_common` (the
threshold registry, strict YAML and JSON Lines, hashing) and `mailroom_record` (read only, by
`runs/record_reader.py` alone), may import `mailroom_labels` (the label interface is structural,
so no import is needed today), and imports nothing from any engine or from `llm_dojo_scoring`.

```bash
.venv/bin/pip install -e packages/common -e packages/record -e "packages/dojo[dev]"
.venv/bin/python -m pytest packages/dojo/tests -q -n 4
```

## Layers

| Module | What it does |
|:---|:---|
| `profile/` | `load_scoring_profile(path)` reads, validates and freezes a scoring profile: classes, field types, label vocabularies, row variants, thresholds. A malformed profile raises `ProfileError` naming the YAML path. A profile is immutable, hashable and identified by `content_hash`. |
| `profile/label_folding.py` | `LabelVocabulary`: a closed set of label tokens and how written labels fold onto them (`exact`, `aliases`, `inventory`, `catalog`, `allowed_set`). |
| `values/` | `is_empty_value`, `parse_json_container`: what counts as absent. |
| `normalization/` | text (`normalize_text`, token similarities, Jaro-Winkler), money (`parse_money`) and dates (`parse_date_parts`, with a fixed two-digit-year pivot, never the clock). |
| `field_scoring/scalar_scorers.py` | one scorer per scalar type: `id`, `date`, `money`, `name`, `label`, `free_text`, `containment`. Each is `(predicted, expected, rescue=None) -> float` in `[0, 1]`. |
| `field_scoring/scorer_registry.py` | `FieldScorerRegistry`: type name → scorer, built-ins plus the plug-ins a profile declares; `resolve("entity_list:name")`. |
| `field_scoring/plugins/` | plug-in scorers bundled with the Dojo: `cms_doc_ref` for CMS supporting-document identifiers; `ratio` for an exchange ratio (equal at the label's decimal places, rounded half-even, or exactly for a fraction label; so a whole-number label such as `1` accepts any prediction within half a unit, `1.4` scores 1 and `1.5` scores 0; a label that is not one ratio, such as a collar, raises `UnscorableExpected` and the field is listed in `unscorable_label_fields`, with or without a prediction; a profile may not type a list of ratios); `matching_right_period_ordinal` for the matching-right period (credit by step distance on the business-day scale, `continuous` and `no_matching_right` exact, the design's `none` renamed by owner ruling 2026-12-08 because `none` is a null word and its label would be skipped as empty; its credits are registered in `config/thresholds.yaml`). |
| `field_scoring/similarity_backend.py` | optional embedding rescue: an injected `SimilarityBackend`, with every backend failure kept as a reported `SimilarityFallback`. Off unless a caller passes a backend. |
| `field_scoring/sentence_transformer_backend.py` | an optional local `sentence-transformers` backend (extra `embeddings`, local files only). |
| `field_scoring/entity_lists.py` | `score_entity_list`: pairs items by the Hungarian algorithm (scipy), thresholded by `thresholds.list_match_threshold`, then precision, recall and F1. The greedy matcher runs only when asked (`matcher="greedy"`) or allowed as the fallback for a missing scipy (`fallback_matcher="greedy"`); `EntityListScore.matcher` and `.matcher_fallback` say which ran and why. |
| `field_scoring/audits.py` | the factuality audit: `audit_list_field`, `audit_scalar_field` (a predicted value is true when it matches the label or is grounded in the document text: a field named in the profile's `audit.phrase_fields` by `phrase_support` reaching `audit.phrase_cutoff`, every other field by `audit.token_coverage` of its tokens; a date is grounded by a full date in the text written numerically, as month-day-year or as a day-of-month phrase, so an ISO `2014-08-18` or a bare `August 2014` in the text grounds nothing: see `docs/score-changelog.md`), `verify_list_items`, `field_audit_support`. |
| `field_scoring/category_presence.py` | `score_category_presence`: the share of labelled clause categories a predicted span covers, with reasoning-trace routing and an optional `PresenceSimilarity` whose backend failures are reported. |
| `field_scoring/row_variants.py` | the rules of a profile's row variants (documented-absent fields, type overrides, an unstated marker, a marker read from a fallback field). |
| `field_scoring/trace_capture.py` | `capture_trace`: model-emitted `confidence` and `reasoning`, captured for the run log under the profile's `TraceCaptureOptions`, never scored. |
| `field_scoring/extraction.py` | `score_extraction(profile, class_key, predicted, expected, ...)` → `ExtractionScoreResult` (field scores, overall score, judge-review fields, list scores, audits, trace). A plug-in scorer that returns anything but a finite number in `[0, 1]` raises `ScorerResultError`. |
| `field_scoring/applicability.py` | the effective extraction schema a document is scored on (gold gate design, section 1), read through the structural `ScoringSchema` Protocol (the labels package's `EffectiveSchema` fits it; no import). `check_scoring_schema` refuses another class, an undeclared field, a type that differs from the profile (`SchemaMismatchError`) and a placeholder selection (`PlaceholderSchemaError`). With `score_extraction(schema=..., subclass=...)` a field outside it is not requested: listed in `not_requested_fields`, never scored or audited. The schema must be the one resolved for the document's labelled class and subclass (a schema for another subclass, an empty one or one naming a field twice is refused), so a misrouted document scores zeros. |
| `classification/` | `ClassLabelSet.from_profile(profile)` and the classification metrics: `normalize_label`, `exact_match`, `accuracy`, `fbeta`, `per_class_stats`, `macro_accuracy`, `macro_prf`, `confusion_matrix`, `top_confusions`, `binary_metrics`, `class_distribution`. The class set, its match order and retired classes come from the profile. |
| `measures/` | `Measure(value, n, cost_basis, label_status, method, ci=None, reason=None, subject=Subject(), provenance=None, label_tiers=frozenset())`: an immutable number that carries its sample size, cost basis (closed vocabulary), label status, label tiers (`gold`, `ground_truth`, `silver`; `label_tier` reads them as one tier, `mixed` or `none`; `label_slice` reads them as the slice `trusted` (gold, ground truth or both) or `silver`, else `none` or `pooled`; a headline, default view or archive gate shows the trusted slice only, else `SilverInHeadlineError`), subject (agent, class, field) and provenance (the old provenance keys), validated when built, plus `comparability_problems` / `assert_comparable` (same method, subject, cost basis, label status and provenance; `vary` for the compared axis) and `combined_label_status`. `load_metric_table()` reads the metric table (`measures/metrics.yaml`, package data) into a `MetricTable` identified by `content_hash`; `MetricTable.check(measure)` applies the per-metric rules (unit range, whole counts, interval in range and around the value, labels required, cost basis, a subject agent the row targets, and label tiers: stated when the measure needs labels, else `LabelTiersUnstatedError`; never silver pooled with gold or ground truth, else `PooledLabelTiersError`; inside the row's `tiers`, else `LabelTierOutsideRowError`); `MetricTable.check_for_view(measure)` adds the trusted-only rule of headlines, default views and the archive gate (`SilverInHeadlineError`), `MetricTable.reads_trusted_only(id)` says which rows have it, and `MetricTable.view_measures(measures)` picks what those views may show; `MetricTable.default_view(agent)` gives the agent's one default number. |
| `statistics/` | `bootstrap_ci`, `delta_significance` (unpaired), `wilson_ci`, `wilson_bounds`; calibration and risk: `clopper_pearson_upper`, `clopper_pearson_interval` (exact two-sided, new for D5), `required_samples`, `cutoff_at_target`, `cross_fit_cutoffs`, `cutoff_for_precision`, `expected_calibration_error`, `brier_score`, `reliability_bins`, `auroc` (ranking power), `spearman`, and `calibration_by_group` (per agent and class). Paired run comparison, over `{document id: value}` mappings paired by id (unpaired documents refused unless `allow_unpaired=True`): `paired_bootstrap_delta` (per-document score differences) and `outcome_flip_test` (exact McNemar). Seeds are arguments; results are frozen dataclasses whose `to_dict()` is the old Dojo's dictionary. |
| `statistics/cost.py` | the threshold method's fit: `FitRow`, `Costs`, `doc_cost`, `cutoff_at_min_cost` (lowest mean cost in review units, ties to the higher cutoff, exact fractions), `cutoff_within_ceiling` (the cheapest cutoff within a review-share ceiling; one always exists, so the cross-fit flags where the ceiling binds and what it cost), `cross_fit_by_class` (per-class cutoffs with out-of-fold counts, rates and Clopper-Pearson bounds; `fitted`, `pooled`, `review_all` or `no_signal`) and `sweep` (one cost changed at a time). |
| `statistics/band.py` | the judge band (judge band design, 2026-12-04): `Band`, `action` (where a band sends a row: archive, judge or review), `band_at_min_cost` (the cheapest `low <= high` pair in one sorted pass, ties to more review), `cross_fit_band` (per class and subclass, out of fold; a small subclass pooled only within its own class; `fitted`, `class_pooled`, `too_few`, `review_all`, `no_signal`, `judge_unreliable` when the judge's out-of-fold miss-rate bound is above the bar, or `judge_unproven` when it never missed but has too few out-of-fold passes, none included, to bring the bound under the bar; each subclass's result is a `BandFit`), `cross_fit_band_with_actions` (the same, plus each row's action, which the fit's projections count), `judge_quality` (each class's `JudgeQuality`: the judge's miss and false-alarm rates) and `sweep_band`. |
| `statistics/signal_check.py` | the check before a cutoff is fitted: `rank_auroc` (exact Mann-Whitney, ties half), `hanley_mcneil_se`, `signal_check` (the one-sided lower bound) and `has_signal`. |
| `statistics/risk_coverage.py` | how well a score routes (field risk routing design, stage 1): `risk_coverage_curve` (`CoveragePoint`s, one per distinct score, ties together), `aurc` (the mean risk over the curve, lower is better, independent of input order) and `optimal_aurc` (a perfect ranking's). The fit records both beside each signal check. |
| `fit.py` | `read_fit_rows`, `read_splits` (the split assignments every row is checked against), `fit`, `write_fitted` and `write_text_atomic` (fsynced temporary file, then a rename), `check` (moved inputs and a hand-edited body): from the registry, a rows file and the split assignments to the fitted document (see "The threshold fit" below). |
| `fit_report.py` | `render_report`: the fitted document as a markdown report (provisional banner, class tables, projections, binding and breached review ceilings, sweep tables); no document id or text. |
| `cli.py` | the `mailroom-dojo` console script: `mailroom-dojo fit` and `fit --check`, and `mailroom-dojo intake-classifier train`, `diagnose` and `disagree`. |
| `intake_classifier/` | an offline second opinion beside the sorter (issue #79), never a prompt input: `train_classifier` (TF-IDF over the start of each document, softmax regression, one temperature fitted on out-of-fold logits, each fold model building its own vocabulary and IDF; every setting comes from `config/intake-classifier.yaml`, read by `inputs.read_settings`, with no defaults in code; `training.class_weight` sets the class weighting of each level, `none` (every row alike, the unweighted fit) or `balanced` (each row weighs `n / (k * n_c)` for its label, the scikit-learn formula, over the rows of that one fit, so each out-of-fold fit weighs by its own training rows), applied to the gradient only: the temperature and every metric stay unweighted; the committed config balances `subclass` and leaves `class` unweighted, and the trainer picks the value for the level of its labels; `IntakeClassifier` with `predict`, `to_dict`, `from_dict`, `content_hash`, its out-of-fold accuracy with a Wilson interval the hash of the split files it was trained under, which the checks require to match, and `training_inputs`, the hashes of the documents, settings and split files it was trained from; its `settings` record the class weighting of its own level only (`{"subclass": "balanced"}` in the file; in memory sorted `(level, value)` pairs, so the settings and the model stay hashable), and a model file without it, with another value or naming another level is refused; the model file's schema is `mailroom-dojo/intake-classifier/v2`, which added that record, so a v1 file is refused by its schema; a model whose labels mix class and `class/subclass` levels is refused, in training too), `diagnose` (accuracy with its Wilson interval, top-k, ECE and top-label Brier, each raw and calibrated, confusions, per-group and per-label scores, labels never trained, with the seen-label support and interval), `disagreement_report` (the classifier's class against a sorter's, paired by document id; the classifier's class is the class holding most of its probability, so a subclass model's sibling subclasses are summed, and its floor is then a ranking threshold, not a calibrated class-level probability; flags at a confidence floor, by default the config's `check.min_confidence`, registered as `policy.intake_cross_check.min_confidence`, and, with labels, errors caught, false alarms and silent misses) and `inputs` (documents and sorter-answer files; training reads `pool` and `calibration`, the checks `dev` only; a documents or sorter file naming a held-out or retired document is refused, whatever `--splits` file is given: the ids the committed runbook-v2 assignments mark `heldout` or retire are refused too, and a run that cannot read those committed files is refused; so is a class name holding `/` (a sorter answer too, never cut to its class), and an id, class or subclass that is not its shape (the shapes admit a subclass value of up to 64 letters, digits, spaces, `_` and `-`, which appears in reports as written: the published Hub values are such values, so check a report before sharing it); each input file is read once and its SHA-256 recorded in the report's `inputs` (`docs`, `settings`, `model_file` for the model file's bytes, `sorter`, `splits` for `--splits` and the retired lists beside it, and `committed_splits` for the committed assignments and their retired lists; a model's `training_inputs` keep only `docs`, `settings` and `splits`; the report's top-level `model` is the model's `content_hash`, the SHA-256 of its canonical JSON), and what the command parses comes from those bytes, copied to a private temporary folder (`diagnose` hashes `--settings` without parsing it); before writing, it hashes the files again and refuses the run if a recorded hash changed, so a change undone before that final comparison is not seen (and cannot have changed what was parsed); `--out` is refused over an input and where a later run would read it as a retired list (a name matching the retired-list pattern beside either assignments file, judged by the name it gives, links included, or the file an existing retired list there resolves to; checked before the inputs are read and again just before the write); the model and reports are written `0600`, a rewrite too). Every `diagnose` and `disagree` report names its label tier, `"labels_tier": "ground_truth"` (the documents file holds published Hub values, ADR-0011). No model call; the model file holds training vocabulary, so it stays out of git. |
| `runs/` | `score_run(run, labels, profile, schemas, table, *, pins, contract=None, vocabularies=None, contract_policy="exclude", unverified="refuse", check_evidence=False, selectors=LEGACY_SELECTORS)` scores one sealed run from the record into a frozen `Scorecard` (issue #48). `open_sealed_run(log, blobs, run_id)` (`record_reader.py`, the only Dojo module that imports `mailroom_record`) runs `verify_run` and refuses an unsealed, pruned or damaged run, then exposes the events up to the last seal only, re-checking from the bytes it reads the event hashes and links, the header's run id and kind, and the verified seal's own hash (a seal replaced after verification by one whose hash is recomputed is not detected: that needs `verify_run` to return the seal it verified). The stage-contract gate (`contracts_gate.py`) leaves documents that fail an integrity error rule out of every row and scores those that fail an output error rule 0 (`exclude`), or refuses the run (`refuse`); with no contract the scorecard says contracts not checked. A failed run-scope error rule (#96, for example an empty run under `legacy` v2) refuses the run under either policy. `outcomes.py` reads each document's final extraction and predicted class through `OutcomeSelectors` (`LEGACY_SELECTORS`: the record importer's shape). Each document is scored on the effective schema of its labelled class with label tiers, and rows (`ScoreRow`) are keyed by slice (trusted: gold and ground truth; silver), never pooled: `extraction_overall_score` (run and per class) and `per_field_scores`; `accuracy` (with its 95% Wilson interval) and `f1_macro` are missing until class labels carry a tier (`score.CLASS_LABEL_TIER`). `DocumentCounts` puts every document in one bucket and refuses buckets that do not sum to the run; `ScorecardProvenance` names the run and seal hashes, the snapshot, schemas, profile, metric table, contract and outcome selectors; `Scorecard.headline(table)` shows the trusted slice only; `inputs_hash` and `scorecard_hash` are canonical JSON hashes. Refusals are named in `errors.py` (`ScoreRunRefused` and its `code`). |
| `outcome/` | document outcomes and the archive gate's numbers (D6, issue #50): `grade_run(run, card, bars, table, *, selectors=LEGACY_SELECTORS, routes=LEGACY_ROUTES)` grades every scored document of a `Scorecard` as correct, review, unscorable, wrong or crash, with a cause code (`mechanism:`, `review:`, `labels:`, `classification:`, `format:` or `capability:`) and a utility, once per label slice (trusted, silver; never pooled); a class mismatch on an archive is wrong (`classification:wrong_class`, owner ruling 2026-12-07): while class labels carry no tier (read at call time from `score.CLASS_LABEL_TIER`, recorded in the report) it is wrong on both slices, states only its field tiers and is flagged `class_tier_unpublished` (counted per slice by `wrong_class_unpublished_tier`); once the tier is published it is wrong on that tier's slice and unscorable (`classification:tier_off_slice`) on the other; and returns an `OutcomeReport` (counts and causes per slice, rows for the run and per labelled class: label-free `review_rate` over every run document; per slice `correct_archive_rate` (over graded documents, `n` counting every graded document of the slice whatever its labels there) and `wrong_archive_rate` (over scorable archives) with exact Clopper-Pearson intervals, `wrong_archive_upper95` (Wilson, as the metric table defines it) and `document_utility`; `headline(table)` never shows silver; `report_hash`). Each `OutcomeRow` states its class-label basis, `class_label` (`unread`, `unpublished` or the class label's tier; every per-class row reads it) and `wrong_class_unpublished_tier`, and a row counting a class mismatch on an unpublished tier has label status `mixed`. `OutcomeBars.from_registry` reads the quality bar, the scorable-field minimum and each outcome's utility from `config/thresholds.yaml` (`measures.outcome.*`), never from code; `RouteSelectors` (`LEGACY_ROUTES`: the importer's `stage` and `review_causes`) say where the route sits in the record and which review cause tokens a report may carry (the dictionaries package's `review_causes` keys); any other cause string is read as `unlisted`. The archive gate's pass rule waits for the owner's targets. |
| `run_layer/` | `score_run_layer(run, table, prices, *, doc_classes=None, call_selectors=DEFAULT_CALL_SELECTORS, outcome_selectors=LEGACY_SELECTORS)` (issue #49, D5, first chunk): beside `score_run`, the run layer of one sealed run for every launch path. `read_calls` (`calls.py`) is the one reader of `model_call` events, field for field from the record (agent, model, prompt id and the header's prompt hash, tokens in, out and cached, latency, price basis), and puts each call in a completion class (`completed`, `length_finish`, `context_overflow`, `other_error`) from its `cause` token through `CallSelectors` (data, so another backend's tokens are a selector value; by default a normal or tool-call finish, `stop`, `end_turn`, `stop_sequence`, `eos`, `tool_calls`, `tool_use` or `function_call`, is `completed`, and `content_filter`, `refusal`, `error` and any unknown token are `other_error`; a selector token that does not encode as UTF-8 is refused). A frozen `RunLayerCard` holds `Measure` rows per run and per (agent, model): `llm_call_count`, `prompt_tokens`, `completion_tokens`, `total_tokens`, `e2e_latency_seconds`, `e2e_p50`, `e2e_p95`, `tokens_per_second`, `error_rate` and `estimated_cost_usd` (cost basis `token_price_estimate`); `success_rate` and `cost_per_document` for the run only (`success_rate` and every `error_rate` row carry a two-sided 95% exact Clopper-Pearson interval, rounded outward); and `cost_per_document` per class when the caller passes `doc_classes` (the class scope holds nothing else). Each row is checked by `MetricTable.check`, with the backend label as a column; completion counts for the run and each (agent, model) pair; and a provenance with the run and seal hashes, the metric table, the price sheet's version and hash, the selectors and the class map's hash (`card_hash`, independent of the hash seed). A field a backend did not report makes the figure missing with one reason token (`not_reported_by_backend`, `no_price_for_model`, `cached_above_input`, `price_out_of_range`, `zero_latency`, by the fixed order `MISSING_REASON_PRIORITY`), never zero or a partial sum, and a sum, mean or rate too large for a float is missing (`price_out_of_range` for cost, `value_out_of_range` otherwise), never inf; a blank agent or model is read as none named, and a blank class in `doc_classes`, or a doc id or class that does not encode as UTF-8, is refused. `load_price_sheet` (`prices.py`) reads `config/prices/token-prices.v<N>.yaml` (tiers by prompt size, cached-input rates, USD only; v2 adds each price's source and check date, each model's endpoint (`chat` or `decisions`), billing (`input_only`: a Decisions API call is priced on its input tokens alone), dated snapshot slug and limits, and a cache-write rate kept but not applied). `scripts/build_price_sheet.py` writes the next price sheet from OpenRouter's saved chat and Decisions catalogs (no network; `--all` prices every catalog model with a token price and lists the rest under `skipped` with a reason from `SKIP_REASONS`) and `--check` reports drift, models added and removed and, with `--roster`, each evaluated model whose status no longer holds (exit 1). `load_evaluated_models` (`evaluated_models.py`) reads the roster `config/prices/evaluated-models.yaml`; `EvaluatedModels.uncovered(sheet)` names each model a sheet does not cover as the roster says. `load_backend_profiles` (`backends.py`, `config/backends/`: one profile per launch path; `default.yaml` names `openrouter`, the launcher's default; `load_backend_profiles` reads and checks it and returns it as `BackendProfiles.default`, but the Dojo never scores by it: a run is scored by the backend label its header records) reads each launch path's provider, models and deployment defaults: `BackendProfile.endpoints` and `role_models` (each role's model and endpoint); `BackendProfile.api_models` is None for a backend with no closed model list (OpenRouter: any priced model; Compose: any model the run spec names), and an empty list is refused; `sandbox_considered` is informational. No run-layer row reads a profile yet. |
| `labels_interface/` | structural Protocols (`LabelSource`, `ExpectedDocument`, `PresenceExpectation`) meant to match the labels package's shapes (tested with stand-ins; not yet checked against `mailroom_labels`, where `doc_class` and `content_sha256` may be None), `expected_values(...)` (keeps scorable fields only, with each field's status and tier; refuses or flags unverified documents), and `hub_rows.py`, a reference adapter for Hub rows that is meant to move to `mailroom_labels`. |
| `gold_gate/` | gold gate rounds, step G6 (cells, audit sample, blind packet): `cells.py` builds the round's cell list (`build_cells`, `build_cell_list` with its counts: `dev` only, a held-out or retired document refused, ids checked as tokens, a candidate named by `candidate_hash` and never by its value, already-gold cells left out), `sampler.py` draws the seeded, stratified audit (`draw_audit`, policy from `policy.gold_gate.*` in the threshold registry, `audit_manifest`), `packet.py` writes the blind review packet (`build_packet`, `write_packet`: no source, tier, rank, verdict or queue, person columns empty, written atomically). The round outcome, signing and the import of filled packets are later steps. |

## The scoring profile

`config/clients/mailroom-dataset/scoring.yaml` is the profile for the mailroom dataset.
It reproduces the old Dojo (llm-dojo-scoring 0.30.1, commit `23f8234c`) exactly: eight
classes in the old registry order (three retired), their field types, the intent,
subclass and label vocabularies, the CMS DE-SynPUF row variant and every default
threshold.

A profile states each key once per mapping. YAML merge keys (`<<`) may supply keys, but
a local key that repeats a merged one is refused as a duplicate, never read as an
override.

## Adding a document type or a client

Nothing in Python changes for a new document type built from existing field types:

1. Add a class under `classes:` in the client's `scoring.yaml` (or a new
   `config/clients/<client>/scoring.yaml` with `profile_format: 1`, `client`, `version`).
2. List its fields with a type: `id`, `date`, `money`, `name`, `label`, `free_text`,
   `containment`, `entity_list` or `entity_list:<scalar type>`. A `label` field needs a
   `vocabulary` (`tokens`, a `fold` method and, for `aliases`/`inventory`/`catalog`, an
   alias table).
3. Optional: `compare: containment` for location-like text, `coverage: recall` for lists
   whose label may be partial, `subclasses` with a `catalog` or `allowed_set` fold, and
   `variants` for rows with a different shape inside one class.
4. Load it: the loader refuses unknown keys, unregistered types, label fields without a
   vocabulary, duplicate classes and out-of-range thresholds, naming the YAML path.

Classes appended after the existing ones in `classification.match_order` keep every
existing classification, with two exceptions: text that matched no class may now match a
new one, and a whole output equal to a new class's sorter label (ignoring case) is read as
that class even if an existing class's pattern matched it, because exact labels are tried
before patterns. Pick sorter labels no existing class's output takes.

A field type the built-ins do not cover (a VIN, a policy number format) is a **plug-in**:
write a scorer `(predicted, expected, rescue=None) -> float`, declare its name under
`scorer_plugins:` in the profile, and pass it in code with
`FieldScorerRegistry.for_profile(profile, {"vin": score_vin})`. A plug-in cannot replace
a built-in type, and a plug-in passed in code that the profile does not declare is refused.
Before a plug-in field is scored, with or without a prediction, `score_extraction` probes the
plug-in with the `NO_PREDICTION` sentinel against the label: a plug-in that cannot read the label
raises `UnscorableExpected`, and the field is listed in `unscorable_label_fields` instead of
scored. Any other error the probe raises (a plug-in written for text) counts as "label readable",
so the plug-in is then scored as before; the probe's score is discarded.
A field of a closed type (`label`, `matching_right_period_ordinal`; `field_types.CLOSED_TYPES`)
needs a `vocabulary`, no other field may have one, and scoring folds both sides onto it first.

## Embedding rescue

Scoring is string-only by default. To let a semantic backend lift low `name` and
`free_text` scores, set `embedding.enabled: true` in the profile and pass a backend:

```python
rescue = EmbeddingRescue.from_profile(profile, SentenceTransformerBackend("/models/minilm"))
score_name_field("ACME Corp", "Acme Corporation of Delaware", rescue)
rescue.fallbacks  # every time the backend raised, returned NaN, a non-number or a value outside [0, 1]
```

## Scoring an extraction

```python
result = score_extraction(profile, "insurance_claim", predicted, expected, doc_text=document_text)
result.to_dict()                 # field_scores, overall_score, ambiguous_fields, entity_list_scores, entity_list_audit, trace
result.audit_support             # audited fields, mean verified precision and hallucination rate
result.similarity_fallbacks      # every time an embedding backend's answer was not used
result.field_type_fallbacks      # unregistered types scored as name (only with unknown_field_types="score_as_name")
```

To score on the document's effective schema and report tiers (G3), pass the schema of its
true class and subclass and the tiers from its labels:

```python
schema = lineages.effective_schema(values.class_key, values.subclass)  # mailroom_labels
result = score_extraction(profile, values.class_key, predicted, values.fields,
                          schema=schema, subclass=values.subclass,
                          expected_tiers=values.field_tier)
result.not_requested_fields      # labelled fields outside the schema, never scored
result.schema_warnings           # set when the subclass has no lineage and the class core was used
result.label_tiers               # the tiers a Measure built from overall_score rests on
result.overall_by_tier           # {"gold": ..., "ground_truth": ..., "silver": ...}: silver kept apart
```

With `field_types=None` the class's field types come from the profile; an explicit map
is used as given (it also opts retired and accepted-unscored keys back in). An
unregistered type in a caller's map raises `UnknownFieldTypeError`; an expected key with
no type follows the profile's `unmapped_fields` policy. Pass `apply_variants=False` when
the expected values are not ground truth (comparing two model outputs).

## The metric table

`src/mailroom_dojo/measures/metrics.yaml` has one row for every id of the old Dojo's metric
registry (184, in the old order), ten metrics the old golden baseline emits outside it,
and 36 planned rows (`origin: design`) for numbers the master design and the gold gate
design need that no old metric gives (wrong-archive and review rates, utility, silent-wrong
per 1,000, per-slot summaries, cost per classification and per 1,000 documents, throughput,
log health, cost truth, the gaps a future gold-generation step fills, intake's class
accuracy; eight `<old id>_vs_gold` rows that grade the decision agents on gold derived from
labels, a new rule, while the old ids keep the old one, each computed per tier slice; and
nine `labeling_*`
rows for the gold gate round's labeling benchmark, read by `labeling_benchmark`). Each old row keeps the old
description, aggregation, agents, ground truth, inclusion and citation, and its unit
(normalised to one spelling per unit); the nine kept numeric rows whose ground truth the old
registry left unset (or never listed) now state it, and `confidence_calibration_error`, which
the old registry called label-free, needs labels (its correctness is graded against them); tiers are replaced by `headline` (exactly the old
tier-0 ids), a `layer`, a `status` and the `readers` (gate, report or projection) that use
it. A row is `implemented` or `planned` only when a named reader uses it; every other id
stays as a `not_ported` row with its reason, so it can be revived without changing its
meaning. Duplicates point at their canonical row (`alias_of`, `same_as`).

Every row names the label tiers it may be computed on (`tiers`: `gold`, `ground_truth`,
`silver`; ADR-0011, gold gate design section 2,
[ADR-0026](../../docs/adr/0026-label-tier-is-a-key-of-each-result.md)). Each result is keyed
by its metric id and its tier slice: *trusted* (gold, ground truth or both) or *silver*;
there are no separate silver rows. Every kept labelled row takes all three tiers, except the
calibration rows (`confidence_calibration_error`, `reviewer_confidence_ece`: gold and ground
truth, ADR-0011) and the `labeling_*` rows (gold only); a row that needs no labels names none.
`MetricTable.check` refuses, under every kept row whatever its ground truth, a valued
measure whose `label_status` is not `none` and that states no tier (`LabelTiersUnstatedError`),
one that pools silver with gold or ground truth (`PooledLabelTiersError`), and one whose tiers
fall outside its row's (`LabelTierOutsideRowError`; a row that needs no labels takes no tier). A kept headline, a default view's metric and guard, and the
archive gate's rows read the trusted slice only: their rows name gold and ground truth among
their tiers (the loader checks), and `MetricTable.check_for_view` refuses the silver slice
there, valued or missing (`SilverInHeadlineError`), which is exactly what
`MetricTable.view_measures` leaves out; the silver slice is reported beside them under the same id. This
replaces the 2026-11-18 decision that gold comes from every label layer, pooled.

`agent_roster` lists every agent with a status: the 16 `live` agents of llm-mailroom, the
`legacy` auditors and `retired` specialists (rows kept for golden parity, no default view),
and the entries that are not model agents. `default_views` gives every live agent one
default number and a guard, with the label layers its gold comes from (the labels
package's layer kinds `hub`, `interim`, `near_gold`, `review`, `staged` and `transformed`, or `derived_gold`,
computed from them for the decision agents, whose views show `_vs_gold` design rows), or
`null` with a reason; `confirmed` marks
the owner's decisions, the rest are proposals.
`direction` is stated per row (the source of truth), frozen in
`tests/fixtures/measures/metric_directions.json`, and a test lints it against the id's
words. `noise_floor` is unset (D7 measures it). The header of the file documents every
column, reader and rule. `MetricTable.content_hash` is the sha256 of the table's canonical
JSON form, so a run can record which table it was scored against; it is frozen with the
table's `version` (4) in `tests/fixtures/measures/table_identity.json`, so a content change
without a version bump fails a test.

`tests/test_metric_table_parity.py` checks the table against
`tests/fixtures/measures/old_metric_registry.json`, which
`scripts/capture_old_metric_registry.py` captures from an old checkout (commit recorded in
the file); the tests never read an old checkout.

## The threshold fit

`mailroom-dojo fit` fits every cutoff the threshold registry (`config/thresholds.yaml`) names
under `fitted`, from a rows file, and writes `config/thresholds-fitted.yaml` (threshold method
design, section 3; predecessor lessons design, L3). The rows file is JSON Lines, one object per
document and decision point, with exactly the `FitRow` keys: `doc_id`, `doc_class`, `score`,
`archive_wrong`, `missed_key_fields`, `spend_usd`, `scorable`, `label_tier` (`gold`,
`ground_truth` or `silver`), `split` and `decision_point` (a fitted id without `fitted.`).
A row at a judge band decision point (`fit: cost_min_band`, today `route.judge_band`) also needs
`doc_subclass` (a token), `judge_pass` (the judge's verdict) and `judge_spend_usd`; a cutoff row
may leave them out, and an absent one is left out of the rows hash.
Until the outcome layer (D6) produces these rows from sealed records, they come from a file.

```bash
mailroom-dojo fit --rows <rows.jsonl> [--registry config/thresholds.yaml] \
    [--splits config/clients/mailroom-dataset/splits/runbook-v2/assignments.jsonl] \
    [--labels-manifest <manifest>] [--out config/thresholds-fitted.yaml] [--report <report.md>]
mailroom-dojo fit --check --rows <rows.jsonl> [--labels-manifest <manifest>]   # exit 1: a moved input or a hand edit
```

- **What it refuses.** A row labelled silver (fitting reads gold and ground truth only,
  ADR-0011), a row whose `split` is not `calibration` (the fit reads the calibration set only, owner
  ruling Q3; dev is kept for admissions and held-out for release), and a row whose document the split assignments
  (`--splits`, by default the committed runbook-v2 `assignments.jsonl`, with every
  `<set>-retired.ids` beside it) put in another set (dev and held-out included), leave out, or list as
  retired, named by its row number, never its id: no test or held-out row is fitted, and the
  assignments file is read only to refuse them. A row's `label_tier` is trusted as the rows file
  gives it: no label snapshot is checked against yet, and `--labels-manifest` only hashes the
  manifest into the inputs. Also refused: a row with an unknown or missing key (named only when it is a token), a value of the wrong type
  or past the float range, an integer score a float cannot hold exactly (past 2**53), a `doc_class`, `split` or `decision_point` that is not a token
  (`[a-z0-9][a-z0-9_.-]*`), a `doc_id` that is not UTF-8 text, a row nested too deeply to read, a
  document given twice at one decision point, and a decision point the registry does not hold,
  each with its count or row number. A registry value outside its domain (a cost or sweep value
  below 0, `dollars_per_review` not above 0, `folds` below 2, `spend_bootstrap_resamples` below
  1 or above 100000 (a memory guard: one mean is held per draw), `confidence` outside [0.5, 1), the
  ceiling or the AUROC floor outside [0, 1]) is refused naming the entry, and a fit whose numbers
  would not be finite (spend near the float maximum) naming the decision point. Every refusal
  is exit 2 with a message; an input error no check names prints only its kind, never the raw
  input. An `--out` or `--report` that names an input file (`--rows`, `--registry`,
  `--labels-manifest`, `--splits` or a retired list beside it) or the other output is refused
  before anything is written, and a registry whose bytes change while the fit reads it is refused, so the recorded hash is
  always that of the settings used.
  The report is rendered before either file is written, and a rewritten file keeps the
  old one's mode (`0644` when new).
- **Per class.** The signal check first: the AUROC of the score for "safe to archive" (not a
  wrong archive, no missed key field) and its one-sided lower bound (from the larger of the
  Hanley-McNeil error and the no-signal (null) error, at `method.confidence`); a bound not above
  `method.signal_min_auroc_lower`, or no AUROC at all, gives `no_signal` and no cutoff. Then the cheapest cutoff within `policy.review_ceiling_share`,
  cross-fitted over `method.folds` with `method.seed`; below `method.min_documents` a class takes
  the pooled cutoff; a class with nothing safe to archive, or whose cutoff archives none of its
  safe rows, is `review_all` (safe has the signal check's meaning throughout). The basis and the
  signal check use all the class's fitting rows (every class's when pooled); when that check
  fails every row is reviewed in every fold (a cautious direction, so those figures are not
  strictly out of fold); when it passes each fold is also gated on its own training rows, and a
  fold whose training rows fail it reviews its held-out rows.
- **AURC beside the signal check** (field risk routing design, stage 1). Every class and band
  fit also records `aurc` and `aurc_optimal` (the fitted file's schema is
  `mailroom.thresholds_fitted/v3`): the area under the score's risk-coverage curve (the mean,
  over the documents sorted best score first, of the share not safe to archive, a wrong archive
  or a missed key field, among those automated at each cut; tied scores enter together; lower
  is better) and the same for a perfect ranking, on exactly the rows and the "safe to archive"
  outcome the signal check reads. They are report only: no cutoff, basis or gate reads them,
  and the report prints them as an `AURC (optimal)` column beside the AUROC.
- **Per class and subclass, at a judge band point** (`docs/plans/2026-12-04-judge-band-per-class-design.md`).
  Archive at or above `high`, judge from `low` up to `high`, review below `low`, cut to
  minimise exact cost, cross-fitted like the cutoff. A subclass below `method.min_documents`
  takes its own class's pooled band when `policy.judge_band_class_pool` is 1 (never another
  class's), else reviews all (`too_few`); a pooled subclass whose own out-of-fold judge misses
  per pass are above the bar takes the pool's judge-free band (`judge_unreliable`, owner
  decision 2026-12-04). The signal check runs first, on all the fitting rows,
  and gates each fold on its own training rows as for the cutoff; a band whose judge's
  out-of-fold miss rate per pass has no upper bound (no pass) or one above
  `policy.judge_max_miss_rate_upper` loses its judge step (`judge_unreliable` after a miss,
  `judge_unproven` with none). That bar, too, is decided on all the fitting rows (a cautious
  direction: when it fails no fold judges), and when it passes each fold keeps its judge step
  only when its own training rows prove the bar in an inner cross-fit, so a held-out row's
  label never grants its own fold the judge step. Out: the band's rates with the judge's miss and
  false-alarm rates and the missed-field rate per archive (on the score or passed by the judge),
  `judge_quality` per class, and judge calls per million beside the flagged reviews, QA spot
  checks, human reviews and spend (a band's reviews, below `low` or flagged by the judge, go to a
  person, and its archives draw spot checks), and the review load of every subclass whose final band reviews everything (`no_signal`,
  `too_few`, `review_all`, or a band with neither cutoff whatever its basis), largest first.
  The bar is applied only to a band that judges (`low != high`). The band's policy is read, and listed, only when a band point has rows.
- **Out.** Out-of-fold counts and rates with bounds (the wrong rate and the missed-field rate,
  the share of archives that missed a key field, each per archive; the review rate per
  document), the signal check, every binding review ceiling (with the extra wrong archives and
  cost it forced; a pooled class is flagged only when the move changed one of its rows) and every
  breach, and projections per million documents over every row, unscorable ones included,
  labelled as projections from the fitted rows: flagged reviews (no spot checks), QA spot checks
  (archived documents times `policy.desk.sample.rate`), human reviews (flagged plus spot checks)
  and model spend, with upper bounds. At a cutoff point whose documents below the cutoff do not
  go to a person (one not in `HUMAN_REVIEW_POINTS` in `fit.py`, which lists
  `route.archive_cutoff`; `route.judge_band` was one while it was fitted as one cutoff) the first
  counts documents below the cutoff and the spot-check and human-review figures are null; a band
  point always projects human reviews. Each decision point's projections count its own rows, so
  two points' figures are never added up: with two or more fitted points the file carries
  `projection_overlap` (the documents with rows at more than one) and the report says so. Also the
  sweep over every provisional cost, the sha256 of the registry, the rows (order-independent),
  the split files, the fit code and the labels manifest, per fitted id and class the gold and
  ground-truth row counts every number rests on (`rows_by_tier`), and `body_sha256`, the hash of
  the file's own body, so `--check` reports a hand edit (`edited:`, exit 1). The same inputs give
  the same bytes.

The fitted file is written only by the command, never by hand; none is committed until there are
real calibration rows. Tests call `mailroom_dojo.cli.main(argv)` directly.

## Gold gate rounds: cells, the audit sample and the blind packet

`scripts/gate_round.py` prepares a gold gate round (gold gate plan, step G6; design section 3,
"Person review, blind"). It draws from the **`dev` split only** and refuses any other split, and
it refuses every held-out or retired document (`heldout`, `heldout-retired`) at each step: the
committed split list is read only to refuse them. Its module docstring has the full commands. A
refused input exits 2 with a one-line message that names files by name only and points at a
column, key, line or row and its length, never at an input value: every id is checked as a
token before any message names it. A CSV row with more or fewer cells than its header, a CSV
field over the csv module's size limit and a JSON line nested too deeply are refused the same
way. `cells` and `sample` never overwrite: an `--out` (or the sample manifest) that already
exists, an input included, is refused.

**Inputs, and what the population leaves out.** `--queue` (the rc.19 promotion queue) and
`--select` (the core-field review queue) take the formats of
`docs/label-roadmap/2026-12-04/silver_promotion_queue_without_heldout.csv` (on `main` since
#95) and of the file PR #98 adds (not on `main` yet). The queue applies the promotion-candidate
rule that is still pending as tracker #25's ruling 1, so the round's population is a guess until
that ruling and G4 (the staged rc.19 snapshot) land: Hub cells and rc.19 values the queue did not
promote are not in it.

1. `cells` builds the cell list (JSON Lines, ids and hashes only). With `--select` it keeps that
   file's `round_eligible == yes` rows in `review_order`; without it, only rows with
   `selection_status == selected` and `schema_role` `core` or `family_add`. It leaves out the
   cells a person already decided (`<labels-dir>/decisions.jsonl` rows with
   `reviewer.model == human`). With `--select`, a selected key whose document is not on `dev` is
   left out and counted in the digest (`selected but not on dev, left out: N`) and refuses a labels snapshot that the client profile (`--profile`,
   default `config/clients/mailroom-dataset/profile.yaml`) does not pin under
   `legacy_gold_reviews` by snapshot id and manifest hash. `candidate_hash` is for integrity, not
   secrecy: a short value can be guessed.
2. `sample --seed N` draws the audit. **Pass the cells the round's model review accepted**: the
   design draws the audit from the accepted cells. Run on the whole cell list before any model
   review, it is a direct person audit of silver candidates, a departure the owner decides. Per
   class it takes `max(ceil(audit_rate x N), audit_min_per_class)` cells, capped at the class's
   cells (raised to the number of owed strata if that is larger). Strata are (subclass, field)
   pairs; pairs under `audit_stratum_min_cells` pool per field. Every stratum of at least that
   size gets one cell first, then the rest goes by largest remainder; so another stratum can end
   below the floor of its quota, and a small pooled stratum can draw 0. An equal deficit goes to
   the larger stratum, then to the stratum label in sorted order. Within a stratum, cells are
   ranked by the sha256 of the canonical JSON (sorted keys, no spaces, UTF-8) of
   `{"document_id": <id>, "field": <field>, "seed": "<seed as decimal text>"}`, ascending: the
   design's `{doc_id, field, round_seed}` under the workspace's names. It prints the allocation and writes
   `<out stem>.manifest.json` beside the audit file: seed, split (`dev`), policy, registry hash,
   the input and audit cell-list hashes and the allocation (per stratum its `subclass` and `field` apart, since an
   id may hold `/`; `stratum` is only the display label).
3. `packet` writes `packet.csv` (the values, for a person to fill in: `decision` is `keep`,
   `correct` or `unsure`) and `manifest.json` (round, seed, split, counts, allowed decisions and
   hashes), each through a fsynced temporary file, a rename and a folder fsync, the manifest
   last, while an exclusive `.packet.lock` claims the directory (a second writer is refused; a
   lock left by a crash refuses the directory until a person removes it). It refuses an output
   directory inside a git working tree: the packet holds values, so it goes to the project's
   shared files, never into git. **Open `packet.csv` with every column as text**: a value
   starting with `=`, `+`, `-` or `@` would otherwise be read by a spreadsheet as a formula.
   Values are never altered.

## Tests

See `docs/test-strategy-dojo-core.md`. The differential corpus
(`tests/fixtures/differential/scalar_cases.jsonl`) holds 21,549 inputs with the old Dojo's
outputs (540 of them through fake embedding backends); `scripts/capture_old_dojo_scalar_cases.py` regenerates it from an old checkout
and never runs in CI.

The extraction corpus (`tests/fixtures/differential/extraction_cases.jsonl`, 6,594 cases)
holds the old golden run's `score_extraction` calls, tied to the old `scores.json` by
path and hash, the calls the old tests make into the extraction layers, and seeded
generated inputs, many under non-default settings that the replay builds into a profile,
180 of them through fake embedding backends.
`scripts/capture_old_dojo_extraction_cases.py` regenerates it byte for byte.

The statistics corpus (`tests/fixtures/differential/statistics_cases.jsonl`, 2,000 cases)
holds every encodable call the old golden run and eleven old test files made into the old
bootstrap and calibration modules, plus seeded inputs. Four old-test calls with NumPy
arguments are not encodable and are counted in the header's `captured_test_skipped`
instead: `auroc` with a float32 and with an int64 argument, `clopper_pearson_upper` with
an int64 and `required_samples` with an int32. Every valid input gives the old number;
the 195 invalid inputs that now raise are listed with reasons in
`statistics_intended_differences.json` and in `docs/score-changelog.md`.
`scripts/capture_old_dojo_statistics_cases.py` regenerates its case lines byte for byte on
Python 3.12, the version in the corpus header (the header's `supplements` record, from the
`--supplement` run that added 21 generated cases, is not rewritten by a full run). On
Python 3.13 the old code sorts NaN differently, so three `bootstrap_ci` cases with a NaN
score come out otherwise; all three are listed refusals in the new code. The script refuses
an old checkout at another commit or with an edited `analysis/bootstrap.py` or
`analysis/calibration.py` (their SHA-256 is pinned with the commit), or an
`llm_dojo_scoring` imported from outside it; `--supplement` also refuses a corpus whose
header names another seed or old commit.
