# Score changelog

Every way `mailroom_dojo` scores differently from the old Dojo (llm-dojo-scoring 0.30.1,
commit `23f8234c`), and every old behaviour that looks wrong but was kept on purpose.

## Intended differences (task A)

None of these changes a score on the differential corpus or on any old golden case: no
golden case uses an embedding backend, and the corpus's 540 fake-backend cases answer in
`[0, 1]`, None, NaN or by raising, where the old and new rescue agree.

- **Embedding rescue is injected, never fetched.** The old Dojo built a remote embedding
  matcher itself when none was passed (settings and environment driven). The new Dojo
  never builds one: with no backend, name and free-text scoring is string-only.
- **A backend answer that is not a number in `[0, 1]` is not used.** The old rescue
  returned `max(string_score, float(similarity))`: a backend answering `1.5` produced a
  score of 1.5, the text `"0.9"` and `True` were converted to numbers, NaN silently kept
  the string score, and a list raised `TypeError` out of the scorer. The new rescue keeps
  the string score in every one of these cases and records a `SimilarityFallback`
  (`out_of_range`, `not_a_number` or `backend_raised`) on the `EmbeddingRescue`, logged as
  a warning.
- **The backend receives text.** The old rescue passed the raw values; the new one passes
  `str(predicted)` and `str(expected)`, the same strings its blank check already used.

## Found, not changed (task A)

Old behaviour kept for parity, pinned by tests or by the differential corpus wherever the
old output was deterministic, so changing one is a deliberate, listed score change.

- **`parse_money` reads `"nan"`, `"inf"` and `"1_000"`** as floats (Python's `float()`
  accepts them). A money field whose text is "nan" parses to NaN and never matches.
- **The money tolerance is applied in binary floating point.** `$100.00` against `$100.01`
  is a miss (`100.01 - 100.00 > 0.01`), while `$0.00` against `$0.01` is a match.
- **`frozenset()` is not empty.** `is_empty_value` names list, dict, tuple and set only.
- **Scalar scorers read `None` as the word "None".** `score_name_field(None, "None")` is
  1.0, and a `None` side can be offered to embedding rescue as `"None"`. Callers drop
  empty values before scalar scoring, so this is reached only by direct calls.
- **A label with no ASCII letter or digit never matches, even itself** (`"¹"`, `"日本"`):
  labels compact to `[a-z0-9]`.
- **The catalog subclass fold compares the compacted text with the raw catalog key.** A
  key with an underscore (`license_agreement`) is never matched by that step; such values
  reach their key through the alias or label steps instead.
- **`heuristic_field_type` matches name substrings**: `valid` is typed `id` and
  `candidate` is typed `date`.
- **The allowed-set subclass fold** took the first set member with the same compact form
  in set iteration order, which could differ between runs. The new fold keeps a token
  order, and the loader refuses two tokens with the same compact form, so the order never
  decides.

## Intended differences (task B)

None of these changes a score on the extraction corpus (6,594 cases, 180 through fake embedding backends) or on the 16
`score_extraction` calls of the old golden run.

- **The list matcher is chosen, not fallen back to.** The old `score_entity_list` fell back
  to a greedy matcher on *any* exception while building or solving the similarity matrix,
  so a scorer bug or a NaN similarity silently changed the algorithm. Now the Hungarian
  matcher is the default; the greedy matcher runs only with `matcher="greedy"`, or with
  `fallback_matcher="greedy"` when scipy cannot be imported (reported on
  `EntityListScore.matcher_fallback` and logged). Every other error propagates; a NaN
  element score makes the solver raise `ValueError`.
- **Malformed arguments fail at once.** A truthy `predicted`, `expected` or
  `audit_predicted` that is not a mapping, a `field_types` that is not a mapping, or a
  field type that is not text raises `TypeError` naming the argument. The old code raised
  `AttributeError` or `ValueError` from deep inside, or for some shapes returned a result
  (a list of pairs as `predicted` with no expected fields). A falsy non-mapping
  `audit_predicted` (`[]`) now means "no audit source"; the old code raised. A non-dict
  mapping as `expected` can now mark a row variant (the old check required a `dict`).
- **Unregistered field types are refused.** The old scorers scored any unknown type in a
  caller's map as `name`. Now `UnknownFieldTypeError` is raised unless the caller passes
  `unknown_field_types="score_as_name"`, which keeps the old scores and lists each such
  field in `ExtractionScoreResult.field_type_fallbacks`.
- **No field-type map means the profile's.** `field_types=None` takes the class's types
  from the profile (the old function required a map); a class the profile lacks is then a
  `KeyError`.
- **Unmapped keys follow a policy.** `unmapped_fields: heuristic` (the mailroom profile)
  types a key by its name as before; `skip` and `error` are new.
- **Presence has no built-in default field.** The old scorer assumed `cuad_clauses` for an
  expectation without a `field`; now the caller passes `default_field`, or a `ValueError`
  names the category. The unused `field_types` argument is gone.
- **Presence similarity answers are checked.** The old presence matcher used
  `float(similarity) >= threshold`, so `1.5` or the text `"0.9"` matched and `True` counted
  as 1.0. Now a `PresenceSimilarity` accepts only real numbers in `[0, 1]`; anything else
  (and a backend that raises) does not match and is recorded as a `SimilarityFallback`.
- **Logging.** Warnings go through the standard `logging` module (the old code used
  structlog events `bipartite_matching_failed` and `presence_embedding_similarity_failed`).

## Found, not changed (task B)

- **A list score can depend on item order.** The Hungarian matcher maximises the total
  similarity, not the number of pairs that pass the threshold. When two pairings have the
  same total, the solver picks by input order, and the matched count can differ:
  `["alpha beta", "beta"]` against `["beta alpha beta", "alpha gamma"]` matches 1, the same
  items in the other order match 0 (free text). In the old Dojo 45 of 20,000 random
  two-to-three-item lists over a four-word vocabulary showed this. Lists of all-or-nothing types (`id`, `label`,
  `cms_doc_ref`) are order invariant; a property test checks it.
- **The marker fallback and the predicted-value type override apply to every row of the
  class.** A blank predicted `cms_source_table` is read from `claim_type`, and a table token
  predicted on `claim_type` is scored as an exact label, even on a row not recognised as
  CMS and with `apply_variants=False`.
- **A variant-only field is typed on every class.** An expected `cms_source_table` with no
  type in the caller's map is scored as a `label` whatever the class (the old code named
  the field in `score_extraction` itself).
- **The audit uses the map's types, not the variant's.** On a CMS row,
  `supporting_documents` is scored as CMS identifiers but audited as names, and a scalar
  audit compares with the expected value as stored (a JSON text is not parsed).
- **Class keys are matched three ways.** Accepted-unscored keys (`maud_clauses` on
  `contract`) are found case-insensitively, label folding strips and lowercases the class
  key, while row variants and type overrides need the exact key.
- **Reasoning written as text breaks presence routing.** With routing on, a `reasoning`
  that is a non-empty string or list raises `AttributeError` (it has no `entries`
  mapping).
- **A single pair and a matrix treat NaN differently.** A one-to-one list compares a NaN
  element score with the threshold (false, so unmatched); a larger list now raises.


## Review fix: plug-in scorer results are checked

Not a score change for any built-in scorer (they are not wrapped and stay proved by parity). A plug-in scorer
(for example a VIN or policy-number scorer a client adds) now raises `ScorerResultError` when it returns anything
but a finite number in `[0, 1]`. Before the check, 2.0 flowed into the field scores, NaN into `overall_score`
(and made the solver refuse an entity-list matrix, which the old Dojo answered by silently switching to the
greedy matcher), and None failed with an unhelpful `TypeError`.

## Review fix: an integer too large for a float

`parse_money` on an int such as `10**400` raised `OverflowError` in the old Dojo (a JSON number can be that
large). It now returns signed infinity, like the text `"1e999"`, and a money field holding it scores 0.0 against
anything, as `"inf"` does. No recorded or generated parity case contained such an int, so no fixture changes.

## Review fixes: backend integers, supplied scorers, and two old behaviours kept

- A similarity backend returning an integer too large for a float is now reported as an `out_of_range`
  fallback (the detail is cut to 80 characters) instead of raising `OverflowError`.
- A supplied plug-in scorer replaces the bundled one by presence, not by truthiness.
- **Found, not changed:** `binary_metrics(..., normalize=True)` compares the normalized value with `positive`
  exactly as given, so `positive` must be a class key (its docstring says so; a sorter label or a mixed-case
  name never matches). This is the old Dojo's behaviour. (The row-variant marker token noted here at first
  was changed later; see "Review fixes, round 5".)

## Review fixes, round 3

- `parse_json_container` returns JSON text nested deeper than the interpreter allows unchanged; the old Dojo
  raised `RecursionError` out of extraction scoring on it.
- **Found, not changed:** the `catalog` fold's normalizer maps a mixed-case or punctuated catalog key only through
  the key, the aliases or the label prefix, as the old `normalize_corpus_subclass` did; `fold` and `normalize`
  can therefore differ for such a key. Differential parity covers the old behaviour, so it stays. (Changed
  later for keys the old Dojo could not hold; see "Review fixes, round 5".)

## Review fixes, round 4

- `parse_confidence` reads an integer too large for a float as no confidence; the old Dojo raised
  `OverflowError` out of trace capture.
- **Found, not changed:** `date_phrase_contained` tests the year-month pattern `\d{4}-\d{1,2}` against a key whose
  hyphens were already turned into spaces, so that branch of `explicit_month` never matches (the old Dojo is the
  same). Changing it would score some contained year-month dates differently, which is a scoring change for the
  Dojo owner to make first, not a port.

## Review fixes, round 5

- **A numeric row-variant marker is read as its text.** The marker token was read with `str(value or "")`, so
  an expected JSON number `0` (or `False`) became an empty token and a profile marker `"0"` never matched it.
  It is now `""` only for None and an empty list, dict, tuple or set; a number or boolean keeps its text. The
  old Dojo had one fixed marker field whose values are table names, so it could not express such a marker. No
  score changes for the mailroom profile: its marker values are `carrier`, `inpatient`, `outpatient` and `pde`,
  none of which is the text of a number or a boolean, and both the empty and the new token miss them. The
  fixtures and the intended-differences ledger are unchanged.
- **A catalog normalizer finds a token by its compact form last.** When the key, alias and label steps all
  miss, `normalize` now returns the token whose compact form equals the value's (as `fold` does) instead of the
  unknown token, so a key such as `Co-Op` whose label does not start like it is no longer unknown. The three
  old steps run first and unchanged, so only a value that used to get the unknown token can move. No mailroom
  score moves: every mailroom token already normalizes to itself
  (`test_every_mailroom_vocabulary_is_closed_and_has_fixed_points`), and the normalizer reads a value only
  through its compact form, so any value with a token's compact form already reached that token before the
  new step. The old Dojo's catalogs were fixed lowercase tables and could not hold such a key.
- **Found, not changed** (each checked against the old Dojo at `23f8234c` on the same input, identical output):
  - `cms_document_signature`: when the word NDC appears, the first run of 9 to 11 digits is read as the NDC, even
    a claim number before it (`"claim 1234567890 NDC 00703051002"` is NDC `01234567890`, so it misses
    `"NDC 00703051002"`).
  - Presence routing: a reasoning entry tagged with the category whose evidence and section reference are both
    blank still counts as routed, so the field's own candidates are ignored and the category scores false.
  - Recall-coverage lists: an empty predicted item (`[""]`) is not a role phrase, so it "names a party" and
    role-word expectations (`Seller`) get recall credit.
  - `date_grounded_in_document` finds only full dates in the document (numeric, month-day-year, day-of-month),
    so a prediction "August 2014" is not grounded by a document that says "August 2014", and a year-first ISO
    date in the document ("2014-08-18") grounds nothing (numeric means day or month first).
  - Trace capture: a reasoning value that is a single mapping with only a `span` key is dropped (a bare entry
    needs `field` or `evidence`), and `missing_confidence` `assume_1` or `assume_0` fills the confidence for the
    gate only, so the calibration error stays None. The `TraceCaptureOptions` docstring, which said the policy
    also applied to calibration, now says what the code does; the old Dojo's comment made the same wrong claim.


## Review fixes, round 6

- **A huge backend integer never crashes a fallback.** Not a score change: the fallback reason only. A
  `PresenceSimilarity` backend returning an integer too large for a float (`10**400`) raised `OverflowError` out
  of `covers`; it is now an `out_of_range` fallback, as it already was for embedding rescue. An integer over
  Python's digit limit (`10**5000`) made the fallback detail itself raise `ValueError` in both places; the detail
  now reads `<int too large to show>`. The old Dojo raised on both (`float(similarity)`); in every case the
  string or containment score is kept, so no score moves and no fixture changes.

## One float sum on every Python

- **Intended difference, on Python 3.11 and on 3.14 or later.** Every float mean (field audit
  support, `overall_score`, the entity-list audit mean, macro accuracy and the macro precision,
  recall, F1 and F2, and in `statistics/` the bootstrap and paired means, ECE bin means, the
  Brier score, the AUROC rank sum and Spearman's sums) adds its values with `mailroom_dojo.values.summation.compensated_sum`. On
  3.12 and 3.13 that is the builtin `sum()`, so nothing changes there. On every other version
  it is a port of 3.12's compensated loop: 3.11's own `sum()` is naive, and 3.14's also
  compensates integer addends (`[1e16, 1, 1, 1, 1]` sums to `1.0000000000000004e16` on 3.14
  and `1e16` on 3.12), where the old Dojo used the running Python's `sum()`. A four-place mean can
  therefore differ from the old Dojo's in its last digit on 3.11 only (one parity corpus case:
  0.5669, where 3.11's own `sum()` gave 0.5668). The corpus was recorded on 3.12 or later, so
  the new Dojo now matches it on every supported Python.

## Review fixes, round 7

- **A blank marker reads the fallback of every variant sharing the marker field.** When two variants of a
  class share a marker field and accept different marker values, a blank predicted marker was read through the
  first variant's fallback fields only, so a value only the second accepted scored as missing. Variants are now
  searched in profile order until one finds a token. No mailroom score moves: its class has one variant, and
  the old Dojo had one fixed marker field.
- **The sentence-transformer backend no longer reads a NaN cosine as 0.0.** `max(0.0, nan)` is 0.0, so a
  degenerate embedding was clipped to a valid similarity and no fallback was recorded. The backend now returns
  NaN, and `EmbeddingRescue` keeps the string score and records `not_a_number`. The backend is new (the old Dojo
  had a remote matcher), and no parity case uses it.
- **An inventory alias that targets the unknown token folds only whole.** A prefix alias (`misc: other`) or an
  alias found inside a value (`miscellaneous: other`) folded `misc note` and `note miscellaneous` onto `other`,
  though the module promises the prefix and substring steps never reach the unknown token. They now skip such
  aliases; the whole alias still folds. No mailroom score moves: no mailroom alias targets `other`, and neither
  did the old Dojo's intent aliases (its one prefix rule was `amend` to `amend_merger`).
- **A variant-only field is compared and covered by its own spec.** `compare: containment` and
  `coverage: recall` on a field a row variant adds were ignored (only the class's own fields were searched,
  then the name defaults), so `Delaware courts` against `Delaware` got token F1 and an extra contact cost
  precision. The active variant's added field now decides, then the class's first variant-only field of that
  name, then the name defaults. No mailroom score moves: its one variant adds only `cms_source_table`, a label.

## Found, not changed (review round 7)

Old behaviour kept for parity, confirmed by calling the old Dojo (23f8234c) and the port on the same input.
Changing any of these would change a score, so each waits for a deliberate score change.

- **Classification metrics normalize a label twice.** `["__merger agreement__"]` against itself normalizes to
  `merger agreement`, then again to `merger_agreement`, which the class list no longer holds: the macro metrics
  report 0 classes for identical inputs (old and new: `n_classes` 0).
- **A zero label is blank.** `score_label_field(0, 0)` is 0.0 in both: the compaction reads `0` as no value.
- **The unverified-year cap needs a parsed label.** `nine months after the date hereof (2024)` against
  `nine months after the date hereof` keeps full credit (1.0 in both): the label parses to no date, so the year
  check is skipped.
- **An ordinal date phrase keeps only a four-digit year.** `10th day of January 69` parses to no date in both;
  `10th day of January 1969` parses to 1969-01-10.
- **A predicted `"null"` on an entity list is one item.** With role-word coverage, `"null"` against
  `["buyer", "Acme Corporation"]` scores precision 1.0 and recall 0.5 in both, like the empty item `[""]`
  listed in round 5.

## D2: `Measure` and the metric table

### Intended differences (D2)

- **A measure over nothing has no value.** A `Measure` with `n == 0` carries `value=None` and a
  reason; it is never `0.0`. Some old scorers returned `0.0` for an empty input (an empty
  document set or a field set with nothing scorable), which reads as "everything wrong". D2
  defines the rule; no scorer is ported in D2, so no score changes yet. D3b applies it when it
  ports the suites, and lists each scorer it changes here.
- **`contracteval_false_no_related` is an alias** of `false_no_related_rate` (same unit,
  direction and aggregation). The table resolves the alias; a `Measure` filed under it is
  refused.
- **`composite`** (the chained summary's weighted score) is a table row; the old registry had
  no id for it, though the golden baseline emits it.

- **Gold for the decision agents is derived, not human-only, in new rows.** By the owner's
  decision (2026-11-18) gold no longer waits for human resolutions: it is derived from the
  class and field labels of `hub`, `interim`, `near_gold` and `review`, with the bands from
  the scoring profile. That is a new rule, and every kept id keeps its old meaning (port
  design, section 10, decision 4), so it lives in eight new design rows,
  `reviewer_class_accuracy_vs_gold`, `reviewer_wrong_accept_upper_95_vs_gold`,
  `judge_verdict_accuracy_vs_gold`, `judge_escalation_recall_vs_gold`,
  `arbiter_decision_accuracy_vs_gold`, `arbiter_wrongful_accept_rate_vs_gold`,
  `boss_wrongful_approve_rate_vs_gold` and `boss_needless_review_rate_vs_gold`, and the views
  of the sorter reviewer, judge, arbiter and boss show them. No scorer is ported in D2; D6
  applies the rule.
- **Correction (review round 3).** Until this round the derived rule sat in the
  `status_reason` of the eight old ids themselves (`boss_wrongful_approve_rate` "replaces the
  old 'human outcome only' rule"), so one id carried two rules. The old rows are restored to
  their old meaning (no derived-gold text; the judge rows' pairing and the arbiter and boss
  rows' pairing notes, added only for the views, are gone with it), the rule moved to the
  `_vs_gold` rows, and two tests keep it there: no row carried from the old registry or golden
  baseline states a derived-gold rule, and a view on `derived_gold` shows design rows only
  (also a loader rule).
- **Six golden values are intended D3b golden-parity differences (review round 3).** The old
  golden baseline emits them, but their rows are `not_ported`, so the D3b parity gate reports
  them as intended differences, not as failures:
  - `gpu_memory_used_gb`, `kv_cache_utilization`, `queue_time_seconds` and
    `prompt_tokens_per_second` under `suites.local_vs_api.score.api` and `.local`: serving
    telemetry of the old serving scorecard (vLLM and nvidia-smi readings) that the new engine
    does not emit and nothing reads;
  - `false_negative_rate` and `false_positive_rate` under
    `task_kinds.legalbench.score.binary`: LegalBench's binary error rates, which no gate,
    report or projection reads.

  `tests/test_metric_table_parity.py` checks that every row a per-side or binary block names
  is kept, one of these six, or a run setting or sample size (a Measure's provenance or `n`).
  The earlier note that the per-side blocks hold only "figures that are rows already" was
  wrong for these four.
- **The intake clerk diagnostics are dropped** (owner decision): `intake_prep_completeness`,
  `intake_changed_rate`, `intake_messy_rate`, `intake_hyphen_unwraps` and
  `intake_collapsed_blanks` are `not_ported`. The old golden intake suite emits them, so D3b
  lists them as intended differences of the parity gate.
- **Intake is judged on its own row, `intake_class_accuracy`; `accuracy` keeps its meaning.**
  By the owner's decision intake is judged only by its triage class against the gold class,
  with no guard. In the old intake suite `accuracy` is the exact match of the cleaned text
  against the clerk's gold and `f1_macro` the token F1 (`pipeline/intake.py` `_score_one`;
  golden `suites.intake.score.accuracy = 1.0`), so the class accuracy is a new planned row
  (`dojo:intake_class_accuracy`, direction higher, unit proportion, gold from the class
  layers) and intake's default view. The old suite numbers stay as they are.
- **The headline `bert_elapsed_ms` is dropped with the BERT fast path.** It was an old tier-0
  (headline) metric of intake; the port design drops llm-mailroom's BERT intake gate (section
  7), so the row is `not_ported`. The dashboard queries (`headline_rows`, `rows_for_agent`,
  `headlines_by_agent`) leave `not_ported` rows out unless called with
  `include_not_ported=True`, so intake shows no headline from the old tier 0.
- **An unstated ground truth is unknown, not "no labels".** The old registry left
  `ground_truth` unset on some rows. The table writes that as `null` and reads it as unknown:
  a default view whose metric has a `null` ground truth may name label layers, and
  `MetricTable.check` refuses `label_status="none"` for it. The nine kept numeric rows with
  no stated ground truth (unset in the old registry, or a golden-baseline row it never
  listed: `no_related_rate`) now state it: `maud_category_accuracy`, `character_accuracy`,
  `per_field_scores` and `extraction_category_presence` are `required` (scores against
  gold); `llm_call_count`, `total_tokens`, `classification_attempts`,
  `extraction_attempts` and `no_related_rate` are `none` (counts and a behaviour rate over
  every pair). No value changes; only the label rule a measure of them must keep.
- **Units have one spelling.** `usd` is written `USD` and `int` `count`; `confusion_matrix`,
  `per_class_stats` and `bootstrap_ci` are `structure`, not `float[0,1]`. The meaning is
  unchanged; a `structure` row is never reported as one number.
- **Duplicates name their canonical row** (`same_as`, `alias_of`). The old note on
  `contracteval_false_no_related`, "mirrors ContractEval no_related_rate", is wrong: it is
  `false_no_related_rate` (positive pairs), not `no_related_rate` (all pairs). The note keeps
  its old text; the row's `status_reason` corrects it.
- **A denominator the run sets is not paired (review round 3).** A `denominator` column
  (`gold` or `run`) says whether the evaluation set or the run's own decisions set a row's
  denominator. The loader refuses a pairing on a `run` row and needs `gold` on every
  `paired_percentile_bootstrap` row. `wrong_archive_rate` (over the run's scorable archives),
  the judge's `_vs_gold` verdict accuracy and escalation recall, and the sorter reviewer's
  class accuracy, wrong-accept and routed-to-review rates (the old ids and the `_vs_gold` row)
  were paired; they now carry a `pairing_note`, and D7 builds the resample. No value
  changes; only how two runs' values may be compared.
- **The table is `version: 2`.** Its content changed after version 1 (the `_vs_gold` rows,
  the restored decision rows, the `denominator` column and the pairing notes above), so the
  version moved with it. The version and content hash are frozen in
  `tests/fixtures/measures/table_identity.json`; a test fails when the hash moves, and says
  so when the version did not.
- **A varied draw seed must be present (review of PR #8).** The old
  `validate_comparison_provenance` skipped `draw_seed` when both legs lacked it, even when
  `vary=("draw_seed",)` said the comparison was across draws, so two full-split runs passed as
  a comparison of draws. `comparability_problems` now reports `provenance_missing (draw_seed)`
  then; without `vary`, two full-split runs still compare. No number changes; only which
  measures may be compared.
- **A cost basis or label status must be a `str` (review of PR #8).** A NumPy array passed the
  vocabulary check element-wise (`numpy.array(["none"])`) or raised a bare `ValueError`; it is
  now a `MeasureError`, and a `str` subclass is stored as a plain `str`. The old Dojo had no
  `Measure`, so no old behaviour changes.
- **The table is `version: 3` (review of PR #8).** Two rows changed:
  - `confidence_calibration_error` states `ground_truth: required`; the old registry said
    `none`, but the number is `|confidence - correctness|`, and the old suite passed
    `overall_score` as the correctness (`scoring/suites.py`, line 588), which is graded against
    the expected fields. With `none`, `MetricTable.check` accepted a measure of it with
    `label_status="none"`, claiming no labels were used: `Measure(value=0.2, n=4,
    label_status="none", method="confidence_calibration_error", ...)` passed before and is
    refused now ("needs labels"). The value and its producer are unchanged; only the label
    rule a measure of it must keep.
  - `slot_cap_use` (a design row) has unit `ratio`, not `float[0,1]`: 11 overrides on a cap of
    10 is a use of 1.1, which `check()` refused before. A negative use is still refused.
- **27 planned design rows** (`origin: design`, ids `dojo:<id>`) add numbers the old Dojo never
  had; none changes an old number. Eight of them are the `_vs_gold` rows above.

### Correction

Commit `56a5a5e` said "No score-changelog entry: no metric's meaning changed", and `ab609ff`
listed the `n == 0` rule as ported. Both are wrong: the `n == 0` rule is new (above), and the
alias and the composite row are table changes. The commits are not amended; this entry is the
correction.

### The old `scorecard_honesty.py`

Old module: `llm_dojo_scoring/metrics/scorecard_honesty.py` at `23f8234c` (1,176 lines). "D2"
means ported in this chunk (`mailroom_dojo.measures`); D3b, D4, D5, D6 and D7 are the owning
build chunks of the port design (section 6); "dropped" gives the reason.

| Old public name (line) | Disposition |
|:---|:---|
| `SCORER_VERSION` (56) | D2 shape: `Provenance.scorer_version`; D5 stamps the value from the run record |
| `PROVENANCE_KEYS` (58) | D2: `PROVENANCE_KEYS` (less `metric_id`, which is `Measure.method`) and the `Provenance` fields |
| `COST_BASIS_TOKEN_PRICE`, `COST_BASIS_VALUES` (74, 76) | D2: `COST_BASES` (the three values plus `none`) |
| `ERROR_CLASS_LENGTH_FINISH`, `ERROR_CLASS_CONTEXT_OVERFLOW` (81, 82) | D5: completion error classes of the run layer |
| `DEFAULT_SCHEMA_GATE`, `DEFAULT_INSURANCE_SCHEMA_GATE`, `SCHEMA_PROMOTION_GATES` (207-213) | D5, with the thresholds moved to `config/` (tuning is configuration) |
| `MAUD_HEADLINE_FIELDS` (428) | D3b: MAUD suite headline scope |
| `IncomparableMetricsError` (231) | D2: replaced by `IncomparableMeasuresError` (`method_mismatch`) |
| `UnknownMetricNameError` (235) | D2: replaced by `UnknownMetricError` |
| `ProvenanceExportError` (243) | D2: replaced by `IncomparableMeasuresError` (`provenance_missing`, `provenance_mismatch`, `cost_basis_mismatch`) |
| `GtAssessment` (248) | D2 shape: `Measure.label_status` and `reason`; D4 computes the assessment |
| `metric_id_for` (260) | D2: `MetricTable.get(id).metric_id` (an unknown id raises, as before) |
| `metric_ids_for_class`, `metric_id_allowed` (288, 293) | D7: which metric ids a class's comparison may use belongs to run comparison |
| `assert_comparable_metric_ids` (301) | D2: `assert_comparable` (`method_mismatch`) |
| `assess_extraction_gt` (362) | D4: scorable-field rules over the label set (fail closed) |
| `unscorable_extraction_result` (405) | D3b: suite output, built from `Measure.missing` |
| `headline_scope` (515) | D3b: which live fields a class headline covers |
| `intent_split` (612) | D3b: intent reported apart from the other fields |
| `aggregate_quality_honest` (674) | D2 rule (unscorable rows carry no value; nothing scored gives no value); D3b aggregates |
| `export_quality_verdict` (747) | Dropped: "unproven" is a `Measure` with `value=None` and a reason; "scored" is one with a value |
| `score_format_layer` (767) | D5: rows `parse_ok`, `schema_valid`, `schema_adherence` (layer D5) |
| `check_schema_promotion_gate` (814) | D5, threshold from `config/` |
| `classify_extraction_failure` (843) | D6: cause codes (format against capability) |
| `score_empty_field_contract` (859) | D3b: with `extraction_binary_metrics` (rows `extraction_f1`, `extraction_f2`) |
| `detect_maud_gt_ambiguity` (927) | D3b: MAUD question scoring |
| `canonical_error_class` (965) | D5: run-layer completion |
| `summarize_run_completion` (988) | D5: run-layer completion (rows `success_rate`, `error_rate`) |
| `aggregate_quality_itt` (1023) | D5: intention-to-treat quality over attempted documents |
| `stamp_provenance` (1055) | D2 shape (`Provenance`); D5 stamps it from the sealed record |
| `validate_comparison_provenance` (1103) | D2: `comparability_problems(..., vary=...)`: every key on both sides and equal, `vary` keys present but free, `draw_seed` absent on both allowed unless `vary` names it, cost basis equal |
| `normalize_serving_kind_token` (1165) | D5: serving by backend (`Provenance.serving_kind` is compared as given until then) |

The old tests, `tests/test_v018_scorecard_honesty.py` (13 test functions):

| Old test (line) | Disposition |
|:---|:---|
| `test_unscorable_triage_only_contracts_gt_not_zero` (29) | D4 (assessment) and D3b (suite output); the "no silent zero" half is D2: `test_unverified_labels_never_carry_a_value`, `test_a_missing_value_needs_a_reason` |
| `test_metric_id_mismatch_incomparable` (55) | D2: `test_measures_that_differ_in_identity_are_not_compared[method_mismatch]`; the `compare_serving` half is D5 |
| `test_schema_valid_gate_insurance` (68) | D5 |
| `test_maud_collapsed_gt_ambiguous` (80) | D3b |
| `test_maud_distinct_subquestion_keys_score_normally` (111) | D3b |
| `test_format_vs_extraction_and_empty_fields` (151) | D3b (empty fields) and D6 (failure class) |
| `test_prose_wrapped_json_is_parse_fail_not_zero_extraction` (169) | D5 (format layer) and D3b (extraction P/R/F) |
| `test_correctly_empty_fields_score_one` (188) | D3b; the `score_extraction` half already passes in chunk 1 (`field_scoring`) |
| `test_normal_finish_reasons_count_as_completed` (221) | D5 |
| `test_normal_finish_reasons_preserve_error_signals` (242) | D5 |
| `test_error_finish_reasons_count_as_errors` (261) | D5 |
| `test_completion_and_cost_basis` (269) | D5 (completion, ITT, cost basis per record); "never mix cost bases" is D2: `cost_basis_mismatch` |
| `test_modal_serving_kind_not_local` (308) | D5 |

## Intended differences (D1, statistics)

`mailroom_dojo.statistics` gives the old `analysis/bootstrap.py` and
`analysis/calibration.py` numbers on every valid input of the statistics corpus (2,000
cases, among them every encodable call of the old golden run and of eleven old test
files; the four old-test calls with NumPy arguments, `auroc` with a float32 and with an
int64 argument, `clopper_pearson_upper` with an int64 and `required_samples` with an
int32, are counted in the corpus header's `captured_test_skipped` and not replayed). The
195 cases that differ are all invalid inputs; each is listed with its new outcome in
`tests/fixtures/differential/statistics_intended_differences.json`. No golden score moves:
the golden run's 12 calls (`bootstrap_ci`, `delta_significance`) are identical.

- **A NaN or infinite score is refused.** `bootstrap_ci` and `delta_significance` raise
  `ValueError` naming the position (`values[1] is not a finite number: nan`); the old Dojo
  returned a NaN or infinite interval, a `significant` flag decided by where NaN sorted, or
  `None` when the other side was short. The text `"nan"` is read as NaN, so it is refused too.
- **A NaN or infinite confidence or score in a cutoff search is refused**
  (`cutoff_at_target`, `cross_fit_cutoffs`, `cutoff_for_precision`); the old Dojo sorted it
  to an arbitrary place and returned a cutoff that depended on where it landed. ECE, Brier,
  reliability bins, AUROC and Spearman still drop such values, as before.
- **An integer confidence too large for a float is dropped by ECE, Brier and reliability
  bins**, like any other confidence outside `[0, 1]`; the old Dojo raised `OverflowError`
  from `float(10**400)`. `bootstrap_ci` and `cutoff_for_precision` still raise it, as
  in the old Dojo and the corpus. The corpus holds no such calibration call, so the ledger has no entry;
  `tests/test_statistics_faults.py` pins it.
- **Resampling parameters are checked.** `n_boot` must be an integer of at least 1
  (`n_boot=0` raised `IndexError` inside the old resampler), `alpha` must be in `(0, 1)`
  (`alpha=1.5` gave an interval with `lo` above `hi`), and `seed` must be an integer (the
  old Dojo seeded `random.Random` with text such as `"abc"` and returned an interval). As in
  the old Dojo, fewer than two usable values give `None` first, so `bootstrap_ci([0.5],
  n_boot=0)` and `delta_significance([0.5], [0.1, 0.2], alpha=nan)` are still `None`; with
  enough values a bad parameter raises. A `decimal.Decimal` or `Fraction` `alpha` inside
  `(0, 1)` gives the old interval, as before. A NumPy integer `seed` or `n_boot` is read as a
  plain int: the old Dojo raised `TypeError` from `random.Random` for a NumPy seed and
  reported a NumPy `n_boot` as given, which `json.dumps` refuses; the numbers are those
  of the same plain int. The corpus holds no NumPy parameter, so the ledger has no entry.
- **A Wilson rate must be a rate.** `wilson_ci` and `wilson_bounds` refuse a `p` outside
  `[0, 1]`, NaN or infinite (`ValueError`), a bool `p` and a text `p` such as `"0.5"`
  (`TypeError`). The old Dojo answered `[0, 1]` for NaN, gave bounds for `p = 1.1`, raised
  `TypeError` comparing a complex number for `p = 3.0`, and read `"0.5"` with `float()`.
  A `decimal.Decimal` rate is read by `wilson_ci` as before; `wilson_bounds` still refuses
  it with a `TypeError` (the old one raised from `Decimal + float`), with another message.
- **A Wilson support must be a whole number.** With a rate, `n = 2.5` or `True` is a
  `TypeError` (the old Dojo computed with 2.5 trials and reported `n = 2`, and read `True`
  as one trial). An integer-valued float (`10.0`, NumPy's `float64(10.0)`, as workbook
  rows arrive) is ten trials, as before. `wilson_bounds(p, 0)` is a `ValueError` (it was
  `ZeroDivisionError`). Unchanged from the old Dojo, `wilson_ci` returns `None` before any
  check for any real `n < 1` (`0.5`, `-2.5`, `-inf`, `False`) and, when `p` is `None`, for
  any real `n` (`2.5`, `True`, NaN, `inf`). A NaN or infinite `n` with a rate is a
  `TypeError` (`n must be an integer; got nan`); the old Dojo raised too, a `ValueError`
  or `OverflowError` from `int()`. A `decimal.Decimal` support takes part in the `None`
  checks as before (`wilson_ci(None, Decimal(5))`, `wilson_ci(0.5, Decimal(0))` and
  `wilson_ci(0.5, Decimal("-Infinity"))` are `None`); past them it is a `TypeError` naming
  the Decimal, where the old Dojo raised `TypeError` from `float / Decimal` (from
  `Decimal(1)` up, integral or not) or `decimal.InvalidOperation` for a NaN Decimal. The
  corpus holds no NaN, infinite or Decimal support, so the ledger has no entry for them;
  `tests/test_statistics_faults.py` pins these behaviours.
- **An infinite `z` is refused** (it gave the interval `[0, 1]`).
- **`cross_fit_cutoffs` answers for a confidence just below 1 (review of PR #8).** For the
  largest float below 1, `0.5 + confidence / 2` rounds to 1.0, and the old Dojo raised
  `StatisticsError` from `inv_cdf(1.0)`. The new code takes `z` from the lower tail there
  (`-inv_cdf((1 - confidence) / 2)`, about 8.2) and returns the result; every confidence
  where the old sum stays below 1 keeps the old `z`. The corpus holds no such call, so the
  ledger has no entry; `tests/test_statistics_faults.py` pins it.
- **Results are frozen dataclasses** (`BootstrapInterval`, `DeltaInterval`,
  `WilsonInterval`, `CrossFitResult`, `ReliabilityBin`, `PrecisionCutoff`); `to_dict()` is
  the old dictionary, key for key. Not a score change.

## Found, not changed (D1, statistics)

- **Scores are coerced as before.** `bootstrap_ci` and `delta_significance` drop `None` and
  anything `float()` cannot read (`"abc"`, `{}`), read booleans as 1.0 and 0.0 and numeric
  text (`" 0.5 "`) as numbers; `n` counts what was kept. An integer too large for a float
  raises `OverflowError`. The new paired functions are strict instead: numbers and booleans
  only.
- **`required_samples` names "confidence" for a bad `risk`** (`confidence must be in (0, 1);
  got 1.0`), because the old code validated both with one helper. The message is kept.
- **`wilson_ci` keeps `z` as given** (an integer `2` stays `2`) and rounds `p` to 4 places.
  The interval is computed with that `z`; `to_dict()` alone gives a NumPy or `Fraction` `z`
  as a plain `int` (an integer) or `float`, so the dictionary is JSON (the old one held the
  NumPy value). A NumPy `float32` or `float16` `z` still makes `lo`, `hi` and `half` NumPy
  values of that type, as in the old Dojo, so that dictionary is still not JSON. Example,
  old and new alike: `wilson_ci(0.9, 100, z=numpy.float32(1.96))` gives `lo`, `hi` and
  `half` as `float32` `0.8256`, `0.9448` and `0.0596`, so `json.dumps(....to_dict())`
  raises `TypeError`. Converting them with `float()` would report `0.8256000280380249`,
  `0.9448000192642212` and `0.05959999933838844` instead: a changed number, so it is left
  for a decision with the owner (a review finding, kept for parity).
- **ECE and `reliability_bins` can bin a boundary score differently.**
  `expected_calibration_error` buckets by `int(confidence * bins)` and `reliability_bins` by
  `index / bins <= confidence < (index + 1) / bins`, both as in the old code; a score whose
  product rounds below an integer lands in different buckets. Example, old and new alike:
  `[(0.58, True), (0.579, False)]` with `bins=100` gives ECE `0.0795` (both rows in bucket
  57), while `reliability_bins` puts them in buckets 57 and 58, a weighted gap of `0.4995`.
  Sharing one rule would change the ECE to `0.4995`. Kept for parity (a review finding).
- **The cross-fit shuffle and the bootstrap resampler are `random.Random(seed)`**, as in the
  old Dojo, so the same seed gives the same numbers across Python 3.12 and 3.13 (the corpus
  was captured with 3.12 and is replayed with 3.13).

## New (D1, statistics)

Not in the old Dojo, so not a difference: `paired_bootstrap_delta` (paired percentile
bootstrap of per-document score differences, B minus A), `outcome_flip_test` (exact
two-sided McNemar test on outcome flips; significant when `p < alpha`) and `calibration_by_group` (ECE, Brier and AUROC
per agent, class or both). These are the design's "Comparing runs" and "Confidence" needs.
The paired functions take `{document id: value}` mappings and pair by id, in sorted id
order; a document missing or `None` in one run is a `ValueError` naming it, unless the
caller passes `allow_unpaired=True`, which leaves it out and returns it in `unpaired_ids`.
`calibration_by_group` reads correctness strictly (a bool, NumPy's included, or `None`,
which is dropped and counted; text such as `"no"` or a number is a `TypeError` naming the
row) and reads NumPy confidences (`float32`, integers) as numbers. The ported ECE, Brier
and reliability functions keep the old lenient reading (`bool(correct)`, and only `int` or
`float` confidences), for parity.

## Intended additions (core extraction schema, step 0.3)

- **`merger_agreement` declares `agreement_date` as a `date` field.** The sandbox's near-gold
  merger labels (imported as `labels/near-gold-2026-11-30-r4/`) carry it, and it is one of the
  proposed core merger fields (`docs/plans/2026-12-03-core-extraction-schema-design.md`,
  section 0). A merger run can now be scored on it as a declared field of the class: it is
  part of the class's field list and its type comes from the profile, not from the field name.
  Under the mailroom profile's `unmapped_fields: heuristic` an expected `agreement_date` key
  was already typed `date` by its name, so the score of that field on a row does not move;
  what changes is that the field is declared (a profile with `skip` or `error` would now score
  it rather than skip or refuse it) and the profile's content hash. No golden or differential
  parity case moves (`tests/test_golden_parity.py`, `tests/test_differential_*_parity.py`
  unchanged).
- The frozen old registry (`tests/fixtures/old_registry_field_types.json`) is not edited: the
  addition is listed with its reason in `tests/fixtures/intended_field_additions.json`, and
  `test_every_class_field_type_equals_the_frozen_old_registry` fails on an unlisted
  difference and on a listed addition that no longer occurs.
- Scoring profile `version` `2026-11-18` to `2026-12-03`; content hash
  `606528b88e228a07f181191524b23461cd3f449456cbd8a794260fd02537e970` before,
  `afe8350d668d6289e1ac180d4b6482be5b430188e76c51811daec4d8da913199` after.

## New (threshold fit and the L3 signal check)

Not a score change: no measure, scorer or reported rate of a run moves. `mailroom-dojo fit`
(`mailroom_dojo.fit`, `statistics/cost.py`, `statistics/signal_check.py`) is new, so it is
not a difference from the old Dojo either. It reads gold and ground-truth calibration rows only (owner ruling Q3)
(rows labelled silver and every other split are refused, and each row's document must be a
calibration document in the committed split assignments, so no test or held-out row is fitted; the
tier is taken from the rows file) and writes fitted routing cutoffs, which nothing reads until
the engine does. What the fit decides, and where its method lives:

- A document is safe to archive when it is not a wrong archive and missed no key field;
  this is the threshold method design's definition of a correct archive, not a tunable. The
  signal check and the `review_all` decision use it alike.
- Each fitted class's cutoff minimises its own expected cost (the registry's `costs.*`),
  cross-fitted by class with out-of-fold rates and Clopper-Pearson upper bounds (each with its
  sample size). A pooled class (fewer than `method.min_documents` scorable rows) takes one cutoff
  fitted on every class's rows; it minimises the pooled cost, so it may not minimise the class's
  own.
- A class gets no cutoff unless its score ranks safe documents above unsafe ones: the
  AUROC's one-sided lower bound must be above `method.signal_min_auroc_lower`.
- An owner-set review ceiling (`policy.review_ceiling_share`) can lower a cutoff; the
  fitted file flags when it binds, with the change in wrong archives and cost that it causes
  (a binding ceiling archives more, but not necessarily more wrong documents).
- Each class also reports the out-of-fold missed-field rate (archives that missed a key field,
  per archive) with its bound; the projections per million add QA spot checks
  (`policy.desk.sample.rate` of the archives) and human reviews (flagged plus spot checks),
  except at a cutoff point whose documents below the cutoff go on to a next step (as at
  `route.judge_band` while it was one cutoff, below which the judge decided).

## New (routing AURC beside the signal check)

Not a score change: no measure, scorer, cutoff, band or reported rate moves. `mailroom-dojo fit`
also records, for every class fit and band fit, `aurc` and `aurc_optimal`
(`statistics/risk_coverage.py`; field risk routing design,
`docs/plans/2026-12-05-field-risk-routing-design.md`, stage 1): the area under the score's
risk-coverage curve and a perfect ranking's, on exactly the rows and the "safe to archive"
outcome its signal check uses. Tied scores enter together, so the value does not depend on row
order. The fit report prints them in an `AURC (optimal)` column. The fitted file's schema moves
to `mailroom.thresholds_fitted/v3` for the two new keys, and the metric table to version 4 for
the planned rows `routing_aurc` and `routing_aurc_optimal`.

## New (judge band per class and subclass)

Not a score change: no measure, scorer or reported rate of a run moves. The judge band
(`statistics/band.py`, fitted by `mailroom-dojo fit` at `fitted.route.judge_band`; judge band
design, `docs/plans/2026-12-04-judge-band-per-class-design.md`) is new, so it is not a
difference from the old Dojo either. It reads the same gold and ground-truth calibration rows as the
threshold fit, plus each row's subclass, judge verdict and judge spend, and writes fitted
routing bands, which nothing reads until the engine does. The fitted file's schema moves to
`mailroom.thresholds_fitted/v2`, since a band point holds two cutoffs per class and subclass.
What the band decides, and what can change routing:

- Per class and subclass, two cutoffs on the score: archive at or above `high`, let the judge
  decide from `low` up to `high` (its pass archives, its flag sends to review), review below
  `low`. The pair minimises the exact expected cost; a judge miss costs what its archive costs.
- A subclass below `method.min_documents` takes its own class's pooled band
  (`policy.judge_band_class_pool`), never another class's, or reviews everything.
- The judge keeps its step only where its out-of-fold miss rate per pass has an upper bound at
  most `policy.judge_max_miss_rate_upper` (0.10): decided on all the fitting rows, then per fold
  on that fold's training rows, and for a pooled subclass also on its own passes. Otherwise the
  band has no judge step (`judge_unreliable` or `judge_unproven`).
- A band reports the missed-field rate per archive (on the score or passed by the judge) with its
  bound, and its projections are human reviews: below `low` plus the judge's flags, with the QA
  spot checks its archives draw (`policy.desk.sample.rate`). Each decision point's projections
  count its own rows, so two points' figures are not added up (`projection_overlap`).
- Routing changes when any of these move: the costs, `method.*`, the two policy entries, the
  review ceiling (reported for bands, never binding), the rows (labels, scores, judge verdicts
  and spend) or the band code; `mailroom-dojo fit --check` names the input that moved.

## Intended additions (G3: effective schemas and label tiers)

Nothing here changes a score for a caller that passes neither a schema nor tiers (two
contracts are tightened, both listed below): the
differential and golden corpora pass unchanged, and `ExtractionScoreResult.to_dict()` keeps
its old keys.

- **`score_extraction(schema=...)`** scores a document on its effective extraction schema
  (gold gate design, section 1). An expected field outside it is *not requested*: listed in
  `not_requested_fields`, never scored or audited, and no part of `overall_score`. This is a
  deliberate score change for callers that pass a schema: on the v1 schemas an
  `insurance_claim` is scored on 5 fields instead of the profile's 17, a
  `corporate_record` on 3 (or its subclass's) instead of 40. A field inside the schema that the
  prediction leaves out scores 0.0, so a misrouted document scores zeros on its true schema.
- **A schema the profile cannot score is refused** (`SchemaMismatchError`): another class, a
  field the class does not declare, or a field typed differently. A placeholder schema
  (`contract`, `merger_agreement` until the MAUD and CUAD build) raises
  `PlaceholderSchemaError`: no score is built on it.
- **The schema must be the labelled subclass's.** `score_extraction(schema=...)` needs
  `subclass=` (the document's labelled subclass, or None), and a schema resolved for another
  subclass is refused: scored on a sibling subclass's schema, a document's own fields would
  be not requested and a miss would read as 1.0. Subclasses are compared stripped and
  lowercased; give the subclass the schema was resolved from. An empty schema, a field named
  twice, or a class not written as the profile key is refused too. A subclass with no lineage
  of its own is scored on the class core and the result carries the schema's warning
  (`schema_warnings`). `not_requested_fields` lists labelled fields only, and a prediction
  outside the schema does not count as a prediction for documented-absent fields.
- **Row variants apply inside the schema only.** A documented-absent or variant-added field
  the schema does not request is not requested either; `check_scoring_schema` accepts a
  variant-added field (`cms_source_table`) as declared. No v1 `insurance_claim` schema
  requests `cms_source_table`, `adjuster` or `denial_reasons`, so a CMS DE-SynPUF row scored
  on its schema is scored on the five core fields.
- **A label without a valid tier is refused (a tightened contract).** `expected_values` now
  raises `ValueError` for any labelled field, scorable or not, whose `tier` is missing or
  outside `gold`, `ground_truth`, `silver`, as it already did for an unknown status. The
  labels package's `FieldLabel` carries a tier since G1 (#20), so no workspace caller is
  affected; an older stand-in without `tier` is.
- **Tiers (ADR-0011).** `expected_values` carries `field_tier`; `score_extraction(expected_tiers=...)`
  reports `field_tiers` and `overall_by_tier`, and refuses a scored field with no tier
  (`MissingTierError`). A marker derived from the subclass takes the lowest tier of the
  document's scored labels.
- **A labelled headline measure must state its tiers (the second tightened contract).**
  `MetricTable.check` refuses a headline that needs labels (required, or optional or unstated
  and the measure claims labels) when its measure has a value and empty `label_tiers`; such a
  measure passed before. Tiers are stated by the caller: `ExtractionScoreResult.label_tiers`
  gives the tiers behind `overall_score`, which pools every scored field, so a headline must
  be built from gold and ground-truth fields only (the per-tier means, `overall_by_tier`).
- **A measure's tiers agree with its status.** When every label behind it carries one status
  word, `label_tiers` may only be that word's tier (`STATUS_TIER`: `gold` to gold, `hub` to
  ground truth, `interim`, `near_gold` and `staged` to silver); tiers are otherwise stated by
  the caller, from `ExpectedValues.field_tier`. A headline whose ground truth is optional
  still takes a label-free measure (`label_status: none`).
- **`Measure.label_tiers`** (and `label_tier`: one tier, `mixed` or `none`) joins the measure and
  its comparability rule. `MetricTable.check` refuses a labelled headline whose measure has a
  value but rests on silver or states no tier (`SilverInHeadlineError`). This replaces the
  2026-11-18 decision that gold comes from every layer, for headlines; the per-tier
  `*_vs_gold` rows of `metrics.yaml` are a follow-up (#47). `Measure.to_dict()` gains
  `label_tier` and `label_tiers`, so a serialized measure has two more keys.

## Intended differences (G3b: label tier slices, 2026-12-05, #47)

The metric table is `version: 5` (content hash `a1516dd43b44f3ab6c4bfb558e47b95a845665b8384096693a28e304dc810f89`,
was `a9cc1d231e56ecfbb03f27ffb95179fba01e886a14a2c6e762bf946b82a0416b` at version 4, the routing AURC rows of #92). No
old id's meaning changes and no value an existing producer computes changes; what a measure
may carry, and what a view may show, does. The model is the owner's of 2026-12-05,
recorded in [ADR-0026](../../../docs/adr/0026-label-tier-is-a-key-of-each-result.md): the
label tier is a key of each result, not a separate row.

- **Each result is keyed by (metric id, tier slice).** Two slices: *trusted* (gold, ground
  truth or both) and *silver* (silver alone). `label_slice(tiers)` and `Measure.label_slice`
  (in `measures/measure.py`, beside `combined_label_tier`) answer `trusted`, `silver`, `none`
  or `pooled`. A row's `tiers` lists every tier the metric may be computed on. There are no
  `*_vs_silver` twin rows: the silver slice of a metric is reported under the metric's own id
  with its tier.
- **Every row names its label tiers (`tiers`).** Every kept labelled row takes
  `[gold, ground_truth, silver]` (headlines, default-view metrics and guards, the `*_vs_gold`
  rows and the archive-gate rows included), with two restrictions: the calibration rows
  `confidence_calibration_error` and `reviewer_confidence_ece` take `[gold, ground_truth]`
  (ADR-0011: calibration reads gold and ground truth only), as do the planned `routing_aurc`
  and `routing_aurc_optimal` rows (#92: the fit reads gold and ground truth only), and the nine
  `labeling_*` rows take `[gold]` (the benchmark rests on gold only). A row that needs no labels names none. The loader
  refuses a kept labelled row with no tiers, a label-free row with some, an unknown or repeated
  tier, tiers out of the order `gold`, `ground_truth`, `silver`, and a row that reads trusted
  only (a kept headline, a default view's metric or guard, a row the archive gate reads) whose
  tiers leave out gold or ground truth, since its view could never show a value.
- **`MetricTable.check` (a tightened contract).** Besides the unit, range, agent, label-status
  and cost checks, it refuses, under every kept row whatever its ground truth: a valued
  measure whose `label_status` is not `none` and that states no `label_tiers`
  (`LabelTiersUnstatedError`; ADR-0026, decision 4); a measure that pools silver with gold or
  ground truth (`PooledLabelTiersError`, naming both slices; ADR-0011, "never pooled"); a
  measure whose tiers fall outside its row's `tiers` (`LabelTierOutsideRowError`: silver under
  a calibration row, anything but gold under a `labeling_*` row, any tier under a row that
  needs no labels, such as `ttft_seconds` or `judge_error_rate`). All three are `MeasureError`s. **`check` no longer raises
  `SilverInHeadlineError`**: a silver-slice measure under a headline id is that metric's silver
  slice, and passes.
- **The trusted-only selection moved to the view.** `MetricTable.reads_trusted_only(id)` is
  true for a row that may need labels and is a kept headline, a default view's metric or guard,
  or read by the archive gate (`wrong_archive_rate`, `wrong_archive_upper95`).
  `MetricTable.check_for_view(measure)` runs `check`, then raises `SilverInHeadlineError`
  ("silver in a headline view", its meaning unchanged) when such a row is given a measure on
  the silver slice, valued or missing. `MetricTable.view_measures(measures)` returns the
  measures a headline, view or gate may show (the view rows' measures, label-free ones
  included, without the silver slice), so on a view row it keeps exactly what
  `check_for_view` takes (a measure of a row outside the views passes `check_for_view` but is
  not kept);
  `score_run` (#48) calls these.
- **The eight `<old id>_vs_gold` rows are computed per tier slice.** Their ids, units,
  directions, aggregations, readers, pairing notes, denominators and default-view roles are
  unchanged; their description, status reason, citation and inclusion now say each result is
  computed over the documents of its tier slice, a document resting on the lowest tier of the
  labels its value reads, and the default view reads the trusted slice. This replaces the
  2026-11-18 decision that this gold comes from every label layer, pooled (hub, interim,
  near_gold, review), as the gold gate design (section 2), ADR-0011 and ADR-0026 decided; the
  table header marks that note superseded. The old ids keep the old rule.
- **`intake_class_accuracy`** (intake's default view) is computed per tier slice; its inclusion
  says the view reads the trusted slice and the silver slice is reported under the same id.
- **Nine `labeling_*` rows (planned, `origin: design`, layer `G7`)** give the labeling
  benchmark's numbers their ids (gold gate design, section 5): `labeling_agreement_rate`,
  `labeling_distance`, `labeling_wrong_accept_rate`, `labeling_wrong_accept_upper_95`,
  `labeling_over_correction_rate`, `labeling_verdict_kappa`, `labeling_confidence_ece`,
  `labeling_confidence_brier` and `labeling_confidence_reliability`, each with tiers `[gold]`,
  agent `labeler` and the new reader `labeling_benchmark`. The vocabularies grow to match: the
  layer `G7`, the reader `labeling_benchmark`, the agent status `labeling` (the roster's new
  `labeler`, no default view) and the unit `float[-1,1]` (Cohen's kappa; `check` refuses a
  value or interval bound outside `[-1, 1]`). The inclusion of `labeling_agreement_rate` and
  `labeling_wrong_accept_upper_95` now says their Wilson and Clopper-Pearson bounds are
  computed on each stratum's unweighted counts, and that a population rate weighted by inverse
  sampling rates takes its interval from the Kish effective sample size (or a stratified
  method), never from the raw counts (a review finding: those bounds assume unweighted counts).
  `labeling_distance`, `labeling_verdict_kappa`, `labeling_confidence_ece`,
  `labeling_confidence_brier` and `labeling_confidence_reliability` each state their own
  statistic over every reviewed cell, each audited cell weighted by the inverse of its
  stratum's sampling rate; the four numbers take any interval from the Kish effective sample
  size, and the reliability bins (a structure) carry none.
- **Tests moved, not dropped.** G3's headline tests in `tests/test_metric_table.py` now call
  `check_for_view`, guarding the same behaviour: `test_a_headline_over_silver_or_unstated_labels_is_refused`
  became `test_a_headline_view_over_silver_or_unstated_labels_is_refused` (silver raises
  `SilverInHeadlineError`; pooled and unstated tiers now fail `check` itself with
  `PooledLabelTiersError` and `LabelTiersUnstatedError`);
  `test_a_headline_over_gold_and_ground_truth_is_accepted` became
  `test_a_headline_view_over_gold_and_ground_truth_is_accepted`;
  `test_silver_is_reported_in_its_own_non_headline_row` became
  `test_the_silver_slice_of_a_headline_passes_check_but_not_its_view` (it also shows `check`
  taking silver under a headline id); `test_an_optional_labels_headline_measured_without_labels_is_not_refused`
  and `test_a_headline_with_unstated_ground_truth_still_refuses_silver` keep their names and
  call `check_for_view`. `tests/test_metric_table_parity.py` gains
  `test_each_vs_gold_row_is_computed_per_tier_slice_and_its_view_reads_the_trusted_one` (new).
- **Fixtures refreshed, each on purpose:** `tests/fixtures/measures/table_identity.json`
  (version 5 and the hash above); `metric_directions.json` (the nine `labeling_*` rows'
  directions, and four reviewed name-lint exceptions: `labeling_agreement_rate`,
  `labeling_distance`, `labeling_over_correction_rate`, `labeling_verdict_kappa`; no existing
  direction changes); `default_views.json` (the roster gains `labeler`; no view changes).
  `old_metric_registry.json` is unchanged.

## New (offline intake classifier and sorter cross-check, #88 and #103)

Not a score change: no measure, scorer, cutoff, band or reported rate of a run moves.
`mailroom-dojo intake-classifier train`, `diagnose` and `disagree`
(`mailroom_dojo.intake_classifier`, issue #79) are new, so they are not a difference from the
old Dojo either. They write their own model file and reports, which no run, fit or metric
table row reads; the classifier is never a prompt input. What can move the numbers they report:

- `diagnose` reports the classifier's own accuracy (with its Wilson interval and sample size),
  top-k, ECE and top-label Brier on `dev` ground-truth rows; `disagree` flags documents where the
  classifier's class differs from a sorter's at `policy.intake_cross_check.min_confidence`. Both
  move when the documents, the splits, the settings in `config/intake-classifier.yaml` or the
  classifier code change; each report records the SHA-256 of every input.
- **Class-balanced training (#103).** `training.class_weight` weighs each training row
  `n / (k * n_c)` for its label (`balanced`) or alike (`none`), per level. The committed config
  balances `subclass` and leaves `class` unweighted, so a class model trains bit for bit as
  before, while a subclass model's predictions, and every number `diagnose` and `disagree`
  report from it, change. The weights touch the gradient only: the temperature fit and every
  reported metric stay unweighted. A model file records its level's weighting, and its schema
  moves to `mailroom-dojo/intake-classifier/v2`, so a v1 file is refused; the config's schema
  moves to `mailroom-dojo/intake-classifier-config/v2`, since `class_weight` is required.

## New (MAUD and CUAD build plan Task 2: the `ratio` and `matching_right_period_ordinal` plug-ins)

Not a score change for any field today: no profile field has either type yet (build plan
Task 3 adds them), and no existing field changes type here. Neither scorer exists in the old
Dojo (llm-dojo-scoring 0.30.1) or in `local-mailroom-sandbox`, so there is no parity to keep;
both are new and deterministic. What will move numbers once a field uses them:

- **`ratio`** (bundled plug-in, design section 5a). A prediction scores 1.0 when, rounded
  half-even to the decimal places the label was written with, it equals the label
  (`0.45123` against `0.4512` is 1.0; `0.4513` and `0.45` are 0.0); a fraction label
  compares as an exact rational (`0.75` against `3/4` is 1.0, `0.3333` against `1/3` is 0.0).
  No partial credit. The tolerance follows the label as written: a whole-number label (no
  decimal places, such as `1` or `1 share`) accepts any prediction within half a unit (`1.4`
  against `1` is 1.0; `1.5` rounds half-even to 2 and is 0.0, `2.5` against `2` is 1.0), while
  `1.0000` accepts only `0.99995` to `1.00005`. This is the design's rule (section 5a: round to
  the label's places), kept on purpose; a label that means more precision than it shows must
  be written with its places. Only a whole decimal or fraction of at most 30 ASCII digits, with an
  optional `share`, `shares` or `x`, is read; a range, a collar, a sign, an exponent, NaN or a
  zero denominator is not a ratio. A float is read through its `repr`, and a non-negative
  `int` (a JSON whole number) of at most 30 digits through `str`, so `2` scores 1.0 against
  `"2"` on both sides, as the audit's text comparison already had it; a `bool` and any other
  non-text are not a ratio. This departs from the build plan's interface (Task 2), where every
  type but `str` and `float` gave None: there `2` scored 0.0 against `"2"` while the audit
  counted it matched, and an int label was unscorable (pre-PR review finding 3). Under `id`, a
  correct `0.45120` would have failed against `0.4512`.
- **`matching_right_period_ordinal`** (bundled plug-in). Two scale terms
  (`le_2_business_days` < `3_business_days` < `4_business_days` < `5_business_days`) score
  `[1.0, 0.667, 0.333, 0.0][distance]` (registered as
  `measures.contracts.merger_agreement.matching_right_period.credit_by_steps`); `continuous`
  and `no_matching_right` score 1.0 against themselves and 0.0 against anything else; any other
  term scores 0.0, even against itself. Under `label`, a 4-day answer against 5 days scored the
  same as `no_matching_right`. The design named that term `none`; it was renamed by owner ruling
  2026-12-08, because `none` is a null word and its label would be skipped as empty before any
  scorer ran (`test_the_no_matching_right_term_is_scored_end_to_end`).
- **The vocabulary fold covers every closed type.** `score_extraction` folded a value onto its
  vocabulary for `label` fields only; it now does so for every type in
  `field_types.CLOSED_TYPES` (`label`, `matching_right_period_ordinal`), and the audit's retry
  on folded labels follows. The loader requires a vocabulary on those types and refuses one on
  any other, as it did for `label`. Unchanged for every `label` field.
- **An unreadable label is unscored, not 0.** A scorer may raise `UnscorableExpected` (only
  `ratio` does, for a label that is not one ratio: silver `exchange_ratio` labels are free
  text and can hold a collar). `score_extraction` then leaves the field out of
  `field_scores`, the mean and the tiers, and lists it in `unscorable_label_fields`, which
  `to_dict()` writes only when non-empty, so no golden byte moves. The label is judged before
  the missing-prediction rule, so a missing prediction on such a label is unscorable too, not
  0.0: `score_extraction` asks a plug-in field's scorer about the label by scoring the
  `NO_PREDICTION` sentinel against it and keeps only whether it raised (the plug-in stays the
  only judge; built-in scorers are never asked, as they never raise). Any other error the probe
  raises (a plug-in written for text, calling `predicted.strip()`) counts as "label readable", so
  such a plug-in is scored exactly as before this change. A field with a
  `predicted_value_type_override` has its label judged on both its own type and the override
  type, so whether it is unscorable never depends on the prediction. A list with one unreadable
  item is unscorable as a whole, so the loader refuses a list of a scalar-only type
  (`field_types.SCALAR_ONLY_TYPES`, today `ratio`): `entity_list:ratio` is not a profile type
  (no planned field needs one). `audit_scalar_field` treats such a label as unmatched, so
  grounding in the document text alone decides whether the prediction is true, and
  `audit_list_field` treats such an expected item as matching nothing while the other items
  still match. The build plan names the result field `unscored_fields`; it ships as
  `unscorable_label_fields`, so it does not clash with `ExpectedValues.unscored_fields`.
- **Review fixes (PR #123).** The audit inside `score_extraction` now reads a scalar label it
  lists in `unscorable_label_fields` as matching nothing, whatever type it compares under: a
  `name` field with a `ratio` override had its collar label unscorable, yet the audit compared
  it as a name and could mark the same collar text matched (only grounding decides now). The
  loader refuses a `predicted_value_type_override` to a closed type (`label`,
  `matching_right_period_ordinal`) on a field with no vocabulary: scoring folds a closed type
  onto the field's vocabulary, so with none "4 business days" scored 0.0 against "5 business
  days" instead of 0.667. No committed profile has either shape, so no current score moves.

## New (`score_run`: a whole sealed run from the record, #48, #106)

`score_run` is new output: no run was scored by the new Dojo before it, so no earlier score
moves. These are the rules that decide its numbers, listed here because each one is a choice a
later change would have to list again (the module docs of `mailroom_dojo.runs.score` and
`contracts_gate` hold the full rules).

- **Only the sealed prefix is scored.** Events written after the run's last seal are committed
  by no seal and never reach a row, so appending to a sealed run does not change its score. An
  unsealed, `service_period`, pruned or damaged run is refused, not scored.
- **The stage contract decides three effects** (`contract_policy="exclude"`, the default): a
  document that fails an integrity error rule leaves every score row and is counted as
  `excluded_by_contract`; a document that fails an output error rule is scored 0 on every
  requested field (`scored_zero_by_contract`), whatever its output blob holds; a warning is
  only reported. Under `refuse` any error rule refuses the run, and a failed run-scope error
  rule (#96) refuses it under either policy. Every failed rule has a counted
  `contract_failures` row with its `effect`.
- **Missing output scores 0, an unreadable output is left out.** A final error event, no final
  event or no extraction scores every requested field 0 (`scored_zero_output_error`,
  `scored_zero_output_missing`). An extraction blob that is gone, corrupt or not a JSON object is
  left out of the rows and counted (`excluded_output_unreadable`), unless the contract zeroed it.
- **Aggregation: mean of document means, rounded once.** A document's value on a slice is the
  mean of its scored fields on that slice; a run or class value is the mean of those document
  values over the documents with at least one field on the slice. Document means stay
  unrounded and only the run or class value is rounded to four places, so rounding per
  document cannot move a run's value. Trusted (gold and ground truth) and silver rows
  are never pooled (ADR-0026).
- **Classification rows stay missing** until the labels package publishes a tier per class
  label (owner ruling, 2026-12-06, #48). Once computed, `accuracy` carries its 95% Wilson
  interval beside `n`, from the unrounded share of hits; `f1_macro` is not a proportion and
  carries none.
- **The outcome selectors are an input.** Which events, blob role and decision key hold a
  document's final outcome is part of `ScorecardProvenance` (`outcome_selectors`), so two
  scorecards read with different selectors never share an `inputs_hash`; the sequences are
  recorded sorted and without repeats, so equivalent selectors share one.

## Intended differences (D5 run layer, #49)

`score_run_layer` is new output: no run had a run layer from the new Dojo before it, so no
earlier score moves. The rules below differ from, or add to, the `inclusion` and `description`
text the metric table (`measures/metrics.yaml`) carries from the old registry. The table text is left as
it is in this change (the D5 metric table update owns it); the code follows the rules below. The
reason is the same for each: a missing value is never silent and never a made-up number
(`Measure`, rule 3; the design's "every number carries its sample size, its cost basis and the
status of the labels behind it"), so a figure whose inputs are not all known is missing with
one reason token, not a zero and not a partial sum.

- **`estimated_cost_usd` is missing, not 0, when usage is missing.** The table says "0 when
  usage is missing" (old `cost.estimate_cost`). The run layer sums each call's price only when
  every call it covers is priced; otherwise the figure is missing with the reason
  (`not_reported_by_backend`, `no_price_for_model`, `cached_above_input` or
  `price_out_of_range`). A zero would read as a free run. `cost_per_document` follows the
  same rule.
- **`prompt_tokens` and `completion_tokens` are never partial sums.** The table says "None when
  no observation recorded" them, so the old sum was over the calls that did. The run layer
  reports the sum only when every call in the scope reports the count; if any one call lacks
  it, the figure is missing (`not_reported_by_backend`). A partial sum would understate the run
  and could not be compared across backends that report different shares of calls.
  `total_tokens` needs both counts on every call.
- **`error_rate` is the share of model calls not `completed`.** The table describes "serving
  requests recorded as failed". The run layer counts a call as an error when its completion
  class (`calls.py`, from the call's `cause` through `CallSelectors`) is `length_finish`,
  `context_overflow` or `other_error`, so a length cut counts as an error, not a success; with
  no call the figure is missing (`no_model_call_recorded`), not 0.0. A call that finished by
  asking for a tool (`tool_calls`, `tool_use`, `function_call`) is `completed`; a filtered,
  refused or failed call (`content_filter`, `refusal`, `error`) is `other_error` (the mapping
  is in `calls.py`'s module doc).
- **`success_rate` is the share of the run's documents the run finished.** The table describes
  "runs completing without abort/stage failure" and says the old package never computed it. The
  run layer computes it per run only: a document counts as a success when its final outcome is
  `ok`, `no_extraction` or `unreadable`, and as a failure when it ended in an error or has no
  final event; documents on `run_doc_ids` (`_run`) are not documents. With no document it is
  missing (`no_document`).
- **The two rates carry an exact interval.** The old figures were bare proportions. The run
  layer attaches to `success_rate` (finished documents of n) and to every `error_rate` row (calls
  not completed of n, per run and per (agent, model)) a two-sided 95% exact Clopper-Pearson
  interval (`statistics.clopper_pearson_interval`, method `clopper_pearson_exact`), its bounds
  rounded outward to 4 decimals so it contains the exact interval and the value. A proportion
  with its n but no interval cannot say how far a small run's rate may be from the true one.
  No other run-layer figure carries an interval in this chunk.
- **Latency figures need a latency on every call.** The table says `e2e_p50` and `e2e_p95` are
  "None when no request has e2e", so the old figures were over the requests that had one. The
  run layer reports `e2e_latency_seconds` (mean), `e2e_p50`, `e2e_p95` and `tokens_per_second`
  only when every call in the scope reports its latency (`tokens_per_second` also needs
  `tokens_out`); otherwise each is missing (`not_reported_by_backend`). `tokens_per_second` is
  the mean over calls of each call's `tokens_out` over its latency in seconds, where the table
  describes `completion_tokens / e2e latency`; a call whose latency is 0, or so small that its
  seconds round to 0, has no rate (`zero_latency`), not the table's "None when e2e ≤ 0" for the
  figure alone.
- **A value too large for a float is missing, never inf.** A call's rate, or a sum or mean of
  finite values over the calls, that does not fit a float makes the figure missing:
  `price_out_of_range` for a cost figure, `value_out_of_range` for any other. Call and token
  counts are summed as exact integers and turned into a float once.
- **One reason per figure.** When the calls of a figure miss values for different reasons, the
  figure names one, the first present in `MISSING_REASON_PRIORITY` (`card.py`), never a joined
  list, so a reason is always one token a report can count.

## Intended difference: a Decisions API call is priced on its input tokens only (#49)

`estimated_cost_usd` for a model the v2 price sheet marks `billing: input_only` (every priced
model of OpenRouter's Decisions API catalog, called through `/api/alpha/decisions`) is its prompt
tokens times the input rate. Its output count is neither charged nor needed: a decisions call
whose record lacks `tokens_out` is priced, where a chat call is missing with
`not_reported_by_backend`. The sandbox's sheet already priced these models input only (output
rate 0), so no number changes for a call that reports both counts; only the missing-output case
does. A v1 sheet bills input and output as before. With no output count and a model the sheet
does not list (or none recorded), the reason stays `not_reported_by_backend`, as on develop and in
`MISSING_REASON_PRIORITY`: an earlier draft of this change named `no_price_for_model` there, and
the second review of D5 part 2a restored develop's order (pinned by
`test_a_missing_output_count_is_named_before_an_unknown_model`).

## New (document outcomes and the archive gate's rates, D6, #50)

`grade_run` is new output; no earlier score moves. It ports the sandbox archive gate's outcomes
(`job/gate.py` at `93f298c`) and its utility weights (`autoresearch/scoring.py`
`UtilityWeights`) from the descriptions in `docs/plans/2026-11-18-launcher-inventory.md`
(sections 2.6 and 2.7): the old code is not in this repository and was not run, so every rule
below is a port from that description, not a checked parity. The rules that decide its numbers:

- **Per slice, never pooled.** Each document is graded once on the trusted slice (gold and
  ground truth) and once on silver (ADR-0026); the sandbox graded one pooled label set.
- **Rule order.** Crash (an error final event, no final event, or a route value the selectors
  do not name), then review, then, for an archive: unscorable (fewer labelled fields on the
  slice than `measures.outcome.min_labelled_fields`), class mismatch, below the quality bar,
  correct. Unscorable comes before the class check so that every correct or wrong verdict rests
  on the slice's labels; the sandbox's own order between the two was not checked.
- **A class mismatch is a wrong archive** (owner ruling, 2026-12-07). An archived document
  whose predicted class is not its labelled class (an unread class included) is `wrong` with
  `classification:wrong_class`, so it counts in `wrong_archive_rate`, its Wilson upper bound,
  `document_utility` (the wrong weight) and the counts, whether or not the class label tier is
  published. The ruling narrows the 2026-12-06 ruling on #48 (results resting on class labels
  stay missing until that tier is published) for the outcomes and the archive gate only;
  `score_run`'s `accuracy` and `f1_macro` rows stay missing. So that no trusted row claims a tier
  it lacks, while the tier is unpublished the verdict's tiers are the slice's field tiers alone,
  the document is flagged `class_tier_unpublished` (in its dict and the report hash), and the
  report counts the flagged wrong verdicts per slice (`wrong_class_unpublished_tier`, a body key
  beside `not_graded`, and the method of that name, per class too; the rows themselves are
  unchanged, so the metric table's check is unchanged). Once the tier is published (read at call
  time through `score_run`'s seam, `mailroom_dojo.runs.score.CLASS_LABEL_TIER`, and recorded in
  the report as `class_label_tier`) the mismatch is `wrong` on that tier's own slice, its tiers
  naming the class label's tier, and `unscorable` with `classification:tier_off_slice` on the
  other slice. A class match is not checked against the tier.

  *Superseded rule, dated note (2026-12-07):* from the first D6 commit until this ruling, a class
  mismatch was `unscorable` with `classification:tier_unknown` while the tier was unpublished,
  chosen as the bucket that makes no claim; its cost was that a run's wrong-archive rate left out
  its misclassified archives. The owner ruled that the wrong-archive rate must track them, so
  that cause token is gone. On the synthetic whole-run fixture of `test_outcome.py` the trusted
  wrong-archive rate moves from 1/2 (0.5) to 2/3 (0.6667), its Wilson upper bound to 0.9386 and
  the mean utility from -0.3214 to -0.4643. No released score moves: D6 was not on `main`.
- **A route the selectors do not name is a crash** (`mechanism:unmapped_route`), counted and
  visible, never silently an archive or a review.
- **Cause codes.** `mechanism:` (crashed, no final event, unmapped route), `review:` (the first
  recorded review cause, else `unstated`), `labels:too_few_fields`,
  `classification:tier_off_slice`,
  `classification:wrong_class`, and for a below-bar archive `format:contract`,
  `format:no_extraction` or `capability:below_bar` (the old `classify_extraction_failure`:
  format against capability). The sandbox's cause precedence (`gate_causes.py`
  `primary_cause`, mechanism first, with judge, input and per-field-type causes) is not ported:
  the judge and per-field-type causes need the oversight events and the review cause families,
  the follow-up chunk of #50.
- **Review causes are a closed vocabulary.** The route selectors carry the vocabulary of cause
  tokens (`LEGACY_ROUTES`: the 30 keys of the dictionaries package's `review_causes`, version
  2); a recorded cause string outside it is read as `unlisted` (so `review:unlisted`), never
  copied, and a non-string is dropped. The decision-point composite
  `decision_point:<slot>:<cause>` is not a key there, so it reads as `unlisted` too.
- **Utility.** Each outcome's weight is read from the registry (review -0.25, unscorable 0,
  wrong -1, crash -1, as the inventory records `UtilityWeights`); a correct archive earns its
  weight (1.0) times its document score. That scaling is **inferred**, not read: with weight 1
  per correct archive, v1's counts (6, 5, 7, 7 and 5, 5, 8, 7, 25 documents each) give mean
  utilities of -0.090 and -0.130, not the recorded -0.101 and -0.140; scaling by the score fits
  both when the correct archives' mean scores are about 0.954 and 0.950 (both above the 0.90
  bar), which no stored number here confirms. `judge_error -1` waits for the judge's events.
- **Bounds.** `wrong_archive_rate`, `correct_archive_rate` and `review_rate` carry an exact
  two-sided 95% Clopper-Pearson interval (from `clopper_pearson_upper`, rounded outward), as
  #50 asks. `wrong_archive_upper95` stays the Wilson 95% upper bound the metric table defines
  and the sandbox gate printed, so that number keeps its meaning; whether it should become the
  exact bound is an owner question (a table change with its own version bump).
- **Denominators.** Graded documents are those in a scored bucket of the scorecard (labelled,
  verified, readable or zeroed); the rest are counted in `not_graded` by bucket.
  `review_rate` divides by every document of the run, graded or not, as the metric table's
  inclusion says ("every document of the pool"); a document with no final event or an unmapped
  route counts as not reviewed, and a per-class row groups documents by labelled class, so an
  unlabelled document counts in the run's row only. `correct_archive_rate` and
  `document_utility` divide by the slice's graded documents and are missing only when none of
  them has a label on the slice (a run that archived nothing still has them: 0.0, and the mean
  weight); their `n` counts every graded document of the slice whatever its labels there (a
  review, a crash or an unscorable archive with no label on the slice is in it); `wrong_archive_rate` and `wrong_archive_upper95` divide by the slice's scorable
  archives (correct plus wrong) and are missing when there is none.
- **Label status.** Each label row states the status the scorecard gave the fields it rests on
  (their `per_field_scores` rows on the slice, combined), plus the class label's status for a
  class verdict (`CLASS_LABEL_STATUS` of its tier, public in `mailroom_dojo.runs.score`; `mixed`,
  a label of unknown status, while the tier is unpublished, so a row counting a class mismatch
  never reads as cleanly `gold` or `hub`); a silver row whose labels are all interim says
  `interim`, not `mixed`.
  A missing row keeps the fail-closed `unverified` only when the slice has no labelled graded
  document; when the slice has labels and only the scorable archives are missing, the two
  wrong-archive rows state those labels' status and tiers (2026-12-08, #118 bot review). Known
  limit, deferred: a document's status comes from its class's combined `per_field_scores` rows,
  so a row can read `mixed` where its own documents are uniform (never cleaner than they are);
  a per-document status needs the scorecard to carry each field's label status.
- **Class-label basis of each row** (2026-12-07, #50 second review). The measure cannot carry it
  (`review_rate` is a structural row with no tiers, so a labelled status there is refused), so
  each `OutcomeRow` states it: `class_label` is `unread` when nothing in the row rests on a class
  label (the run's `review_rate`, and a run row with no class-mismatch verdict), else the class
  label's tier, or `unpublished` while `CLASS_LABEL_TIER` is None; every per-class row reads the
  class label, since it groups documents by it, `review_rate` included. `wrong_class_unpublished_tier`
  counts the row's wrong verdicts that rest on a class label of unpublished tier. A headline
  shows the measures only, so it shows such a rate at status `mixed`; the row's fields say why.
- **The bars live in the threshold registry.** The quality bar, the scorable-field minimum and
  the utility weights are registry entries (`config/thresholds.yaml`, `measures.outcome.*`,
  provisional), which replace the planned `config/clients/<client>/bars.yaml` (threshold
  method design, decision 5: every decision number lives in one registry; #50 item 1). The
  older plans that name `bars.yaml` carry a dated note saying so.
- **Not reproduced here.** The design's proof (v1: 6, 5, 7, 7 and 5, 5, 8, 7, mean utility
  -0.101 and -0.140; slice-100 r2: 40 of 55 wrong archives, 9 of 95 reviews) needs the stored
  run folders, which are not in this repository, and the label snapshot the sandbox scored
  them against. It is the follow-up chunk of #50; every difference it finds goes here.

## Intended difference: entity names are grounded as phrases (owner ruling 2026-12-07, #113)

- **The factuality audit grounds an entity name only as a phrase.** The old Dojo grounded every
  predicted value whose content tokens were at least `audit.token_coverage` (0.7) present
  anywhere in the document, so a long name with one word swapped for a word found elsewhere
  was grounded. A field named in the profile's new `audit.phrase_fields` is now grounded only
  when `phrase_support` (`normalization/text.py`: its words together and in order, or the best
  difflib ratio over the document runs that share the most tokens with it) reaches
  `audit.phrase_cutoff`. Every other field keeps token coverage, and dates keep their own rule.
- The mailroom profile lists the seven entity-name fields (`entity_name`, `insured_party`,
  `insurer`, `parties`, `recipient`, `sender`, `signatories`) at 0.94, fitted on calibration
  ground truth by `docs/label-roadmap/2026-12-07/`. Other `name`-typed fields (`keywords`,
  `status`, `governing_law`, undeclared keys under `unmapped_fields: heuristic`) do not move.
- What moves: `verified_in_doc`, `true_items`, `verified_precision`, `hallucinated` and
  `hallucination_rate` of those seven fields' audits, and so `audit_support` and
  `overall_verified_precision`, for a prediction that does not match the label. They can move
  either way: down when its words are in the document but not as a phrase, up when a
  near-spelling inside a name reaches the cut-off while under 70% of its tokens are in the
  document (`Acme Mutal Insurance` in a text naming `Acme Mutual Insurance Company`). Field
  scores do not move.
- Never looser than token coverage on a value with no content tokens (stopwords only, such as
  "of the"): it is not grounded, as under token coverage. A value of more than 32 tokens
  (`audit.phrase_max_tokens`) or 256 characters (`audit.phrase_max_chars`) is grounded only as an
  exact phrase, which bounds the work.
- **Every number of the rule is in the profile** (PR #113 bot review). The search limits were
  constants in code: the token and character caps, the 64 runs compared
  (`audit.phrase_candidates`) and the runs one token shorter or longer than the value
  (`audit.phrase_run_slack`: 1). They are audit keys now, at the values the code held, so no
  score moves; each enters the content hash, and each is registered as provisional in
  `config/thresholds.yaml`. The cut-off lost its code default of 1.0: a profile naming
  `phrase_fields` must set `phrase_cutoff` and every limit, or it is refused. A field only a row
  variant adds may now be named in `phrase_fields` (it was refused as undeclared), and a field a
  variant overrides to a date is refused like any date field.
- **Known limitation.** The ratio counts characters, so on a long name a swapped two-letter word
  can stay above 0.94 ("First National Bank of the West Coast Region" against "... Bank in the
  West Coast Region": 0.955). The fit's near misses swap words of three letters or more, so the
  rates in `docs/label-roadmap/2026-12-07/README.md` do not measure it; that README names the fix
  that would need its own fit.
- Parity: the differential extraction corpus pins the old Dojo, so
  `tests/test_differential_extraction_parity.py` takes every `phrase_*` audit key out of its
  profile variant; with them in, `score_extraction` cases move. No golden case moves.
- A profile without `phrase_fields` hashes as before (the phrase keys enter the canonical form
  only when it is set).
- Scoring profile `version` `2026-12-03` to `2026-12-07`; content hash
  `afe8350d668d6289e1ac180d4b6482be5b430188e76c51811daec4d8da913199` before,
  `1055aa14a3247ed3b671f28ace93c35302421675e049f9c45132b01297dfb889` after (the phrase cut-off
  and the four search limits; `c8378779dcc291479a7315169662c20ee1a1d9eec7805983c9b6ca6bde16ca47`
  before the limits moved into the profile, earlier in #113).
