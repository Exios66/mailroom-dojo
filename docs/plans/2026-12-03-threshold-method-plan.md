# Threshold Method Implementation Plan

**Decision records:** [ADR-0011](../adr/0011-label-tiers-gold-ground-truth-silver.md) (limits fitting to gold and ground truth), [ADR-0012](../adr/0012-the-gold-gate-and-the-labeling-benchmark.md) (adds the gate's numbers to the registry as policy entries). The registry and fit method have no decision record of their own yet.

> **Amended 2026-12-03.** `2026-12-03-gold-gate-and-subclass-schemas-design.md` adds policy entries to the registry and restricts fitting to gold and ground truth labels (ADR-0011). See `docs/plans/README.md` for what is current.

> **Update 2026-12-04.** The integration's section 11 (`docs/plans/2026-12-03-design-integration.md`) lists the later scoring requirements. Task 1 is on `main` (#61, `b325bb7`: the registry, schema `mailroom.thresholds/v1`, with the `gold_gate.*` entries; #68 moved it to v2), the fit tasks too (#67, `fcb8a0e`), and the judge band per class and subclass (#68, `bb8414b`). The owner decided on 2026-12-04 that the fit reads `calibration` (Q3 stands): the fit and the band fit on `main` read it.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One registry of every number the workspace decides with, and one fit command that
picks the fitted ones by minimising expected cost, cross-fitted on the calibration set (owner ruling Q3; the plan first said dev), writing a hashed file
that runs pin.

**Architecture:** The registry loader is domain-free and lives in `mailroom_common`, so every
package (dojo, desk, engine) reads numbers the same way. The cost-minimising cutoff, its
cross-fit and the sweep live in `mailroom_dojo.statistics.cost` beside the existing calibration
functions. The fit command (`mailroom-dojo fit`) is the Dojo's first console script; it reads
fit rows from a JSONL file until the Dojo's outcome layer (D6) can produce them from sealed
records.

**Tech Stack:** Python 3.11, pydantic (through `mailroom_common.config`), PyYAML, pytest,
hypothesis.

**Spec:** `docs/plans/2026-12-03-threshold-method-design.md` (approved 2026-12-03).

**Integration (2026-12-03, proposed, for the owner):** `docs/plans/2026-12-03-design-integration.md` asks Task 1 for a `reproduced`
registry section for the `legacy` lineage, puts the fitted-file reader (not the writer) in
`mailroom_common.thresholds` so the engine can read it without importing the Dojo, adds
`agent_models` to the fitted file's `inputs` (Task 5), and records the owner's split decision: the fit
reads `calibration`, not `dev` (its Q3, decided 2026-12-03); the test split is `heldout`.
Its section 10 adds review findings for Tasks 2, 3, 5 and 6: F19 (`FitRow` gains the decision
point), F20 (`ClassFit` gains the unscorable count and the missed-field rate with its bound) and
F21 (each fitted input records its source, so `--check` can recompute it).

## Global Constraints

- Every owner-set entry has a non-empty `reason`; the loader refuses one without it.
- `provisional: true` entries are printed as provisional in every report that uses them.
- Provisional costs: `wrong_archive` 20, `missed_key_field` 2, `dollars_per_review` 1.5; review
  is the unit (1). Sweeps: `[5, 10, 20, 50, 100]`, `[0.5, 1, 2, 5]`, `[0.5, 1, 1.5, 3, 5]`.
- Method: `folds` 5, `seed` 42, `confidence` 0.95, `min_documents` 60 (provisional).
- Ties in the cost search go to the higher cutoff (more review).
- Rates are reported only out of fold, with Clopper-Pearson bounds at `confidence`.
- A class below `min_documents` takes the pooled cutoff (`basis: pooled`); one whose pooled
  cutoff archives nothing correct is `basis: review_all`.
- `config/thresholds-fitted.yaml` is written only by the fit command; the same inputs give
  byte-identical output.
- The test split never feeds a fit.
- No real model call in any test; tests use `tmp_path`; they pass under `-n auto`.
- Package boundaries: `mailroom_common` imports nothing of ours; `dojo` imports `common`,
  `record` and `labels` only.

## Review Focus

1. A class with zero scorable documents, or with documents but no correct archive at any
   cutoff: the fit must say `review_all`, never crash or emit a cutoff of 0.
2. All documents with the same score: one candidate cutoff; the tie rule must still give a
   deterministic answer.
3. A `source` entry whose file was edited after the registry: the loader names the entry and
   both values.
4. Rows file order shuffled: identical fitted bytes (the fit sorts by document id before
   folding).
5. A cost of 0 for `missed_key_field` or a sweep containing the current value: the sweep keeps
   working, and the current value's row equals the main fit.

---

### Task 1: Registry loader and the first registry

**Files:**
- Create: `packages/common/src/mailroom_common/thresholds.py`
- Create: `config/thresholds.yaml`
- Test: `packages/common/tests/test_thresholds.py`, `tests/test_thresholds_registry.py`

**Interfaces:**
- Produces:
  - `load_registry(path: str | Path) -> Registry` (pydantic `ConfigModel`): sections `costs`,
    `method`, `fitted`, `measures`, `policy`, `targets`.
  - `Registry.value(entry_id: str) -> float | list[float]` for owner-set ids (dotted, for
    example `costs.wrong_archive`, `measures.scoring.list_match_threshold`).
  - `Registry.provisional_ids() -> list[str]`
  - `check_sources(registry: Registry, root: Path) -> list[str]`: one message per `source`
    entry whose file value differs, empty when all match.
  - `registry_sha256(path) -> str` (`sha256_file`).

- [x] **Step 1: Write failing tests** in `packages/common/tests/test_thresholds.py`:
  `test_owner_set_entry_without_reason_is_refused` (raises `ConfigError` naming the id),
  `test_provisional_ids_lists_marked_entries`, `test_unknown_section_is_refused`,
  `test_source_mismatch_names_entry_and_both_values` (tmp files), `test_fitted_entry_needs_per_fit_score`.
- [x] **Step 2: Run** `.venv/bin/python -m pytest packages/common/tests/test_thresholds.py -q`. Expected: FAIL (import error).
- [x] **Step 3: Implement** the loader with `mailroom_common.config.load_config`. A `source`
  entry reads its file with strict YAML and a dotted `key` (for example
  `thresholds.list_match_threshold`).
- [x] **Step 4: Write `config/thresholds.yaml`** with the design's section 2 content. Use these real entries:
  - `costs` and `method` from Global Constraints;
  - `fitted.route.archive_cutoff` and `fitted.route.judge_band` (`per: class`, `fit: cost_min`, `score: specialist_confidence`);
  - `measures` for each numeric leaf of `config/clients/mailroom-dataset/scoring.yaml` (`thresholds.ambiguous_band`, `thresholds.list_match_threshold`, `audit.token_coverage`, `presence.embedding_threshold`, `embedding.rescue_below`), each with a `source`;
  - `policy.desk.sample.rate` with `source: config/review/default.yaml`;
  - the core extraction design's evidence rules and admission bars as `policy.core_extraction.*`, provisional, `source` the design (a value, not a file key: `source_doc`);
  - `targets: {}`.

  Every reason is one line. Where none was ever recorded, write "set by hand before the threshold method; review at the baseline" and mark it provisional.
  *As built (2026-12-04):* the evidence rules have since moved into `config/clients/mailroom-dataset/extraction-schema/evidence-rules.yaml`, so the `policy.core_extraction.*` evidence-rule entries use `source` and `key` on that file; only the admission bars, and the gold gate design's `policy.gold_gate.*` numbers (header note), use `source_doc`.
- [x] **Step 5: Workspace test** `tests/test_thresholds_registry.py`: the committed registry
  loads, `check_sources` is empty, and every numeric leaf in the two named config files is
  registered (a new number added there without a registry entry fails).
  *As built (2026-12-04):* the test covers six files, not two: the scoring profile, `config/review/default.yaml`, the evidence rules file and the derivation rules file (`config/clients/mailroom-dataset/extraction-schema/derivation-rules.yaml`, whose three subclass numbers and eight family and calibration numbers are read from there; its calibration grids, seed and resample count are exempt as method inputs). It also covers the field contracts (`contracts.yaml`, whose urgency credits are registered) and the overlay import settings (`overlay-import.yaml`, whose excerpt cap is exempt as a public-safety cap, not a decision). The per-cause SLA hours of the review policy stay exempt, an open question. The headers of the evidence rules and derivation rules files still say their numbers move into the registry; those files are pinned by sha256 in every derived schema version, so their prose is left as is and this note is the record. Numbers held in code (the date credits, the near-date window and the money tolerance in `mailroom_dojo/field_scoring/scalar_scorers.py`) are not registered yet, a follow-up.
- [x] **Step 6: Run** both test files and `make lint typecheck spell`. Expected: PASS; quote each exit code.
- [x] **Step 7: Commit** `feat(common): the threshold registry and its first entries`.

### Task 2: The cost-minimising cutoff

**Files:**
- Create: `packages/dojo/src/mailroom_dojo/statistics/cost.py`
- Test: `packages/dojo/tests/test_statistics_cost.py`

**Interfaces:**
- Produces:
  - `FitRow` (frozen dataclass): `doc_id: str`, `doc_class: str`, `score: float`,
    `archive_wrong: bool`, `missed_key_fields: int`, `spend_usd: float`, `scorable: bool`.
  - `Costs` (frozen dataclass): `wrong_archive: float`, `missed_key_field: float`,
    `dollars_per_review: float` (review is 1).
  - `doc_cost(row: FitRow, archived: bool, costs: Costs) -> float`: archived →
    `wrong_archive*archive_wrong + missed_key_field*missed_key_fields`, else `1.0`; plus
    `spend_usd / dollars_per_review` either way.
  - `cutoff_at_min_cost(rows: Sequence[FitRow], costs: Costs) -> float | None`: candidates are
    the distinct scores plus "above every score" (returned as `None`, meaning review all); a row
    is archived when `score >= cutoff`; the lowest mean cost wins, ties to the higher cutoff.

- [x] **Step 1: Write failing tests:**
  - `test_known_answer`: five rows with scores 0.9 (right), 0.8 (right), 0.7 (wrong), 0.6 (right), 0.5 (wrong), costs 20/2/1.5 and no spend. The answer is 0.8.
  - `test_tie_goes_to_higher_cutoff`.
  - `test_no_correct_archive_returns_none`.
  - `test_all_equal_scores_is_deterministic`.
  - `test_spend_adds_the_same_to_every_cutoff`: spend never moves the cutoff.
  - A hypothesis property: the chosen cutoff's mean cost is no greater than any candidate's.
- [x] **Step 2: Run** `.venv/bin/python -m pytest packages/dojo/tests/test_statistics_cost.py -q`. Expected: FAIL.
- [x] **Step 3: Implement** with one sorted pass (cumulative sums from the top score down), not
  a loop over candidates times rows.
- [x] **Step 4: Run** the test, then mutate: flip the tie rule. `test_tie_goes_to_higher_cutoff` must go red. Restore it.
- [x] **Step 5: Commit** `feat(dojo): the cost-minimising cutoff`.

### Task 3: Cross-fit, pooling and bounds

**Files:**
- Modify: `packages/dojo/src/mailroom_dojo/statistics/cost.py`
- Test: `packages/dojo/tests/test_statistics_cost.py`

**Interfaces:**
- Consumes: `cutoff_at_min_cost`, `clopper_pearson_upper` (calibration).
- Produces:
  - `ClassFit` (frozen): `doc_class`, `cutoff: float | None`, `basis: Literal["fitted", "pooled", "review_all"]`, `n`, `archived`, `wrong`, `reviewed`, `missed_key_fields`, `mean_cost`, `wrong_rate`, `wrong_rate_upper`, `review_rate`, `review_rate_upper`.
  - `cross_fit_by_class(rows, costs, *, folds, seed, confidence, min_documents) -> list[ClassFit]`, sorted by class. All counts and rates are out of fold. Rows are sorted by `doc_id` before a `random.Random(seed)` shuffle. Unscorable rows are excluded and counted separately (`unscorable`).

- [x] **Step 1: Write failing tests:**
  - `test_rates_are_out_of_fold`: a planted row that alone would move the in-sample cutoff does not change its own fold's decision.
  - `test_small_class_uses_pooled_cutoff` (59 rows, then 60).
  - `test_class_with_no_correct_archive_is_review_all`.
  - `test_row_order_does_not_change_the_result`.
  - `test_unscorable_rows_are_counted_not_scored`.
- [x] **Step 2: Run** and expect FAIL.
- [x] **Step 3: Implement.** The final per-class cutoff is fitted on all of that class's rows (or on all rows for `pooled`), while the reported rates come from the folds. As built (PR #67 review): the final basis and signal check use all the class's fitting rows; when that check fails every row is reviewed in every fold (a cautious direction, so those figures are not strictly out of fold); when it passes each fold is also gated on its own training rows.
- [x] **Step 4: Run** the tests. Mutate: fit each fold on all rows. `test_rates_are_out_of_fold` must go red. Restore it.
- [x] **Step 5: Commit** `feat(dojo): cross-fitted cost cutoffs by class`.

### Task 4: The cost sweep

**Files:**
- Modify: `packages/dojo/src/mailroom_dojo/statistics/cost.py`
- Test: `packages/dojo/tests/test_statistics_cost.py`

**Interfaces:**
- Produces: `sweep(rows, costs, sweeps: Mapping[str, Sequence[float]], **fit_args) -> dict[str, list[tuple[float, list[ClassFit]]]]`, keyed by cost name. For each value, that one cost is changed (the others are held) and `cross_fit_by_class` is rerun.

- [x] **Step 1: Failing tests:** `test_sweep_row_at_current_value_equals_main_fit`,
  `test_zero_missed_field_cost_is_allowed`, `test_higher_wrong_archive_cost_never_lowers_the_cutoff`
  (monotonic on a fixed fixture).
- [x] **Step 2–4:** Run red, implement, run green.
- [x] **Step 5: Commit** `feat(dojo): the cost sweep`.

### Task 5: The fitted file, `fit` and `fit --check`

**Files:**
- Create: `packages/dojo/src/mailroom_dojo/fit.py`, `packages/dojo/src/mailroom_dojo/cli.py`
- Modify: `packages/dojo/pyproject.toml` (`[project.scripts] mailroom-dojo = "mailroom_dojo.cli:main"`)
- Test: `packages/dojo/tests/test_fit.py`

**Interfaces:**
- Consumes: `mailroom_common.thresholds.load_registry`, `registry_sha256`, Tasks 2–4.
- Produces:
  - `read_fit_rows(path) -> list[FitRow]` (JSONL; one object per row; unknown keys refused).
  - `fit(registry_path, rows_path, *, inputs: Mapping[str, str]) -> dict`: the fitted
    document has `schema: mailroom.thresholds_fitted/v1` (`v2` since the judge band, PR #68; `v3` since the routing AURC, PR #92); `inputs` (registry sha, rows sha,
    plus caller-given hashes such as `labels_manifest` and `runs`); `costs` (with `provisional`
    flags); `method`; `fitted: {<id>: {<class>: ClassFit as dict}}`; and `sweep`.
  - `write_fitted(doc, path)`: canonical YAML (sorted keys, fixed float format), so bytes are
    stable.
  - `check(path, registry_path, rows_path) -> list[str]`: names each input whose hash moved.
  - CLI: `mailroom-dojo fit --registry R --rows F [--labels-manifest M] [--out O]` and
    `mailroom-dojo fit --check --registry R --rows F [--out O]` (exit 1 with the stale names).
    Both default to `config/thresholds.yaml` and `config/thresholds-fitted.yaml`.

- [x] **Step 1: Failing tests:**
  - `test_same_inputs_give_identical_bytes`.
  - `test_check_names_the_moved_input` (registry, rows and labels each separately).
  - `test_provisional_costs_are_marked_in_the_output`.
  - `test_unknown_key_in_rows_is_refused`.
  - `test_cli_fit_then_check_passes`, `test_cli_check_fails_after_registry_edit` (exit 1, names it).
- [x] **Step 2–4:** Run red, implement, run green. Run the dojo boundary test (`packages/dojo/tests/test_boundaries.py`); it must allow `mailroom_common`.
- [x] **Step 5: Commit** `feat(dojo): mailroom-dojo fit and fit --check`.

### Task 6: The fit report and the docs

**Files:**
- Create: `packages/dojo/src/mailroom_dojo/fit_report.py`
- Modify: `packages/dojo/README.md`, `AGENTS.md` ("Configuration, not code"), `README.md`
  (layout map: `config/thresholds.yaml`, `config/thresholds-fitted.yaml`),
  `docs/plans/2026-11-18-dojo-d2-measures-plan.md` and the dojo port plans (D5 schema gates
  and D6 outcomes produce `FitRow`s; D7 comparison holds targets), and
  `.claude/hooks` guarded paths, if the hook lists generated files, so that
  `config/thresholds-fitted.yaml` is never hand-edited.
- Test: `packages/dojo/tests/test_fit_report.py`

**Interfaces:**
- Produces: `render_report(fitted: dict) -> str`: markdown with a provisional banner when any
  cost is provisional; per fitted id a class table (cutoff, basis, n, wrong rate with upper
  bound, review rate with upper bound, mean cost); and one sweep table per cost. It never
  includes document ids or text. `mailroom-dojo fit --report <path>` writes it (the owner
  points it under `docs/reports/`).

- [x] **Step 1: Failing tests:** `test_report_shows_provisional_banner`,
  `test_report_has_no_document_ids`, `test_report_is_deterministic`.
- [x] **Step 2–4:** Run red, implement, run green.
- [x] **Step 5: Docs.** Every path and command named exists or is marked "(after D6)". Quote the probe.
- [x] **Step 6: Commit** `feat(dojo): the fit report; docs for the threshold method`.

### As built (2026-12-04): tasks 2 to 6 and the L3 amendments

Built on branch `claude/project-thread-36za03-fit`, stacked on the registry (#61). Where the
build differs from the tasks above:

- **`FitRow` has three more fields**: `label_tier` (`gold`, `ground_truth`, `silver`), `split`
  and `decision_point` (a fitted id without `fitted.`). `fit` refuses rows labelled silver
  (ADR-0011) and any split field but `calibration` (owner ruling Q3, 2026-12-04; first built as `dev`), with the counts; rows for several decision points
  share one file, and a decision point the registry does not hold is refused. As built (PR #67
  adversarial review): a row's own `split` is not trusted alone. Each row's document is checked
  against the committed split assignments (`--splits`, default
  `config/clients/mailroom-dataset/splits/runbook-v2/assignments.jsonl`, keys `id` and `set`,
  and every `<set>-retired.ids` beside it; the registry holds numbers, not paths, so the default
  is `DEFAULT_SPLITS` in `cli.py`): a document they put in another set, held-out included, leave
  out or list as retired is refused, naming the row number, never the id. So no test or
  held-out row is fitted, and the assignments file is read only to refuse them. `label_tier` is
  still trusted from the rows file: no label snapshot is checked against yet, and
  `--labels-manifest` only hashes the manifest into the inputs. `fitted.route.judge_band` is fitted as a single cutoff
  like the archive cutoff; a band (two cutoffs) is an open question for the engine plan.
- **The signal check** (predecessor lessons design, L3; `statistics/signal_check.py`). Before a
  class's cutoff is fitted, the AUROC of its score for "safe to archive" (not a wrong archive and
  no missed key field) is measured on the rows the cutoff would be fitted on, with a one-sided
  lower bound at `method.confidence` from the larger of the Hanley-McNeil error and the
  no-signal (null) error. A bound not above
  `method.signal_min_auroc_lower` (0.5), or an undefined AUROC, gives `basis: no_signal`, no
  cutoff and review-all rates. A class with nothing safe to archive, or whose cutoff archives
  none of its safe rows, is `review_all`: "safe" has the signal check's meaning there too (PR #67
  adversarial review; a class of rows that are never wrong but each miss a key field was pooled
  and archived). As
  built (PR #67 review): when that check fails every row is reviewed in every fold (a cautious
  direction, so those figures are not strictly out of fold); when it passes each fold is also
  gated on its own training rows, and a fold whose training rows fail it reviews its held-out rows.
- **The review ceiling** (`policy.review_ceiling_share`, 1.0, provisional): the cheapest cutoff
  whose review share on the fitting rows is within it. Some cutoff always is (archiving every
  row reviews none), so a tight ceiling never fails; it archives more. When the cutoff it picks
  differs from the unconstrained cost-optimal one, the class gets `ceiling_binds` with the extra
  wrong archives and extra mean cost on the fitting rows (a pooled class only when the pooled
  move changed one of its own rows). A `no_signal` class is never fitted
  through it, and `ceiling_breached` flags any class whose out-of-fold review rate is above it.
  The report lists every binding ceiling (with what it cost) and every breach.
- **Projections per million documents**, per class and in total, over every row (unscorable
  documents still pass the decision point and cost spend): documents, scorable share, reviews
  (the scorable rows' out-of-fold reviews plus the unscorable rows the final cutoff reviews, over
  every row, times a million, with a Clopper-Pearson upper bound on that count) and model spend
  (mean `spend_usd` times a million, with a percentile-bootstrap upper bound seeded from
  `method.seed`, `method.spend_bootstrap_resamples` draws), labelled as projections from the
  fitted rows. As built (PR #67 adversarial review): `reviews_per_million` is the flagged
  reviews only; each projection adds QA spot checks (archived documents times
  `policy.desk.sample.rate`, now read and recorded by the fit) and human reviews (flagged plus
  spot checks, with the upper bound the flagged reviews' bound gives). At a cutoff point whose
  documents below the cutoff go on to a next step rather than a person (`HUMAN_REVIEW_POINTS` in
  `fit.py` lists the ones that go to a person; `route.judge_band` was such a point while it was
  one cutoff) the spot-check and human-review figures are null and the report calls the column
  documents below the cutoff. A band point (below) always projects human reviews.
- **The missed-field rate** (PR #67 adversarial review): each class reports `missed_archives`
  (out-of-fold archives that missed at least one key field), `missed_rate` (that count per
  archive) and its Clopper-Pearson upper bound, in the class tables and the sweep. It is a share
  of archives, not key fields per archive, because a document can miss several fields and an
  exact binomial bound needs a share; `missed_key_fields` keeps the field count.
- **Inputs**: the rows hash is over the rows sorted by decision point and document id, so a
  reordered file gives the same bytes (review focus 4); the fit code's own hash is an input, so
  `--check` also names a code change. It covers every workspace module the fit reaches through
  its imports (`CODE_FILES` in `fit.py`, `mailroom_common` modules included; a test walks the
  imports and fails on one left out). `check` takes the caller's input hashes (`labels_manifest`)
  like `fit`. As built (PR #67 adversarial review): the split files' hash is an input too, and
  the fitted file records `body_sha256`, the hash of its own body, so `--check` reports a hand
  edit (`edited:`, exit 1). An `--out` or `--report` that names any input file or the other
  output is refused before anything is written.
- **The sweep** is per fitted id and covers every provisional cost; each step keeps a class's
  basis, cutoff, rates and mean cost, not the whole `ClassFit`.
- **Docs**: `config/thresholds-fitted.yaml` is not committed (no real rows yet); the layout map
  marks it "not yet produced". `.claude/hooks/guard_paths.py` lists stored runs, `.env` files and
  script-written reports but no generated config, so the fitted file is not hook-guarded yet: a
  governance change left to the owner.
- **Engine requirement** (not built here): the engine refuses a decision number that is not in
  the registry, and a run whose fitted-file pin does not match; the workspace-port design's
  section 4.3 carries it.
- **Follow-up, not built here (#57, item 2):** `mailroom-dojo fit --check` refusing a run spec
  whose policy relies on a `no_signal` point. Run specs and policies do not exist until the
  engine plan, so the check is built with them; the workspace-port design's section 4.3 note
  records it. This branch writes the `no_signal` basis it will read.

### As built (2026-12-04): the judge band per class and subclass

Built on branch `claude/project-thread-36za03-judge-band`, stacked on the fit branch (#67), from
the proposed `2026-12-04-judge-band-per-class-design.md`. It replaces the note above that
`fitted.route.judge_band` is fitted as one cutoff:

- The registry's `fitted.route.judge_band` is `per: subclass`, `fit: cost_min_band`; the loader
  accepts those words, and the fit maps `(class, cost_min)` to a cutoff and `(subclass,
  cost_min_band)` to a band, refusing any other pairing.
- `statistics/band.py` fits a two-sided band (archive, judge, review) per class and subclass,
  cross-fitted like the cutoff, with a small subclass pooled only within its own class
  (`policy.judge_band_class_pool`, 1, the owner's choice) and the judge's quality
  bar (`policy.judge_max_miss_rate_upper`, 0.10, the owner's choice). No new cost: a judge miss costs
  the archive it causes, and judge spend is measured per row.
- Rows at a band point carry `doc_subclass`, `judge_pass` and `judge_spend_usd`; cutoff rows do
  not need them, and an absent one is left out of the rows hash. The band's policy entries and
  `judge_quality` appear in the fitted file only when a band point has rows, so a cutoff-only
  fit on the testkit's synthetic rows is byte-identical to the fit branch's (#67's head
  `dd01d5f`) apart from the schema line, the code and registry hashes and the body hash.
- PR #67's review fixes hold for the band too (merged into the band branch 2026-12-04): the split
  cross-check refuses a band row as it does a cutoff row, `--check` notices a hand edit of a band
  point, the band reports the missed-field rate per archive with its bound, and its projections
  carry QA spot checks and human reviews (`human_review: true`: below `low` and the judge's flags
  go to a person). `HUMAN_REVIEW_POINTS` stays `("route.archive_cutoff",)` and now speaks of
  cutoff points only. Each point's projections count its own rows; with two or more fitted
  points the file carries `projection_overlap` and the report says the points' figures are not
  added up.

## Not in this plan (owned elsewhere)

- **Producing `FitRow`s from sealed records.** The Dojo's outcome layer (D6) does this. Until
  then a fit reads a JSONL rows file, and the D6 plan gains an update note in Task 6.
- **The engine.** It refuses an unregistered decision point and a pin mismatch, and stores the
  registry and fitted hashes in the record. This goes into the engine plan when it is written.
  Task 6 adds the requirement to the workspace-port design.
- **The paired target check.** Holding a target uses the existing
  `mailroom_dojo.statistics.paired`. Wiring it to `targets` belongs to D7 (comparison).
- **Choosing the costs and setting targets.** These are owner steps after the first baseline.

## Test strategy (R8)

- Known-answer, tie, empty and constant-score cases.
- Hypothesis properties on optimality and order independence.
- Byte-determinism of the fitted file.
- One deliberate mutation per behavioural task (Tasks 2 and 3 name theirs).
- Every test uses `tmp_path` and passes under `-n auto`.
