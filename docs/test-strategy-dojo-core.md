# Test strategy: `mailroom_dojo` scoring core

What the Dojo core must prove, how each claim is tested and where the test lives. The plan
is `docs/plans/2026-11-18-dojo-scoring-core-plan.md`; the port inventory is
`docs/plans/2026-11-18-dojo-scoring-port-inventory.md`. This file covers task A (profile,
values, normalization, scalar scorers, scorer registry, similarity backend, CMS plug-in);
tasks B and C and chunk D1 (statistics) add their sections.

## Principles

- **A wrong number here is a wrong number everywhere.** Parity with the old Dojo
  (llm-dojo-scoring 0.30.1, commit `23f8234c`) is proven on data, with exact floats, before
  anything is improved. Old behaviour that looks wrong is kept and listed under "Found, not
  changed" in `packages/dojo/docs/score-changelog.md`.
- **Failure is never silent.** A malformed profile raises `ProfileError` at the exact YAML
  path; an unregistered field type raises unless the caller asks for a reported fallback;
  a failing similarity backend keeps the string score and records a `SimilarityFallback`.
  Each failure has a test that asserts the exact exception or report, not just "it failed".
- **Invariants, not only examples.** `hypothesis` drives hostile inputs through every scorer
  (bounded float, no exception), every fold (result inside the vocabulary), the profile
  hash (stable under any key reordering) and the date parser (same answer under different
  fake clocks).
- **No global state, no network, no clock.** Checked statically (AST over the whole source)
  and dynamically (sockets forbidden while the corpus is scored; threads with two profiles).
- **Tests must fail when the code is wrong.** Mutation checks (below) show it.

## Claims and tests

| Claim | Test |
|:---|:---|
| Every scalar layer gives the old output exactly | `test_differential_scalar_parity.py`: 21,549 cases (2,748 calls captured from the old direct tests, the rest seeded generated inputs, 540 of them through fake embedding backends), 37 functions, compared as canonical JSON |
| The corpus is what it says | same file: header names the old commit and version; counts per function match the lines; both sources present |
| The mailroom profile equals the old registry | `test_profile_loading.py`: classes and order, live/retired, field maps (corporate_record's 40 fields), name rules, CMS variant, defaults |
| Every malformed profile is refused at its path | `test_profile_loading.py`: 84 failure cases (unknown keys at every level, unregistered types, a label or `matching_right_period_ordinal` field without vocabulary, an override to a closed type on a field without one, a vocabulary on a `ratio` field, a list of ratios, duplicate class/variant/token/sorter label, variant fields not in class, NaN/inf/bool/text/out-of-range thresholds, reversed bands, bad aliases and catalogs, duplicate YAML keys, YAML 1.1 booleans as keys, invalid YAML) |
| A profile is immutable and identified by content | `test_profile_loading.py`: frozen attributes and mappings; hash equal across loads, file vs mapping, any key order (hypothesis); changes with any rule, value or ordered list |
| Label folding is closed and ordered | `test_label_folding.py`: each fold method, tie order, fixed points of every mailroom token, results inside the vocabulary for any input (hypothesis) |
| Scorers are bounded and behave as documented | `test_scalar_scorers.py`: documented examples, `[0, 1]` float for any hostile input, self-match, symmetry where it holds, the directional date rules |
| Dates never read the clock | `test_normalization.py`: fixed two-digit pivot under four fake years; property test under two fake clocks; a clock that raises is never touched |
| Hard dependencies fail loudly | `test_normalization.py`: importing without jellyfish, python-dateutil or PyYAML is an import error |
| Similarity backend failures are reported | `test_similarity_backend.py`: raises, NaN, text, bool, list, Decimal, out of range and infinity each keep the string score and record one fallback with exact reason and detail, plus a warning; None declines silently |
| Two profiles do not interfere | `test_similarity_backend.py`: eight threads, two thresholds, 2,400 scores, each thread sees only its own threshold and fallbacks |
| No network | `test_similarity_backend.py`: `socket.socket`, `create_connection` and `getaddrinfo` raise while the profile loads and a seventh of the corpus is scored |
| sentence-transformers is optional and local | `test_similarity_backend.py`: lazy import (subprocess check), `local_files_only=True`, missing extra named in the `ImportError`, bounded cache, clipped cosine |
| The registry resolves every mailroom type | `test_scorer_registry.py`: built-ins equal the loader's type names; plug-ins only when declared; fallback only when asked, and flagged |
| No global state | `test_no_global_state.py`: no environment reads, `global`, cache decorators, clock calls, network/thread/LLM/old-Dojo imports, or mutable module-level values; a positive control proves the checks see each pattern |

## Mutation check (task A)

A scratch script applied 17 single-line mutations to the source, one at a time, and ran the
suite: dropping a null token, ignoring NaN as empty, `<=` to `<` on the money tolerance,
the two-digit-year pivot, the date partial credit, the inventory alias length, the token
ranking order, the backend range check, the rescue threshold comparison, the NaN check,
the unknown-key check, the number range check, the band order check, unsorted hash keys,
an order-sensitive `FrozenMapping` hash, a money name word and the NDC padding. All 17
were caught.

## Task B: entity lists, audits, presence, trace capture, `score_extraction`

- **Parity.** `test_differential_extraction_parity.py` replays 6,594 recorded old-Dojo cases (the old golden
  run's `score_extraction` calls, the old direct tests' inputs and seeded generated inputs: role words,
  duplicates, empty lists, partial-GT and containment fields, CMS identifiers, grounded and ungrounded dates
  with `doc_text`, confidence and reasoning in many shapes, 180 cases through fake embedding backends) and requires canonical-JSON equality. The golden
  cases are tied to `scores.json` paths and hashes in the fixture header.
- **Behaviour under fault.** A scipy import failure reports the greedy matcher and why; any other matcher error
  propagates. A failing, NaN or out-of-range similarity backend inside lists and presence is reported, never
  swallowed. An unknown field type raises unless the caller opts into scoring it as `name`, and the fallback is
  listed on the result. Non-mapping arguments raise `TypeError` at once. Hostile shapes (None, dicts for lists,
  10k-item lists, huge strings) finish inside a time budget.
- **Properties.** Precision, recall and F1 stay in [0, 1] and obey their identities; matched counts are
  invariant under shuffles except where the old scorer's ties make them order-dependent (that case is pinned by a
  test and recorded as "found, not changed").
- **Mutation check.** 22 single-line mutations over the six modules: 15 caught first, one targeted test added per
  survivor, 22 of 22 on the second run.

## Task C: classification, label interface, golden parity, new types, boundaries

| Claim | Test |
|:---|:---|
| Every old golden boundary call gives the identical result | `test_golden_parity.py`: all 674 recorded calls (24 functions, the 16 `score_extraction` calls among them) replayed with the mailroom profile; each `field_scores` tied by hash to its `scores.json` paths (and to the real file with `OLD_DOJO_CHECKOUT`); an unlisted or stale entry in `intended_differences.json` fails |
| Classification gives the old outputs | `test_classification_parity.py`: 7,774 cases from the old direct tests and seeded sorter outputs, 14 functions |
| The label set comes from the profile | `test_classification.py`: the old class table reproduced, retired classes out, match order, sorter labels and synonyms, conflicting labels refused at their path, exact length-mismatch messages, hostile and deep-JSON outputs, two profiles in eight threads |
| Metric identities hold for any input | `test_classification_properties.py`: accuracy is trace over total, per-class counts are matrix rows and sum to the kept rows, macro values bounded, binary counts cover every row, row order changes nothing, F-beta bounds and symmetry |
| Labels are read structurally and never scored silently | `test_labels_interface.py`: stand-ins with the labels package's attributes satisfy the Protocols (not yet checked against `mailroom_labels` itself); only scorable fields kept; unverified refused unless flagged; bad status, bad tier and unknown class refused; 1,194 Hub-row cases equal the old GT helpers |
| A new type is configuration only (R4) | `test_new_document_type.py`: a YAML class scored with exact numbers, source tree byte-identical and never naming it, broken profiles refused at their path, two new types at once, existing classification and extraction unchanged when classes are appended (and the first-match exception documented) |
| One-way dependencies (R9) | `test_boundaries.py`: static, relative and dynamic imports, environment, globals, caches and module-level mutables, with a planted positive control; a fresh interpreter importing every module loads no engine, old Dojo or network client |

Mutation check (task C): 23 single mutations over `classification/` and
`labels_interface/` (pattern joiner, retired filter, JSON lowercasing, stripping, synonym
case, label conflicts, None-as-text, accuracy denominator, F-beta guard, label order, tie
order, flag stripping, empty class, rate defaults, one-sided length check, scorable and
verified filters, status check, pending annotation, annotation keys, placeholder spans,
subclass token): all 23 caught. Fixtures and their regeneration: `packages/dojo/docs/golden-parity.md`.

## Chunk D1: statistics (bootstrap, calibration, paired tests)

`mailroom_dojo.statistics` ports the old `analysis/bootstrap.py` and
`analysis/calibration.py` and adds the paired comparisons the design's "Comparing runs"
layer names. The plan is section 6 of `docs/plans/2026-11-18-workspace-port-design.md`
(chunk 1, D1); its gate is "old tests and a differential corpus, identical".

| Claim | Test |
|:---|:---|
| Same numbers as the old Dojo on every valid input | `test_differential_statistics_parity.py`: 2,000 cases over the 16 old public functions (12 from the old golden run, 445 from eleven old test files, 1,543 seeded, 21 of them added by `--supplement`), results as canonical JSON, exceptions by type and message; every golden-run and old-test case is identical; the 195 differences are all invalid inputs, each listed with its reason and new outcome in `statistics_intended_differences.json` (an unlisted, stale or changed entry fails, with a positive control) |
| The old tests still hold | `test_statistics_old_cases.py`: the 6 cases of the old `test_bootstrap.py` and the 19 of `test_calibration.py`, same expected values, read through the new result types |
| Invalid input is refused with an exact error, or answered exactly | `test_statistics_faults.py`: empty and too-small input (None), NaN and infinities (refused naming the position, or dropped where the old Dojo dropped them), mismatched lengths, one-class populations (AUROC None), bad parameters and types (a `Decimal` alpha gives the old Dojo's interval; a non-finite or out-of-range one is refused), NumPy scalars as inputs (a NaN score refused, a `float64` support, integer counts and scores read as numbers), a `Decimal` Wilson support (`None` below one trial or without a rate, as in the old Dojo, otherwise refused), a NumPy or `Fraction` Wilson `z` given by `to_dict()` as a plain number and JSON; each error's type and full message |
| Invariants over random input | `test_statistics_properties.py` (hypothesis): the bootstrap interval holds the mean of symmetric data and narrows with nine times the documents; Wilson bounds hold the rate, shrink with more trials and are rounded outward; ECE and Brier in [0, 1] and the ECE is the bins' weighted gap; AUROC in [0, 1] and reverses with the scores; Spearman bounded and symmetric; the Clopper-Pearson bound is above the observed rate and loosens with confidence; `required_samples` is the smallest clearing size; `cutoff_at_target` and `cutoff_for_precision` equal a brute-force search (`cutoff_for_precision` in one sorted pass: 20,000 distinct scores in under 2 s, `test_statistics_faults.py`); a seed fixes every result whatever ran in between |
| The new comparisons and per-group confidence are right | `test_statistics_comparison.py`: constant differences give a point interval; the paired interval equals `bootstrap_ci` on the per-document differences; pairing detects a 0.03 gain the unpaired test misses; runs are paired by document id (a document missing or `None` in one run is refused, or with `allow_unpaired=True` left out and named), and the result does not depend on mapping order; exact McNemar p-values by hand and against `scipy.stats.binomtest` up to 2,001 flips, symmetric in the runs, `p == alpha` not significant; `calibration_by_group` by hand (agent and class keys, dropped rows, one-class groups; correctness read strictly: text or a number is a `TypeError` naming the row, `None` is dropped; NumPy confidences read) and equal to the population functions on random rows; exact errors for empty input, NaN, text, mismatched lengths and bad parameters; NumPy resampling parameters (integer `seed` and `n_boot`, `float32` and `float64` `alpha`) and a `Fraction` `alpha` stored as plain numbers, `significant` a plain bool and every `to_dict()` JSON, with a `float32` alpha keeping the old percentile positions; seed determinism, delta and p-value invariants (hypothesis) |
| The corpus is what the capture script generates | `test_statistics_capture_script.py`: the generator's cases at the header's seed and the corpus's generated cases are the same set, the supplement is recorded in the header, Decimal arguments round-trip through the tagged JSON; the script, in a full run and with `--supplement`, refuses an old checkout at another commit or with an edited or missing old module (SHA-256 pinned with the commit), and a full run refuses an `llm_dojo_scoring` imported from outside the checkout, before anything runs; `--supplement` refuses a corpus whose header names another seed or old commit and leaves it byte for byte unchanged; a worktree's relative `gitdir` is read against the checkout from any directory; the supplement runs the bytes it verified, not a planted `.pyc` with a matching timestamp and size, and a full run looks up bytecode only in a fresh, empty directory (restored afterwards) |
| No global state, network or environment | `test_boundaries.py` and `test_no_global_state.py` cover the new modules automatically (AST walk and fresh-interpreter import) |

Mutation check (D1): dropping the `- 1` from the lower percentile index in
`bootstrap.py` turns `test_new_code_reproduces_every_old_output[bootstrap_ci]` and
`[delta_significance]` red; taking the larger flip count's tail in `paired.py` (`max` for
`min`) turns tests red (hand-computed p-values, the scipy cross-check, the alpha test); iterating documents in mapping order instead of sorted id order turns `test_paired_results_do_not_depend_on_mapping_order` red, and `p_value <= alpha` for `<` turns `test_a_p_value_equal_to_alpha_is_not_significant` red.
Both restored. `packages/dojo/scripts/capture_old_dojo_statistics_cases.py` regenerates
the corpus's case lines byte for byte on Python 3.12, the version in its header; on 3.13
the old code sorts NaN differently and three `bootstrap_ci` cases with a NaN score differ
(all three are listed refusals in the new code). The header's `supplements` record (21
generated cases added with `--supplement`, old modules loaded by path, Python 3.13) is not
rewritten by a full run.

## D2: `Measure` and the metric table

Plan: `docs/plans/2026-11-18-dojo-d2-measures-plan.md`.

| Claim | Test |
|:---|:---|
| A `Measure` is valid when built | `test_measure.py`: finite values, `n == 0` has no value, a missing value needs a reason, unverified labels carry no value, closed vocabularies, interval rules, any integral `n` (numpy too, never bool), `missing()` unverified by default; hypothesis property tests both ways |
| Only like is compared with like | `test_measure.py`: method, subject, cost basis, label status and each provenance key; `vary` keys present but free; `draw_seed` absent on both sides allowed unless it is the varied key; a cost basis or label status that is not a `str` (a NumPy array) refused; an unknown `vary` key raises |
| The table keeps every old id and golden metric | `test_metric_table_parity.py`: 184 registry ids in the old order plus ten golden-only metrics, the old fields kept (units through `UNIT_NORMALISED`), the 28 nested golden blocks and the chained composite accounted for, the owner-dropped intake diagnostics listed, against the re-captured `old_metric_registry.json` |
| Golden values of dropped rows are listed differences | `test_metric_table_parity.py::test_every_row_a_side_or_binary_block_names_is_kept_or_a_listed_difference` (per-side and binary blocks: kept, `INTENDED_PARITY_DIFFERENCES`, or a run setting or sample size), `test_each_intended_parity_difference_is_dropped_and_in_the_score_changelog` |
| Design needs are planned rows with readers | `test_metric_table_parity.py::test_design_rows_are_planned_needs_with_a_named_reader`: the 36 `design` rows (eight `<old id>_vs_gold` and nine `labeling_*`), `dojo:<id>` ids, readers, paired keep-rule rows |
| The registry capture writes only the pinned commit's data, outside the old checkout | `test_metric_registry_capture_script.py`: a checkout at another commit, or with local changes (`git status --porcelain`), is refused before the registry is read; an `llm_dojo_scoring` already imported from elsewhere is refused; a failed write keeps the previous fixture; an `--output` inside the checkout (directly, through `..`, the checkout itself or a symlink) is refused before anything is read; a sibling path is written |
| The loader refuses a broken table at its path | `test_metric_table.py`: fault cases for every column, duplicate YAML keys, a `table_format` that is not an int (`1.0`, `true`), a noise floor too large for a float (`10**400`, raised `OverflowError` before), a `source` key that is not a non-empty string (`1` and `"1"` collapsed through `str()` before), an id, agent or family with a trailing newline (`$` matched before it), unknown keys of two types (`sorted()` raised `TypeError`), a scalar PyYAML cannot construct (`version: 2026-02-30` raised `ValueError`), the roster, default views and guards (a guard that needs labels in a view with no label layer), label layers, pairing, alias, `same_as` and design ids; `check()` refuses a measure whose subject agent the row does not target, a fractional count, an interval outside the unit range or not around the value, a negative value outside `utility` and `float[-1,1]`, and a measure filed under an alias |
| Every live agent has a view; none for legacy or retired | `test_metric_table.py`: `test_every_live_agent_has_one_entry_and_no_legacy_or_retired_agent_has_one`, `test_no_default_or_guard_uses_a_directionless_or_dropped_metric`, `test_the_default_views_are_the_reviewed_ones` (views and roster against `fixtures/measures/default_views.json`); agent picks are read from the data, never named in code |
| Directions are stated and frozen; names are only linted | `test_metric_directions.py`: every direction equals `fixtures/measures/metric_directions.json`; the whole-word name lint reports exactly the 53 reviewed exceptions; whole words only; keep-rule rows have a direction |
| A content change bumps the version | `test_metric_table.py::test_the_version_and_content_hash_are_the_frozen_ones` against `fixtures/measures/table_identity.json` (version 5) |
| One spelling per unit | `test_metric_table.py::test_the_unit_vocabulary_is_closed` |
| Every column moves the content hash | `test_metric_table.py::test_every_column_is_part_of_the_hash` (one valid single-column edit each) and `test_the_canonical_form_writes_every_row_and_view_field` |
| Label layers are the labels package's | `test_metric_table.py::test_label_layers_are_the_labels_package_layers_and_derived_gold` (skips without `mailroom_labels`) |
| An unstated ground truth may need labels | `test_metric_table.py::test_an_unstated_ground_truth_is_unknown_not_label_free`, `test_every_kept_number_states_its_ground_truth`, `test_calibration_error_needs_the_labels_its_correctness_comes_from`; `test_metric_table_parity.py::test_every_stated_ground_truth_was_unset_in_the_old_registry`, `test_each_corrected_ground_truth_was_stated_otherwise_in_the_old_registry` |
| Dashboard queries show kept rows | `test_metric_table.py::test_dashboard_queries_leave_out_dropped_rows_unless_asked` |
| Shared ids keep their meaning; intake has its own row | `test_metric_table.py::test_intake_is_judged_on_its_own_class_accuracy_and_accuracy_keeps_its_meaning` |
| Every default-view and guard metric says how it is compared | `test_metric_table.py::test_every_default_and_guard_metric_names_its_pairing_or_why_not`, the "default without pairing" and "guard without pairing" faults, `test_a_whole_set_statistic_has_no_per_document_pairing` |
| A kept old id keeps its old rule; a new rule is a new row | `test_metric_table.py::test_no_kept_old_row_claims_a_new_rule` (no registry or golden row states a derived-gold rule), `test_every_view_on_derived_gold_uses_design_rows`, the "derived gold on an old id" and "derived gold on an old guard" faults; `test_metric_table_parity.py::test_each_derived_gold_row_stands_beside_its_unchanged_old_row` |
| A row that is not a number is never compared or shown as a view | the "structure with a direction", "structure with a pairing", "structure with a pairing note", "tag with a direction", "view on a structure" and "guard on a structure" faults in `test_metric_table.py` |
| A denominator the run sets is never paired | `test_metric_table.py::test_the_run_denominator_rows_are_the_reviewed_ones` (`RUN_DENOMINATOR`), `test_no_run_denominator_is_paired_and_every_paired_row_divides_by_gold`, the "run denominator paired", "run denominator two-sample", "paired without a gold denominator" and "bad denominator" faults |
| Pairings are D1's methods | `test_metric_table.py`: each pairing maps to a D1 method string |

Mutation check (D2): each single mutation below, applied by a scratch script that restores
the file and prints its hash, turned the suite red.

| Mutation | Result |
|:---|:---|
| comparability ignores the subject | 4 failed |
| whole-count check removed | 2 failed |
| interval-contains-value check removed | 1 failed |
| "a kept row names its pairing" removed | 2 failed |
| alias check removed | 4 failed |
| a nested golden block renamed in the capture | 2 failed |
| "every live agent has an entry" removed | 1 failed |
| "no view for a legacy or retired agent" removed | 2 failed |
| "a view or guard has a direction" removed | 2 failed |
| `usd` put back in the unit vocabulary | 1 failed |
| "a `same_as` target is canonical" removed | 1 failed |
| the signed-unit exception removed (`utility`) | 1 failed |
| the name lint matching substrings | 3 failed |
| the boolean 0-or-1 check of `check()` removed | 1 failed |
| one of `same_as`, `alias_of`, `pairing_note`, `readers`, `status`, a view's `label_layers` or `agent_families` dropped from the canonical form | 1 failed each |
| "a default view or guard names its pairing" removed | 2 failed |
| a reviewed name-lint exception renamed | 1 failed |
| "a non-numeric row has direction none and no pairing" removed | 4 failed (the four row faults) |
| "a view or guard is a number" removed | 2 failed (the view and guard faults) |
| a description edited without a version bump | 1 failed ("metrics.yaml changed ... but version is still 2") |
| `INTENDED_PARITY_DIFFERENCES` emptied | 1 failed (`score.api`, `gpu_memory_used_gb`) |
| "a run denominator has no pairing" removed from the loader | 2 failed (the two faults) |
| `wrong_archive_rate` paired again with denominator gold | 3 failed (the reviewed run rows, the paired-row check, the "run denominator paired" fault) |
| "a view on derived gold shows design rows" removed from the loader | 2 failed (the two faults) |
| the boss view pointed back at `boss_wrongful_approve_rate` (with the loader rule also removed) | 1 failed (`test_every_view_on_derived_gold_uses_design_rows`) |

Earlier mutations of code the review replaced (the derived-direction check, the
headline-view rules) are in the git history of this file.

## The threshold fit (threshold method plan, tasks 2 to 6, and L3)

`mailroom_dojo.statistics.cost`, `statistics.signal_check`, `statistics.band`, `fit`, `fit_report` and `cli`. Every
row in these tests is synthetic.

| Claim | Test |
|:---|:---|
| The cutoff minimises mean cost, ties to the higher cutoff | `test_statistics_cost.py`: a five-row known answer (0.8), an exact tie between two cutoffs and one with review-all, no correct archive gives `None`, constant scores, spend never moves the cutoff, and a hypothesis property against a brute-force exact search over every candidate |
| Rates are out of fold; small classes pool; no cutoff archives nothing safe | `test_statistics_cost.py`: a planted row that alone moves the in-sample cutoff is reviewed in its own fold, for a fitted class and for a pooled one; 59 rows pool and 60 fit; a class with no correct archive or no scorable row is `review_all`, as is a pooled cutoff that archives none of a class's correct rows, and a class whose rows each miss a key field (nothing safe to archive, pooled or large); Clopper-Pearson bounds by hand, with the out-of-fold missed-field count and missed-field rate and a mean cost that carries the spend; shuffled input and unscorable rows change nothing, and `mean_spend_usd` is over the scorable rows |
| No cutoff on a score with no signal | `test_statistics_signal_check.py`: AUROC known answers (perfect 1, reversed 0, ties 0.5), agreement with the ported `auroc`, the Hanley-McNeil error at 0.5, the bound below the estimate and narrowing with n, strictly above the minimum; `test_statistics_cost.py`: flat and reversed scores get `no_signal` though archiving looks cheap, a missed key field is not safe, an all-safe class has no AUROC, a class below `min_documents` with no pooled signal gets no cutoff, and a fold whose training rows lack a signal reviews its held-out rows though the class passes |
| The review ceiling binds and says what it cost | `test_statistics_cost.py`: a ceiling of 1 equals the unconstrained fit and never binds (property); 0.2 lowers the review share, binds and reports the 20 wrong archives and 3.6 review units it forced; 0 archives everything and binds; a pooled class none of whose rows the pooled move changed is not flagged; a `no_signal` class above a ceiling is breached, never fitted; `test_fit.py` and `test_fit_report.py`: each binding ceiling is listed with its cost |
| The sweep changes one cost at a time | `test_statistics_cost.py`: the row at the current value equals the main fit; the other costs are held; a zero cost is allowed; a dearer wrong archive never lowers a cutoff |
| The fitted file is honest and stable | `test_fit.py`: identical bytes for the same inputs and for a reordered rows file; `--check` names exactly the moved input (registry, rows, split files, labels manifest, and the code for a byte change to any `CODE_FILES` module, which must list every workspace module the fit reaches through its imports, found by walking them with `ast`); identical bytes also with a spend that varies by row (the bootstrap's fixed row order); silver rows and rows outside calibration (dev included) refused with counts; a row whose document the split assignments put in another set (a held-out id claiming dev, through the committed file and the default `--splits`), leave out or list as retired refused naming the row, never the id; a malformed assignments row refused with its row number; a hand-edited fitted file makes `--check` exit 1 (`edited:`); an `--out` or `--report` aimed at any input or at the other output refused before anything is written; unknown or missing keys (raw keys only counted), wrong types, non-token classes, splits and decision points, a `doc_id` that is not UTF-8 and a row nested too deeply refused with the row number; each registry value outside its domain refused naming the entry; spend too large for finite projections refused; any other input error is exit 2 naming only its kind; provisional entries marked; `rows_by_tier` counts gold and ground-truth rows per class; projections per million count unscorable documents (reviewed below the final cutoff, archived at it) and their spend, and spend carries a seeded bootstrap upper bound; spot checks (archives times `policy.desk.sample.rate`) and human reviews (flagged plus spot checks, bounded) are projected, and a cutoff point outside `HUMAN_REVIEW_POINTS` (`route.judge_band` fitted as one cutoff) has null ones; the atomic write syncs the file before and the folder after the rename and keeps the file mode; a report that fails to render leaves the fitted file untouched; the CLI's exit codes 0, 1 and 2 |
| The judge band is the cheapest ordered pair, ties to more review | `test_statistics_band.py`: a hypothesis property against a brute force over every `low <= high` pair (exact cost, `low` absent only with `high` absent, ties to the higher `low` then the higher `high`, and with no judge step the cutoff fit's own answer); judge over archive and review over judge at equal cost |
| Band rates are out of fold; small subclasses pool within their own class only; the judge bar collapses a band (unreliable or unproven) | `test_statistics_band.py`: a planted row that alone opens the in-sample band is reviewed in its own fold, and with no out-of-fold judge pass the band has no judge step (`judge_unproven`); a small subclass takes its own class's band, never the all-class one, and a class whose pool is too small is `too_few`; the class pool switch at 0 reviews all; a miss-rate bound above the bar gives `judge_unreliable` with `low == high` and nothing judged; a judge with 0 misses in 18 passes is `judge_unproven` at a 0.10 bar and keeps its step at a bar of 1.0 or exactly at its bound; no signal gives no band, and a fold whose training rows lack a signal reviews its held-out rows though the subclass passes; a known-answer cross-fit on planted rows pins every out-of-fold count, the wrong rate over score archives and judge passes, the judge's misses and false alarms, the missed-field archives and rate per archive with its bound, the mean cost with judge spend, the unscorable count and the `review_all` shortcut to hand counts; the judge's miss rate is per pass and its false-alarm rate per safe document; a row without its subclass, judge verdict or judge spend is refused; an AUROC floor outside [0, 1] is refused; the sweep at the current value is the main fit |
| The band point in the fitted file | `test_fit.py`: identical bytes with band rows too; each class and subclass fitted with an ordered band, a small subclass `class_pooled`, `judge_quality` per class, the band policy read, both values the owner's choices and neither provisional; reviews and judge calls per million from the out-of-fold actions plus each unscorable row by its final band, and judge spend only where the judge looks; a band whose out-of-fold review rate is above the ceiling is listed by class and subclass; a judge spend too large to compute with is refused naming `judge_spend_usd`; the band's human reviews (below `low` plus judge flags) and QA spot checks (its archives, on the score or passed, times `policy.desk.sample.rate`) pinned to hand counts; `projection_overlap` counts the documents with rows at both points and the report says the points are not added up; a held-out band row refused by the split check; a hand edit of a band's `low` named `fitted_body` by `--check`; a cutoff-only fit reads no band policy and carries no `judge_quality`; absent judge keys left out of the rows hash; missing judge keys refused with the count, bad ones with the row number; an unknown `per` and `fit` pairing and band policy values outside their domain refused naming the entry; `test_fit_report.py`: the band table per class and subclass, the judge quality table, judge calls per million and the review load of subclasses with no band (each with its share of all reviews, largest first) |
| The report hides nothing and leaks nothing | `test_fit_report.py`: the provisional banner names each provisional entry; no document id; deterministic, also after a round trip through the file; projections labelled; breaches (a band's with its subclass) and unfitted ids listed; the gold and ground-truth counts per fitted id; which numbers are out of fold and which are on the fitting rows; a rendered upper bound (wrong rate and missed-field rate); the flagged, spot-check and human-review columns, and a non-human cutoff point's column named documents below the cutoff; the band's flagged, spot-check and human-review columns; the band's missed-field rate with its count over its archives, in the table and the sweep |

Mutations (2026-12-04, each on a scratch copy, then restored): the tie rule `<` to `<=` turns
`test_tie_goes_to_higher_cutoff` red; fitting each fold on all rows turns
`test_rates_are_out_of_fold` red; `has_signal`'s `>` to `<` turns
`test_reversed_score_gets_no_cutoff` (and nine others) red; dropping the ceiling filter turns
`test_a_tight_ceiling_lowers_the_review_share` red; never setting `ceiling_binds` turns
`test_a_binding_ceiling_is_flagged_with_the_wrong_archives_it_forced` red; sweeping with unchanged costs turns
`test_higher_wrong_archive_cost_never_lowers_the_cutoff` red; hashing rows in file order turns
`test_same_inputs_give_identical_bytes` red; skipping the silver refusal turns
`test_silver_rows_are_refused` red; dropping the provisional banner turns
`test_report_shows_provisional_banner` red.

More mutations (2026-12-04, PR #67 adversarial review, each on a scratch copy, then restored):
folding pooled rows with the final pooled cutoff turns `test_pooled_rates_are_out_of_fold` red;
dropping the spend from the mean cost or the missed fields from the count turns
`test_rates_carry_clopper_pearson_bounds` red; rendering the wrong rate as its own bound turns
`test_wrong_rate_is_shown_beside_its_archive_count` red; removing the split check turns
`test_a_document_the_split_assignments_do_not_put_in_dev_is_refused` red; turning the output
guard off turns `test_cli_refuses_an_output_at_another_file_it_names` red; ignoring the body hash
turns `test_cli_check_fails_after_a_hand_edit_of_the_fitted_file` red; spot checks over every
document turns `test_projections_add_qa_spot_checks_to_human_reviews` red; flagging every pooled
class turns `test_a_pooled_class_the_ceiling_did_not_move_is_not_flagged` red; "nothing correct"
in place of "nothing safe" turns `test_a_class_with_nothing_safe_to_archive_is_review_all` red;
treating every decision point as a human review turns
`test_judge_band_projections_are_not_called_human_reviews` red (since the band merge,
`test_a_cutoff_point_outside_the_human_review_points_has_no_human_reviews`, which fits
`route.judge_band` as one cutoff).

Judge band mutations (2026-12-04, one scratch script applying each and restoring it, 18 of 18
red): ties to more archive (`<=` on the running minimum) and to less review turn the tie test
and the brute-force property red; swapping `low` and `high` turns the property red; fitting
each fold on every row turns `test_band_rates_and_the_judge_bars_passes_are_out_of_fold` red; pooling a small subclass
over every class turns `test_small_subclass_pools_within_its_own_class_only` red; ignoring the
class pool switch, never collapsing on the judge bar, skipping the signal check and counting
flagged unsafe documents as false alarms each turn their named test red; in `fit.py`, reading
the band policy on every fit, hashing absent judge keys, skipping the judge key check, dropping
judge flags from the projected reviews, bootstrapping spend in file order, reading an unknown
pairing as a cutoff and accepting a negative judge spend each turn their test red; skipping the
band table turns the report test red; and a loader that accepts any `fit` word turns
`test_fitted_entry_names_a_known_grain_and_fit` red.

Judge band review fixes (2026-12-04, the pre-PR reviewer's mutation list adjusted to the current
code plus 8 more, one scratch script over `test_statistics_band.py`, `test_fit.py` and
`test_fit_report.py`, 23 of 23 red): the known-answer test catches the `review_all` shortcut
off, false alarms or `judged_safe` counted wrongly, every pass counted as a miss, the wrong rate
over score archives only, the mean cost without judge spend, missed key fields of judge passes
dropped, the unscorable count dropped and the gate counting flagged rows as passes; the
out-of-fold test catches a gate on the in-sample band and a gate where no evidence holds the bar;
the clean-judge test catches `>` to `>=` on the bar and a basis that is always
`judge_unreliable`; the breach tests catch `ceiling_breached` never set, an empty breach list
and a report line without the subclass; the refusal tests catch each dropped judge key check
and the AUROC floor range check; the projection test catches unscorable rows always reviewed or
their judge spend dropped; the pooling and judge quality tests catch their own mutations.

Judge band adversarial review fixes (2026-12-04, one scratch script over the same three files,
each mutation in a fresh copy, 28 of 28 red): the reviewer's mutations M1 to M24 (M3, M4, M7,
M8, M18, M21, M23 and M24 adapted to the code they moved to) each turn a test red, now
including M15 (the asymmetric judge quality known answer), M17 (judge call bounds pinned to
their own count on 300 rows) and M7, M23 and M24 (one no-band table test with a `too_few`, a
`review_all` and a `no_signal` subclass whose loads order them). Six more: an inner judge gate
that always proves turns `test_a_held_out_rows_own_label_never_grants_its_fold_the_judge_step`
red; the bar applied to a band with no judge zone turns
`test_a_band_with_no_judge_zone_is_not_relabelled_by_the_judge_bar` red; unscorable reviews
left out of the no-band total turn `test_the_no_band_total_is_the_projections_review_count`
red; a pooled subclass that never contradicts its pool turns
`test_a_pooled_subclass_keeps_the_judge_step_only_if_its_own_passes_agree` red; rates without
their denominators turn `test_band_rates_show_their_numerators_and_denominators` red; and the
fitted schema back at `v1` turns `test_fitted_document_carries_each_class_and_its_signal` red.

PR #67's review fixes merged into the judge band (2026-12-04, each mutation in a fresh scratch
copy, then removed; 13 of 13 red): band projections with no spot checks, spot checks over every
document, a band projection called not human and the band report without its spot-check column
turn `test_band_projections_count_human_reviews_and_spot_checks` or
`test_report_has_a_band_table_per_class_and_subclass` red; counting every document as shared and
dropping the report's note turn `test_projection_overlap_counts_documents_at_both_points` red;
every cutoff point called human turns
`test_a_cutoff_point_outside_the_human_review_points_has_no_human_reviews` red; the band's
missed-field rate over score archives only, or without the judge's passes, turns
`test_band_counts_rates_and_costs_match_a_hand_count` red, and the band table or sweep without it
turns `test_band_rates_show_their_numerators_and_denominators` red; a split check narrowed to
cutoff rows and a body hash that leaves out `fitted` turn the two band tests of those guards red.
On the merged code the judge band set above is 28 of 28 red, the first PR #67 set 18 of 18, and
the second 14 of 16: `spend upper unsorted` was adapted to `_spend_upper`'s mapping and is red,
`review_all on safe` no longer applies (the code already tests safe documents, as on #67's
head), and `pooled folds ungated` survives, as it did on #67's head.

## G3: effective schemas and label tiers

Plan: `docs/plans/2026-12-03-gold-gate-and-subclass-schemas-plan.md`, step G3 (ADR-0010, ADR-0011).

| Claim | Test |
|:---|:---|
| A field outside the effective schema is not requested | `test_schema_applicability.py::test_a_field_outside_the_schema_is_not_requested_and_changes_no_average`, `test_the_audit_skips_fields_outside_the_schema` |
| Row variants apply inside the schema only | `test_schema_applicability.py::test_a_variant_field_the_schema_does_not_request_is_not_requested`, `test_a_schema_that_requests_variant_fields_scores_them_by_the_variant_rules`, `test_a_documented_absent_addition_takes_the_tier_of_the_variant_marker` |
| A schema for another subclass, an empty or duplicated one is refused; fallbacks are reported | `test_schema_applicability.py::test_a_schema_resolved_for_another_subclass_is_refused`, `test_a_schema_needs_the_documents_labelled_subclass`, `test_a_core_fallback_carries_its_warning`, `test_a_malformed_schema_is_refused`, `test_a_prediction_outside_the_schema_does_not_steer_documented_absence`, `test_a_labelled_field_without_a_tier_is_refused_under_a_variant`, `test_a_result_states_the_tiers_a_measure_built_on_it_rests_on` |
| A misrouted document scores zeros on its true schema | `test_schema_applicability.py::test_a_misrouted_document_is_scored_on_its_true_schema_as_zeros` |
| A schema the profile cannot score is refused by name | `test_schema_applicability.py::test_a_schema_the_profile_cannot_score_is_refused` (placeholder, other class, undeclared field, type differs) |
| Every committed selected schema fits the scoring profile | `test_schema_applicability.py::test_every_committed_selected_schema_checks_clean_against_the_profile` (reads the lineages on disk; skips without `mailroom_labels`) |
| No schema, no change | `test_schema_applicability.py::test_without_a_schema_the_result_serializes_as_before`; the differential and golden corpora pass unchanged |
| Tiers travel and silver stays apart | `test_labels_interface.py::test_tiers_travel_with_the_expected_values`, `test_a_label_tier_outside_the_vocabulary_is_refused`, `test_a_derived_marker_takes_the_lowest_tier_of_the_documents_labels`; `test_schema_applicability.py::test_scores_are_reported_per_tier_and_silver_stays_apart`, `test_a_scored_field_without_a_tier_is_refused` |
| A `Measure` states its tiers; unlike tiers are not compared | `test_measure.py::test_label_tier_reads_the_tiers_as_one_word`, `test_a_tier_outside_the_vocabulary_is_refused`, `test_a_measure_on_no_labels_has_no_tiers`, `test_measures_on_different_tiers_are_not_comparable`, `test_one_status_word_states_only_its_own_tier`, `test_label_tiers_are_the_labels_package_tiers` |
| A headline reads gold and ground truth only (since G3b, through `MetricTable.check_for_view`; the tests were renamed there, ADR-0026) | `test_metric_table.py::test_a_headline_view_over_silver_or_unstated_labels_is_refused`, `test_a_headline_view_over_gold_and_ground_truth_is_accepted`, `test_the_silver_slice_of_a_headline_passes_check_but_not_its_view`, `test_an_optional_labels_headline_measured_without_labels_is_not_refused`, `test_a_headline_with_unstated_ground_truth_still_refuses_silver`; `test_measure.py::test_status_tiers_are_the_client_profiles_tiers` |

Mutation check (G3), each applied by a scratch script that restored the file:

| Mutation | Result |
|:---|:---|
| the applicability check in `score_extraction` removed | 3 failed |
| the headline tier rule in `MetricTable.check` removed | 2 failed |
| a derived marker given `gold` instead of the lowest tier | 2 failed |
| the status-and-tier agreement check removed | 4 failed |
| the documented-absent tier fallback to the marker removed | 1 failed |
| the optional-headline exemption removed | 1 failed |
| variant-added fields left out of the schema check | 1 failed |
| the labelled-subclass check removed | 1 failed |
| predictions outside the schema counted as a prediction | 1 failed |
| unlabelled variant additions listed as not requested | 1 failed |
| the unstated-ground-truth headline rule removed | 1 failed |
| `STATUS_TIER` drifted from the client profile (`staged` made ground truth) | 2 failed |
| the empty-schema refusal removed | 1 failed |

## The intake classifier (issue #79)

`packages/dojo/tests/test_intake_classifier.py`, synthetic documents only (made-up words per
class, never dataset text).

| Claim | Test |
|:---|:---|
| It learns separable classes and ranks labels best first | `test_learns_separable_classes_and_ranks_best_first` |
| Training is deterministic and the model file round-trips | `test_training_is_deterministic_and_the_model_file_round_trips` |
| Confidence is calibrated out of fold, not on what the model saw | `test_temperature_is_fitted_out_of_fold_so_noise_labels_give_low_confidence` |
| A document never shapes the vocabulary or IDF of its own out-of-fold score, and only documents outside its dealt fold shape it; a fold left with no word is refused | `test_a_document_never_shapes_the_features_of_its_own_out_of_fold_score`, `test_refuses_a_fold_whose_training_documents_keep_no_word` |
| Every fold holds documents, so no logit is left at zero (the test sets its own temperature grid and checks every document's out-of-fold logits) | `test_every_fold_holds_documents_so_the_temperature_is_never_fitted_on_zeros` |
| Folds are a balanced SHA-256 order of the seed and index, the same on every numpy version | `test_folds_are_a_balanced_sha256_order_of_the_seed_and_index` |
| Predict scores from the model's own IDF, weights, bias and temperature, raw and calibrated | `test_predict_scores_from_the_model_s_own_idf_weights_bias_and_temperature` |
| Temperature ties go to the first, lowest grid value; only a genuine tie of the unclipped log loss counts | `test_temperature_ties_go_to_the_first_lowest_grid_value`, `test_temperature_fit_compares_the_true_log_loss_not_a_clipped_one` |
| The fitted temperature never makes the final model's scores on its training documents non-finite (a tiny `temperature_low` the out-of-fold logits tolerate is left out); a grid of only such temperatures is refused | `test_the_temperature_never_overflows_the_final_model_s_scores_on_its_own_training_documents` |
| Features survive an IDF whose squares overflow; a document with no vocabulary word stays valid | `test_features_survive_an_idf_whose_squares_overflow_and_an_empty_document_stays_valid` |
| Scores that overflow are refused before the softmax hides them; finite scores whose probabilities round to zero stay valid | `test_predict_refuses_scores_that_overflow_before_softmax_but_keeps_underflowing_probabilities` |
| `class_weight: none` trains bit for bit as the pre-weighting gradient descent (the trainer re-run with that fit swapped in, on an imbalanced corpus, at both levels) | `test_class_weight_none_trains_bit_for_bit_as_the_unweighted_fit` (2 cases) |
| `class_weight: balanced` lifts the minority label's bias and raw logit margin, for the level it is set for and never the other; the model records the weighting it used | `test_balanced_class_weight_lifts_the_minority_label_at_the_level_it_is_set_for` (2 cases) |
| The settings and the model stay hashable: `class_weight` is stored as sorted `(level, value)` pairs, a mapping given on construction cannot change them later, and the model file still holds a plain `{level: value}` map | `test_settings_and_model_are_hashable_and_their_class_weight_cannot_change` |
| Balanced row weights are `n / (k * n_c)` over the labels present in the fit; a balanced corpus fits as the unweighted one; integer row weights summing to `n` fit as the unweighted fit of each row repeated that many times, in the weight matrix and the bias alike | `test_row_weights_follow_the_scikit_learn_formula_and_weigh_as_repeated_rows` |
| Balanced weights of an out-of-fold fit come from its fold's training rows: flipping a held document's label leaves its fold's logits alone | `test_a_document_never_shapes_the_features_of_its_own_out_of_fold_score` (`balanced` case) |
| The committed config trains a class model unweighted and a subclass model balanced, and each model file records which | `test_command_trains_diagnoses_and_cross_checks_without_printing_document_text`, `test_command_scores_a_subclass_model_per_subclass_and_cross_checks_by_class` |
| `max_chars`, `vocab_size`, `l2` and `steps` each change the trained model (from a baseline the test sets, not the committed config) | `test_each_training_setting_changes_the_trained_model` (4 cases) |
| A model file that does not fit is refused, naming the field and never its value (an integer too large for a float in a coefficient or a setting included); the model records its training input hashes; labels that mix levels or lack their level's shape are refused; so is a `class_weight` missing, not a map, of another value than `none` or `balanced`, or naming another level than the model's; a v1 model file, trained before class weights, is refused by its schema (the model file is `mailroom-dojo/intake-classifier/v2`), not as malformed settings | `test_refuses_a_model_file_that_does_not_fit` (30 cases), `test_training_is_deterministic_and_the_model_file_round_trips` |
| The out-of-fold accuracy carries its Wilson interval and count | `test_out_of_fold_accuracy_carries_its_wilson_interval_and_count`, and the train print in the command test |
| The settings file, not the code, decides the word length and the temperature grid | `test_min_word_length_from_the_settings_decides_the_vocabulary`, `test_the_temperature_grid_comes_from_the_settings` |
| The committed config loads; a missing, unknown or bad value is refused (a NaN floor, an integer too large for a float, and a `min_word_length` above `max_chars` or the regex repeat limit included, and a `class_weight` that leaves out a level, names an unknown one, holds another value or is not a map), a config of the old shape (schema v1, no `class_weight`) by its schema (the config is `mailroom-dojo/intake-classifier-config/v2`), and invalid YAML by file and line, never the loader's text | `test_the_committed_config_sets_every_setting_and_flags_every_disagreement`, `test_the_config_refuses_a_missing_unknown_or_bad_value` (19 cases, editing parsed keys so they hold whatever the tuned values are) |
| The command trains with the config's settings, takes its floor from the config unless `--min-confidence` overrides it, and hashes the config into each report | `test_command_trains_diagnoses_and_cross_checks_without_printing_document_text` |
| Training it cannot do is refused, a diverging fit, a grid with no finite loss, labels mixing class and subclass levels and a `class_weight` that sets nothing for the labels' level by name | `test_refuses_training_it_cannot_do` (7 cases) |
| Diagnostics count hits, unseen labels (with the seen-label accuracy's support and interval), groups and confusions (capped), with the raw and calibrated Brier scores; an unseen truth is never a hit | `test_diagnostics_count_hits_unseen_labels_groups_and_confusions` |
| The disagreement check flags by class above a floor and counts catches, false alarms and silent misses, each over its own denominator | `test_disagreement_flags_by_class_with_confidence_floor_and_counts_what_flags_catch` |
| A subclass model is read by its class mass, not its top subclass; a class tie goes to the higher-ranked label | `test_disagreement_reads_a_subclass_model_by_its_class_mass_not_its_top_subclass` |
| The floor is inclusive; unpaired documents count on both sides | `test_disagreement_floor_is_inclusive_and_unpaired_counts_both_sides` |
| Unpaired documents and missing labels are refused; the floor has no default in code | `test_disagreement_refuses_unpaired_documents_unless_allowed_and_needs_every_label` |
| A repeated id, an id, class or subclass that is not its shape, and a class holding `/` (in the documents or the sorter file) are refused by row, never by value | `test_an_input_row_that_does_not_fit_is_refused_by_row_never_by_value` (11 cases) |
| Published subclass values with capitals and spaces are read, every non-held-out one in the committed assignments included | `test_published_subclass_values_with_capitals_and_spaces_are_read` |
| Held-out and retired documents never enter; checks never score the training sets | `test_held_out_documents_are_never_selected_or_accepted`, `test_command_refuses_held_out_documents_and_in_sample_sets` |
| The committed held-out and retired ids are refused whatever `--splits` says, a link to the committed file included, the committed lists read beside the file it resolves to; an unreadable committed file is a refusal | `test_committed_held_out_documents_are_refused_whatever_splits_file_is_given`, `test_a_linked_splits_file_still_refuses_the_committed_retired_list` |
| The split files' hash and assignments come from one read, the committed files' hash and refusal set too | `test_a_split_file_swapped_and_restored_between_hash_and_parse_cannot_change_the_training_set`, `test_the_committed_refusal_set_comes_from_the_bytes_its_hash_names` |
| The committed files' hash is recorded as `committed_splits` (reports only, not the model's `training_inputs`) and rechecked before anything is written | `test_a_committed_retired_list_changed_during_the_run_is_refused` (2 cases) |
| Every other input (documents, settings, sorter, model) is hashed and parsed from one read; parse errors name the file given, never the private copy | `test_an_input_replaced_and_restored_around_its_parse_cannot_change_the_report` (4 cases) |
| `--out` is never written where a later run would read it as a retired list, judged by the name it gives (a link named like a retired list, a folder link, the folder of a linked `--splits`), nor over the file an existing retired-list link points to, a link retargeted there during the run included (checked again just before the write) | `test_out_is_refused_where_a_later_run_would_read_it_as_a_retired_list`, `test_out_through_a_link_named_like_a_retired_list_is_refused`, `test_out_is_refused_over_the_file_a_retired_list_link_points_to` (2 cases), `test_out_is_refused_over_a_file_a_retired_list_link_is_retargeted_to_during_the_run` (2 cases) |
| The model and report files are written `0600` whatever the umask, a rewrite too | `test_intake_model_and_report_files_are_private_whatever_the_umask` |
| The command trains, diagnoses and cross-checks without printing document text (a sentinel planted in a training and a dev document is absent from the train summary and both reports, and present in the documents file), and each report names its label tier | `test_command_trains_diagnoses_and_cross_checks_without_printing_document_text` |
| `--out` writes the printed report, `--top-k` sets k, `--allow-unpaired` lets a partial sorter run through | `test_command_honours_out_top_k_and_allow_unpaired` |
| A model whose scores overflow is refused, nothing written | `test_command_refuses_a_model_whose_scores_overflow` (2 cases) |
| A subclass model is scored per subclass and cross-checked by class | `test_command_scores_a_subclass_model_per_subclass_and_cross_checks_by_class` |
| A bad input is named | `test_command_names_the_bad_input` (3 cases) |
| A model trained under other split assignments is refused | `test_command_refuses_a_model_trained_under_other_split_assignments` |
| An input that changes while it is read is refused, in training and in the checks | `test_command_refuses_an_input_that_changes_while_it_is_read` |
| An input removed before the final check is refused the same way (exit 2, no path in the message), not a raw file error | `test_command_refuses_an_input_deleted_while_it_is_read` |
| A malformed model file's keys never reach the error text | `test_command_never_prints_a_key_from_a_malformed_model_file` |

Mutations shown to turn a test red (2026-12-05): fitting the temperature on in-sample logits
(the noise-label test: mean confidence 0.99, bar 0.7); reading a subclass model by its top
subclass; an exclusive floor; counting unpaired documents on one side; random fold draws;
keeping held-out documents from `--docs`; allowing the training sets in the checks; forcing
the class level; keeping retired documents in `select`; ignoring retired ids in `--docs`. Added with the config file
(2026-12-05): a fixed word pattern; a fixed temperature grid; accepting an unknown training key;
ignoring the config's floor; training with other settings than the config's; dropping the
interval from the train print; an unbounded `out_of_fold_correct`; allowing `--out` over
`--settings`. Regressions from the review bots, each red before its fix and green after: a
vocabulary and IDF shared across folds; a repeated vocabulary word accepted from a model file;
a class name holding `/`; the seen-label accuracy without its interval; a model not pinned to
its split files; inputs hashed apart from their reads (training and checks); a repeated JSON
key's name in the error text; the seen-label support counting every document. From the adversarial review: the seen-label interval over every document; the
out-of-fold interval over the fold count. From the #88 audit (2026-12-05), each survived the
earlier tests and now turns one red: the calibrated Brier score from the raw confidences;
false alarms over every labelled document; silent misses over the sorter errors; sorter
accuracy from its errors; `class_vote` ties to the last class; no confusions cap; temperature
ties to the last grid value; the raw confidence set to the calibrated one; IDF ignored at
predict; `max_chars`, `vocab_size`, `l2` or `steps` ignored; a repeated document or sorter id
accepted; `--out` never written; `--allow-unpaired` or `--top-k` ignored. Added with the audit's
fixes: the non-finite score refusal removed; each id, class and subclass shape check removed;
the subclass length cap removed, or spaces refused; a `class/subclass` sorter answer accepted;
`labels_tier` dropped; the fold order without the seed, unbalanced, or numpy's permutation
back in training; `training_inputs` not written, its keys unchecked, or not set by the
command; the divergence refusal removed. From the CodeRabbit review of #88 (2026-12-05), each
red before its fix (on the PR's earlier head) and under its mutation after: the committed
held-out ids ignored under another `--splits`; an unreadable committed file let through; the
assignments parsed from the live file rather than the hashed bytes; an `--out` matching the
retired-list glob allowed; an unseen truth credited as a top-1 or top-k hit; the raw Brier
score from the calibrated confidences; the YAML loader's text re-raised; no scaling before the
feature norm; a grid with no finite loss returning 1.0; mixed label levels, or a label without
its level's shape, accepted. From CodeRabbit's second pass on #88 (2026-12-06), each red on the
earlier head and under its mutation after: `--out` resolved before its name was checked, or the
folder of a linked `--splits` left out; the committed check skipped for a `--splits` link, or
the committed lists read beside an unresolved link; a non-split input parsed from the given
file rather than the hashed bytes, or a parse error naming the private copy; the private mode
set to `0644`, or ignored by the writer; the temperature loss capped at `-log 1e-12`; mixed
label levels accepted by the trainer. From CodeRabbit's third pass on #88 (2026-12-06), each
red on the earlier head and under its mutation after: the OverflowError guard removed from the
number conversion, or the floor converted before its range check; the finiteness check moved
back after the softmax, or a probability that rounds to zero refused; the resolved comparison of
`--out` with existing retired lists removed, or done unresolved; the committed files left out of
the final check, or parsed from a separate live read. Two test-only fixes, each shown failing
with correct code under a re-tuned committed config and passing after: the fold test with a grid
of 0.01 to 0.02 (now also red when only one fold's logits are filled), and the settings test
with `l2: 0.5` (still red when the fit ignores `l2`). The config cases edit parsed keys: with the shipped floor moved to
0.5, only the test that pins the shipped floor goes red.

Class weights (2026-12-06), each mutation turning the named tests red and restored: every
balanced weight set to one (the minority-lift test at both levels, and the formula test);
weights computed from all rows rather than the fold's training rows (the out-of-fold test's
`balanced` case); weights inverted to `n_c / n` (the minority-lift and formula tests); the level
resolution swapped, so class trains balanced (the minority-lift and bit-for-bit tests at both
levels, and both command tests); the `none` or `balanced` value check removed (the config and
model-file `class-weight-unknown-value` cases); the model reader's level check removed (the
model-file `class-weight-other-level` and `class-weight-both-levels` cases).
The row weights in the weight-matrix gradient (`x.T @ gradient`) were first guarded by no
test: with `x.T @ (error / len(x))`, all 129 tests stayed green, since the minority-lift margin
includes the bias. The repeated-rows equivalence in the formula test now goes red under that
mutation, and under the bias-only one (`(error / len(x)).sum(axis=0)`, which also turns the
minority-lift test red at both levels). Storing `class_weight` as the mapping it was given,
or as any mutable form, fails the import-time `replace` of the committed settings, so the whole
file goes red at collection; dropping the sort turns the hashable-settings test red.
The model file's schema id moved to `mailroom-dojo/intake-classifier/v2`: with it left at v1, a
v1 file without `class_weight` was refused as "malformed: settings", and the model-file
`schema-v1` case went red. The config's schema id moved to
`mailroom-dojo/intake-classifier-config/v2` (#103 CodeAnt): with it left at v1 in the reader
and the config, an old-shape config was refused for its missing key, not its schema, and the
config `old-v1-shape` case went red. How these runs were made, so they can be rerun: one
scratch script replaces one exact source string per mutation, runs
`PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest packages/dojo/tests/test_intake_classifier.py -q -p no:cacheprovider`,
and restores the file. Keep the bytecode setting: a mutation and its restore in the same
second, at the same size, can leave a stale `.pyc` that Python still trusts.

## G3b: label tier slices in the metric table

Issue #47 (metric table version 5; ADR-0011; ADR-0026; gold gate design, sections 2 and 5).
Each result is keyed by (metric id, tier slice); views and the archive gate read the trusted
slice.

| Claim | Test |
|:---|:---|
| A valued labelled measure states its tiers under every row | `test_metric_table.py::test_a_valued_labelled_measure_must_state_its_tiers_under_every_row` (a row that takes silver, a default view row, an archive gate row, a gold-only row, the label-free headline `ttft_seconds`, the structural archive gate row `judge_error_rate`; through `check` and `check_for_view`) |
| Silver is never pooled with gold or ground truth | `test_metric_table.py::test_a_measure_pooling_silver_with_trusted_tiers_is_refused_under_any_row` (six rows of every kind by three pooled sets) |
| A measure on a tier its row leaves out is refused | `test_metric_table.py::test_a_measure_on_a_tier_its_row_leaves_out_is_refused` (the benchmark off gold or on silver, calibration on silver, any tier under `ttft_seconds` or `judge_error_rate`, which need no labels; through `check` and `check_for_view`) |
| `check_for_view` takes exactly what `view_measures` keeps on a view row | `test_metric_table.py::test_check_for_view_takes_exactly_what_view_measures_keeps_on_a_view_row` (a missing silver slice, a silver slice, a trusted slice, a missing measure with no tier, a label-free headline) |
| `label_slice` keys each result by its slice | `test_measure.py::test_label_slice_keys_a_result_by_trusted_or_silver_and_names_the_rest` (no tier, gold, ground truth, both, silver, each pooled set, an unknown word; only `trusted` and `silver` lie in `LABEL_SLICES`) |
| `check` takes a headline's silver slice; its view does not | `test_metric_table.py::test_the_silver_slice_of_a_headline_passes_check_but_not_its_view`, `test_a_headline_view_over_silver_or_unstated_labels_is_refused`, `test_a_headline_view_over_gold_and_ground_truth_is_accepted`, `test_an_optional_labels_headline_measured_without_labels_is_not_refused`, `test_a_headline_with_unstated_ground_truth_still_refuses_silver` |
| Default views, guards and the archive gate read the trusted slice | `test_metric_table.py::test_every_trusted_only_view_refuses_silver_and_takes_its_trusted_slice`, `test_reads_trusted_only_is_the_labelled_view_and_gate_rows`, `test_view_measures_keep_the_view_rows_and_drop_the_silver_slice` |
| The loader refuses bad tiers | `test_metric_table.py`'s loader fault table: tiers not a list, a tier twice, out of order, an unknown word, tiers on a label-free row, a kept labelled row without tiers, a headline on gold alone, an archive gate row, a default view's metric and its guard without gold or ground truth |
| Each `*_vs_gold` row declares per-slice computation (its tiers; no producer computes it until `score_run`, #48); no `_vs_silver` row | `test_metric_table_parity.py::test_each_vs_gold_row_is_computed_per_tier_slice_and_its_view_reads_the_trusted_one` |
| Only calibration, the threshold fit's routing AURC rows and the benchmark leave silver out | `test_metric_table_parity.py::test_only_calibration_the_threshold_fit_and_the_labeling_benchmark_leave_silver_out`, `test_the_labeling_rows_rest_on_gold_and_feed_the_benchmark_only` |
| Only utility and an agreement coefficient may be negative | `test_metric_table.py::test_only_utility_and_an_agreement_coefficient_may_be_negative` |

Mutation check (G3b, ADR-0026 model), each applied by a scratch script that restored the
files, over `test_metric_table.py` and `test_metric_table_parity.py`:

| Mutation | Result |
|:---|:---|
| the unstated-tiers rule in `MetricTable.check` removed | 5 failed |
| the pooled-slices rule in `MetricTable.check` removed | 20 failed |
| the tiers-inside-the-row rule in `MetricTable.check` removed | 4 failed |
| `label_slice` reads a pooled set as trusted | 20 failed |
| `check_for_view` lets silver through | 7 failed |
| archive gate rows left out of the view rows | 3 failed |
| default view metrics and guards left out of the view rows | 4 failed |
| `view_measures` keeps the silver slice | 1 failed |
| the loader's headline and archive-gate tiers rule removed | 2 failed |
| the loader's default-view metric and guard tiers rule removed | 3 failed |
| a kept labelled row allowed without tiers | 1 failed |
| `confidence_calibration_error` widened to silver in `metrics.yaml` | 3 failed |
| `labeling_distance` widened to silver in `metrics.yaml` | 3 failed |

Mutations after the final pre-PR review of PR #89, each restored (the first three over
`test_metric_table.py`, the last over `test_measure.py -k label_slice`):

| Mutation | Result |
|:---|:---|
| the tiers-inside-the-row rule skipped when the row names no tier (`row.tiers and …`) | 2 failed |
| the unstated-tiers rule skipped under a row that needs no labels | 2 failed |
| `check_for_view` refuses only a valued, labelled measure outside the trusted slice | 1 failed |
| `label_slice` without its "no tier is `none`" branch | 1 failed |

## G6: gate round cells, the audit sampler and the blind packet

Plan: `docs/plans/2026-12-03-gold-gate-and-subclass-schemas-plan.md`, step G6 (cells and the
sampler) and the export half of the blind packet; design section 3, "Person review, blind". The
command-line tests are in `test_gate_round_script.py`.

| Claim | Test |
|:---|:---|
| A round draws from `dev` only | `test_gold_gate_cells.py::test_a_round_draws_from_dev_only` (heldout, heldout-retired, calibration, pool) |
| A held-out or retired document is refused at every step, never dropped | `test_gold_gate_cells.py::test_a_held_out_document_is_refused_whatever_its_row_says`, `test_a_hand_made_cell_file_with_a_held_out_document_is_refused`; `test_gate_round_script.py::test_cells_refuses_a_held_out_document`, `test_sample_and_packet_refuse_a_cell_file_with_a_held_out_document` (sample, packet) |
| A candidate must agree with its committed split; duplicates and unassigned documents are refused | `test_gold_gate_cells.py::test_a_row_whose_set_differs_from_its_assignment_is_refused`, `test_a_document_without_an_assignment_is_refused`, `test_a_duplicate_document_field_is_refused` |
| Without `--select`, only selected core and family-add rows become cells | `test_gold_gate_cells.py::test_without_a_selection_only_selected_core_and_family_add_rows_are_kept`, `test_a_queue_without_the_selection_columns_is_refused`; `test_gate_round_script.py::test_without_select_only_selected_core_and_family_add_rows_become_cells` |
| Other splits and existing gold are left out, and only the gold actually left out is counted | `test_gold_gate_cells.py::test_other_splits_and_existing_gold_are_left_out`, `test_only_gold_cells_that_would_be_kept_are_counted_as_gold_left_out`, `test_the_retired_list_overrides_the_assignment_and_only_human_decisions_are_gold` |
| Existing gold comes only from the snapshot the client profile pins | `test_gate_round_script.py::test_cells_refuses_a_labels_snapshot_the_profile_does_not_pin` (other hash, other snapshot) |
| Ids are tokens, checked when a cell is built | `test_gold_gate_cells.py::test_a_round_id_that_is_not_a_token_is_refused`, `test_an_empty_or_odd_id_is_refused_when_the_cell_is_built`; `test_gate_round_script.py::test_a_round_id_that_is_not_a_token_is_refused_by_the_command_line` |
| A cell names its value by hash only and serialises deterministically | `test_gold_gate_cells.py::test_a_cell_names_its_value_by_hash_only`, `test_cells_serialise_the_same_bytes_whatever_the_input_order`, `test_a_cell_file_carrying_a_value_is_refused` |
| Source rank and tier follow the documented rule; a selection keeps its order, counts its keys off dev and needs ASCII review orders | `test_gold_gate_cells.py::test_source_rank_follows_the_reason_and_every_cell_is_silver`, `test_a_selection_keeps_its_eligible_rows_in_review_order`, `test_a_selection_key_off_the_split_is_counted_and_order_must_be_ascii_digits`; `test_gate_round_script.py::test_a_selected_key_off_dev_is_counted_in_the_digest` |
| The audit meets the rate, the per-class minimum, the cap and one per stratum, with small strata pooled per field | `test_gold_gate_sampler.py::test_the_class_target_is_the_rate_or_the_minimum_capped_at_all_cells`, `test_the_allocation_meets_the_rate_the_minimum_and_one_per_stratum` (hypothesis), `test_small_strata_pool_per_field_and_a_small_class_is_taken_whole`, `test_strata_whose_joined_labels_collide_stay_apart_in_the_record` (each stratum records its subclass and field apart, since ids may hold `/`), `test_largest_remainders_and_ties_follow_the_documented_rule`, `test_an_equal_deficit_goes_to_the_larger_stratum`, `test_owed_strata_can_leave_another_stratum_below_its_quota_floor` |
| The policy comes from the registry, not code; the draw is recorded | `test_gold_gate_sampler.py::test_the_policy_is_read_from_the_threshold_registry`; `test_gate_round_script.py::test_the_sample_manifest_is_written_and_deterministic` (its input and audit hashes equal the files' cell-list hashes) |
| The draw is seeded and order-free | `test_gold_gate_sampler.py::test_the_draw_does_not_depend_on_input_order` (hypothesis), `test_a_different_seed_gives_a_different_draw` |
| The packet is blind and never prefilled | `test_gold_gate_packet.py::test_the_packet_is_blind_to_source_tier_rank_verdict_and_queue`, `test_the_person_columns_are_never_prefilled`, `test_the_order_is_seeded_and_ignores_the_input_order` |
| Packet values match their cells; the manifest holds ids, decisions and hashes only | `test_gold_gate_packet.py::test_each_value_matches_its_cell_hash_and_a_changed_value_is_refused`, `test_a_cell_without_its_value_or_from_another_round_is_refused`, `test_the_manifest_holds_ids_and_hashes_only`, `test_a_manifest_for_a_split_other_than_dev_is_refused` (both manifests record the split; held-out, retired and calibration refused) |
| The packet is written atomically, manifest last | `test_gold_gate_packet.py::test_a_failed_write_leaves_no_manifest_and_no_temporary_file` (a failing rename injected), `test_a_second_writer_into_the_same_directory_is_refused_while_the_first_writes` (a rival write injected mid-write) |
| The packet is never written inside a git working tree | `test_gate_round_script.py::test_packet_refuses_an_output_inside_a_working_tree` |
| A bad input is a one-line refusal with no traceback and no local path | `test_gate_round_script.py::test_an_unreadable_input_is_refused_without_a_traceback_or_a_local_path` (missing file, not UTF-8, short row, field over the csv limit, nested cell line, a bad split row whose error carries its path), `test_a_path_with_spaces_is_cut_to_its_file_name_in_a_refusal`; `test_gold_gate_cells.py::test_a_malformed_queue_row_is_refused_by_line` (short, long, oversized), `test_a_deeply_nested_cell_line_is_refused` |
| A refusal never echoes an input value | `test_gold_gate_cells.py::test_a_refusal_names_the_key_and_line_never_the_value`, `test_a_cell_file_with_a_non_token_id_is_refused_by_key_and_row`; `test_gate_round_script.py::test_a_free_text_id_is_refused_without_echoing_it`, `test_a_bad_json_line_is_refused_without_echoing_its_text` (a duplicated key) |
| Outputs never overwrite an input or an earlier output | `test_gate_round_script.py::test_an_existing_output_or_an_input_is_never_overwritten` (cells onto its queue or a file, sample onto a file or its manifest) |
| The command line runs end to end | `test_gate_round_script.py::test_the_command_line_runs_cells_sample_and_packet_end_to_end` |

Mutation check (G6), each applied by a scratch script that restored the file, over the four G6
test files (97 tests), measured on the final head:

| Mutation | Result |
|:---|:---|
| the per-class minimum dropped from the class target | 8 failed |
| the held-out refusal in `build_cells` removed | 5 failed |
| a `reason` column added to the packet | 1 failed |
| the default round filter (selected, core or family_add) removed | 2 failed |
| `schema_role` and `selection_status` no longer required in the queue | 1 failed |
| the gold count taken over every gold key | 2 failed |
| the round id check skipped | 6 failed |
| the round id `..` check removed | 1 failed |
| the token check in `Cell` removed (a hand-made cell file) | 1 failed |
| owed strata not given one cell first | 3 failed |
| the allowed decisions left out of the packet manifest | 1 failed |
| the packet manifest renamed into place before the CSV | 1 failed |
| the split re-check removed from `sample` | 1 failed |
| the split re-check removed from `packet` | 1 failed |
| the profile pin check removed | 2 failed |
| `OSError` not caught by the script | 1 failed |
| `UnicodeDecodeError` not caught by the script | 1 failed |
| the registry hash left out of the sample manifest | 1 failed |
| the short or long CSV row check removed | 2 failed |
| `csv.Error` not turned into a refusal | 1 failed |
| `RecursionError` not turned into a refusal | 1 failed |
| a token refusal that echoes the value | 2 failed |
| the candidate token check before any message removed | 1 failed |
| `without_paths` made the identity | 1 failed |
| the larger-stratum tie-break removed | 1 failed |
| the larger-stratum tie-break reversed | 1 failed |
| the sample manifest's input hash taken over the audit cells | 1 failed |
| selected keys off the split not counted | 2 failed |
| the ASCII-digit review_order check removed | 1 failed |
| existing outputs not refused | 4 failed |
| the quoted-path scrub removed (a folder with a space) | 1 failed |
| a bad JSON line passed through with its parser text | 1 failed |
| a stratum's subclass and field taken from its joined label | 1 failed |
| the packet directory's lock file created without `O_EXCL` | 1 failed |
| the split check removed from `audit_manifest` | 3 failed |
| the split check removed from `build_packet` | 3 failed |
| the split left out of the sample manifest | 1 failed |
| the split left out of the packet manifest | 2 failed |

## `score_run`: a whole sealed run from the record (issue #48)

`test_score_run.py` builds every run under `tmp_path` through the record package's public
writer (`EventLog.create_run`, `open_writer().append`, `BlobStore.put`, `seal_run`), in the
importer's shape, and scores it with the legacy stage contract v2. No model call, no network.

| Claim | Test |
|:---|:---|
| The scorecard reproduces hand-computed numbers, per slice, never pooled | `test_scorecard_reproduces_hand_computed_numbers`: three documents, exact-match fields with one tier each; trusted 0.5 (n 3), silver 0.6667 (n 3), per-field rows, missing slices with reasons, no row holds the pooled 0.625; class rows missing ("class label tier not published") |
| A broken document leaves every row and is counted | `test_a_broken_document_leaves_every_row_and_is_counted`: a document without its intake original fails `S0.intake_original` (integrity error); numbers equal the three-document run's; one `contract_failures` row and one `excluded_by_contract` |
| Silver-only labels give no headline value | `test_a_silver_only_run_has_no_headline_value_and_a_silver_row`: the headline is missing with a reason; the silver row is 0.6111 |
| Every refusal is named | `test_score_run_refuses_by_name`: unsealed, tampered byte, pruned, snapshot, manifest and contract pins, contract pinned but absent, unverified under `refuse`, placeholder schema, `check_evidence`, contract `refuse`, vocabulary missing, duplicate label content hash |
| Only the sealed prefix is scored | `test_events_appended_after_the_seal_do_not_change_the_scorecard`: an all-wrong item event after the seal changes no byte; the reader notes one unsealed event |
| The Dojo writes nothing to the record | `test_scoring_writes_nothing_to_the_store` (every file's path, size and sha256 unchanged) and `test_boundaries.py::test_no_module_names_a_record_write_api` (no write API named; only `runs/record_reader.py` imports `mailroom_record`), with a planted positive control |
| One input, one byte string; every input is hashed | `test_label_order_does_not_change_the_scorecard_bytes`; `test_each_input_is_in_the_inputs_hash` (profile, metric table, snapshot, outcome selectors) |
| A failed run-scope error rule refuses the run under either policy (#96) | `test_a_failed_run_scope_error_rule_refuses_the_run_under_either_policy` (an empty run fails `S0.run_has_documents`; mutation: the `run_errors` refusal skipped, both cases red) |
| Every document is in exactly one bucket | `test_every_document_lands_in_exactly_one_bucket` (eight documents, one per bucket; zero buckets score 0); `test_document_counts_refuse_buckets_that_do_not_sum_to_the_run` |
| The class-tier decision is one constant | `test_class_rows_are_computed_once_the_class_label_tier_is_set`: accuracy 0.6667, F1 0.8 on the trusted slice |
| Accuracy carries its interval | `test_the_accuracy_row_carries_its_wilson_interval`: 2/3 over n 3, 95% Wilson [0.2076, 0.9386] |
| A header rewritten after verification cannot reopen the run | `test_a_run_turned_into_a_service_period_after_verification_is_refused` (`UnsealedRunError`) |
| The outcome selectors stay immutable and hashable | `test_outcome_selectors_refuse_mutable_or_non_text_values`: a list in any of the four sequences, a non-string item, a lone surrogate, a list or None scalar is a `TypeError`; `test_equivalent_outcome_selectors_share_one_inputs_hash` (reordered and repeated entries) |
| A seal changed after verification, without its hash recomputed, is refused (a replacement whose hash is recomputed is not detected: that needs `verify_run` to return the seal it verified) | `test_a_record_or_seal_changed_after_verification_is_refused` (its `seal-` cases): a head edited with the stale hash (`seal_mismatch`), not JSON or unreadable (`seal_corrupt`), removed (`seal_missing`) |
| The accuracy interval contains the exact one | `test_the_accuracy_interval_contains_the_exact_one`: 2/6 gives [0.0967, 0.7001] around the exact [0.096769, 0.700012] |

Mutations, each restored (one targeted test per row, `-n 0`): slices pooled; the prefix ignores
the seal; integrity failures not excluded; the headline shows silver; the snapshot pin skipped;
an unsealed run accepted; damage accepted; the profile left out of `inputs_hash`; the bucket sum
unchecked; an unreadable output scored; class pairs read the true class; the reader writes a file
to the store; the reader names `.put`. Each turned its test red (1 failed).

Mutations after the #106 review fixes, each restored (`-k` on the named test): the status-less field
falls back to `mixed`; the reader's header closed re-check removed; the provenance records
`LEGACY_SELECTORS` instead of the selectors passed; accuracy drops its interval (each 1 failed); the
selectors accept a list (4 failed). After the pre-PR review: the selectors' provenance not frozen
(1 failed); the item check and the scalar check each removed (2 failed); the seal's own hash not
re-checked (1 failed). On the previous commit the new interval, seal, surrogate and equivalence
tests fail (5 failed).

## MAUD and CUAD Task 2: the `ratio` and `matching_right_period_ordinal` plug-ins

Build plan `docs/plans/2026-12-04-merger-and-contract-schemas-from-maud-cuad-plan.md`, Task 2.
Both scorers are new (no old-Dojo or sandbox counterpart), so they are pinned by their
documented tables rather than by a differential corpus.

| Claim | Test |
|:---|:---|
| A ratio parses only as one decimal or fraction, never raising, never slow | `test_ratio_scorer.py`: the parse table (decimal, trailing zero, unit words in any case, fraction, float through `repr`, an int through `str`, at the 30-digit cap); the not-a-ratio table (range, collar, NaN, sNaN, Infinity, an exponent of a billion, 10,000 and 31 digits, a sign, a zero denominator, non-ASCII digits, an exponent float, both bools, an int of 31 digits, an int past `str`'s 4,300-digit limit, a negative int, None, a list) gives None, and the whole table parses in under a second |
| A ratio matches only at the label's precision | `test_ratio_scorer.py`: the score table, half-even ties both ways, a fraction label exact, a whole-number label's half-unit tolerance (`1.4` against `1` is 1, `1.5` is 0); an unreadable label raises `UnscorableExpected`, also against the `NO_PREDICTION` sentinel (the plug-in contract `score_extraction` relies on), which it otherwise scores 0.0 |
| The ordinal scorer credits step distance and nothing else | `test_ordinal_scorer.py`: the scale, exact terms and credits; every scale pair scores `credits[abs(i - j)]`; exact terms against themselves and every other term; unknown terms 0.0 even against themselves; a credit list that does not fit the scale is refused; the constant and the bundled scorer's credit at every distance equal the registry entry (`test_the_bundled_scorer_gives_the_registered_credits`) |
| Both are bundled, resolvable and never shadow a built-in | `test_scorer_registry.py`: `test_a_profile_naming_a_bundled_merger_plugin_resolves_it`, `test_no_bundled_plugin_shadows_a_builtin_type` |
| Closed types need a vocabulary, others refuse one | `test_profile_loading.py`: `test_a_closed_plugin_type_takes_a_vocabulary` and the two failure cases above |
| An unreadable label is unscored, and a closed plug-in field folds | `test_extraction_scoring.py`: `test_an_unparsable_expected_ratio_is_unscored_not_zero` (out of `field_scores` and the mean, `unscorable_label_fields` serialised only when non-empty, the audit run beside it does not raise), `test_an_unscorable_label_is_unscored_even_with_no_prediction` (the label is judged before the missing-prediction rule), `test_a_list_with_one_unreadable_label_is_unscorable_whatever_the_prediction` (missing, empty and one-item predictions), `test_unscorable_label_fields_are_sorted_whatever_the_label_order`, `test_a_closed_plugin_field_folds_onto_its_vocabulary_before_scoring`, `test_a_closed_plugin_field_audit_is_retried_on_folded_labels` (an unfolded "4 Business Days" matches only after the retry) |
| The audit reads an unreadable label as unmatched | `test_audits_presence_trace.py`: `test_audit_treats_unscorable_expected_as_unmatched` (grounded in the text: true; not grounded: hallucinated; in a list audit the collar item matches nothing and the readable one still matches); `test_extraction_scoring.py`: `test_a_list_with_one_unreadable_label_is_unscorable_whatever_the_prediction` (the list audit inside `score_extraction` does not raise), `test_the_audit_matches_nothing_against_a_label_the_scoring_found_unscorable` (a `name` field with a `ratio` override: the collar the scoring left unscorable is not matched under `name`; a readable label still is) |
| The label probe never crashes a plug-in and never depends on the prediction | `test_extraction_scoring.py`: `test_a_text_only_plugin_survives_the_label_probe` (a plug-in calling `predicted.strip()` is scored as before, scalar and list), `test_whether_a_label_is_unscorable_does_not_depend_on_the_prediction` (a `predicted_value_type_override` to `ratio`: a collar label is unscorable for a missing, an "n/a" and a "0.4" prediction), `test_an_override_type_still_scores_a_label_it_reads`; `test_scorer_registry.py`: `test_is_plugin_is_true_only_for_a_plugin_scorer` |
| The matching-right exact terms are scored end to end | `test_extraction_scoring.py`: `test_the_no_matching_right_term_is_scored_end_to_end` (1.0 against itself, 0.0 against a scale term; the term was `none`, a null word skipped as empty, until the owner ruling of 2026-12-08) |
| A list of a type that can refuse a label is not a profile type | `test_profile_loading.py`: the `a ratio list` failure case; `test_scorer_registry.py`: `test_the_scalar_only_types_are_the_bundled_plugins_that_refuse_a_label` |

Mutations, each restored (`-n 0`, the named file or `-k`), every one red: every ordinal miss
scores 0 (the plan's mutation; 2 failed: the whole pair table and the 0.667 fold case); an unknown term matches
itself (3 failed); the credit-count check removed (1 failed); the credits changed from the
registry's (4 failed); no rounding to the label's places (5 failed); half-up instead of
half-even (2 failed); the 30-digit cap removed (1 failed); an int read with no digit bound
before `str` (2 failed); a zero denominator accepted (2
failed); unit words dropped (4 failed); an unreadable label scoring 0 instead of raising (1
failed); the label judged only when a prediction exists, the old behaviour (3 failed) or only
when none exists (3 failed); `UnscorableExpected` not caught in the scalar audit (1 failed) or the list audit (2 failed);
`entity_list:ratio` accepted at load (1 failed); `ratio` left out of `SCALAR_ONLY_TYPES` (2
failed); `unscorable_label_fields` never serialised (1 failed); the fold for `label` only (1 failed); the audit's folded retry for `label` only (1 failed, the whole suite run);
an ordinal field without vocabulary accepted (1 failed); `matching_right_period_ordinal` left
out of `CLOSED_TYPES` (1 failed); `ratio` not bundled (2 failed); a bundled plug-in named
`money` (1 failed). Final review fixes (scratch script, `-n 0`): the probe catching only
`UnscorableExpected` (2 failed); the label judged on the declared type only (3 failed);
`is_plugin` as `scorer is not None` (7 failed); the exact term back to `none` (1 failed).
PR #123 review fixes (`-n 0`, the named file): the registry entry's 0.667 changed to 0.66 (1
failed), the bundled scorer built from `(1.0, 0.5, 0.25, 0.0)` (2 failed); before each fix, its
regression test failed on the old code (the closed override accepted at load: 1 failed; the
audit matching an unscorable label under `name`: 1 failed).

## The run layer: completion, tokens, latency and cost per launch path (issue #49, D5, first chunk)

`test_run_layer.py` writes each synthetic run under `tmp_path` through the record package's
public writer and reads it back with `open_sealed_run`, so the run layer reads what a sealed
record holds; the property test uses an in-memory `SealedRun` built from `Event.build`. The
price sheets are synthetic. No model call, no network.

| Claim | Test |
|:---|:---|
| The figures reproduce hand-computed numbers: tokens, latency mean and percentiles, tokens per second, error rate and the token-priced cost with tiers and cached tokens, per run and per (agent, model); the success rate and cost per document per run; the cost per document per class (the class scope holds nothing else) | `test_hand_computed_tokens_latency_completion_and_cost` (worked in the test's comment) |
| Every launch path goes through one reader; a field a backend does not report is missing with `not_reported_by_backend` (or `no_price_for_model`), never zero or a partial sum | `test_each_launch_path_reports_its_fields_or_says_they_are_missing` (OpenRouter-, Modal/vLLM-, Compose- and local-like runs) |
| A new backend label needs no code change | `test_a_new_backend_label_scores_with_no_code_change` |
| A run with no model call has no zero cost | `test_a_run_with_no_model_call_reports_every_call_figure_missing` |
| The reader keeps the record's fields and reads the prompt hash from the header | `test_the_reader_keeps_record_fields_as_written` |
| Normal finish reasons count as completed; length and overflow keep their class; another backend's tokens are a selector value | `test_completion_classes_keep_error_signals`, `test_a_backend_with_other_finish_tokens_is_a_selector_value` |
| A broken price sheet is refused, naming its path; a call the sheet cannot price gets a reason, never 0; the committed sheet loads and lists no unchecked price | `test_the_price_sheet_loader_refuses_a_broken_sheet`, `test_a_call_the_sheet_cannot_price_gets_a_reason_not_a_price`, `test_the_committed_price_sheet_loads_and_lists_no_unchecked_price` |
| The price sheet and the selectors are in the card hash | `test_the_price_sheet_and_selectors_are_in_the_card_hash` |
| Per-agent figures add up to the run's | `test_agent_groups_add_up_to_the_run` (hypothesis) |
| Every input that changes only the provenance (an unused model's rate, the class map, the outcome selectors) changes the card hash | `test_every_input_that_leaves_the_rows_alone_still_changes_the_card_hash` |
| The card hash and row order follow neither the hash seed nor the input order (None sorts before "") | `test_the_card_hash_does_not_depend_on_the_hash_seed`, `test_rows_tied_but_for_none_against_empty_sort_the_same_whatever_their_input_order` |
| A blank agent or model is read as none named, and a blank model has no price; a class map value that is not a non-blank string is refused, naming the document | `test_a_blank_agent_or_model_scores_as_none_named`, `test_a_class_map_value_that_is_not_a_class_name_is_refused` |
| A price too large for a float is missing (`price_out_of_range`), never inf; cached tokens fall back to the input rate | `test_a_price_too_large_for_a_float_is_missing_with_a_reason_not_inf`, `test_cached_tokens_fall_back_to_the_input_rate_when_a_tier_has_none` |
| A zero latency, or one so small its seconds round to 0, gives no rate (`zero_latency`); a rate, sum or mean too large for a float is missing (`value_out_of_range`, or `price_out_of_range` for cost), never a crash | `test_a_zero_latency_gives_no_tokens_per_second`, `test_a_tiny_positive_latency_gives_a_missing_rate_not_a_crash`, `test_an_aggregate_too_large_for_a_float_is_missing_not_a_crash` |
| Token counts are summed exactly and rounded once, even near int64 max | `test_token_counts_sum_exactly_before_one_conversion_to_float` |
| Run-level calls count in the run's cost per document, never a class's | `test_run_level_calls_count_in_the_run_cost_but_in_no_class` |
| A figure missing for several reasons names one token by fixed priority; a scope with no document says `no_document` | `test_a_figure_missing_for_several_reasons_names_one_by_fixed_priority`, `test_a_run_with_no_document_says_so_in_one_token` |
| The card cannot be changed after hashing, and pickles | `test_a_run_layer_card_cannot_be_changed_after_hashing_and_pickles` |

Mutations, each restored (the whole file run per mutation): the tier boundary `>=` made `>`; cached
tokens priced at the input rate; equal tier thresholds accepted; an unreported field read as 0; an
unpriced call costed at 0; a branch that drops calls for unknown backend labels; a length finish
counted as completed; an error outcome counted as success; the price sheet left out of the
provenance; one agent group dropped; the prompt hash not read from the header; a cached count above
the prompt count priced. Each turned at least one test red.

After the first pre-PR review, each restored (the whole file per mutation): the price sheet's
content hash, the class map hash and the outcome selectors each left out of the provenance; the
`zero_latency` reason replaced; cached tokens priced at 0 when a tier has no cached rate;
run-level calls counted in a class's cost; an unknown root key and a non-mapping `models`
accepted; groups and row sort keys reading None as ""; a blank agent kept; the price overflow
check removed; the model key text check removed; the 2**53 count cap removed; reasons joined
into one string; the priority reversed; a prose reason. Each turned at least one test red. Since
the second review the reader turns a blank model into None too, so None and "" no longer meet
among the groups and the group-sort mutation changes no output (it survives as an equivalent
mutant); the row sort-key mutation is still caught.

After the second pre-PR review, each restored: the seconds-equal-0 check removed; the aggregate
finiteness check removed (a per-call rate check was dropped as an equivalent mutant: an inf
rate makes the mean inf, which the aggregate check reports the same way); every out-of-range
aggregate named `price_out_of_range`; counts turned into floats before the sum; a blank model
kept; a blank model id accepted in the price sheet; the class map check removed; the provenance
not frozen; the price sheet provenance stored as a mapping proxy (does not pickle). Each turned
at least one test red. `test_no_global_state.py` allows the
frozen `CallSelectors` at module level, as it allows `OutcomeSelectors`.

## The run layer: the OpenRouter price log and backend profiles (issue #49, D5 part 2a)

`test_run_layer_prices.py` builds v2 sheets from dicts; `test_run_layer_backends.py` builds
profiles from dicts and checks the committed `config/backends/` and `config/prices/` files.
`test_build_price_sheet_script.py` runs `scripts/build_price_sheet.py` on small synthetic chat
and Decisions catalogs, a profile and a roster under `tmp_path`. `test_evaluated_models.py`
checks the evaluated-model roster, synthetic and committed. No model call, no network, no real
price.

| Claim | Test |
|:---|:---|
| A v2 sheet states its sources and an ISO date (a real day); a skipped model has a known, non-blank id and reason and no price; v1 takes no v2 key; the cache-write rate and the catalog prices not applied are kept, never applied | `test_a_v2_sheet_states_its_sources_and_v1_stays_strict`, `test_a_v2_cache_write_rate_and_unapplied_prices_are_kept_but_not_applied` |
| A Decisions API model (`billing: input_only`) is priced on input tokens alone and needs no output count; a chat model still needs both; an `input_only` model charging output, a `decisions` model billed `input_output` (regression, PR #124 review), an unknown endpoint and a zero limit are refused; with no output count, an unlisted or unrecorded model reads `not_reported_by_backend` (develop's order, `MISSING_REASON_PRIORITY`) on v1 and v2 sheets | `test_a_decisions_model_is_priced_on_its_input_tokens_only`, `test_a_v2_sheet_states_its_sources_and_v1_stays_strict`, `test_a_missing_output_count_is_named_before_an_unknown_model` |
| The run layer prices a chat call on both counts and a Decisions call on its input alone, per run and per (agent, model), also when the decisions call records no output count | `test_run_layer.py::test_a_v2_sheet_prices_chat_calls_on_both_counts_and_decisions_calls_on_input_only` |
| Broken profiles and profile folders are refused, naming the path (a `default.yaml` default that is a list or a mapping included); a key variable holds a name, never a key | `test_the_profile_loader_refuses_a_broken_profile`, `test_a_profile_folder_is_checked_whole` |
| Every run-layer config loader (sheet, profile, roster) fails only with a `ConfigError` whose message encodes as UTF-8: mixed or non-string keys, a list where a word belongs, a lone surrogate, a number too long to show or too large for a float (regression rows), and any single hostile value or key in a valid file (property, with a positive control that its edits change the file and reach the loader) | `test_a_config_loader_fails_only_with_a_config_error`, `test_the_hostile_edits_reach_the_loader`, the regression rows of `test_the_profile_loader_refuses_a_broken_profile`, `test_the_roster_loader_refuses_a_broken_entry`, `test_the_roster_loader_refuses_an_unreadable_model_id` and `test_a_v2_sheet_states_its_sources_and_v1_stays_strict` |
| A loaded profile keeps what the launcher will read (key and base URL variable names, base URL, judge model, price sheet); `get` finds a profile by backend label and `provenance` follows each file's content | `test_a_profile_keeps_what_the_launcher_will_read_and_the_folder_finds_it_by_label` |
| A profile's endpoints use the sheet's vocabularies (a `decisions` endpoint bills `input_only` only, regression, PR #124 review), a role routes only to a declared endpoint, `default` and `judge` agree with `default_model` and `judge_model`; an empty `api_models` list, which would allow no model, is refused (regression, PR #124 review) | `test_the_profile_loader_refuses_a_broken_deployment_default` |
| The committed config agrees: OpenRouter is the default and its `price_sheet` names the newest sheet in `config/prices/` (`newest_price_sheet`); its models are open (`api_models: null`, as are Compose's, which calls the models its run spec names), the sandbox's 16 are informational and priced, and the newest sheet prices the whole catalog (over 400 models) with no model both priced and skipped; each committed role default and candidate is priced on its endpoint, billed as that endpoint bills | `test_the_committed_backends_and_newest_sheet_agree`, `test_a_profile_may_leave_its_models_open_and_name_the_considered_ones` |
| Every evaluated or configured model in the committed roster is priced, skipped for the sheet's reason or flagged `not_in_catalog` against the newest sheet (coverage), including each role default; each way a roster can disagree with a sheet is named; broken roster entries (a repeated role, an impossible date, a blank id included) are refused | the four tests of `test_evaluated_models.py` |
| The script reads both catalogs and turns per-token strings into exact per-million rates and overrides into tiers that inherit unstated rates, writes each model's endpoint, billing, slug and limits, refuses a model in both catalogs (or twice in one, named as a repeat) and an unpriced named model (a broken catalog price included), never overwrites (a sheet that appears after any check included; the write is atomic and a failed one leaves nothing behind) and reports drift (a rate, a slug or an unapplied side price), exiting 1; with `--all` it prices every catalog model with a token price, skips the rest with their reason (free, per request, variable, time of day, unreadable), never writes an unsafe id, and `--check` names models added and removed and, with `--roster`, a roster model that left the catalog | `test_build_price_sheet_script.py` from `test_a_sheet_is_written_from_both_catalogs_with_tiers_details_and_billing` to `test_check_reports_a_roster_model_that_left_the_catalog` |
| The script survives a hostile catalog: a price that overflows Decimal, underflows it, or becomes inf or 0 as a float, a tier threshold above 2**53, or overrides that are not a list, skip that model as `unreadable_price`; a catalog nested too deeply is bad input (exit 2); a limit above 2**53 is null; a "0.0" side price is no price; only `provider/model` ids are written (no URL, email address or `..`); a broken newest sheet under `--check` and `--roster` without `--all` are bad input (exit 2); each catalog's SHA-256 is in the sheet's source; `--check --roster` raises each drift alarm (a changed skip reason, a roster model's skip reason or endpoint); a Decisions catalog row with a completion price is bad input (exit 2, nothing written; regression, PR #124 review) | `test_a_hostile_catalog_price_skips_that_model_and_the_rest_is_written`, `test_a_decisions_model_with_a_completion_price_is_refused`, `test_an_id_that_is_not_provider_slash_model_is_never_written`, `test_check_against_a_broken_newest_sheet_is_bad_input`, `test_a_roster_without_all_is_refused`, `test_check_raises_each_drift_alarm`, `test_a_catalog_nested_too_deeply_is_bad_input`, `test_a_sheet_is_written_from_both_catalogs_with_tiers_details_and_billing` |

Mutations on this branch, each restored (the five test files above run per mutation), 22 red:
input-only billing ignored in `price()` (red in the card test too); an `input_only` model with an
output rate accepted; a v2 date not checked; the cache-write rate applied; a model both priced
and skipped accepted; an environment value accepted as a variable name; a profile's name not
checked against its file; `api_models: null` refused; a `default` role disagreeing with
`default_model` accepted; a role on an undeclared endpoint accepted; each of the three roster
mismatches (priced but gone, wrong endpoint, flagged but listed) not found; an unknown roster
role accepted; an override not inheriting rates; an existing sheet overwritten; the script
billing decisions models `input_output`; a per-request price read as free; a model in both
catalogs accepted; the drift exit code forced to 0; roster drift never found; slug, endpoint and
limit drift ignored. Earlier mutations of the same script, recorded when it was first built
(a free model priced at 0, time-of-day pricing not skipped, a negative price not read as
variable, an unsafe id written, `--all` ignored, an added or removed model not reported, an
unpriced model written), were each red then. One stays green: removing the script's own
negative-rate check in `_per_million`, because a negative prompt or completion is classified
`variable_price` first and any other negative rate is refused by the sheet validator the script
runs before writing. (Charging an input-only model's output stayed green because such a model's
output rate is 0 by validation; the dead branch was removed.)

Mutations of the pre-PR review fixes, each restored (the five test files above, or the
mutated code's own test file), 23 red:
the shared `unreadable` check finding nothing; a list accepted as a roster status or a role's
endpoint; a date checked by its pattern only; a blank skipped id and a repeated roster role
accepted; a profile dropping `price_sheet`; a sheet dropping `not_applied`; `--roster` allowed
without `--all`; only `InvalidOperation` trapped; a price that is inf as a float accepted;
overrides defaulted on any falsy value; a "0.0" side price counted; the old plain-token id
rule; the catalog hash not written; a limit above 2**53 written; the newest sheet's validation
dropped, and the newest sheet read outside the error handling, as before; a changed skip reason,
a roster model's skip reason and a roster model's endpoint not reported; the judge left out of
the role agreement check; a newer sheet the OpenRouter profile does not name (a copy of v2 as
v3).

Mutations of the second pre-PR review's fixes, each restored (the mutated code's own test file,
and `test_run_layer.py` for the price order), 11 red: `price()` naming an unlisted model before a
missing output count (4 rows red); a `default.yaml` default not type-checked; a tier threshold
above 2**53 accepted; `RecursionError` not caught; the underflow check made on the scaled price;
a repeat within one catalog not named; the sheet moved into place with `os.replace` (3 red: it
overwrites); the temporary file not removed (6 red); `not_applied` left out of the drift keys;
`_changed` returning its input (the property and its control, 6 red); `price()` dropping the
output term, against the committed default model's own rates. One stays green: pricing the
committed default model on its last tier, because that model has one tier (tier choice is
guarded by the v1 tier tests).

## Document outcomes and the archive gate's rates (D6, issue #50)

`test_outcome.py` grades synthetic runs written under `tmp_path` through the record package's
public writer, in the importer's shape (`decision["stage"]`, `decision["review_causes"]`), after
`score_run`. No model call, no network.

| Claim | Test |
|:---|:---|
| Each outcome rule gives its outcome, cause and utility, in order | `test_outcome_rules_grade_a_document` (15 rows: crash on an error, no final event, a route-less document or an unmapped route; review with its first cause or `unstated`; unscorable below the field minimum, silver not counted on the trusted slice, and before a class mismatch; a wrong or unread class a wrong archive (`classification:wrong_class`) while the class label tier is unpublished; at the bar correct and worth its score; just below it wrong (capability); contract-zeroed and missing extraction wrong (format)) |
| A class mismatch is a wrong archive (owner ruling 2026-12-07), flagged while the class label tier is unpublished and wrong only on its tier's slice once published (owner ruling 2026-12-06, #48) | `test_a_class_mismatch_rests_on_the_class_label_tier` (7 rows: unpublished tier wrong on both slices, stating the field tiers only and flagged `class_tier_unpublished`; a gold or ground-truth class tier wrong on trusted with the tier stated beside gold fields; silver wrong on silver; each tier unscorable off its slice; none flagged once published); `test_a_class_match_or_a_below_bar_archive_is_never_flagged_for_the_class_tier`; `test_a_wrong_class_on_an_unpublished_tier_is_wrong_on_both_slices_and_flagged` (a whole run: wrong on trusted and silver, rows stating gold and silver only, `wrong_class_unpublished_tier` 1 per slice, the flag in the hashed body); `test_a_published_class_label_tier_turns_the_class_check_on` (the tier read at call time through `score.CLASS_LABEL_TIER`, recorded in the report, the flag gone, rows stating the tier); `test_a_published_silver_class_tier_is_off_slice_on_trusted` (off-slice unscorable on trusted, wrong on silver, no pooled-tier error) |
| A row counting a class mismatch states the class label it rests on (#50 second review) | `test_a_wrong_class_row_states_the_class_label_it_rests_on` (3 rows: unpublished tier status `mixed`, field tiers only, `class_label` unpublished, count 1, and the headline shows it at `mixed`; ground-truth tier `mixed` with both tiers; gold tier `gold`) |
| Wrong-archive rows rest on scorable archives only; an `OutcomeRow` refuses an unknown slice or class basis | `test_wrong_archive_rows_state_the_tiers_of_scorable_archives_only`; `test_outcome_row_refuses_an_unknown_slice_or_class_basis` |
| The outcome package uses only public names of other subpackages | `test_outcome_imports_no_private_name_from_another_subpackage` (`FrozenMapping`, `CLASS_LABEL_STATUS`; the private names stay aliases) |
| Nothing outside the scored buckets, the two slices or the label tiers is graded | `test_grade_document_refuses_an_ungraded_bucket_or_slice` |
| The route is the highest-`seq` final event's | `test_read_route_reads_the_highest_seq_final_event` |
| Review causes outside the closed vocabulary never reach a report | `test_review_causes_outside_the_closed_vocabulary_never_reach_the_report` (a name, a host and free text read as `unlisted`, objects dropped, repeats once); `test_the_legacy_cause_vocabulary_is_the_review_causes_dictionary`; `test_route_selectors_refuse_an_ambiguous_or_mutable_shape` |
| The bars come from the registry file, never from code | `test_bars_are_read_from_the_registry_and_move_the_verdict` (an edited copy moves a 0.6 document from wrong to correct and its utility to 1.2); `test_bars_refuse_a_missing_or_invalid_registry_entry` (a missing weight, a list, a bar above 1, a zero field minimum); `test_bars_refuse_a_non_finite_number_or_a_malformed_provisional_list` |
| The exact interval is Clopper-Pearson | `test_exact_interval_is_the_clopper_pearson_beta_quantiles` (property, n up to 400, against `scipy.stats.beta`) |
| A run is graded per slice, never pooled, with hand-computed numbers | `test_a_run_is_graded_per_slice_with_hand_computed_numbers` (ten documents, with one that has no event (a crash, not reviewed) and a labelled memo that is not graded but has its own per-class `review_rate`; counts and causes per slice, `review_rate` over all eight, rates, the Wilson upper bound, utility, silver rows `interim`, a class with no scorable archive keeping its every-document rows; a scrubbed cause object never read) |
| Rates over every document need no archive | `test_rates_over_every_document_need_no_scorable_archive` (all reviewed: 0.0 and -0.25; all crashed: 0.0 and -1.0) |
| The headline never shows silver, not even a missing row; one input, one report | `test_the_headline_never_shows_silver_and_the_report_is_deterministic` |
| The report hash names its bars and routes; the report pickles | `test_the_report_hash_covers_the_bars_and_the_routes`; `test_the_report_and_its_bars_pickle_and_stay_read_only` |
| A scorecard of another run or seal, or read with other selectors, is refused | `test_grade_run_refuses_another_runs_scorecard_or_other_selectors` |

Mutations, each restored, run against a scratch copy of the source with the whole of
`test_outcome.py` (33 tried, 33 red on the final commit): the bar compared with `<=`; the quality
bar hard-coded; a correct archive's utility not scaled by its score; silver pooled into the
trusted slice; the one-sided level used for both interval sides; the headline bypassing
`view_measures`; the selector check, the seal check or the archive/review overlap check removed;
the last review cause taken; the wrong-archive rate over every graded document; scrubbed cause
objects kept; the vocabulary check removed; the lowest-`seq` final event read; the bars, the
routes or the class tier dropped from the report hash; silver missing rows stating no tier; the
Wilson bound at z = 1.645; the provisional list emptied; a NaN weight accepted; an unmapped route
read as an archive; a route-less document not a crash; the output-error bucket not graded; an
off-slice class tier judging; a class mismatch wrong while the tier was unknown (retired below); the tier frozen
instead of read at call time; the class tier not stated in the tiers; the every-document rows
needing a scorable archive; `review_rate` over graded documents only; silver status always
`mixed`; the bars' weights a `MappingProxyType`; the provisional type check removed. After the
owner's ruling of 2026-12-07 (a class mismatch is a wrong archive) the class mutations were re-run
on the change's commit: the class check skipped (12 red), the `class_tier_unpublished` flag dropped
from the document's dict and so from the report hash (8 red), the flag never set (4 red), and the
off-slice branch counting wrong (2 red); the earlier "a class mismatch wrong while the tier is
unknown" mutation now describes the ruled behaviour and was retired. After the second pre-PR
review, a script applying 12 mutations one at a time to the source, each restored, turned
`test_outcome.py` red 12 of 12 times: the four class mutations above; the class label's status
not added to a wrong-class verdict, and not added while the tier is unpublished; the `OutcomeRow`
slice check removed; the wrong-archive rows taking every graded document's tiers; per-class rows
only for classes of graded documents; a document with no final event counted as reviewed;
per-class rows marked `unread`; the row's unpublished-tier count dropped. After the bot review of #118,
a missing wrong-archive row on a labelled slice stating the fail-closed `unverified` instead of
that slice's label status and tiers turns `test_rates_over_every_document_need_no_scorable_archive` red. The v1 and
slice-100 r2 reproductions are not tested here: the stored runs are not in this repository
(`packages/dojo/docs/score-changelog.md`, D6).

## The audit's phrase rule for entity names (owner ruling 2026-12-07, #113)

A field named in the profile's `audit.phrase_fields` is grounded only when the document holds the
value as a phrase (`phrase_support` at least `audit.phrase_cutoff`, searched within the
profile's `phrase_max_tokens`, `phrase_max_chars`, `phrase_candidates` and `phrase_run_slack`);
every other field keeps token coverage (`packages/dojo/docs/score-changelog.md`).

| Claim | Test |
|:---|:---|
| A phrase scores 1, a swapped or scattered word well below the cut-off; scores stay in [0, 1]; long values and long tokens stay cheap | `test_normalization.py`: `test_phrase_support_needs_the_words_together_and_in_order`, `test_phrase_support_is_bounded_and_exact_on_its_own_text` (hypothesis), `test_a_value_over_the_token_bound_must_be_an_exact_phrase`, `test_phrase_support_stays_cheap_on_a_long_document_of_common_words`, `test_phrase_support_stays_cheap_on_long_tokens` (CPU time; red at 13 s before the character bound) |
| Each search limit is the caller's, not a constant: a tighter limit lowers the score; a limit that is not a usable count is refused | `test_normalization.py`: `test_each_phrase_search_limit_comes_from_the_caller` (red, 3 cases, with the limits hard-coded back), `test_phrase_limits_refuse_a_value_that_is_not_a_usable_count` |
| Only the listed fields use the rule, scalar and list alike, through `score_extraction` too; the cut-off comes from the profile | `test_audits_presence_trace.py`: `test_entity_names_are_grounded_by_the_phrase_rule_and_other_fields_by_token_coverage`, `test_score_extraction_passes_each_field_name_to_the_audit` (red when the list call drops `field_name`), `test_the_phrase_cutoff_comes_from_the_profile` |
| The rule is never looser than token coverage on a value or document without content tokens: no tokens, or stopwords only, ground nothing; on other values it can move either way (a near-spelling inside a name is grounded by phrase and not by token coverage) | `test_audits_presence_trace.py`: `test_the_phrase_rule_never_grounds_in_a_document_without_tokens`, `test_the_phrase_rule_never_grounds_a_value_of_stopwords_only`, `test_the_phrase_rule_grounds_a_near_spelling_that_token_coverage_refuses` |
| A malformed rule is refused at its index; phrase fields need the cut-off and every limit (no code default); each enters the hash, and a profile without the rule hashes as before; a variant-only field may be a phrase field, a date (or a variant's date override) may not | `test_profile_loading.py`: `test_a_malformed_audit_phrase_rule_is_refused`, `test_the_audit_phrase_rule_is_hashed_only_when_used`, `test_the_phrase_rule_reads_its_search_limits_from_the_profile`, `test_phrase_fields_need_every_phrase_setting` (red, 5 cases, without the required check), `test_a_variant_only_field_may_be_a_phrase_field_unless_it_is_a_date`, `test_audit_settings_refuse_a_bare_string_of_fields`, `test_audit_settings_refuse_phrase_fields_without_their_numbers` |
| The cut-off fit never reads held-out documents and reads calibration for ground truth only; it fits on raw scores and unrounded precision, its near misses never repeat the true value, donors stay in their split, and `--tiers` is honoured | `tests/test_grounding_fit_refuses_heldout.py` |

## Running

```bash
.venv/bin/python -m pytest packages/dojo/tests -q -n 4               # whole suite, seconds
HYPOTHESIS_PROFILE=thorough .venv/bin/python -m pytest packages/dojo/tests -q -n 4   # ten times more examples
```

The capture scripts (`packages/dojo/scripts/capture_old_dojo_*.py`) need an old Dojo
checkout and its environment; they are maintenance tools and never run in CI.
