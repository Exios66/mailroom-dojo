# Test strategy: `mailroom_labels` (project 2)

What the labels package must prove and how each claim is tested. The plan is
`docs/plans/2026-11-18-labels-plan.md`; the tests are in `packages/labels/tests/`.

## Real behavior and failure states (R8)

- **Tamper matrix.** For every snapshot file and the manifest: flip one byte, truncate, append a line,
  delete, add an unlisted file, swap two rows, edit the manifest count. Each must raise the exact typed
  error. Positive control: the untouched snapshot loads.
- **Determinism.** Building a snapshot twice from the same source gives byte-identical files and the same
  `manifest_hash`; a one-label change changes exactly one file hash and the `manifest_hash`.
- **Precedence is tested against an oracle.** A tiny, independent, table-driven reference resolver in the
  tests; `hypothesis` generates random layer sets and asserts the real resolver equals the oracle, that
  every resolved status and value comes from some layer, that a populated Hub value is never replaced
  by `gap_fill`, `derived` or `near_gold` (a Hub absence may be replaced by interim `gap_fill` or
  `derived`, never by `near_gold`), that a gold decision always wins, that results do not depend on input order,
  and that resolving twice gives the same result.
- **Failure states are reported, not swallowed.** Malformed JSON line (reported with file and line),
  duplicate (document, field), unknown status, unknown field, wrong type, vocabulary violation,
  document missing from the Hub index, content-hash mismatch, decision aimed at nothing, conflicting
  decisions: each has a test asserting the finding kind and that valid neighbours still load.
- **Real data golden checks** (no network, committed snapshots only): document and label counts per layer
  and class; zero quality errors; the coverage table; the known facts from the review (1,038 of the 1,039
  correspondence audit decisions equal the near-gold catalog value, one differs: DOC-672cec2c85c83c39
  action_items); the 8 human desk decisions resolve to `gold`.
- **Parity with today's behavior.** A test restates the sandbox rules (a populated Hub value wins over `gap_fill`,
  `derived` and `near_gold`, a Hub absence yields to `gap_fill` and `derived`; `correction` replaces; document hash mismatch leaves the document untouched) and runs
  them on fixtures.
- **Boundary.** `mailroom_labels` imports only `mailroom_record` among workspace packages; `record`
  still imports none.
- **Mutation check.** The reviewer applies at least five source mutations (skip the hash check, swap two
  precedence ranks, drop the duplicate check, treat `disputed` as truth, ignore vocabulary) and every
  one must fail a test.

## Additions from the pre-PR reviews

- **Stored manifest metadata is read-only.** A loaded manifest's `source` and
  `known_warnings` are copies on every read, and the stored values are deep read-only, so no
  edit can make a reader see a manifest its hash does not pin; the manifest still copies,
  pickles and dumps the bytes it was read from (`test_snapshot.py`).
- **Reports carry our own tokens.** A synthetic set with a sentinel string in every value
  the report could print, and the report must not contain it (`test_labels_report.py`).
- **Bad source rows are rejected, never a crash.** An overlay or review row nested deeper
  than the reader allows, or holding a lone surrogate, lands in `source.rejected_lines`
  (`test_importers.py`); so does a source number that overflows a float (`1e999`) and a
  review line whose `doc_id` or `field` is not a name, which would otherwise group with the
  string it prints as and supersede a valid decision (`test_hardening.py`).
- **Dumps do not depend on the hash seed.** Set-valued fields dump the same bytes in
  subprocesses under eight `PYTHONHASHSEED` values (`test_labelset.py`).

## Reviewed subclass corrections (core schema review, finding 1)

`mailroom_labels.importers.subclass_corrections`, the `subclass_correction` layer reader,
`layers.corrected_subclasses`, the resolver and the gate; tests in `test_subclass_corrections.py`
and the `test_quality.py` contract table.

| Claim | Test |
| --- | --- |
| Without a correction a row on another subclass is stale | `test_without_a_correction_a_row_on_another_subclass_is_stale` |
| A row on the reviewed subclass counts and the document takes that subclass (source `correction`) | `test_a_row_on_the_reviewed_subclass_counts_and_the_document_takes_it`, `test_a_correction_moves_the_subclass_even_when_no_layer_carries_it` |
| A third subclass is still stale; a staged subclass wins over a correction | `test_a_row_on_a_third_subclass_is_still_stale`, `test_a_staged_subclass_wins_over_a_correction` |
| A rejected decision, or one that does not fit the index, is inert and a warning | `test_a_correction_that_does_not_fit_the_index_is_inert`, `test_a_correction_that_does_not_fit_the_index_is_a_warning` |
| Disagreeing corrections are an error and neither applies; an unknown corrected subclass is `unknown_subclass` | `test_two_corrections_that_disagree_are_an_error_and_both_inert`, `test_a_correction_to_a_subclass_the_profile_lacks_is_an_unknown_subclass` |
| The import keeps the decision only (no evidence quote, note or run text) and refuses what it cannot read | `test_the_import_keeps_the_decision_and_drops_every_text`, `test_the_import_refuses_a_row_it_cannot_read`, `test_the_import_refuses_a_document_corrected_twice`, `test_the_cli_imports_and_checks` |

Mutation shown red: staleness that ignores the corrected subclass
(`test_a_row_on_the_reviewed_subclass_counts_and_the_document_takes_it`).

## Split assignments (core extraction schema plan, step 0.2)

`mailroom_labels.splits` and `mailroom-labels import-splits`; tests in `test_splits.py`.

| Claim | Test |
| --- | --- |
| The import copies the source file byte for byte, with its provenance and both dataset revisions | `test_a_clean_split_loads_and_records_its_provenance`, `test_a_rebuild_is_byte_identical` |
| A source file whose sha256 is not the one its manifest lists, or whose set sizes differ, is refused | `test_the_import_refuses_a_file_that_is_not_the_one_its_manifest_lists`, `test_the_import_refuses_set_sizes_that_differ_from_the_source_manifest` |
| Every corpus document has exactly one set; each refusal names its document | `test_the_import_refuses_naming_the_document` (duplicate, unknown set, outside the index, class disagrees, index document missing, bad line, no id) |
| Loading verifies the manifest first, as snapshots do | `test_load_refuses_a_changed_file`, `..._a_missing_file`, `..._an_extra_file`, `..._an_edited_manifest` |
| Rows are checked even when a hand-written manifest matches | `test_load_refuses_a_duplicate_even_when_the_manifest_matches` |
| The mapping does not depend on row order (property) | `test_the_loaded_mapping_does_not_depend_on_row_order` |
| The committed split covers the Hub index once, with its source commit, hashes and revisions | `test_the_committed_split_covers_the_index_once` |
| Retired members (the sandbox's `<set>-retired.ids`) are copied, verified and marked, keeping their set | `test_retired_members_keep_their_set_and_are_marked`, `test_a_split_without_retired_members_says_so`, `test_the_committed_split_carries_the_ten_retired_heldout_documents` |
| A retired list outside its set, with the wrong count or not the one the source lists is refused; a changed or missing one fails the load | `test_the_import_refuses_a_bad_retired_list`, `test_the_import_refuses_a_retired_file_its_manifest_does_not_list`, `test_load_refuses_a_changed_retired_list`, `test_load_refuses_a_missing_retired_list` |

Fault matrix: corrupt line, missing id, duplicate id, unknown set, id outside the index, class
disagreement, indexed document with no set, changed, missing or extra file, edited manifest.
Mutation shown red: drop the duplicate check (`[duplicate]` and the hand-written-manifest test).
A subclass that differs from the index is counted in the manifest, not refused: the split keeps
the subclass it was drawn with, and subclasses are revised by review.

## Field evidence (core extraction schema plan, step 1)

`mailroom_labels.evidence`, `scripts/field_evidence_report.py` and `mailroom-labels evidence`;
tests in `test_evidence.py`, on a synthetic class built from `DocumentLabels` directly and on the
committed `current` set.

| Claim | Test |
| --- | --- |
| Valued (non-empty truth) is counted apart from labelled, per set | `test_valued_is_counted_apart_from_labelled` |
| A field with fewer than 20 values still gets a dominant share (no minimum) | `test_a_field_with_few_values_gets_a_dominant_share_with_no_minimum` |
| A field fixed by subclass shows a within-subclass share of 1 | `test_a_field_fixed_by_subclass_has_a_within_subclass_share_of_one` |
| A subclass-only field is reported per offering subclass | `test_a_subclass_only_field_is_reported_per_offering_subclass` |
| Unverified documents are counted and listed, never used | `test_unverified_documents_are_counted_and_listed_never_used` |
| A document with no set is an error, not a skip | `test_a_document_missing_from_the_split_is_an_error_not_a_skip` |
| A retired member is counted under `<set>-retired`, never in its set | `test_retired_members_are_counted_apart_from_their_set` |
| The counted tiers decide what each count rests on; the by-tier columns show every tier | `test_counted_tiers_choose_what_the_counts_rest_on` |
| Every per-set count and every by_subclass row carries a tier breakdown that sums to it | `test_set_and_subclass_counts_carry_a_tier_breakdown` |
| The committed JSON is compact (small mappings on one line), parses back and is stable | `test_the_report_json_is_compact_and_parses_back` |
| Same bytes under shuffled documents and split rows (property) | `test_the_report_does_not_depend_on_input_order` |
| No value text in the report (sentinel with a positive control) | `test_no_value_text_reaches_the_report`, `test_the_value_token_is_the_labels_reports_token` |
| The committed report is a fresh build; its header names the set, snapshot and split hashes | `test_the_committed_report_matches_a_fresh_build`, `test_the_report_header_names_the_current_set_and_every_input_hash` |
| The design's worked cases on the committed data | `test_the_design_worked_cases_on_the_committed_data` |
| Every reported type equals the scoring profile's where it declares the field | `test_every_reported_type_equals_the_scoring_profiles_type` |
| The report hashes only the scoring field types and offering subclasses it reads: an audit edit, a reorder or a field outside the profile leaves the hash; a type, subclass or declaration change moves it (owner ruling 2026-12-09) | `test_the_scoring_fields_hash_moves_only_with_what_the_report_reads` |
| Regression (PR #113: a scoring-only edit re-versioned 62 lineages): an audit edit to `scoring.yaml` leaves the committed report byte-identical | `test_a_scoring_edit_that_changes_no_field_type_leaves_the_report_byte_identical` |
| A released report with the old whole-file `scoring_profile` hash still passes the derivation's input check | `test_a_released_report_with_the_scoring_file_hash_still_passes_the_input_check` |
| The pooled counts (labelled, valued, by tier, shares) leave the `pooled_exclude_sets` out, held-out among them, while their per-set columns and the replication check still read held-out (regression: MAUD and CUAD plan, Task 0) | `test_heldout_documents_never_enter_the_pooled_counts`, `test_the_replication_test_still_reads_heldout` |
| An excluded set the split does not have is refused, not silently ignored | `test_an_excluded_set_the_split_does_not_have_is_an_error` |
| The Markdown subclass table shows each subclass's documents over every set and in the pooled sets, which its bars are sized on (review of the pooled-bars branch) | `test_the_subclass_table_shows_the_pooled_documents_the_bars_are_sized_on` |

Mutation shown red: count every scorable label as valued (five tests fail); pool every set
regardless of `pooled_exclude_sets` (MAUD and CUAD plan, Task 0); the pooled-documents column
showing every set's documents (the subclass-table test).

## Evidence rules (core extraction schema plan, step 2)

`mailroom_labels.evidence_rules` and `config/clients/mailroom-dataset/extraction-schema/evidence-rules.yaml`
(schema v2: scaled bars, tier weights, `unconfirmed_by_truth`, `needs_contract`); tests in
`test_evidence_rules.py`. The boundary cases use synthetic rules, so retuning the committed
(provisional) file moves only the committed-file tests.

| Claim | Test |
| --- | --- |
| A scaled bar is clamped to its floor and cap, uses the written decimal, never falls as documents grow, and is scaled to its own scope | `test_a_scaled_bar_is_clamped_to_its_floor_and_cap`, `test_a_scaled_bar_uses_the_share_as_written_not_a_binary_float`, `test_a_scaled_bar_is_bounded_and_never_falls_as_documents_grow`, `test_the_bars_of_a_scope_are_scaled_to_its_own_documents` |
| Tier weights apply to the valued counts, not to confirming; silver alone never confirms | `test_tier_weights_apply_to_the_valued_count_and_not_to_confirming`, `test_silver_counts_half_against_the_bar`, `test_silver_alone_never_confirms_a_field_however_much_there_is` |
| Each bar at, just below and just above its threshold (weighted valued and dev, confirming, near-constant, fixed by subclass, no truth) | `test_valued_bar_boundaries`, `test_dev_bar_boundaries`, `test_confirming_bar_boundaries`, `test_near_constant_boundaries`, `test_fixed_by_subclass_boundaries`, `test_no_truth_boundary` |
| A field that requires a contract fails until one defines a scale of at least two distinct levels; the contracts file is read or absent | `test_a_field_that_requires_a_contract_fails_until_one_defines_its_scale`, `test_a_contract_defines_a_scale_with_at_least_two_distinct_levels`, `test_an_absent_contracts_file_defines_no_scale`, `test_an_unreadable_contracts_file_is_a_config_error` |
| Fields failing only confirmation are listed apart; the header names the contracts file | `test_a_field_failing_only_confirmation_is_listed_apart`, `test_the_header_names_the_contracts_file` |
| Only simple Dojo types pass; a field the scoring profile does not declare fails `free_text` | `test_only_simple_types_pass` |
| Descriptive fields fail by name; no labels fail no share rule; fixed by subclass is class-only | `test_a_descriptive_field_fails_by_name`, `test_no_labels_fail_no_share_rule`, `test_fixed_by_subclass_does_not_apply_to_a_subclass_field` |
| Every failing rule is named, in the closed-set order | `test_every_failing_rule_is_named_in_the_closed_set_order` |
| More truth or more variety never adds a failing rule (property) | `test_more_truth_or_more_variety_never_adds_a_failing_rule` |
| A subclass-scoped field passes when one offering subclass passes; otherwise it names the union | `test_a_subclass_field_passes_when_one_offering_subclass_passes`, `test_a_subclass_field_failing_everywhere_names_the_union_in_order` |
| A report counted on other tiers, or rules naming an unknown set, are refused | `test_a_report_counted_on_other_tiers_is_refused`, `test_rules_naming_a_set_the_report_lacks_are_refused` |
| A report pooled on other sets than the rules' `pooled_exclude_sets` is refused; the loader refuses a malformed `pooled_exclude_sets` and a `valued_in_set` bar on an excluded set | `test_a_report_pooled_on_other_sets_than_the_rules_name_is_refused`, `test_the_loader_refuses_each_problem` (its `pooled_exclude_sets` cases) |
| The bars are sized on the pooled sets' documents: a document in a `pooled_exclude_sets` set never raises a scope's bar or counts in a verdict's `documents` (property, both scopes), and a subclass is judged on its pooled documents while its row keeps every set (regression: owner's ruling of 2026-12-05, rules `2026-12-05.2`) | `test_heldout_documents_never_raise_a_scopes_bars`, `test_a_subclass_with_heldout_documents_is_judged_on_its_pooled_documents` |
| `pooled_documents` refuses excluded sets holding more documents than the scope, and an excluded set's count that is not a whole number of at least 0 (negative, float, text, bool), never raising a bar silently (review of the pooled-bars branch) | `test_pooled_documents_refuses_an_impossible_excluded_count` |
| The loader refuses every malformed file | `test_the_loader_refuses_each_problem`, `test_the_loader_refuses_a_duplicate_key_and_names_the_file` |
| No threshold, simple type or descriptive field name is a literal in the code | `test_no_threshold_type_or_field_name_appears_in_the_code` |
| One number changed in a `tmp_path` copy moves a verdict; a contract in a copy clears `needs_contract`; `count_tiers` in a copy changes what the counts rest on | `test_changing_one_number_in_a_copy_moves_the_verdict`, `test_a_contract_with_a_scale_in_a_copy_clears_needs_contract`, `test_count_tiers_in_a_copy_change_what_the_counts_rest_on` |
| The report header carries `provisional` while the file says so | `test_status_in_the_header_follows_the_file`, `test_the_committed_report_carries_the_rules_hash_and_status` |
| The committed file holds the chosen numbers; every class's bars are the pooled-document bars the owner accepted on 2026-12-05 (contract 25/10/10, corporate_record 20/10/10, correspondence 30/10/16, insurance_claim 30/10/17, merger_agreement 10/5/10: valued, dev, confirming), in the committed report and as `scope_measures` computes them, and the every-set bars differ for every class (regression: rules 2026-12-05.2); the worked cases get their failing rules | `test_the_committed_rules_are_the_chosen_numbers`, `test_class_bars_are_sized_on_the_pooled_documents_not_every_set`, `test_the_design_worked_cases_get_their_failing_rules` |

Mutations shown red (each turns a test red): disable the near-constant rule; a scaled bar ignoring
its cap or its floor; the share read as a binary float; tier weights ignored; confirming counting
silver; `needs_contract` ignoring contracts or never failing; `unconfirmed_only_fields` listing
every field that fails it; the report's `pooled_exclude_sets` not compared with the rules';
`scope_measures` scaling its bars to every set's documents again (both bar regressions red, and
`test_class_bars_are_sized_on_the_pooled_documents_not_every_set`: contract valued_min 30 != 25);
`pooled_documents` accepting a negative count (`[negative]` red) or dropping its larger-than-the-scope
check (`[more-than-the-scope]` red).

## Field contracts (gold gate plan, step G5)

`mailroom_labels.contracts` and `config/clients/mailroom-dataset/extraction-schema/contracts.yaml`;
tests in `test_contracts.py`. The refusal tests use one-contract planted files, so rewording the
committed (provisional) contracts moves only the committed-file tests.

| Claim | Test |
| --- | --- |
| The committed file loads against the profile; every type is the profile's and every contract has a lesson | `test_the_committed_contracts_load_against_the_profile` |
| Every proposed core and add-on field, and every field the evidence report passes or leaves to the gold gate, has a contract or is withheld by an owner ruling the file records (`withheld`: today only corporate_record `instrument_kind`), checked with `uncovered_fields`; a candidate with neither is still uncovered | `test_every_proposed_core_and_add_on_field_has_a_contract`, `test_every_field_the_evidence_report_passes_or_leaves_to_the_gate_has_a_contract`, `test_a_candidate_with_neither_a_contract_nor_a_withheld_entry_is_missing` |
| The `withheld` record is read and read-only; `missing_contracts` still names a withheld field (it has no contract) while `uncovered_fields` leaves it out; a withheld field that also has a contract, a key that is not `<class>.<field>` or not a profile field, a blank reason, a reason of more than one line and a non-mapping are refused | `test_a_withheld_field_is_read_and_left_out_of_uncovered_fields`, `test_a_bad_withheld_entry_is_refused`, `test_the_loaded_mappings_are_read_only` |
| Every field the rules say needs a contract has its full scale; the urgency scale is the profile vocabulary in order | `test_every_field_the_rules_say_needs_a_contract_has_its_scale`, `test_the_urgency_scale_is_the_profile_vocabulary_in_order` |
| Ordinal credit is the scale's own credit for the distance in levels: 1 on the same level, never rising with distance (property); a credit list of the wrong length, not starting at 1, rising or out of range, and scoring without a known method, status or calibration, are refused | `test_ordinal_credit_is_the_credit_for_the_distance`, `test_a_bad_credit_list_is_refused`, `test_scoring_needs_a_known_method_a_status_and_a_calibration` |
| Prompt-facing text (every part, open questions and the calibration note included) names no provider, model or repository path (with a positive control); every money field defers to the one money rule | `test_prompt_facing_text_names_no_provider_model_or_path`, `test_the_word_check_sees_a_planted_name`, `test_every_money_contract_defers_to_the_money_rule` |
| Review findings: a level left empty, a scale in another order or on a field with no vocabulary, a lesson source that is not a name, an out-of-range or oversized credit, every nested part (level, scoring, lesson and source keys; source repository, path, note and commit; design, version, open questions, by_subclass text; invalid Unicode), duplicate scale names and empty sources are each refused; a non-text or huge-integer name, key or source, a flag that is not valid text, and a YAML file with a huge integer are reported as problems, never raised; an off-scale prediction earns 0; the loaded mappings are read-only; no six-word run of contract text appears in a near-gold evidence span, ignoring case and punctuation (with a positive control) | `test_a_level_whose_body_is_not_a_mapping_is_refused`, `test_a_scale_in_another_order_is_refused`, `test_a_scale_on_a_field_without_a_vocabulary_is_refused`, `test_a_lesson_source_that_is_not_a_name_is_refused`, `test_a_credit_that_is_not_a_number_within_range_is_refused`, `test_each_nested_part_is_checked`, `test_duplicate_scale_names_and_empty_sources_are_refused`, `test_a_prediction_off_the_scale_earns_nothing`, `test_the_loaded_mappings_are_read_only`, `test_a_huge_integer_anywhere_is_reported_not_raised`, `test_a_huge_integer_contract_key_is_reported_not_raised`, `test_a_huge_integer_scoring_method_or_status_is_reported_not_raised`, `test_a_yaml_file_with_a_huge_integer_is_a_config_error`, `test_names_that_are_not_text_are_refused`, `test_the_copy_check_finds_a_punctuated_copy`, `test_no_contract_text_copies_a_document` |
| The loader refuses an unknown field, a type other than the profile's, an unknown subclass, a lesson without a declared source, no lesson, a blank or missing part, an unknown key, a type without a type rule, a partial scale, a scale that is not the vocabulary, levels that do not match the scale, a level without flags, a scoring rule that is not a mapping, a bad top level, a duplicate key and an unreadable file | `test_a_field_the_profile_does_not_define_is_refused` and the other refusal tests in the file |

Mutations shown red: drop the type check (`test_a_type_other_than_the_profiles_is_refused` fails); score urgency linearly instead of by the contract's credits (`test_ordinal_credit_is_the_credit_for_the_distance` fails). The review-finding tests fail on the loader and contracts as first written (14 red on the earlier loader; the copy test red on the earlier contracts). The second review's tests fail on the loader of the first fix round (10 red). The final code review's three cases (a huge-integer contract key, scoring method and status) raised a raw `ValueError` before their fix. The `withheld` tests were red on the loader without it (17 red, the committed file's new key among them); dropping the also-contracted check turns `test_a_bad_withheld_entry_is_refused[also-contracted]` red, and letting a withheld field exempt its whole class turns `test_a_candidate_with_neither_a_contract_nor_a_withheld_entry_is_missing` red. Since the split into `missing_contracts` and `uncovered_fields`: `missing_contracts` leaving out withheld fields again turns `test_a_withheld_field_is_read_and_left_out_of_uncovered_fields` red; accepting a reason with a line break (or only refusing `\n`) turns `[multi-line-reason]` (or `[carriage-return-reason]`) red; `uncovered_fields` ignoring `withheld` turns it and the candidate test red.

## Evidence excerpt cap (owner ruling on the near-gold re-import)

`mailroom_labels.importers.overlay` (`shorten_excerpt`, `load_excerpt_policy`, `--excerpt-policy`)
and `config/clients/mailroom-dataset/overlay-import.yaml`; tests in `test_excerpt_cap.py`.

| Claim | Test |
| --- | --- |
| At the cap unchanged; one over cut at a word boundary with the marker; a long word cut inside | `test_text_at_the_cap_is_unchanged`, `test_one_over_the_cap_is_cut_at_a_word_boundary_with_the_marker`, `test_a_word_longer_than_the_cap_is_cut_inside_it` |
| A multi-byte character at the cut stays whole | `test_a_multibyte_character_at_the_cut_stays_whole` |
| Deterministic, bounded, a prefix of the excerpt (property) | `test_the_cut_is_deterministic_bounded_and_a_prefix` |
| The policy file is checked; the committed one caps at 240 | `test_the_policy_loader_refuses_a_bad_file`, `test_the_committed_policy_caps_at_240` |
| The import cuts excerpts, never values, and records counts only; no policy copies as given | `test_the_import_cuts_excerpts_never_values_and_records_counts`, `test_without_a_policy_the_import_copies_excerpts_unchanged` |
| The committed near-gold r3 excerpts are at most 240 characters; every shortened one has a pointer and the per-status counts match its manifest | `test_the_committed_near_gold_r3_excerpts_are_capped`, `test_every_shortened_r3_excerpt_carries_a_pointer_and_the_counts_add_up` |

Mutation shown red: the word-boundary back-up disabled.

### Value-centred concise excerpts and their pointer

`mailroom_labels.importers.excerpts` (`window_excerpt`, `locate`, `full_span_pointer`,
`check_full_spans`; `mailroom-labels check-full-spans`); tests in `test_excerpt_window.py`, on
synthetic text. The concise excerpt is the evidence of record; nothing that resolves, gates or
reports reads the pointer.

| Claim | Test |
| --- | --- |
| The window holds the value at the start, middle and end, centred, found ignoring case and whitespace runs | `test_the_window_holds_the_value_wherever_it_is`, `test_a_middle_value_is_centred`, `test_the_value_is_found_ignoring_case_and_whitespace_runs` |
| A multi-byte character at the window edge stays whole | `test_a_multibyte_character_at_the_window_edge_stays_whole` |
| A list value covers as many elements as fit and counts them | `test_a_list_value_covers_as_many_elements_as_fit`, `test_a_list_whose_found_elements_all_fit_is_inside` |
| A value longer than the cap starts the window and is flagged; a value not found keeps the head cut | `test_a_value_longer_than_the_cap_starts_the_window`, `test_a_value_not_in_the_excerpt_keeps_the_head_cut`, `test_a_value_longer_than_the_cap_is_flagged_on_the_row` |
| Deterministic, bounded and reproduced by its offsets (property) | `test_the_window_is_deterministic_bounded_and_reproducible` |
| Only shortened excerpts carry a text-free pointer; the manifest states the authority, counts and second place; the import is deterministic | `test_only_shortened_excerpts_carry_a_pointer_with_no_text`, `test_the_manifest_states_authority_counts_and_the_second_place`, `test_the_import_is_deterministic` |
| Resolution does not read through the pointer | `test_resolution_does_not_read_through_the_pointer` |
| The check re-derives every concise excerpt, refuses a source at another commit and names each disagreement | `test_the_check_rederives_every_concise_excerpt`, `test_the_check_refuses_a_source_at_another_commit`, `test_a_pointer_that_disagrees_is_named` |

Mutations shown red: no centring (11 tests fail), the pointer's start off by one (2), the check
skipping the sha256 (1). No check in the workspace reads an excerpt's text against the document.

## Schema lineages (gold gate plan, step G2)

`mailroom_labels.extraction_schema`, `mailroom_labels.schema_families`,
`mailroom_labels.schema_calibration`, `packages/labels/scripts/derive_schemas.py` and
`config/clients/mailroom-dataset/extraction-schema/` (`schema-selection.yaml`,
`derivation-rules.yaml`, the lineage files and `admission-log.jsonl`); tests in
`test_extraction_schema.py`. The derivation cases use a synthetic report on the synthetic
profile, so retuning the committed (provisional) rules moves only the committed-file tests.

| Claim | Test |
| --- | --- |
| The derivation is byte-identical across runs; every subclass of the profile gets a file; a second run writes nothing | `test_derivation_is_byte_identical_across_runs` |
| The committed lineages are current (the script's `--check` exits 0) and hold the design's worked excludes | `test_committed_lineages_are_current` |
| A core field is confirmed, provisional (fails only `provisional_rules`) or dropped with its failing rules; with no provisional rules every failing field drops; a class with no passing field has an empty core | `test_core_fields_are_confirmed_provisional_or_dropped`, `test_no_provisional_rules_drops_every_failing_field`, `test_a_class_with_no_passing_field_has_an_empty_core` |
| The exclude share at, just under and just over its bar, and under the minimum documents (table and property) | `test_exclude_share_boundary`, `test_exclude_property`, `test_planted_excludes_reach_the_effective_schema` |
| A subclass add enters only with passing subclass evidence, held-out replication, calibration stability, a contract and a signed-off rationale, and under the cap; otherwise it is `proposed` with what blocks it; candidates are recorded with what blocks them | `test_an_add_with_evidence_and_a_contract_enters_after_the_core`, `test_an_add_without_a_contract_is_proposed`, `test_an_add_without_a_signed_off_rationale_is_proposed`, `test_an_add_without_evidence_is_proposed`, `test_an_add_not_offered_by_the_subclass_is_proposed`, `test_an_add_that_does_not_replicate_on_the_heldout_set_is_proposed`, `test_a_second_add_is_refused_under_the_cap`, `test_candidates_are_recorded_with_what_blocks_them` |
| A report judged by other rules or contracts is refused; the selection refuses unknown names and doubles | `test_a_report_judged_by_other_rules_is_refused`, `test_a_report_that_read_other_contracts_is_refused`, `test_selection_refuses_unknown_names_and_doubles` |
| Review focus 1: a subclass with no lineage file gets the class core with a warning, never an error or the full schema | `test_a_subclass_with_no_lineage_gets_the_core_with_a_warning` |
| A core change without re-derived subclass files fails the check; a refreshed report writes a logged next version and leaves every committed version unchanged; a committed version is never overwritten | `test_a_core_change_without_rederived_subclasses_fails_check`, `test_a_refreshed_report_rederives_to_a_logged_next_version`, `test_a_committed_version_is_never_overwritten` |
| Hand edits fail: an exclude without evidence, a field added outside the derivation, a changed field list under the old hash, a file with no log entry | `test_an_exclude_without_evidence_fails_the_load_and_the_check`, `test_a_hand_added_field_fails_the_load`, `test_a_hand_edited_hash_fails_the_load`, `test_a_lineage_file_with_no_log_entry_fails_the_check` |
| The log's chain breaks on an edited, dropped or reordered line | `test_the_log_chain_detects_an_edited_dropped_or_reordered_line` |
| Review fixes: adds must pass every rule; `applicability()`; a subclass name that only shares a slug; a changed base sha, an exclude outside the core, an add with no reason or evidence; malformed lineage files and reports are `ConfigError`; a report built on another profile; a core field offered by subclasses only; disagreeing types; a slug clash; a bad date; a logged-but-missing file and a double entry; a subclass's logged change; an interrupted write adopted by the next run | `test_an_add_failing_only_confirmation_is_proposed`, `test_applicability_lists_every_subclass_with_its_fields`, `test_a_subclass_name_that_only_shares_a_slug_falls_back_to_the_core`, `test_a_subclass_whose_base_sha_differs_fails_the_load`, `test_an_exclude_outside_the_core_fails_the_load`, `test_an_add_entry_without_a_reason_or_evidence_fails_the_load`, `test_a_malformed_lineage_file_is_a_config_error`, `test_a_malformed_report_is_a_config_error`, `test_a_report_built_on_another_profile_is_refused`, `test_a_core_field_offered_by_subclasses_only_is_refused`, `test_a_field_whose_types_disagree_is_refused`, `test_subclasses_sharing_a_file_name_are_refused`, `test_a_bad_date_is_refused`, `test_a_logged_but_missing_file_and_a_double_entry_fail_the_check`, `test_a_subclass_rederivation_logs_its_change`, `test_an_interrupted_write_is_adopted_by_the_next_run` |
| Second-review fixes: a missing older version is listed, not raised; a report header that is not a mapping, a report row missing a key, a failing list outside the rule names and an unhashable exclude are `ConfigError`; a failed write leaves no lineage file and stale `.partial` files are cleared; an interrupted re-derivation logs the same change as a clean one; an interrupted write resumes after its inputs change, replacing its unlogged version | `test_a_missing_older_version_is_listed_not_raised`, `test_a_report_header_that_is_not_a_mapping_is_a_config_error`, `test_a_report_row_missing_a_key_is_a_config_error`, `test_a_failing_list_outside_the_rule_names_is_refused`, `test_an_unhashable_exclude_field_is_a_config_error`, `test_a_write_that_fails_leaves_no_lineage_file`, `test_an_interrupted_rederivation_logs_the_same_change_as_a_clean_one`, `test_an_interrupted_write_resumes_after_its_inputs_change` |
| A placeholder class says so in every lineage file and needs a note; the committed merger and contract selections are placeholders | `test_a_placeholder_class_says_so_in_every_lineage_file`, `test_a_placeholder_without_a_note_is_refused`, `test_a_subclass_file_whose_status_differs_from_its_core_fails_the_load`, `test_the_committed_merger_and_contract_selections_are_placeholders` |
| The family layer: the script picks a family's adds (uniting, passing every evidence rule at family scope, with a contract), members derive from their family; a uniting field without a contract is a candidate; only an owner ruling lets a family add enter `provisional`; adds are capped in rank order; a family excludes a core field every member lacks; a subclass add that unites its family is `proposed`; bad families are refused, a one-member family among them (one member always meets the quorum, so it would carry a field past the subclass-add bar; the family fixtures run on a profile with a twin subclass so every test family has two members); a member that bypasses its family, a hand-edited family file and a stray file fail the load | `test_the_script_picks_a_family_add_and_members_derive_from_the_family`, `test_a_uniting_field_without_a_contract_is_a_family_candidate`, `test_a_family_add_must_pass_every_evidence_rule_unless_the_owner_ruled_it_in`, `test_family_adds_are_capped_in_rank_order`, `test_a_family_excludes_a_core_field_every_member_lacks`, `test_a_subclass_add_that_unites_its_family_is_proposed`, `test_bad_families_are_refused`, `test_a_member_that_bypasses_its_family_fails_the_load`, `test_a_hand_edited_family_file_fails_the_load`, `test_a_family_with_a_stray_file_name_fails_the_load` |
| The family rules at and around each threshold (gap, lift, member quorum counted over members by documents); shares are over labelled documents, never diluted by unlabelled ones; a family exclude needs every member to lack the field; a bootstrap resample keeps its documents, is seeded and keeps its counts consistent (property); resamples spread around the observed share; a resample keeps the excluded sets out of its pooled counts; both callers of `resamples` (the subclass-add bar and the calibration sweep) draw with the report's `pooled_exclude_sets` and `counted_tiers` (regression: the Task 0 review found no test failing when either argument was dropped, and the subclass-add bar drew uncounted tiers); a member is eligible for the quorum on its documents in the pooled sets only (regression: owner's ruling of 2026-12-05), at every caller of `family_numbers`: the derivation's family adds, the calibration sweep's family-add count and the subclass add's `unites_family` check (regression: review of the pooled-bars branch) | `test_uniting_rules_at_and_around_each_threshold`, `test_family_member_eligibility_counts_only_pooled_documents`, `test_family_member_eligibility_leaves_heldout_out_at_every_caller`, `test_unlabelled_documents_do_not_dilute_a_family_share`, `test_unlabelled_documents_do_not_dilute_a_heldout_share`, `test_a_family_exclude_needs_every_member_to_lack_the_field`, `test_a_resample_keeps_the_documents_and_its_counts_consistent`, `test_resamples_spread_around_the_observed_share`, `test_a_resample_keeps_excluded_sets_out_of_its_pooled_counts`, `test_resamples_count_as_the_report_counts` |
| The calibration sweeps every setting, keeps a policy it cannot improve, prefers fewer schemas with stable adds; the committed policy matches the committed calibration report; the grid must include the current value | `test_the_calibration_sweeps_every_setting_and_keeps_a_policy_it_cannot_improve`, `test_the_calibration_prefers_fewer_schemas_with_stable_adds`, `test_the_committed_policy_matches_the_committed_calibration`, `test_derivation_rules_refuse_a_grid_without_the_current_value` |
| Schema subclass names and the four-check re-check: dataset names map to schema names and others pass through; the profile view lists each schema name once; a bad names file is refused (a profile subclass with no name, an unknown dataset name, a malformed name, an unknown class); the committed contract names are the scoring profile's 25 catalog keys; the report counts two dataset spellings as one schema subclass and counts labelled documents per set in each subclass row (regression: the held-out share was diluted without it); a report counted by other names is refused; an effective schema accepts the dataset spelling; held-out replication needs `heldout_min_labelled` labelled documents (at and under the bar); a resample counts labelled documents per set (property); a candidate lists every check of the bar it fails, with its stability; the committed corporate add-ons show every check they fail | `test_subclass_names.py`; `test_heldout_replication_needs_its_minimum_of_labelled_documents`, `test_heldout_min_labelled_must_be_a_positive_count`, `test_a_resample_counts_labelled_documents_per_set_when_the_report_does`, `test_a_report_counted_by_other_subclass_names_is_refused`, `test_an_effective_schema_accepts_the_dataset_spelling`, `test_an_add_with_no_heldout_documents_has_nothing_to_replicate_on`, `test_candidates_are_recorded_with_what_blocks_them`, `test_the_committed_corporate_add_ons_show_every_check_they_fail`; with the profile, contract keys come from the validating contracts loader and a contract for a field the profile lacks fails: `test_contract_keys_read_with_the_profile_go_through_the_validating_loader`, `test_a_contract_for_a_field_the_profile_lacks_fails_with_the_profile` |

Mutations shown red (each turns at least one test red): `>=` to `>` in the exclude share, the
add cap dropped, the contract check dropped, the no-lineage warning dropped, the log's `prev` check
dropped, every failing field kept as provisional, one per check in the two review-fix rows, and,
for the subclass-names row: `labelled_by_set` dropped from a subclass row, the subclass fold
dropped from the report, the held-out minimum dropped, a resample spreading labels by document
count, the dataset-spelling lookup dropped, the names check dropped from the report agreement,
a candidate's stability not computed, and the missing-name check dropped; and, for the
family-rules row, `pooled_exclude_sets` dropped at either caller of `resamples`, or
`counted_tiers` dropped at the calibration sweep's, or `family_numbers` counting a member's
documents in every set, or `pooled_exclude_sets=()` at any one of the three callers of
`family_numbers` (`extraction_schema.derive_family`, the calibration sweep,
`schema_families.subclass_add_failing`: each turns its case of
`test_family_member_eligibility_leaves_heldout_out_at_every_caller` red).

In the stability bootstrap a resample redraws each set's documents, so its pooled document
count, and the bars and member eligibility sized on it, vary per draw (`resample_row`); no
test pins that variation.

## Label EDA (`mailroom_labels.eda`, the label EDA notebook)

`mailroom_labels.eda` (`data`, `config`, `profiling`, `cooccurrence`, `clauses`, `families`,
`review`, `digest`), `packages/labels/scripts/label_eda_report.py`,
`config/clients/mailroom-dataset/label-eda.yaml` and `docs/notebooks/label-eda/label-eda.ipynb`;
tests in `test_eda_data.py`, `test_eda_profiling.py`, `test_eda_cooccurrence.py`,
`test_eda_clauses.py`, `test_eda_families.py`, `test_eda_review.py`, `test_eda_digest.py` and
`test_eda_notebook.py`. Unit cases use synthetic rows (`labels_testkit.eda_data`) or the
synthetic four-layer set; the committed-data cases read the committed configuration and labels
only, and never write under the workspace.

| Claim | Test |
| --- | --- |
| Held-out is never counted, shown or returned: a document of an excluded set never reaches a row and is refused by id; a request for an excluded set is refused, for a committed revision before any label is read; the excluded sets are the evidence rules' `pooled_exclude_sets`; a retired member counts in its own bucket | `test_held_out_documents_never_reach_a_row_and_are_refused_by_id`, `test_a_request_for_an_excluded_set_is_refused`, `test_the_committed_exclusion_is_the_evidence_rules_and_refused_before_loading`, `test_a_committed_held_out_document_is_refused`, `test_a_retired_member_counts_in_its_retired_bucket_and_can_be_excluded` |
| Valued is the field evidence report's test (populated and not empty), and the EDA's labelled and valued counts equal the committed report's for every class and field | `test_valued_means_populated_and_not_empty`, `test_a_documented_absence_is_labelled_not_valued`, `test_valued_counts_match_the_committed_field_evidence_report` |
| An empty exclusion, a misspelt excluded set, an unknown counted set and a document with no set are configuration errors; an overlay snapshot is read on the committed Hub snapshot | `test_configuration_errors`, `test_a_revision_resolves_to_its_snapshots`, `test_an_unknown_revision_is_a_configuration_error` |
| Completeness bands at their edges; each quality flag fires on its field only; only the field types `format_types` names get a format check; a presence contradiction counts both ways (populated but empty, absent with a value); completeness counts only the offering subclasses, in its numerator too (a valued cell on a subclass not offered the field is counted apart); a profile shows value tokens, never values (positive control) | `test_a_share_lands_in_its_completeness_band`, `test_each_quality_flag_fires_on_its_field_only`, `test_only_the_configured_field_types_get_a_format_check`, `test_a_presence_contradiction_is_counted_in_both_directions`, `test_completeness_counts_only_the_subclasses_offering_the_field`, `test_completeness_counts_only_valued_cells_on_offering_subclasses`, `test_a_profile_shows_value_tokens_never_values` |
| Phi and lift on known tables; a pair lists only items inside the share band (share 0 and share 1 are outside it); average linkage by mean phi (a mean equal to the cut merges), independent of pair order; within-subclass phi skips small subclasses | `test_eda_cooccurrence.py` |
| CUAD: an empty or all-empty mapping is unlabelled and never dilutes a share; MAUD: an answer is a stable token whatever the order of its valid classes, never its text; Cramer's V on known tables; unknown consideration stays out of V and small cells are flagged only over the bar; a deal-point table and an answer table each count their own class only, and the answer table leaves out the subclasses V leaves out; the cross-table point is the most answered deal point (ties in table order) and None when none was answered; the core test needs every large subclass and passes nothing when none is large enough; subclass profiles need `min_present` documents | `test_eda_clauses.py` |
| Families use the derivation's uniting rules (gap, lift, quorum); a member not offered counts at zero and the outside pools offering subclasses only; a CUAD item counts annotated contracts only; a subclass add is a family of one | `test_eda_families.py` |
| The catalog lists every committed snapshot and set; a diff counts cells and subclass moves, never values, counts the cells of a document only one revision holds as removed or added, and counts a document that changed class as removed under its old class and added under its new one; a planned set names its problems (a snapshot named twice included); writing appends only a clean plan to an unchanged file, hashed again just before the replace, keeps the file's mode and leaves no partial file; a command writing to a committed snapshot folder only compares, and every compare-only command names a committed folder; a derived review snapshot is checked against its own source and offered no importer command | `test_eda_review.py` |
| The settings refuse a malformed file (`format_types` not a list of names; a copied derivation threshold; a hypothesis class that is not a profile class, a family member or a subclass add that is not a schema subclass); the committed digest equals a fresh build; the schema view lists only the selected families; subclass profiles read the derivation rules' gap and lift (each raised in turn on the committed contract data); it counts no held-out document and reproduces the cross-checked numbers (306 CUAD contracts, channel's Post-Termination Services failing at lift 1.445, shown as 1.45, 93 mergers, demand action_items 24 of 43 at lift 1.44); no machine path; `--check` fails on a missing or stale digest | `test_eda_digest.py` |
| The committed notebook has no outputs, execution counts, machine paths or functions of its own, reads no digest list at a fixed position, calls the module, and keeps its write flag off (with a positive control per rule) | `test_eda_notebook.py` |

Mutations shown red (one each, restored): the held-out skip dropped, the excluded-set refusal
dropped, the committed refusal moved after loading, valued ignoring empty values, the overlay not
read on the Hub, the top band edge made inclusive, placeholders matched case-sensitively,
completeness over every document, a value printed instead of its token, a missing pair counted as phi 1, an all-empty CUAD mapping read as labelled, an unlabelled
contract counted in a share, a MAUD token by position in `valid_classes`, unknown consideration
kept in V, the core test on small subclasses, every document counted as labelled in a family, an
unlabelled contract counted in a family, the single-snapshot layer check dropped, the write
ignoring a changed file, added and removed swapped in a diff, the digest listing five pairs, the
config's family overlap allowed, `--check` always passing, the notebook output check dropped, and
the notebook's write flag turned on. (The earlier "unknown items counted in a pair" mutation no
longer applies: rows carry no known-items set since `PresenceRow.known` was removed.)

Mutations shown red over the review fixes (one each, restored; run together on 2026-12-05 by a
scratch script that applies each, runs the named test file and restores it): the second hash just
before the replace dropped (`[concurrent-edit]`), the temporary file's `chmod` dropped (`[0o644]`,
`[0o664]`), the temporary-file cleanup dropped (`[concurrent-edit]`, `[replace-fails]`), an empty
exclusion allowed in `rows_from_documents` (`[empty-exclusion]`), each hypothesis check dropped:
the class (`[class-typo]`), a family member (`[member-typo]`) and a subclass add
(`[subclass-add-typo]`), the schema view listing every family lineage file instead of the
selection's families, a derived review snapshot given no re-derivation row or offered its
importer's commands, a small-cell share at the bar flagged (`[share-at-bar]`), linkage stopping at
a mean phi equal to the cut (`[cut-at-phi]`), the profile lift and the profile share gap each
hard-coded in the digest (`[min_lift]`, `[min_share_gap]`), the deal-point table's class filter
dropped, the pair share band dropped; and the eight earlier survivors, now red: a subclass move not
counted in a diff, the profile `min_present` bar made inclusive (`[at-bar]`), the core test
passing with no subclass tested (`[no-subclass-tested]`), an absent cell with a value not counted
as a contradiction (`[absent-with-value]`), the answer table's class filter dropped and the
snapshot-named-twice check dropped (`[snapshot-twice]`) (the small-cell and linkage boundaries,
listed above, are the other two).

Mutations shown red over the PR #90 bot-review fixes (one each, restored): the answer table's
unknown-subclass filter dropped (`test_an_answer_table_leaves_out_the_subclasses_its_cramers_v_leaves_out`);
completeness counting valued cells from every document again
(`test_completeness_counts_only_valued_cells_on_offering_subclasses`); a diff attributing every
cell to the first revision's class again (`test_a_diff_counts_a_document_that_changed_class_under_each_class`); the cross-table point
returning the first row instead of the most answered (`[most-answered]`). The CodeAnt fixes were
red before the code changed: a diff walking only the documents both revisions hold
(`test_a_diff_counts_the_cells_of_a_document_only_one_revision_holds`), the format-checked types
fixed in code (`test_only_the_configured_field_types_get_a_format_check`) and `format_types`
missing from the settings (`[format-types-not-a-list]`). The notebook's
fixed-position read was red on the committed notebook before it moved to `cross_table_point`
(`test_the_committed_notebook_is_clean`), with a positive control (`[fixed-position]`).
