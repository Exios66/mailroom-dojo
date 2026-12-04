# mailroom-dojo

The `mailroom_dojo` package: the pure scoring layers of the Mailroom Dojo, driven by a
per-client **scoring profile**. It decides what "correct" means for one extracted field,
one label or one document class. It holds no global state, reads no environment
variable or clock, and opens no network connection. It depends on no other workspace
package today (it may import `mailroom_record` and `mailroom_labels`; the label interface
is structural, so no import is needed) and nothing from any engine or
from `llm_dojo_scoring`.

```bash
.venv/bin/pip install -e "packages/dojo[dev]"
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
| `field_scoring/plugins/` | plug-in scorers bundled with the Dojo (`cms_doc_ref` for CMS supporting-document identifiers). |
| `field_scoring/similarity_backend.py` | optional embedding rescue: an injected `SimilarityBackend`, with every backend failure kept as a reported `SimilarityFallback`. Off unless a caller passes a backend. |
| `field_scoring/sentence_transformer_backend.py` | an optional local `sentence-transformers` backend (extra `embeddings`, local files only). |
| `field_scoring/entity_lists.py` | `score_entity_list`: pairs items by the Hungarian algorithm (scipy), thresholded by `thresholds.list_match_threshold`, then precision, recall and F1. The greedy matcher runs only when asked (`matcher="greedy"`) or allowed as the fallback for a missing scipy (`fallback_matcher="greedy"`); `EntityListScore.matcher` and `.matcher_fallback` say which ran and why. |
| `field_scoring/audits.py` | the factuality audit: `audit_list_field`, `audit_scalar_field` (a predicted value is true when it matches the label or is grounded in the document text; a date is grounded by a full date in the text written numerically, as month-day-year or as a day-of-month phrase, so an ISO `2014-08-18` or a bare `August 2014` in the text grounds nothing: see `docs/score-changelog.md`), `verify_list_items`, `field_audit_support`. |
| `field_scoring/category_presence.py` | `score_category_presence`: the share of labelled clause categories a predicted span covers, with reasoning-trace routing and an optional `PresenceSimilarity` whose backend failures are reported. |
| `field_scoring/row_variants.py` | the rules of a profile's row variants (documented-absent fields, type overrides, an unstated marker, a marker read from a fallback field). |
| `field_scoring/trace_capture.py` | `capture_trace`: model-emitted `confidence` and `reasoning`, captured for the run log under the profile's `TraceCaptureOptions`, never scored. |
| `field_scoring/extraction.py` | `score_extraction(profile, class_key, predicted, expected, ...)` → `ExtractionScoreResult` (field scores, overall score, judge-review fields, list scores, audits, trace). A plug-in scorer that returns anything but a finite number in `[0, 1]` raises `ScorerResultError`. |
| `field_scoring/applicability.py` | the effective extraction schema a document is scored on (gold gate design, section 1), read through the structural `ScoringSchema` Protocol (the labels package's `EffectiveSchema` fits it; no import). `check_scoring_schema` refuses another class, an undeclared field, a type that differs from the profile (`SchemaMismatchError`) and a placeholder selection (`PlaceholderSchemaError`). With `score_extraction(schema=..., subclass=...)` a field outside it is not requested: listed in `not_requested_fields`, never scored or audited. The schema must be the one resolved for the document's labelled class and subclass (a schema for another subclass, an empty one or one naming a field twice is refused), so a misrouted document scores zeros. |
| `classification/` | `ClassLabelSet.from_profile(profile)` and the classification metrics: `normalize_label`, `exact_match`, `accuracy`, `fbeta`, `per_class_stats`, `macro_accuracy`, `macro_prf`, `confusion_matrix`, `top_confusions`, `binary_metrics`, `class_distribution`. The class set, its match order and retired classes come from the profile. |
| `measures/` | `Measure(value, n, cost_basis, label_status, method, ci=None, reason=None, subject=Subject(), provenance=None, label_tiers=frozenset())`: an immutable number that carries its sample size, cost basis (closed vocabulary), label status, label tiers (`gold`, `ground_truth`, `silver`; `label_tier` reads them as one tier, `mixed` or `none`; a labelled headline takes gold and ground truth only, else `SilverInHeadlineError`), subject (agent, class, field) and provenance (the old provenance keys), validated when built, plus `comparability_problems` / `assert_comparable` (same method, subject, cost basis, label status and provenance; `vary` for the compared axis) and `combined_label_status`. `load_metric_table()` reads the metric table (`measures/metrics.yaml`, package data) into a `MetricTable` identified by `content_hash`; `MetricTable.check(measure)` applies the per-metric rules (unit range, whole counts, interval in range and around the value, labels required, cost basis, and a subject agent the row targets); `MetricTable.default_view(agent)` gives the agent's one default number. |
| `statistics/` | `bootstrap_ci`, `delta_significance` (unpaired), `wilson_ci`, `wilson_bounds`; calibration and risk: `clopper_pearson_upper`, `required_samples`, `cutoff_at_target`, `cross_fit_cutoffs`, `cutoff_for_precision`, `expected_calibration_error`, `brier_score`, `reliability_bins`, `auroc` (ranking power), `spearman`, and `calibration_by_group` (per agent and class). Paired run comparison, over `{document id: value}` mappings paired by id (unpaired documents refused unless `allow_unpaired=True`): `paired_bootstrap_delta` (per-document score differences) and `outcome_flip_test` (exact McNemar). Seeds are arguments; results are frozen dataclasses whose `to_dict()` is the old Dojo's dictionary. |
| `labels_interface/` | structural Protocols (`LabelSource`, `ExpectedDocument`, `PresenceExpectation`) meant to match the labels package's shapes (tested with stand-ins; not yet checked against `mailroom_labels`, where `doc_class` and `content_sha256` may be None), `expected_values(...)` (keeps scorable fields only, with each field's status and tier; refuses or flags unverified documents), and `hub_rows.py`, a reference adapter for Hub rows that is meant to move to `mailroom_labels`. |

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
and 27 planned rows (`origin: design`) for numbers the master design needs that no old
metric gives (wrong-archive and review rates, utility, silent-wrong per 1,000, per-slot
summaries, cost per classification and per 1,000 documents, throughput, log health, cost
truth, the gaps a future gold-generation step fills, intake's class accuracy, and eight
`<old id>_vs_gold` rows that grade the decision agents on gold derived from the label layers,
a new rule, while the old ids keep the old one). Each old row keeps the old
description, aggregation, agents, ground truth, inclusion and citation, and its unit
(normalised to one spelling per unit); the nine kept numeric rows whose ground truth the old
registry left unset (or never listed) now state it, and `confidence_calibration_error`, which
the old registry called label-free, needs labels (its correctness is graded against them); tiers are replaced by `headline` (exactly the old
tier-0 ids), a `layer`, a `status` and the `readers` (gate, report or projection) that use
it. A row is `implemented` or `planned` only when a named reader uses it; every other id
stays as a `not_ported` row with its reason, so it can be revived without changing its
meaning. Duplicates point at their canonical row (`alias_of`, `same_as`).

`agent_roster` lists every agent with a status: the 16 `live` agents of llm-mailroom, the
`legacy` auditors and `retired` specialists (rows kept for golden parity, no default view),
and the entries that are not model agents. `default_views` gives every live agent one
default number and a guard, with the label layers its gold comes from (the labels
package's layer kinds `hub`, `interim`, `near_gold`, `review` and `staged`, or `derived_gold`,
computed from them for the decision agents, whose views show `_vs_gold` design rows), or
`null` with a reason; `confirmed` marks
the owner's decisions, the rest are proposals.
`direction` is stated per row (the source of truth), frozen in
`tests/fixtures/measures/metric_directions.json`, and a test lints it against the id's
words. `noise_floor` is unset (D7 measures it). The header of the file documents every
column, reader and rule. `MetricTable.content_hash` is the sha256 of the table's canonical
JSON form, so a run can record which table it was scored against; it is frozen with the
table's `version` (3) in `tests/fixtures/measures/table_identity.json`, so a content change
without a version bump fails a test.

`tests/test_metric_table_parity.py` checks the table against
`tests/fixtures/measures/old_metric_registry.json`, which
`scripts/capture_old_metric_registry.py` captures from an old checkout (commit recorded in
the file); the tests never read an old checkout.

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
