# Test strategy: `mailroom_desk` (project 7)

What the review desk must prove, how each claim is tested, and which plan task owns the
test. The design is `docs/adr/0008-review-desk-is-event-sourced-on-the-record.md`; the
tasks are in `docs/plans/2026-11-18-review-desk-plan.md`. The bar is the record's
(`docs/test-strategy-record.md`, "JJB's bar"): real behaviour and failure states, not
one-off unit tests.

## Principles

- **The record is the desk's only state**, so tests build real record roots with
  `mailroom_record`'s own APIs (`EventLog.create_run`, `open_writer`, `BlobStore.put`,
  `seal_run`, `Index`) under `tmp_path` and read the result back from disk. Nothing in the
  record is mocked.
- **Every refusal is asserted by its exact error** and by what did not happen: the segment
  bytes are unchanged, no review event exists, the lock is free afterwards.
- **Real processes.** Concurrency and crash tests spawn real interpreters
  (`multiprocessing` `spawn`) and `SIGKILL` them. A desk clock that sleeps (read under the
  lock, between the in-review check and the append) widens the race window on every run,
  so the race tests do not depend on a lucky schedule.
- **Invariants, not examples.** A `hypothesis` property drives random histories and
  checks the fold against the record index after every step.
- **Hermetic and fast.** No network, no model call, no shared paths (CI may run several
  xdist workers); synthetic tokens, classes and reviewers only. The suite runs in about
  ten seconds with `-n 4`.
- **Shared helpers** live in `packages/desk/tests/desk_testkit.py` (on `pythonpath`, so
  spawned children can import the process targets); fixtures live in `conftest.py`.
- **Linux-only tests are marked.** Two tests name a descriptor's file through
  `/proc/self/fd` (the seals-fsync spy and the full-disk injection) and carry a
  `LINUX_ONLY` skip marker, so on another platform they are reported as skipped, not
  failed. Everything else needs only POSIX (`flock`, `fork`, `SIGKILL`).

## Fault and refusal matrix (D1)

| Fault or refusal | How injected | Expected | Test |
|---|---|---|---|
| Two processes enqueue one document | Two spawned children behind a barrier, three documents, slow clock | Exactly one `enqueued` and one `AlreadyInReview` per document; one review event each; `verify_run` ok | `test_processes.py::test_two_processes_enqueueing_one_document_enqueue_it_once` |
| Processes enqueue different documents | Four children, five documents each | All enqueued; queue holds all twenty; `verify_run` ok | `test_processes_enqueueing_different_documents_all_succeed` |
| Desk killed holding the lock | Child's clock writes a marker and hangs inside `enqueue`; parent checks the lock is held, then `SIGKILL` | Lock free, no event, `verify_run` ok, next enqueue proceeds | `test_desk_killed_between_lock_and_append_leaves_a_clean_record_and_no_lock` |
| Lock held too long | A child process (and, separately, this process) holds the desk lock | `DeskLockTimeout` after the timeout, nothing appended; freed when the holder dies | `test_lock_held_by_another_process_times_out_then_frees_on_its_death`, `test_lock_timeout_refuses_and_appends_nothing` |
| Fork while holding the lock | `os.fork()` inside `desk_lock`; the child blocks on a pipe; the parent leaves the lock; positive control: a `spawn` child started under the lock | The forked child keeps the lock (`DeskLockTimeout` with timeout 0) until it exits, then the lock is free; the spawned child never holds it | `test_processes.py::test_a_child_forked_without_exec_keeps_the_lock_after_the_parent_lets_go`, `test_a_spawned_child_does_not_inherit_the_lock` |
| A failing process test hangs the suite | Spawned children that wait at the barrier and never report; result collection times out | Every started child is killed and joined (exit code `-SIGKILL`), so a failing run cannot leave non-daemon children for the interpreter to wait on at exit | `test_processes.py::test_run_children_reaps_every_child_when_collection_fails` |
| Threads of one process | Six threads, one document | One enqueue, five `AlreadyInReview` | `test_threads_of_one_process_are_serialised` |
| Torn tail | Half a line appended to the desk's segment, and to another writer's | Skipped, not an event; the desk writes a new segment; `verify_run` ok with one non-failing `torn_tail` | `test_torn_tail_in_the_desk_segment_is_skipped_and_writing_continues`, `test_torn_tail_in_another_writers_segment_does_not_block_the_desk` |
| Corrupt line, unreadable header, forked chain | Garbage line; broken `run.json`; a seq-0 line copied into a second segment | `RecordDamaged`, nothing appended, lock free; a forked chain is `RecordDamaged` (cause `ForkedChain`) for `case` and `queue` too, never folded | `test_corrupt_line_is_refused_as_damage`, `test_unreadable_run_header_is_damage`, `test_forked_chain_is_refused_as_damage`, `test_reading_a_forked_chain_is_damage_not_a_case` |
| Missing or tombstoned shown blob | A ref to a hash never stored; a tombstoned blob; a blob tombstoned under the lock | `BlobNotPresent` with the state; nothing appended | `test_missing_or_tombstoned_shown_blob_is_refused`, `test_blob_tombstoned_between_check_and_append_is_refused` |
| Another process writing a document across the hand-off | A spawned child opens an engine writer, buffers seq 0 of `d1`, waits; the desk enqueues `d1`; the child then flushes (breaking the one-owner contract on purpose) | The chain forks; `verify_run` reports `forked_chain`; `case`, `queue` (one run and all) and `enqueue` raise `RecordDamaged` with cause `ForkedChain` | `test_processes.py::test_a_writer_in_another_process_breaking_the_one_owner_rule_is_caught_as_a_fork` |
| Pruned run | Two runs with a case each; one sealed, packed and pruned with the record's own API (experiment and service-period kinds) | `queue()` lists only the live run's case; `queue(run_id)`, `case` and `enqueue` (with causes and sample-only) on the pruned run raise `RunArchived`; nothing appended | `test_a_pruned_run_is_skipped_by_the_whole_queue_and_refused_by_name` |
| Sealed experiment run | `seal_run` on a `specialist_only` run | `RunClosed` (also for a sample-only request); a `service_period` run stays open | `test_sealed_experiment_run_is_refused`, `test_unsealed_experiment_and_sealed_service_runs_stay_open` |
| Run-level chain | `_run` with causes, and as a sample-only request the sample would select | `RunChainNotReviewable`; no segment changes; the same sample-only request for a document enters | `test_run_level_chain_is_refused` |
| Seal racing the closed check | Right before the desk's flush (a wrapped `LogWriter.flush`), a separate descriptor tries the seal lock without blocking, and `seal_run` starts | The probe finds the lock held (no sleep: a mutation releasing the seal lock before the flush turns it red); the seal waits, then covers the review event; the next enqueue is `RunClosed` | `test_seal_cannot_land_between_the_closed_check_and_the_append`, `test_seal_guard_is_the_lock_seal_run_takes` (pins the record layout without a sleep: waits for `seal_run` to reach its `flock` and compares the inode with the guard's) |
| Seal landing before the desk takes its locks | The run is sealed after the first closed check, while the enqueue waits for a desk lock held by the test | The check repeated under the locks refuses with `RunClosed`; no segment changes (deleting that re-check fails this test) | `test_seal_landing_while_waiting_for_the_desk_lock_is_seen_under_the_lock` |
| `seals/` created by the desk | `seal_guard` on a run without `seals/`, and again with it; `os.fsync` spied | `seals/` then the run directory are fsynced after the `mkdir`, on every call; a missing run directory is `FileNotFoundError` and creates nothing. Durability across a power cut itself is not testable here | `test_seal_guard_creates_the_seals_directory_durably`, `test_seal_guard_on_a_missing_run_directory_creates_nothing` |
| Unknown run | Missing run, path-like and over-long ids | `UnknownRun`; no directory or lock file created | `test_unknown_run_is_refused` |
| Busy chain | A live writer of this process holds the document, or the `desk` writer id | `RecordBusy`, nothing appended | `test_document_held_by_a_live_writer_in_this_process_is_busy`, `test_desk_writer_id_held_elsewhere_is_busy` |
| Outage cause | `transient_exhausted`, `provider_unavailable`, as a token or a segment | `OutageNotReviewable` in requests; refused in a policy's catalog and rules | `test_outage_causes_are_refused`, `test_outage_tokens_are_refused_in_the_catalog_and_rules` |
| Full disk on the flush | `os.write` raises `ENOSPC` for segment files (like the record's fault tests) | `RecordWriteFailed` with the `OSError` as `__cause__`; nothing in the segment; the lock is free; the next enqueue and `verify_run` succeed | `test_full_disk_on_flush_is_a_typed_error_and_leaves_the_record_usable` |
| Close fails after a good flush | `LogWriter.close` raises `EIO` after closing | `enqueue` returns the durable event; the lock is free; `verify_run` ok | `test_close_failing_after_a_good_flush_does_not_raise` |
| Time at the edges | A desk clock at 9999-12-31T23:00 (the SLA due time overflows); a record-valid far-future review event from another writer; an escalation at 9999-12-31T23:00 with a new SLA; a clock in year 5 | `enqueue` returns its durable event (never raises after the append); the due time saturates at `END_OF_TIME` with exactly one anomaly (on the opening and the escalate path); the queue still lists every case; a four-digit year is written | `test_enqueue_at_the_end_of_time_returns_its_event`, `test_one_far_future_event_does_not_take_down_the_queue`, `test_escalate_past_the_end_of_time_saturates_with_an_anomaly`, `test_enqueue_at_the_start_of_time_writes_a_valid_timestamp` |
| Index behind the log | A desk without the index enqueues, an engine writes a review event, both unseen by the index | `queue()` and `case()` give the same answers as a desk with no index (they read the log only); `index_drift()` reports `r1: 2 document head(s) differ from the log`; after `reindex` it is `[]`; an index that knows the document but holds an older head is drift too | `test_stale_index_changes_no_answer`, `test_index_behind_on_a_known_document_is_drift` |
| Index broken or locked | A directory in place of `index.sqlite` (a raw `sqlite3.OperationalError` the record does not translate); another connection holding `BEGIN EXCLUSIVE` with `busy_timeout=0` | `queue()` and `case()` answer from the log; `enqueue` appends durably and reports `index_error` (`OperationalError: ...`, not only `ApplyRefused`); `index_drift()` reports the index instead of raising; `verify_run` ok | `test_broken_index_changes_no_answer`, `test_locked_index_changes_no_answer` |
| Index refuses the apply | A run created after the index was built | The event is durable; `index_error` names `unknown_run`; a reindex shows it | `test_index_refusal_is_reported_not_raised` |
| `index_drift` on bad input | An unknown run, a path-like, non-string or over-long id, an index never built, a corrupt log line, a broken run header | One problem line each (the id shortened), never an exception; reading still works without the index | `test_index_drift_reports_and_never_raises` |
| Reading cost grows with the cases | A counting wrapper on the desk's `EventLog` (`scan`, `iter_stored`, `doc_head_seqs`, `iter_located`) and an index that fails on any read | `queue()` over two runs is exactly one `scan` per run, `queue("r1")` one, `case()` one scan of its document; the index is applied to (13 events) and never read. Deterministic: counts, not wall-clock | `test_reading_scans_each_run_once_and_never_reads_the_index` |
| Read error while appending | `LogWriter.append` raises `EIO` (it only reads the chain head and buffers) | `RecordDamaged` (not `RecordWriteFailed`) with the `OSError` as cause; nothing written; the lock is free | `test_read_error_while_appending_is_damage_not_a_write_failure` |
| Free text in a payload | Sentinel text in a shown blob | The sentinel is absent from every segment; the blob hash is present (positive control) | `test_payload_holds_no_free_text` |
| Free text in a model's validation error | A marker as a wrongly typed evidence quote, absent reason, field note and case note, directly and nested in a `Correction` | `ValidationError` whose `str` and `repr` hold no marker (`hide_input_in_errors` on the desk models) | `test_a_correction_model_error_never_echoes_its_input` |

## Fault and refusal matrix (D2: case actions and resolve)

| Fault or refusal | How injected | Expected | Test |
|---|---|---|---|
| Two processes claim one case | Two spawned children (reviewers `rv-a`, `rv-b`) behind a barrier, three cases, slow clock read between the re-read and the append; on an experiment run (desk and seal lock) and a `service_period` run (desk lock only) | Exactly one `claimed` and one `AssignedToOther` per case; one claim event each; the claimant is the winner; no seq twice; `verify_run` ok (dropping only the desk lock turns the `service_period` case red: the loser gets `RecordBusy` instead of its refusal) | `test_action_processes.py::test_two_processes_claiming_one_case_one_wins` |
| Two processes resolve one case | The same (both run kinds), both resolving on the version the parent read | Exactly one resolution per case and one `AlreadyResolved` (checked before the version); `review`, `output` and nothing else; queue empty; `verify_run` ok | `test_two_processes_resolving_one_case_one_wins` |
| The case moved since it was read | An `assign` lands after the caller read version 0 | `StaleCase(expected 0, actual 1)` for every action, segments unchanged; the right version succeeds | `test_actions.py::test_every_action_refuses_a_stale_version` |
| Acting on a resolved case | The engine's `output` event after the enqueue | `AlreadyResolved` (head seq 1) for assign, claim, release, escalate, defer and resolve; segments unchanged | `test_every_action_on_a_resolved_case_is_already_resolved` |
| Acting on a document never in review | A document with only an engine event, and one with none | `NoCase`, segments unchanged; `reopen` too | `test_every_action_on_a_document_never_reviewed_is_no_case`, `test_reopen_refuses_bad_causes_and_documents_never_reviewed` |
| Another reviewer holds the case | Live claims, assignments, lapsed leases (injected clock one microsecond before and exactly at the lease end) | `AssignedToOther` (`holder`, `how`) for claim, release, escalate, defer, reopen and resolve; `assign` only against a live claim of someone other than the assignee; free exactly at the lease end; the claimant renews | `test_lease_expiry_frees_the_case_exactly_at_the_lease`, `test_assign_then_only_the_assignee_may_claim`, `test_release_by_the_holder_opens_the_case`, `test_escalate_sets_priority_sla_queue_and_role`, `test_defer_sets_the_case_aside_until_a_time`, `test_reopen_of_a_case_in_review_resets_it_unless_another_holds_it`, `test_the_claimant_renews_and_may_ask_for_another_length` |
| Identity and roles | Strict registry: unknown reviewer, wrong token, a role not held, an assignee without the required role | `UnknownReviewer`, `TokenRejected`, `RoleNotHeld`; nothing appended; a token gives `authenticated`; every desk event carries `{id, role, identity}` | `test_a_token_makes_the_identity_authenticated`, `test_assign_in_a_strict_registry_checks_the_assignee`, `test_claim_and_resolve_act_in_the_required_role`, `test_a_reviewer_outside_the_required_role_cannot_reroute_the_case`, `test_every_desk_event_carries_the_reviewer` |
| No registry, closed or unknown run, run chain | A desk made without a registry; a sealed experiment run; an unknown run; `_run` | `NoRegistry`, `RunClosed`, `UnknownRun`, `RunChainNotReviewable`; nothing appended | `test_every_action_needs_a_registry`, `test_every_action_refuses_closed_unknown_and_run_chain` |
| Bad arguments | A lease outside the policy (0, negative, above `max_minutes`, NaN, infinity, a bool, text, an integer too large for a float, either sign), a deferral not in the future or naive, a non-seq version, a bad resolution, client reference, correction or profile type | `ValueError` or `TypeError`, nothing appended | `test_a_lease_outside_the_policy_is_refused`, `test_defer_sets_the_case_aside_until_a_time`, `test_a_version_that_is_not_a_seq_is_refused`, `test_resolve_argument_checks` |
| A correction that does not fit | 24 cases: each resolution rule, a class or field the profile lacks, a field twice, list and scalar types, a value outside a vocabulary, an absent reason with a value, and a lone surrogate in a case note, a field note, evidence, an absent reason and a value built without validation | `InvalidCorrection` naming the problem by position (never a raw `UnicodeEncodeError` under the lock); the message holds no surrogate; no segment or blob written | `test_a_correction_that_does_not_fit_is_refused_before_anything_is_written` |
| The caller changes its correction during the call | The desk clock (read under the lock, after the check) appends to the caller's list value | The blob holds the value that was checked; the caller's list did change (control) | `test_resolve_stores_the_correction_it_checked` |
| A profile name the desk cannot hold | A profile whose class and field names are 201 characters long (the profile parser sets no length limit) | `resolve` records the verdict; the blob names the class and the field | `test_every_name_the_profile_accepts_can_be_decided` |
| The correction blob cannot be stored | `BlobStore.put` raises `BlobTombstoned`, then `OSError(ENOSPC)` | `BlobNotPresent` (tombstoned), `RecordWriteFailed`; segments unchanged; the next resolve succeeds and verifies | `test_a_tombstoned_or_unwritable_correction_blob_is_a_typed_refusal` |
| Free text in a payload | A marker string in a note, a value, a list value, evidence, an absent reason, a case note and a field name | Absent from every segment and from the `InvalidCorrection` message; present in the blobs (positive control) | `test_free_text_is_only_in_the_blob_never_in_a_payload_or_an_error` |
| A gateway resolve and a direct one differ | The same history on two roots, with `client_ref="client:claude-code"`; a third without | Byte-identical events and blobs; without the reference only `client_ref` differs | `test_a_gateway_resolve_and_a_direct_resolve_write_the_same_event` |

## Fault and refusal matrix (D3: case view and label export)

| Fault or refusal | How injected | Expected | Test |
|:---|:---|:---|:---|
| Text larger than the cap | Shown blobs of exactly the cap (two-byte characters), one code point over (an emoji at the cut), shorter, and binary; a policy `view.max_text_chars` of 10, then 14 | Exactly the cap is not cut; over it is cut to the cap and `truncated`, `chars` the whole length; binary has no text; a larger cap shows it whole | `test_view.py::test_text_is_capped_at_the_configured_limit_exactly` |
| A server path in the view | A case in review (with a prefill and a tombstoned shown blob) and resolved, serialised with `model_dump_json` | The record root (as given and resolved), `blobs/`, `/runs/`, `segments` and home or temp prefixes are absent; positive controls: the document id and a marker in the blob text are present | `test_the_view_holds_no_server_path` |
| A corrupt or erased shown blob | `BlobStore.get` raising `BlobCorrupt` with the root in its message; a tombstone after the enqueue | `content="unavailable"` with the state, and for the corrupt one only the error type; the root never reaches the view | `test_a_corrupt_shown_blob_is_unavailable_with_its_error_type`, `test_a_shown_blob_that_is_gone_is_unavailable_not_an_error` |
| A store error checking a shown blob | `BlobStore.exists` raising `PermissionError` (with the root in its message) for one of two shown blobs | That blob `state="missing"`, `content="unavailable"`, `problem="PermissionError"`; the other blob, the version chain (the same blob `missing`) and the case fields render; the root never reaches the view | `test_a_storage_error_checking_one_shown_blob_marks_only_that_blob_unavailable` |
| A reopened case shows no document | Enqueue with two shown blobs, resolve, reopen, view, resolve again; then reopen twice while in review; and a shown blob tombstoned before the reopen | The reopen event carries the episode's shown blobs in order, the view shows them, both correction blobs list them as shown; a reopen in review carries none; a tombstoned blob is not carried (the record refuses it) but stays in `versions` with its state | `test_a_reopened_case_shows_the_documents_of_the_episode_it_reopens`, `test_a_reopen_carries_only_the_shown_blobs_still_present` |
| `prefill_ref` used as a path | Sentinel files in the working directory, the record root, the run directory and `a/`; refs `<sentinel>`, `a/<sentinel>`, `a/../../<sentinel>`, `runs/r1/<sentinel>`, `a/../<sentinel>` routed by a policy; `../x`, `/etc/passwd`, `../<sentinel>`, `/<sentinel>`, an empty string and a NUL given to `resolve_prefill` | A lookup spy receives exactly the stored string; the status is `unknown` (or `no_lookup`); a Python audit hook plus wrapped `os.stat`/`os.lstat` record no open, listing or existence check naming the sentinel; positive control: the watch sees a real open and a `Path.exists` of the sentinel | `test_a_path_like_prefill_ref_is_never_opened`, `test_hostile_refs_reaching_the_lookup_are_names_only` |
| A prefill lookup that fails | A raising lookup, an unknown name, a non-JSON value (an object, NaN), no lookup, no prefill on the case | `lookup_failed` (error type), `unknown`, `not_json`, `no_lookup`, `None` (lookup never asked); the found content is a copy | `test_the_prefill_is_looked_up_by_name` |
| A prefill nested too deep | A list nested 300 and 5,000 deep, through `resolve_prefill` and `Desk.view`; positive control 50 deep | `not_json`, never a raw `ValidationError`; 50 deep is `found` as given | `test_a_prefill_nested_too_deep_is_not_json_never_an_error` |
| A foreign review event with a path in `prefill_ref` | Another writer's enqueue-shaped payload with `prefill_ref="../<sentinel>"` | An anomaly naming `prefill_ref`; no prefill; nothing opened | `test_a_foreign_review_event_with_a_path_in_prefill_is_an_anomaly` |
| Round trip to silver | enqueue, claim, resolve `correct` (one corrected and one accepted field), export, then `load_snapshot`, `read_layer` and `mailroom_labels.resolve` | Both fields `near_gold` (silver, ADR-0011), rank `review:near_gold`, reviewer `human:desk:rv-a`, `gate` null; unlisted fields absent; the class decision listed and counted, not exported | `test_export.py::test_round_trip_correct_is_silver_with_the_reviewer` |
| Confirmation by omission | `approve_as_is` listing one field; one listing none | Only the listed field is a candidate; the empty one gives no row | `test_approve_as_is_confirms_only_the_listed_fields` |
| Reject and reclassify | A reject with a class; a reclassify with a field of the new class | The reject exports nothing and is listed; the reclassify exports its field and lists the class | `test_a_reject_exports_nothing_and_is_listed`, `test_a_reclassify_exports_its_fields_and_lists_the_class` |
| Resolved more than once | resolve (two fields), resolve again (one field); then a reopen with no resolve; then that episode closed by another node's `output` | Only the latest decision's field; the first is `superseded`; back in review gives no row (`back_in_review`); closed by another node it still gives none (`returned_to_review`) | `test_the_latest_resolution_of_a_document_counts` |
| A new episode closed elsewhere | resolve, enqueue again, another node's `decision` closes it; a second document resolved once (positive control) | The first decision is `returned_to_review`, never exported; the control exports | `test_a_decision_followed_by_a_new_episode_closed_elsewhere_does_not_count` |
| Two runs decide one document | `r2` earlier, `r1` an hour later, different values | `build_review` keeps the later value, lists the older as superseded; `run_ids=["r2"]` alone gives the older | `test_across_runs_the_latest_reviewed_at_wins` |
| Tombstoned or corrupt correction | The latest correction blob tombstoned (an earlier one intact); `BlobStore.get` raising `BlobCorrupt`; `BlobStore.exists` raising `PermissionError` | Skipped and listed (`correction_tombstoned`, `unreadable` with the type); the earlier decision is not used instead; other documents export | `test_a_tombstoned_correction_is_skipped_and_reported`, `test_a_corrupt_correction_blob_is_unreadable_not_fatal`, `test_a_correction_state_check_that_fails_is_unreadable_not_fatal` |
| Forged or broken resolutions | Another writer appends resolution-shaped events: wrong blob schema, reviewer differing from the event, no blob, a payload that does not validate, a field verdict that does not validate, and one well-formed | Five `unreadable` with fixed reasons, never a value; the well-formed one exports | `test_unreadable_resolutions_are_reported` |
| A value the labels reader refuses | A list nested 80 deep (the labels reader caps rows at 64 levels); a `doc_id` with surrounding blanks (the record and the desk accept it, the review build refuses it) | That field, or each field of that document, is `not_a_label_row`; every other row still exports (no `ImportRefused`) | `test_a_value_the_labels_reader_refuses_is_not_a_row`, `test_a_doc_id_the_review_reader_refuses_is_left_out_not_fatal` |
| Repeatability | Two exports of one record into two directories of the same name; one into a directory of another name; one there with the first name passed as `snapshot_id` | Same name: every file byte-identical, equal results, rows sorted by document and field, no scratch directory left. Another name: the same rows, another manifest (the id defaults to the name). The same explicit id: every file byte-identical again | `test_the_export_is_deterministic` |
| Rebuilding a snapshot in place | Export into an existing snapshot, onto a file, through a symlink to an empty directory and a dangling symlink, into an empty directory, with an invalid snapshot id | `ExportTargetExists` naming the directory without its path, the old snapshot byte-identical; a file and both symlinks refused, nothing written through them (dropping the symlink check turns it red); an empty directory accepted; a bad id `ValueError` with nothing created | `test_an_existing_snapshot_is_never_rebuilt_in_place` |
| Overlapping exports to one directory | `build_review` wrapped so a second export to the same new directory and snapshot id (with different content) finishes during the first one's build; then a symlink to an empty directory, and a file, put at the target during the build | The later rename is `ExportTargetExists` (the path's last component only); the finished snapshot byte-identical; nothing written through the symlink; no scratch directory left. Mapping only `ENOTEMPTY` turns the file and symlink case red | `test_an_overlapping_export_never_replaces_a_finished_snapshot`, `test_a_target_taken_by_a_file_or_symlink_during_the_build_is_refused` |
| Unknown and pruned runs | A pruned run among two; named; an unknown run; no runs; `run_ids` as a bare string, bytes, or holding a non-string | Over every run the pruned one is in `archived_runs` (and the manifest); named it is `RunArchived`, unknown `UnknownRun`, a bad `run_ids` `TypeError` (never one run per character), with no target created | `test_run_selection` |
| Free text in the export | Markers in a case note, a field note, an evidence quote and a reject's note | The case and reject notes are in no snapshot file; the field note and the evidence only in that field's row (`note`, `entry.evidence`), never the manifest; rows carry only the review row keys; positive control: the markers are in the blobs | `test_notes_reach_only_the_row_the_labels_shape_gives_them` |

## What is tested, by risk

| Risk | Test type | Where |
|---|---|---|
| A rule matches wrongly or out of order | Unit, each branch (`cause_in`, `class_in`, `confidence_below` strictly below, all conditions together, patterns) and a reordered policy | `test_policy.py` routing tests |
| A policy without a default, or a hidden rule, loads | Validation | `test_missing_default_rule_is_refused`, `test_default_rule_before_the_end_is_refused` |
| Bad YAML loads silently | Validation: duplicate keys (top and nested), unhashable keys, python tags, unknown keys at every level, bad tokens, bad types (strings, bools, NaN, infinities, ranges) | `test_policy.py`, `test_reviewers.py` |
| Hostile config crashes the loader | Integers too large for a float (`sla_hours`, `confidence_below`, `sample.rate`, an integer seed), integer literals too long to read, YAML and Python values nested 5,000 deep, a validator raising `RecursionError`/`ValueError`/`OverflowError`: each is a `PolicyError` or `RegistryError`, and problem messages show values shortened (a 10,000-character queue name and a 4,000-digit rate are cut to under 120 characters); an integer seed too long for text is exactly that problem | `test_integers_too_large_for_a_float_*`, `test_deeply_nested_yaml_is_a_policy_error`, `test_an_oversized_value_is_shown_shortened_in_the_problem`, `test_an_integer_seed_too_long_for_text_is_a_problem`, `test_a_validator_crash_on_hostile_input_is_still_a_policy_error`, `test_hostile_sizes_are_registry_errors` |
| The policy hash misses a change or changes without one | Property-like table: every rule, cause and sample field mutated in turn changes it; key order, comments and `24` vs `24.0` do not | `test_any_change_of_meaning_changes_the_hash`, `test_hash_ignores_key_order_comments_and_number_format` |
| The sample is biased or not repeatable | 10,000 ids at three rates within five binomial sigmas; same seed same set, other seed other set; rate 0 none, 1 all; monotone in the rate; strict threshold | `test_sampling_*` |
| A strict registry admits an unknown reviewer | Unit: strict and open modes, tokens, roles | `test_reviewers.py` |
| A bad view cap loads | Validation: zero, negative, above 1,000,000, a float, a bool, text, a huge integer, unknown keys, not a mapping; the default and the shipped policy; spelling out the default keeps the hash, changing it changes it | `test_bad_view_caps_are_refused`, `test_view_cap_defaults_and_the_shipped_policy`, `test_an_explicit_default_view_hashes_like_no_view`, `test_any_change_of_meaning_changes_the_hash[view.max_text_chars]` |
| A bad claim lease loads | Validation: zero, negative, too large, bools, text, NaN, `minutes` above `max_minutes`, unknown keys; defaults and the shipped policy; spelling out the defaults keeps the hash, changing either value changes it | `test_bad_leases_are_refused`, `test_lease_defaults_and_the_shipped_policy`, `test_an_explicit_default_lease_hashes_like_no_lease`, `test_any_change_of_meaning_changes_the_hash` |
| The fold disagrees with the index | Property: random histories over two runs, four documents and the run-level chain `_run`, of non-review events, foreign review events (also on `_run`, which the queue then shows, as the index does; unreadable payloads, assign, live and lapsed claims, defer, release, a claim with no opening), desk enqueues and desk case actions (assign, claim, release, escalate, defer, reopen, resolve and reject by one of two reviewers, each refused exactly with the error the model predicts: `NoCase`, `AlreadyResolved`, `AssignedToOther`, `RunChainNotReviewable`); after every step the queues of a desk without and with an index are the same list (cases, statuses, order), their membership equals `Index.review_queue()` of an applied and a rebuilt index and a model the test keeps from the operations alone, each status equals the model's, the queue is in `sort_key` order, enqueue refuses exactly when the model says so (`AlreadyInReview`, `RunChainNotReviewable`), an action appends one event when it succeeds and none when refused, no enqueue follows a review event, and `drift == []` | `test_fold.py::test_fold_agrees_with_the_index_on_random_histories` |
| A lease or deferral outlives its time | Injected clock at the boundary (one microsecond before; exactly at); a local clock in a DST fall-back hour (the repeated 01:15, `fold=1`), where arithmetic and comparison within one zone ignore `fold` | `test_claim_holds_until_the_lease_expires_exactly`, `test_injected_clock_drives_lease_expiry_in_the_queue`, `test_release_escalate_defer_and_reopen`, `test_a_lease_on_a_local_clock_in_a_dst_fold_lasts_its_length`, `test_defer_compares_local_times_as_instants` |
| SLA breach is off by one | Boundary: due minus 1 us, due, due plus 1 us; a resolved case never breaches | `test_sla_breach_boundaries`, `test_resolution_ends_the_episode` |
| Queue order is wrong | Priority, then due time, then opened time, then id; an unreadable case first | `test_queue_order_priority_then_due_then_opened_then_id` |
| An unreadable case drops out of the queue, or its anomaly echoes content | Garbage review payloads stay in the queue with `anomalies` that never echo content; an unknown key (at top level, inside `actor`, and nested) is masked as `*`, while schema field names, the action tag and list indices stay | `test_unreadable_and_out_of_place_payloads_are_anomalies_not_drops`, `test_an_unknown_payload_key_never_reaches_the_anomaly`, `test_anomaly_locations_keep_field_names_and_indices` |
| Boundary creep | Static AST walk: the desk imports only record and labels; record and labels import nothing of the desk; positive controls | `test_boundaries.py` |
| A class, field or cause token in code | Static: no class, field or subclass of the labels' synthetic profile, and no cause token of `config/review/default.yaml` (other than the reserved `spot_check`), is quoted in library code | `test_boundaries.py` |

## Mutation pass (D1)

Each mutation below was applied to the source alone, the desk suite was run, and the
source was restored (`git diff` empty afterwards). Every one made the suite fail; the
failing tests are listed in the D1 hand-off report. Mutated: rule order, the sampling
threshold, the in-review (idempotency) check, the outage check, lock release, taking the
desk lock, the episode boundary, seeing the resolution, the lease comparison, the policy
hash input, the SLA comparison, the closed-run check, taking the seal lock, priority
order, the `confidence_below` comparison, strict registry mode, the default-rule check,
duplicate YAML keys and the unknown-cause check.

### Re-check after the D1 review fixes

The same procedure on the fixed code (`git diff` empty after each). Caught, with the test
that fails: reopen keeping the assignee (`test_reopen_clears_assignment_claim_and_deferral`),
claim keeping a deferral (`test_claim_clears_a_deferral`), `authenticate` dropping the role
(`test_authenticate_finds_the_holder_of_a_token`), `sort_key` with opened before due
(`test_queue_order_priority_then_due_then_opened_then_id`), no closed-run re-check under the
lock (`test_seal_landing_while_waiting_for_the_desk_lock_is_seen_under_the_lock`), a plain
`mkdir` of `seals/` or no run-directory fsync
(`test_seal_guard_creates_the_seals_directory_durably`), no `_run` refusal
(`test_run_level_chain_is_refused` and the property), a flush `OSError` left untyped, no
SLA saturation or no saturation anomaly, a year without four digits, trusting a stale index,
raising on an index apply error, drift by membership only, a close `OSError` escaping, a
space allowed in a reference, and deep YAML not caught. One mutation is equivalent and
survives by design: treating an integer too large for a float as a number in
`policy._is_number` (the range checks that follow refuse it anyway).

### Re-check after the second D1 review

The second review's survivors, applied the same way on the final code, each now caught
(`git diff` empty after each): `show()` not shortening (M4,
`test_an_oversized_value_is_shown_shortened_in_the_problem`); `_apply` catching only
`ValueError`/`RuntimeError` (M6, the broken and locked index tests); an unreadable index
reported as no drift (M7, `test_broken_index_changes_no_answer`,
`test_index_drift_reports_and_never_raises`); the escalate path saturating without an
anomaly (M9, `test_escalate_past_the_end_of_time_saturates_with_an_anomaly`); an append
`OSError` mapped to `RecordWriteFailed` (M13,
`test_read_error_while_appending_is_damage_not_a_write_failure`); the "seed too long"
problem dropped (M15, `test_an_integer_seed_too_long_for_text_is_a_problem`);
`index_drift` skipping the run check (M19, `test_index_drift_reports_and_never_raises`).
On the log-only read path: a per-case re-scan (`test_reading_scans_each_run_once_and_never_reads_the_index`),
`queue(run_id)` ignoring its run (that test, the property and
`test_stale_index_changes_no_answer`), dropping the `_run` chain from the queue (the
property, after its foreign events were allowed on `_run`), a sort by ids instead of
`sort_key`, folding only the first document of a run, drift ignoring documents the index
lacks, `index_drift` raising on a damaged log and `case()` ignoring its `now`: all caught.

## Mutation pass (D2)

Each mutation was applied to the source alone, the desk suite was run (`-n auto`), and the
source was restored (byte-identical afterwards). Every one made the suite fail, with the
test that fails: no `StaleCase` check (`test_every_action_refuses_a_stale_version`); no desk
lock around the actions (both process race tests; for the desk lock alone, with the seal
lock still taken, only their `service_period` cases: on an experiment run the seal lock
also serializes the children); no `AlreadyResolved` check
(`test_every_action_on_a_resolved_case_is_already_resolved`, the property); the holder
check ignoring the assignment and `assign` ignoring a live claim
(`test_assign_then_only_the_assignee_may_claim`, the property); `claim` ignoring the
required role (`test_claim_and_resolve_act_in_the_required_role`); `escalate` or a reopen
in review ignoring it (`test_a_reviewer_outside_the_required_role_cannot_reroute_the_case`); the lease counted in
hours (the lease tests); a reject written as `output`
(`test_reject_is_a_decision_event_with_the_reason_as_cause`); no vocabulary check (the
correction table, the free-text test); the blob without `shown`
(`test_approve_as_is_is_an_output_event_with_the_correction_blob`); a note leaking into
`decision` (the free-text test); the lease left out of the policy hash
(`test_any_change_of_meaning_changes_the_hash[lease.*]`); `reopen` ignoring the holder
(`test_reopen_of_a_case_in_review_resets_it_unless_another_holds_it`); `defer` accepting
the past (`test_defer_sets_the_case_aside_until_a_time`).

## Mutation pass (D3)

Each mutation was applied to the source alone, the desk suite was run (`-n auto`), and the
source was restored (the diff hash unchanged afterwards). Every one made the suite fail, with
the test that fails: no text cap and the cap's boundary off by one
(`test_text_is_capped_at_the_configured_limit_exactly`); an existence check on the prefill
name (`test_a_path_like_prefill_ref_is_never_opened`, `test_hostile_refs_reaching_the_lookup_are_names_only`);
the error message instead of its type in the view
(`test_a_corrupt_shown_blob_is_unavailable_with_its_error_type`); the first resolution
counted instead of the latest (`test_the_latest_resolution_of_a_document_counts`); no
back-in-review hold (the same); a reviewer model other than `human` (the round trip); the
target refusal dropped (`test_an_existing_snapshot_is_never_rebuilt_in_place`); a tombstoned
correction falling back to an older one (`test_a_tombstoned_correction_is_skipped_and_reported`);
a note on every row (`test_notes_reach_only_the_row_the_labels_shape_gives_them`); class
decisions not listed (the round trip, the reclassify test); the view cap left out of the
policy hash (`test_any_change_of_meaning_changes_the_hash[view.max_text_chars]`); a reject
not skipped (`test_a_reject_exports_nothing_and_is_listed`).

## Later tasks

- D4: the `human_review` node with a fake engine loop over a real record; the CLI.
- D5: the HTTP API, old-shape compatibility routes, token identity.

## Known gaps

- A crash between the desk's flush and the index apply leaves the index behind the log.
  The desk never reads the index, so no answer changes (tested with an index that was never
  given the events); `Desk.index_drift()` names the run and `reindex` repairs it. No test
  kills a process at that exact point.
- References bound what fits in a payload but cannot stop a short label or a path-like
  string (`a/../../etc` is accepted); `prefill_ref` is treated as an opaque name by the
  case view (D3), never as a path. Tested: whitespace, controls, non-ASCII and over-long
  values are refused, and path-like references reach only the caller's lookup. What the
  lookup itself does with a name is the caller's code and is not tested here.
- The view's "never opened" proof watches Python's audit events (`open`, listings) and
  `os.stat`/`os.lstat`; a C extension touching the file system without an audit event would
  not be seen. The desk calls none for the prefill.
- A label export reads a run's whole log once and holds one document's events at a time;
  no test measures its cost on a large run.
- A process forked without `exec` while it holds a desk lock keeps the lock (tested and
  documented, not prevented): workers must be started with `spawn` or `subprocess`.
- Multi-host writers are out of scope (ADR-0004): `flock` serialises one host only.
- A crash between storing the correction blob and appending the resolution leaves an
  unreferenced blob (content-addressed, harmless; a retry stores the same bytes for the
  same case version). Not tested by a kill at that point.
- No size bounds yet: a correction's notes and values are stored whatever their size (a
  50 MB note is accepted), and `Desk.view` reads a whole blob before capping its text. A
  config cap for both is a D5 follow-up (the plan's D5 row).
- A reviewer `reopen` of a resolved document the engine may be processing again is an
  ownership window the desk cannot see; D4's node contract must close it (reopen only after
  the engine has released the document). Not tested until D4.
- The class decision is checked against the profile, not against the class the case was
  shown with (a review event's `class_hint` is a hint, not a decision); D3's case view
  shows both.
