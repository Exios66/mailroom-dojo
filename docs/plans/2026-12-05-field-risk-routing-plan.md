# Field risk score for routing and review: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development
> (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use
> checkbox (`- [ ]`) syntax for tracking.

**Goal:** Measure how well a score routes (stage 1), then build and test, offline and with no
model call, a per-field risk score that can route better than the self-reported
`specialist_confidence` (stage 2a).

**Architecture:** Stage 1 adds a pure risk-coverage module to `mailroom_dojo.statistics` and
reports AURC beside AUROC wherever the fit already runs its signal check. Stage 2a adds a
`mailroom_dojo.field_risk` subpackage: per-field features computed from the extracted value and
the document text only, a document-grouped cross-fitted logistic regression with isotonic
recalibration (numpy and scipy, no new dependency), and a study command that compares
`field_risk` with `specialist_confidence` per class. Stages 2b, 2c and 3 are planned only after
the study's numbers exist (Part C).

**Tech stack:** Python 3.11, numpy, scipy (already dojo dependencies), PyYAML, pytest,
hypothesis.

**Spec:** `docs/plans/2026-12-05-field-risk-routing-design.md` (approved by the owner,
2026-12-05). Read it with this plan.

## Global constraints

- Fitting reads label tiers `gold` and `ground_truth` only, on split `calibration` only
  (`fit.FIT_TIERS`, `fit.FIT_SPLIT`); silver is reported in its own rows; `heldout` and
  `heldout-retired` documents are refused and named by row number, never read.
- No feature function takes, or can reach, the expected (label) value.
- No document text, extracted value or model free text in any output file, report, log or
  event: features are numbers and tokens.
- No model call anywhere, in code or tests. No new dependency.
- Same inputs give byte-identical outputs: seeds from `method.seed`, folds from
  `method.folds`, stable sorts, no clock, no global state (`tests/test_no_global_state.py`
  refuses `lru_cache`).
- Package boundaries: `dojo` imports `common`, `record` and `labels` only.
- Tuning is configuration: every number lives in `config/thresholds.yaml` or a config file it
  registers (`tests/test_thresholds_registry.py`).
- A field is **correct** when its Dojo field score is at or above the high end of
  `scoring.ambiguous_band` (0.85 today, provisional); an ambiguous field counts as not correct.
  A field the label says is absent and the extraction leaves empty is correct.
- Every field of the document's effective schema is a key field (owner, 2026-12-05).
- Each PR follows `.claude/rules/pr-flow.md`: local gate, one fresh Opus `pre-pr-reviewer`,
  draft PR, owner's merge go-ahead.

## Review focus

1. **Label leakage.** A feature that reads the expected value would make the score look perfect.
   Task 5 pins that no feature function accepts it and that changing the expected value changes
   no feature.
2. **Fields of one document split across folds.** Fields of one document are correlated; if
   they land in different folds the out-of-fold numbers are optimistic. Task 6 pins that every
   fold holds whole documents.
3. **Tied scores.** Self-reported confidence is heavily tied (many 0.95s). AURC must not depend
   on input order. Task 1 pins permutation invariance.
4. **Absent and list fields.** A `None` value, an empty list and a list field must give defined
   features, never an error. Task 5 pins each.
5. **One-outcome or tiny classes.** A class whose rows are all correct, or below
   `method.min_documents` documents, gives `too_few` or `None`, never a crash or a fitted
   model. Tasks 1 and 6 pin these.

---

## Part A: stage 1, routing-quality measures (one PR)

### Task 1: Risk-coverage curve and AURC

**Files:**
- Create: `packages/dojo/src/mailroom_dojo/statistics/risk_coverage.py`
- Modify: `packages/dojo/src/mailroom_dojo/statistics/__init__.py` (export the three names)
- Test: `packages/dojo/tests/test_statistics_risk_coverage.py`

**Interfaces:**
- Produces: `CoveragePoint(coverage: float, risk: float, automated: int)` (frozen dataclass);
  `risk_coverage_curve(scores: Sequence[float], correct: Sequence[bool]) -> list[CoveragePoint]`;
  `aurc(scores: Sequence[float], correct: Sequence[bool]) -> float | None`;
  `optimal_aurc(correct: Sequence[bool]) -> float | None`.

Definition: sort by score descending. Cut points lie only between distinct scores, so a tied
group enters together; the curve has one point per distinct score. `aurc` is the mean, over
positions `k = 1..n`, of the risk (errors among the automated / automated) at the cut point
that includes position `k`, so each member of a tied group takes the group's end risk.
`optimal_aurc` is the same quantity for a perfect ranking (all correct first). Empty input,
or all one outcome, gives `None` for `aurc` and `optimal_aurc` (matching `auroc`).
A NaN or infinite score raises `ValueError` (as `signal_check._finite`).

- [ ] **Step 1: Write the failing tests**
  - `test_aurc_hand_case`: scores `[0.9, 0.8, 0.7, 0.6]`, correct `[T, T, F, T]` gives
    `(0 + 0 + 1/3 + 1/4) / 4 == 0.1458333…` (`pytest.approx`, rel 1e-12).
  - `test_aurc_ties_take_group_end_risk`: scores `[0.95, 0.95, 0.95, 0.5]`, correct
    `[T, F, T, T]` gives `(1/3 * 3 + 1/4) / 4`.
  - `test_aurc_permutation_invariant` (hypothesis): shuffling paired inputs never changes
    `aurc`.
  - `test_perfect_ranking_equals_optimal` and `test_reversed_ranking_is_worst` (hypothesis
    over lists with both outcomes): `aurc(perfect) == optimal_aurc`, and
    `aurc(reversed) >= aurc(any order)`.
  - `test_one_outcome_gives_none`, `test_empty_gives_none`, `test_nan_score_raises`.
  - `test_curve_points`: the hand case gives coverages `[0.25, 0.5, 0.75, 1.0]` and risks
    `[0, 0, 1/3, 1/4]`.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest packages/dojo/tests/test_statistics_risk_coverage.py -q`,
  expect import errors.
- [ ] **Step 3: Implement** the four names in `risk_coverage.py`, pure, with a module
  docstring that cites the design and paper section 4.3.
- [ ] **Step 4: Run** the same command, expect all passed. Show one mutation (sort ascending)
  turns `test_aurc_hand_case` red, then restore.
- [ ] **Step 5: Commit** `feat(dojo): risk-coverage curve and AURC`.

### Task 2: AURC beside the signal check in the fit and its report

**Files:**
- Modify: `packages/dojo/src/mailroom_dojo/statistics/cost.py` (the class fit result near
  line 345 and where `signal` is built near line 416)
- Modify: `packages/dojo/src/mailroom_dojo/statistics/band.py` (`BandFit` near line 262 and
  its construction near line 503)
- Modify: `packages/dojo/src/mailroom_dojo/fit.py` (`SCHEMA` to `mailroom.thresholds_fitted/v3`;
  add `mailroom_dojo/statistics/risk_coverage.py` to `CODE_FILES`)
- Modify: `packages/dojo/src/mailroom_dojo/fit_report.py` (an `AURC (optimal)` column after the
  AUROC column in both the cutoff and band tables)
- Modify: `packages/dojo/README.md` ("The threshold fit": one paragraph on AURC; the module
  list line for `statistics/`)
- Test: `packages/dojo/tests/test_fit.py`, `packages/dojo/tests/test_fit_report.py`

**Interfaces:**
- Consumes: `aurc`, `optimal_aurc` (Task 1).
- Produces: every class fit and band fit carries `aurc: float | None` and
  `aurc_optimal: float | None`, computed on exactly the rows and the "safe to archive" outcome
  its signal check uses (`cost._safe_to_archive`); the fitted file's schema id is `v3`.

- [ ] **Step 1: Failing tests.** `test_fit_records_aurc_on_signal_rows` (a synthetic rows
  file whose AURC is hand-computed: the fitted class entry has that `aurc` and
  `aurc_optimal`); `test_band_fit_records_aurc`; `test_report_prints_aurc_column`;
  `test_fitted_schema_is_v3`.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest packages/dojo/tests/test_fit.py packages/dojo/tests/test_fit_report.py -q`,
  expect failures.
- [ ] **Step 3: Implement.** Report only: no cutoff, basis or gate changes. A class with no
  signal check (too few rows) carries `None`. As built (PR #92): every entry carries the AURC
  of the rows its signal check read, so a cutoff class below `min_documents` carries the
  pool's (basis `pooled`) and a band subclass that borrows its class's band carries the
  class pool's (the report marks it `pool:`); `None` only where those rows hold one outcome.
- [ ] **Step 4: Run** the package suite `.venv/bin/python -m pytest packages/dojo/tests -q`
  and `make lint`; expect all passed. Mutation: compute AURC on all rows instead of the
  signal rows, see `test_fit_records_aurc_on_signal_rows` go red, restore.
- [ ] **Step 5: Commit** `feat(dojo): report AURC beside each signal check`.

### Task 3: Measure rows

**Files:**
- Modify: `packages/dojo/src/mailroom_dojo/measures/metrics.yaml`
- Test: the existing `packages/dojo/tests/test_measure.py` and `test_metric_table.py`

Add `routing.aurc` and `routing.aurc_optimal` rows (built as `routing_aurc` and
`routing_aurc_optimal`: metric ids take no dots), per decision point, class and subclass,
lower is better for `routing.aurc`, label tiers gold and ground truth in the headline and
silver apart, citing the design. Copy the shape of the nearest existing calibration row
(`reviewer_confidence_ece`).

- [ ] **Step 1:** add the rows; **Step 2:** run the two named test files, expect passed;
  **Step 3:** commit `feat(dojo): routing AURC measure rows`.

**Part A done means:** the PR's evidence holds the fit report on the committed synthetic
fixture (as built, PR #92: the report's AURC column is checked by `test_report_prints_aurc_column`
instead, and a rendered excerpt is listed as not verified), the mutation outputs, `make check` exit 0, and the wiki and tracker updates of
`pr-flow.md`. The baseline AURC of `specialist_confidence` on real calibration rows waits for
Task 9 (the rows are not in the repository).

---

## Part B: stage 2a, the field risk study (one PR)

### Task 4: Field risk rows

**Files:**
- Create: `packages/dojo/src/mailroom_dojo/field_risk/__init__.py`, `field_risk/rows.py`
- Test: `packages/dojo/tests/test_field_risk_rows.py`

**Interfaces:**
- Produces: `FieldRiskRow` (frozen dataclass): `doc_id: str`, `doc_class: str`,
  `doc_subclass: str | None`, `field: str`, `field_type: str`, `label_tier: str`,
  `split: str`, `correct: bool`, `specialist_confidence: float | None`,
  `features: Mapping[str, float | None]`; `read_field_risk_rows(path) -> list[FieldRiskRow]`;
  `write_field_risk_rows(rows, path) -> str` (returns the sha256 of the bytes written, through
  `fit.write_text_atomic`); `admit_for_fit(rows, *, splits_path) -> list[FieldRiskRow]`.

`admit_for_fit` reuses `fit.read_splits` and refuses, by row number, a row whose split is not
`calibration`, whose document is held-out or retired, or whose `doc_id`/`field` is not a token;
it drops silver rows (they are kept for the report). Unknown feature names are refused against
`features.FEATURE_NAMES` (Task 5).

- [ ] Steps: failing tests `test_heldout_row_refused`, `test_dev_row_refused`,
  `test_silver_dropped_not_refused`, `test_round_trip_is_byte_identical`,
  `test_unknown_feature_refused`; run, implement, run, commit
  `feat(dojo): field risk rows`.

### Task 5: Features from the value and the document text

**Files:**
- Create: `packages/dojo/src/mailroom_dojo/field_risk/features.py`
- Test: `packages/dojo/tests/test_field_risk_features.py`

**Interfaces:**
- Consumes: `field_scoring.audits.verification_tokens`, `field_scoring.audits.date_grounded_in_document`,
  `field_scoring.audits.verify_list_items` (all existing).
- Produces: `FEATURE_NAMES: tuple[str, ...]` (version-tagged `FEATURES_VERSION = "field-risk-features/v1"`);
  `field_features(value: object, field_type: str, doc_text: str | None, *, token_coverage: float, failed_checks: Collection[str], doc_tokens: int, windows: int | None) -> dict[str, float | None]`.

Features v1 (the design's Grounding, Checks, Field and Document groups; Cited line and Windows
wait for the engine): `present` (0/1), `value_tokens`, `grounded_token_share` (share of
`verification_tokens` found in the text), `grounded_exact` (0/1), `occurrences` (times the
normalised value occurs, capped at 10), `date_grounded` (0/1, dates only, else `None`),
`list_items`, `list_items_grounded_share` (lists only, else `None`), `failed_checks` (count),
one 0/1 per field type in `profile/field_types.py`'s registered set, `log_doc_tokens`,
`windows` (`None` when unknown). `doc_text is None` gives `None` for every grounding feature.

- [ ] Steps: failing tests `test_signature_has_no_expected` (inspect the signature: no
  parameter named `expected`, `label` or `gold`), `test_grounded_value_scores_one`,
  `test_planted_value_twice_counts_two`, `test_absent_value_defined`,
  `test_empty_list_defined`, `test_no_text_gives_none`, `test_feature_names_match_output`;
  run, implement, run, mutation (drop the cap on `occurrences`, a test goes red), commit
  `feat(dojo): field risk features`.

### Task 6: Cross-fitted model and calibration

**Files:**
- Create: `packages/dojo/src/mailroom_dojo/field_risk/model.py`
- Create: `config/field-risk.yaml` (`l2: 1.0`, `doc_score: [product, min]`), registered in
  `config/thresholds.yaml` as `method.field_risk_l2` with `source`/`key` and a reason
- Test: `packages/dojo/tests/test_field_risk_model.py`

**Interfaces:**
- Consumes: `FieldRiskRow` (Task 4), `FEATURE_NAMES` (Task 5).
- Produces: `LogisticModel(feature_names, mean, scale, coef, intercept)` and
  `IsotonicSteps(x: tuple[float, ...], y: tuple[float, ...])` (frozen);
  `fit_logistic(X: numpy.ndarray, y: numpy.ndarray, *, l2: float) -> LogisticModel`;
  `fit_isotonic(scores, outcomes) -> IsotonicSteps`;
  `predict(model, steps, X) -> numpy.ndarray`;
  `cross_fit_class(rows: Sequence[FieldRiskRow], *, folds: int, seed: int, l2: float, min_documents: int) -> ClassRiskFit`
  with `ClassRiskFit(basis: Literal["fitted", "too_few", "one_outcome"], oof: Mapping[tuple[str, str], float], model: LogisticModel | None, steps: IsotonicSteps | None)`.

Rules: one model per primary class; subclass enters as one-hot features. Missing features are
imputed with the training fold's mean plus a 0/1 "missing" indicator per feature. Features are
standardised with the training fold's mean and scale. Logistic regression minimises the L2-
penalised log loss with `scipy.optimize.minimize(method="L-BFGS-B")` from zeros (deterministic).
Isotonic steps by pool-adjacent-violators, fitted on an inner out-of-fold pass within each
training fold. Folds deal **documents**, not fields: sort document ids, shuffle with
`random.Random(seed)`, deal round-robin (as `statistics/band.py` does). Fewer than
`min_documents` documents: `too_few`; all one outcome: `one_outcome`.

- [ ] Steps: failing tests `test_folds_hold_whole_documents`,
  `test_recovers_planted_signal` (one feature equal to the label plus noise: out-of-fold AUROC
  above 0.9), `test_shuffled_labels_have_no_signal` (`signal_check.has_signal` false at the
  registry minimum), `test_isotonic_is_monotone` (hypothesis), `test_too_few_and_one_outcome`,
  `test_same_inputs_same_bytes` (two runs, identical serialised model);
  run, implement, run, mutation (deal fields instead of documents, the fold test goes red),
  commit `feat(dojo): cross-fitted field risk model`.

### Task 7: Document score and the study command

**Files:**
- Create: `packages/dojo/src/mailroom_dojo/field_risk/study.py`
- Modify: `packages/dojo/src/mailroom_dojo/cli.py` (subcommand `field-risk study`)
- Modify: `packages/dojo/README.md` (module list; a "Field risk study" section with the
  command)
- Test: `packages/dojo/tests/test_field_risk_study.py`

**Interfaces:**
- Consumes: Tasks 1, 4, 6.
- Produces: `doc_scores(oof: Mapping[tuple[str, str], float], how: Literal["product", "min"]) -> dict[str, float]`;
  `run_study(rows_path, *, registry_path, splits_path) -> StudyResult`;
  `render_study(result) -> str`.
  CLI: `mailroom-dojo field-risk study --rows <field-risk-rows.jsonl> --out <dir>` writes
  `study.yaml` (numbers, every input's sha256, `FEATURES_VERSION`) and `study.md`.

Per class it reports: documents and fields by tier; out-of-fold AUROC (with `signal_check`
lower bound), AURC and AURC optimal of `field_risk` (product and min) and of
`specialist_confidence`, each against both outcomes (every key field correct; and "safe",
when the rows carry `archive_wrong`), with a paired document bootstrap interval of the AURC
difference (`method.seed`, `method.spend_bootstrap_resamples` draws); calibration error and
Brier of the calibrated field probabilities; and the projected share of documents automated at
the same out-of-fold risk as `specialist_confidence`'s best cutoff. Silver rows get their own
table.

- [ ] Steps: failing tests `test_product_and_min`, `test_study_on_fixture_matches_hand_numbers`
  (a committed synthetic fixture under `packages/dojo/tests/fixtures/field_risk/`),
  `test_study_bytes_repeat`, `test_report_has_no_value_text` (a sentinel value in the fixture's
  text never appears in `study.md` or `study.yaml`); run, implement, run, commit
  `feat(dojo): field risk study command`.

### Task 8: Rows builder from imported runs

**Files:**
- Create: `packages/dojo/src/mailroom_dojo/field_risk/build.py`; CLI subcommand
  `field-risk build-rows --records <dir> --labels <snapshot-manifest> --schema-dir config/clients/mailroom-dataset/extraction-schema --out <rows.jsonl>`
- Test: `packages/dojo/tests/test_field_risk_build.py`

**Interfaces:**
- Consumes: `mailroom_record` read API for imported records (`origin="imported_sandbox"`,
  ADR-0006: text as the `original` blob, the final extraction); `mailroom_labels` effective
  schema (`effective_schema(doc_class, subclass, schema_dir=...)`) and the snapshot's field
  labels with tiers; `field_scoring.extraction.score_extraction(..., schema=..., expected_tiers=...)`
  for `correct`; Task 5 for features.
- Produces: one `FieldRiskRow` per (document, field of its effective schema).

`correct` comes only from `score_extraction`; features only from Task 5, which never sees the
expected value. A record without the text blob gets `None` grounding features and is counted in
the build summary.

- [ ] Steps: failing tests on a synthetic imported record written with `mailroom_record`'s
  importer in `tmp_path`: `test_one_row_per_effective_field`, `test_correct_from_scorer`,
  `test_missing_text_counted`; run, implement, run, commit
  `feat(dojo): build field risk rows from imported runs`.

### Task 9: The study run (operational, the owner's computer, no model calls)

Not code. Preflight first, and stop with a report if any check fails:
1. Stored sandbox runs that cover runbook-v2 **calibration** documents exist on the owner's
   computer, with their text. If they do not, producing them is a paid run and needs the
   owner's approval: stop and ask.
2. The label snapshot pinned by the client profile gives gold or ground-truth field labels for
   at least `method.min_documents` calibration documents in at least one class.

Then, through a Remote Control session in the owner's sandbox folder: import the runs, run
`field-risk build-rows`, run `field-risk study`, and bring back only `study.yaml` and
`study.md` (numbers and tokens) to the project files. The rows file stays on the owner's
computer.

**Part B done means:** the PR carries Tasks 4 to 8 with their evidence, and the study's
numbers per class (with the commit and inputs' hashes) go to the owner with a recommendation
for Part C.

---

## Part C: planned after the study (not detailed here)

| Stage | Starts when | Rough shape |
|:--|:--|:--|
| 2b `field_risk` as a routing score | the study shows, for a class, an AURC difference whose upper bound is below 0 on the "safe" outcome | fitted file `config/field-risk-fitted.yaml`; registry `score: field_risk` per class by owner edit; a written engine contract and the Dojo reference implementation. Open point: the engine imports `record` only, so feature code it needs moves to `common` or is re-implemented and tested against the reference. |
| 2c desk risk view | 2b's fitted file exists | per-field risk numbers on the case; ordered view; `policy.field_risk.mark_below` (owner-set, provisional); one-action approve of unmarked fields; minutes from claim to resolve events; QA misses in unmarked fields |
| 3 agreement call | after 2b, a class's review rate is still above the owner's target | cost estimate per million documents, then the owner's approval at the spend gate |

Each gets its own plan, written against the study's numbers.

## Tracking

Issue #91 (L6 on tracker #54) carries both parts; its live-work row on #54 was claimed on
2026-12-05 before any code. Each part's merge is recorded on #91, #54 and #45 with its
evidence; #91 closes only when both parts' evidence is linked.
