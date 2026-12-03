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

Mutation shown red: count every scorable label as valued (five tests fail).

## Evidence rules (core extraction schema plan, step 2)

`mailroom_labels.evidence_rules` and `config/clients/mailroom-dataset/extraction-schema/evidence-rules.yaml`;
tests in `test_evidence_rules.py`. The boundary cases use synthetic rules carrying the design's
numbers, so retuning the committed (provisional) file moves only the committed-file tests.

| Claim | Test |
| --- | --- |
| Each bar at, just below and just above its threshold (class and subclass valued and dev bars, near-constant, fixed by subclass, no truth) | `test_valued_bar_boundaries`, `test_dev_bar_boundaries`, `test_near_constant_boundaries`, `test_fixed_by_subclass_boundaries`, `test_no_truth_boundary` |
| Only simple Dojo types pass; a field the scoring profile does not declare fails `free_text` | `test_only_simple_types_pass` |
| Descriptive fields fail by name; no labels fail no share rule; fixed by subclass is class-only | `test_a_descriptive_field_fails_by_name`, `test_no_labels_fail_no_share_rule`, `test_fixed_by_subclass_does_not_apply_to_a_subclass_field` |
| Every failing rule is named, in the closed-set order | `test_every_failing_rule_is_named_in_the_closed_set_order` |
| More truth or more variety never adds a failing rule (property) | `test_more_truth_or_more_variety_never_adds_a_failing_rule` |
| A subclass-scoped field passes when one offering subclass passes; otherwise it names the union | `test_a_subclass_field_passes_when_one_offering_subclass_passes`, `test_a_subclass_field_failing_everywhere_names_the_union_in_order` |
| A report counted on other tiers, or rules naming an unknown set, are refused | `test_a_report_counted_on_other_tiers_is_refused`, `test_rules_naming_a_set_the_report_lacks_are_refused` |
| The loader refuses every malformed file | `test_the_loader_refuses_each_problem`, `test_the_loader_refuses_a_duplicate_key_and_names_the_file` |
| No threshold, simple type or descriptive field name is a literal in the code | `test_no_threshold_type_or_field_name_appears_in_the_code` |
| One number changed in a `tmp_path` copy moves a verdict; `count_tiers` in a copy changes what the counts rest on | `test_changing_one_number_in_a_copy_moves_the_verdict`, `test_count_tiers_in_a_copy_change_what_the_counts_rest_on` |
| The report header carries `provisional` while the file says so | `test_status_in_the_header_follows_the_file`, `test_the_committed_report_carries_the_rules_hash_and_status` |
| The committed file is the design's table; the design's worked cases get their failing rules | `test_the_committed_rules_are_the_design_table`, `test_the_design_worked_cases_get_their_failing_rules` |

Mutation shown red: disable the near-constant rule (six tests fail).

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
| The committed near-gold r2 excerpts are at most 240 characters, with the counts in its manifest | `test_the_committed_near_gold_r2_excerpts_are_capped` |

Mutation shown red: the word-boundary back-up disabled. No check in the workspace reads an
excerpt's text against the document (the span offsets still name the full span); a future
anchoring check must compare the excerpt without its marker as a prefix of the span.
