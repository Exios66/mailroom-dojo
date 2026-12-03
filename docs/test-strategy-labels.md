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
| The counted tiers decide what each count rests on; the by-tier columns show every tier | `test_counted_tiers_choose_what_the_counts_rest_on` |
| Same bytes under shuffled documents and split rows (property) | `test_the_report_does_not_depend_on_input_order` |
| No value text in the report (sentinel with a positive control) | `test_no_value_text_reaches_the_report`, `test_the_value_token_is_the_labels_reports_token` |
| The committed report is a fresh build; its header names the set, snapshot and split hashes | `test_the_committed_report_matches_a_fresh_build`, `test_the_report_header_names_the_current_set_and_every_input_hash` |
| The design's worked cases on the committed data | `test_the_design_worked_cases_on_the_committed_data` |
| Every reported type equals the scoring profile's where it declares the field | `test_every_reported_type_equals_the_scoring_profiles_type` |

Mutation shown red: count every scorable label as valued (five tests fail).
