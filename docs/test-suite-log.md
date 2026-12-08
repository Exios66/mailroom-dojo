# Test suite log

One entry per suite review (`.claude/rules/test-suite-upkeep.md`), newest last. Every number
comes from a command run on the named commit; write how it was measured. Fixes found by a
review go in their own pull request.

## 2026-12-04: baseline, whole workspace

Commit `ed9dd79` (the workspace at `main` `8a54d80` plus docs and config only; no test or package
code differs from `main`). Machine: the cloud session's container. Measured, not estimated.

| Measure | Command | Result |
|:--|:--|:--|
| Serial wall time | `make test` | `4839 passed, 15 skipped in 289.43s` |
| Parallel wall time | `.venv/bin/python -m pytest -q -n auto -p no:cacheprovider --durations=15` | `4839 passed, 15 skipped in 83.44s` (real 1m24s, user 4m36s) |
| Skips | `.venv/bin/python -m pytest -q -n auto -rs -p no:cacheprovider` | all 15 are opt-in parity checks needing an outside checkout: 13 in `record` (`MAILROOM_SANDBOX_CHECKOUT`), 1 in `dojo` (`OLD_DOJO_CHECKOUT`), 1 in `dictionaries` (`llm_dojo_scoring` importable) |

Collected test cases per package (`pytest packages/<p>/tests --co -q`; the growth trigger reads
these): dojo 1810, labels 948, record 913, common 482, desk 338, dictionaries 247, and the
workspace `tests/` 116, which sum to 4854 (4839 passed plus 15 skipped). Test functions
(`grep -c 'def test_'`, parametrized cases once): record 573 in 23 files, dojo 554 in 33, labels
514 in 26, common 271 in 12, desk 151 in 7, dictionaries 117 in 7.

Slowest calls (parallel run): `record` `test_record_machine` (stateful, 14.7 s); `dojo`
`test_hostile_values_score_in_bounds_and_in_time[str100000]` (8.6 s); `record`
`test_one_large_document_costs_a_few_words_per_event[0]` and `[3]` (7.6 s and 7.3 s); `record`
`test_cli_output_never_holds_stored_content` (6.3 s). Each guards a stated R8 property (stateful
integrity, hostile-input bounds, streaming cost, no stored content in CLI output), so none is a
removal candidate on time alone.

Reading: the suite is about 3.5 times faster under `-n auto`, so it has no dominant serial
bottleneck; CI still runs serially (`AGENTS.md`, section 12), so turning on `-n auto` there is the
cheapest speed gain. Mutations tried: none in this entry (baseline only). Next review: one
package, starting with `labels` (it grew most with #20 and has the G2 and contracts work queued).

## 2026-12-08: dojo

Trigger: the Dojo grew from 554 test functions (33 `test_*.py` files) to 855 (42 such files) since the baseline,
past the 20% trigger. Measured on commit `9ed41075` (branch `claude/dojo-suite-review-2026-12-08`
from `develop` `9d0b19ae`; this branch's own commits after it change docs only, and a later merge of
`develop` adds the run layer and outcome tests, which this review did not measure). Machine: the cloud session's
container, 4 CPUs shared with other threads' test runs (load average 3 to 10 during the runs), so
wall times are upper bounds.

| Measure | Command | Result |
|:--|:--|:--|
| Cases and functions | `pytest packages/dojo/tests --co -q`; `grep -c 'def test_'` | 2550 cases (2546 before this review), 854 functions in 42 `test_*.py` files (855 before) |
| Serial wall time | `.venv/bin/python -m pytest packages/dojo/tests -q -p no:cacheprovider --durations=15` | `2549 passed, 1 skipped in 234.95s` (user 3m45s) |
| Parallel wall time | the same with `-n auto`, run twice for order independence (`pytest-randomly` is not installed) | `2549 passed, 1 skipped in 119.43s`, then `in 80.23s` (user about 4m each) |
| Skip | `-rs` | `test_golden_parity.py`: needs `OLD_DOJO_CHECKOUT` (as at the baseline) |

Slowest calls (serial): `test_hostile_values_score_in_bounds_and_in_time[str100000]` (10.3 s; a
megabyte value through every contract field, both ways), `test_ten_thousand_items_and_huge_strings_finish_in_time[date]`
(5.9 s; 10,000 items through the matcher) and the trace-capture parity corpus
`test_new_code_reproduces_every_old_output[capture_trace]` (5.8 s). The rest of the top 15 are the no-socket corpus run (5.3 s), the fit's band
projections and the fit report's function-scoped `fitted` and `band_fitted` fixtures (2.8 to
5.2 s each, a whole fit per test). Each guards
a stated R8 property or the parity gate, so none is a removal candidate on time alone; the fit
report's per-test fit is the one fixture worth sharing at module scope in a later pass.

Before the fixes, the first `-n auto` run failed
`test_ten_thousand_items_and_huge_strings_finish_in_time[date]` (35.4 s against a 30 s budget, load
average about 10): its budget and three others read wall time (`time.perf_counter`), so other
processes counted against them. They now read CPU time (`time.process_time`) with the same
thresholds; an injected CPU burn in `cutoff_for_precision` still fails its 2 s budget (5.1 s).

Mutations (one at a time, restored with `git checkout` and a clean `git status` after each; scratch
script, run on the targeted test files with `-x`, survivors re-run on the whole suite): 28 tried,
23 caught by the existing suite, 1 equivalent, 4 gaps now closed.

| Behaviour | Mutation | Caught by |
|:--|:--|:--|
| Scalar dates | near window `<=` to `<` | `test_the_near_window_ends_at_exactly_45_days[45-after]` |
| Scalar names | containment `<=` to `<` | equivalent: `token_set_ratio` already gives 1.0 on equal token sets (0 of 3,756 sampled pairs differ) |
| Entity lists | F1 without the factor 2; threshold `>=` to `>` | `test_metrics_are_bounded_and_consistent`; `test_list_match_threshold_comes_from_the_profile` |
| Classification | F-beta weight; confusion order reversed | `test_metric_examples_from_the_old_tests`; `test_top_confusions` |
| Tiers never pooled | pooled check off; out-of-row check off; silver-in-headline check off; `staged` read as gold | `test_a_headline_view_over_silver_or_unstated_labels_is_refused[gold and silver]`, `test_a_measure_on_a_tier_its_row_leaves_out_is_refused[benchmark off gold]`, `[silver]`, `test_status_tiers_are_the_client_profiles_tiers` |
| `score_run` | silver in the trusted slice; manifest pin unchecked | `test_scorecard_reproduces_hand_computed_numbers`; `test_score_run_refuses_by_name[manifest-pin]` |
| Statistics | percentile lower index; two-sample significance one-sided; sign test one-sided | `test_a_decimal_alpha_is_read_as_the_old_dojo_read_it`; the statistics parity corpus (`[delta_significance]`); `test_flip_test_hand_computed_p_values` |
| Statistics (gap) | paired bootstrap significant on gains only | new case `test_constant_differences_give_a_point_interval[loss]` |
| Intervals and calibration | ECE bins closed on the left; (gap) required samples `<=` to `<` | `test_calibration_measures_stay_in_the_unit_interval`; new `test_a_bound_equal_to_the_risk_clears_it` |
| Judge band and cutoff fit | archive at `high` `>=` to `>`; cost ties; cutoff ceiling breach `>` to `>=`; (gap) band ceiling breach `>` to `>=` | `test_band_counts_rates_and_costs_match_a_hand_count`; `test_band_is_the_cheapest_ordered_pair_ties_to_more_review`; `test_a_ceiling_of_one_changes_nothing`; the hand-count test now asserts no breach at a ceiling of 1.0 |
| Fit admission | silver admitted; held-out by the committed splits admitted | `test_silver_rows_are_refused`; `test_a_document_the_split_assignments_do_not_put_in_calibration_is_refused[heldout-in-committed-splits]` |
| Applicability | another subclass's schema; a type differing from the profile | `test_a_schema_resolved_for_another_subclass_is_refused`; `test_a_schema_the_profile_cannot_score_is_refused[type differs]` |
| Label folding (gap) | inventory searches tokens under 4 letters inside | the inventory order test now asserts a 3-letter token is not found inside |
| Intake classifier | minimum document frequency ignored | `test_refuses_a_fold_whose_training_documents_keep_no_word` |

Bloat: an AST scan (bodies equal once literals are masked) found 4 groups. Folded:
`test_any_content_change_changes_the_hash` into `test_every_column_is_part_of_the_hash` (same body,
complementary edits; all 7 edits kept), and the `score_run` segment and seal tamper tests into
`test_a_record_or_seal_changed_after_verification_is_refused` (all 8 cases, both regressions named,
ids made unique). Kept: `test_a_broken_same_as_is_refused` and `test_a_design_id_is_its_own_and_only_a_design_rows`,
and `test_empty_values` and `test_values_that_are_not_empty` (same shape, each names its own
behaviour). Fixtures used once: `synthetic_profile` inlined; `freeze_clock` and
`default_int_digit_limit` kept (they restore global state). Private helpers imported by tests
(`_fit_temperature`, `_fold_assignment`, `_out_of_fold_logits`, `_neumaier_sum`, `_canonical_json`,
`_ScoredField`): kept, each is the only seam for a named behaviour (out-of-fold fitting, the
Python 3.11 summation fallback, the hash basis).

Quality: no shared `/tmp` path, no environment write outside `monkeypatch`, no sleep, parametrize
ids deterministic; two `-n auto` runs and the serial run passed. Tests added: 4 cases (1 loss case,
3 bound cases) and 2 assertions in existing tests; removed: 2 functions by folding (no case lost)
and 1 fixture. Next review: rotate to `labels`, the package the baseline named.
