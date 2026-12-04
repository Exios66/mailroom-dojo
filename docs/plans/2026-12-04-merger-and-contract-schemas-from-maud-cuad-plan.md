# Plan: merger and contract schemas built from MAUD and CUAD

**Decision records:** [ADR-0010](../adr/0010-core-schema-per-class-and-derived-schema-per-subclass.md) (this plan's family layer extends it for contract and merger), [ADR-0011](../adr/0011-label-tiers-gold-ground-truth-silver.md). ADR-0017 (the transform layer) is pending: Task 1 writes it.

> **For agentic workers:** REQUIRED SUB-SKILL: use superpowers:subagent-driven-development
> (recommended) or superpowers:executing-plans to build this plan task by task. Each task is one
> pull request. Read `docs/plans/README.md` first. Steps use checkbox (`- [ ]`) syntax.

**Goal:** turn the Hub's MAUD answers and CUAD annotations into traceable labels for new simple
fields, and build the merger and contract cores, consideration and clause families, and subclass
schemas on them.

**Architecture:** two new status words, ranks and a `transformed` layer kind threaded through every
copy of the status lists; two new Dojo scorer plug-ins (`ratio`, and
`matching_right_period_ordinal`); the new vocabularies, field types and profile fields; versioned
transform rules in the client config; a deterministic labels-package transform that reads only the
committed Hub snapshot and writes a `transformed` label snapshot with a per-cell trace; yes-only
presence counting in the field evidence; field contracts; and the merger and contract selection on
G2's family layer (merged in #29), which replaces their placeholders.

**Tech stack:** Python 3.11, frozen dataclasses and the typer CLI in `packages/labels`, YAML
dictionaries in `packages/dictionaries`, pytest (with hypothesis, already a labels dev extra).

**Spec:** `docs/plans/2026-12-04-merger-and-contract-schemas-from-maud-cuad-design.md` (approved
2026-12-04; the owner's answers on its post-approval changes are under its status line). Where this
plan and the design differ, the design wins, except for the deviations listed below.

## Global constraints

- No task starts until the owner has approved this plan; approval of the design is not approval of
  the plan. The owner approved it on 2026-12-04 on three conditions, which "Approval conditions"
  below turns into binding steps: the plan stays aligned with the current schema and scoring work,
  the transform is cleanly executed and reproducible, and the transformed labels are evaluated for
  alignment and reviewed in a signed audit round before any selection, calibration, fit or
  headline reads them.
- Every threshold is provisional and lives in config, never in code or in a signature default. The
  family rules are G2's: `derivation-rules.yaml` on `main` holds `family_min_share_gap` 0.15,
  `family_min_lift` 1.5, `family_member_min_share` 0.30, `family_member_quorum` 0.67,
  `family_member_min_docs` 3, `family_max_adds` 3 and `subclass_max_adds` 1, the values G2's
  committed calibration (`schema-calibration-2026-12-04`) chose. Task 10 re-runs the sweep with the
  merger and contract selection in it.
- A family share is `valued / labelled` over the pooled members (a presence field: yes / (yes + no);
  a documented absence counts as labelled), never `valued / documents`, so the 91 unannotated
  contracts cannot dilute a share. G2's `schema_families.family_numbers` computes it this way and
  `test_unlabelled_documents_do_not_dilute_a_family_share` pins it.
- Status words `transformed_exact` (tier `ground_truth`) and `transformed_heuristic` (tier
  `silver`); layer and snapshot kind `transformed`; ranks `transformed:exact` (between
  `interim:correction` and `staged`) and `transformed:heuristic` (last, after `near_gold`, until
  Task 8's evaluation and the owner's decision move it).
- Outcomes, exactly one per considered (document, field): `transformed_exact`,
  `transformed_heuristic`, `unresolved_ambiguous`, `unresolved_parse`, `unlabelled_source`. Only the
  first two write a row.
- An unannotated contract is `unlabelled_source` for every field, never a `no` or an absence: the
  Hub stores its `cuad_clause_labels` as the string `"{}"` with presence `unlabeled` (all 91), and a
  dict whose category lists are all empty reads the same. An unanswered MAUD deal point is
  `unlabelled_source`. A populated dict that lacks a category key is `unresolved_parse` for that
  field.
- An annotated contract with no span for a field is `transformed_exact` with presence
  `schema_documented_absence`.
- Canonical forms. A span's `sha256` is over the UTF-8 bytes of the stored span text, with no
  normalisation; `start` and `chars` count code points (Python `str` indices). `answer_sha256` is
  over the UTF-8 bytes of the stored MAUD `answer` string. A trace's `transform_hash` is the sha256
  of the transform file the rule came from. A trace never carries span or answer text.
- The transform reads only `labels/hub-ccd040f6/` (or the Hub snapshot the label set names). No
  download, no network, no model call.
- The snapshot id is `transformed-<hub snapshot id>-t<8 hex>`: the first 8 hex of the sha256 of the
  ASCII text `<maud sha256>\n<cuad sha256>\n<gazetteer sha256>\n<TRANSFORM_VERSION>` (lowercase hex,
  that order, no trailing newline). `TRANSFORM_VERSION` is a constant in
  `mailroom_labels.transforms.apply`, bumped by any change to the bytes the transform writes and
  pinned by a golden test, so a code change cannot rebuild different bytes under the same id.
- Rows carry no `tier`: the reader takes it from the profile's tier map, as for every layer.
- Subclasses are named by their schema name (`subclass-names.yaml`, read by
  `mailroom_labels.subclass_names`): the selection, the lineage files and the field evidence report
  use the 25 canonical contract names (`license`, `joint_venture`, ...), and the 26 profile
  spellings fold onto them (both `Joint Venture` and `Joint Venture _ Filing` are `joint_venture`).
  `effective_schema` reads a profile spelling as its schema name first. No new fold is needed;
  labels never reads the Dojo's `scoring.yaml` for names.
- Committed snapshots are never edited; `docs/reports/` is written by scripts; `profile.yaml` is
  generated by `build_profile.py`; labels never imports the Dojo or the dictionaries package (a copy
  test reads dictionary files by path).
- No task adds a headline Dojo row for a transformed field: a field with exact and heuristic cells
  reports `label_status` `mixed`, and no headline or fit reads the `transformed` set until a
  signed audit round passes (approval condition C).
- Test commands: `.venv/bin/python -m pytest packages/labels/tests -q`, the same for
  `packages/dictionaries/tests` and `packages/dojo/tests`; each task also runs the governance tests
  and `bash .circleci/check_no_session_links.sh` before its PR (`.claude/rules/pr-flow.md`).
- **The report step.** The field evidence report records the sha256 of `profile.yaml`,
  `scoring.yaml`, `evidence-rules.yaml`, `contracts.yaml` and `subclass-names.yaml` and the counted
  set's manifest, and `test_evidence.py::test_the_committed_report_matches_a_fresh_build` rebuilds
  it. A task that changes any of them: (1) runs
  `field_evidence_report.py --date <today> --label-set <set>` (`current` until Task 7; from
  it, both sets, with the readers on `current` until condition C's audit round passes), a new
  dated file beside the old ones; (2) points the three readers at the new date:
  `test_evidence.py` `REPORT_DATE`, `test_evidence_rules.py` `REPORT_JSON` and `test_contracts.py`
  `REPORT_JSON`; (3) sets `derive_schemas.py`'s `--report` default to the new file (G2's
  `test_committed_lineages_are_current` runs `main(["--check"])` with that default); (4) runs
  `derive_schemas.py --date <today>` (it writes only the lineages whose derivation moved, each
  logged) and checks `derive_schemas.py --check` exits 0; (5) runs
  `derive_schemas.py --calibrate --date <today>` (its report records the evidence report's hash) and
  checks that `test_the_committed_policy_matches_the_committed_calibration` passes; if the chosen
  values moved, stop and tell the owner (a person copies them). Tasks 1, 3, 7 and 9 carry this step.

## Approval conditions (owner, 2026-12-04)

These bind every task below. Where a condition is stricter than a task's text or than the design,
the condition wins (each design change it makes is listed under "Deviations"). Each condition names
the task that carries it and the evidence its pull request shows.

### A. Aligned with the schema and scoring work on `main` and in review

State of `main` at `208f8b1` (2026-12-04), and what each piece means for this plan:

- **Label tiers in the Dojo (G3, #53, `abc20b2`; the gold gate plan's "G3 Dojo: subclass
  applicability and `label_tier`" step).** `Measure` carries `label_tiers`; a labelled headline
  takes gold and ground truth only and raises `SilverInHeadlineError` otherwise; `score_extraction`
  reports `overall_by_tier` with silver kept apart. The Dojo keeps its own copy of the status-to-tier
  map, `STATUS_TIER` in `measures/measure.py`, and `test_status_tiers_are_the_client_profiles_tiers`
  holds it equal to the profile's `tiers:`. Task 1 therefore changes both (the profile and
  `STATUS_TIER`) and adds two Dojo tests: `test_transformed_heuristic_never_reaches_a_headline` (a
  measure over a `transformed_heuristic` cell raises `SilverInHeadlineError` as a headline) and
  `test_transformed_exact_reports_as_ground_truth` (an exact cell lands in
  `overall_by_tier["ground_truth"]`).
- **Effective schemas (G3).** Scoring reads each document's effective extraction schema (its
  subclass lineage, else the class core with a `schema_warnings` entry); a placeholder lineage is
  refused (`PlaceholderSchemaError`). The merger and contract lineages on `main` are placeholders
  until Task 10, so the scoring alignment of condition C runs twice: on synthetic lineages in Task 8,
  and on the real lineages in Task 10.
- **Review cause families (#60, `44336b3`) and stage contracts (#65, `90651bc`).** No change: this
  plan adds no review cause and no pipeline stage. If a task adds a review cause, it adds it to the
  `review_causes` dictionary with its family, because the `legacy` stage contract scores 0 for any
  cause outside that dictionary.
- **Threshold registry, fit and judge band (PRs #61, #67 and #68, open).** The owner's rulings on
  #68 (judge band fitted per class and per subclass, a 10% miss-rate bar per subclass, a small
  subclass borrows its own class's band, a subclass with no signal goes to human review while
  keeping that queue small) apply to the merger and contract subclasses Task 10 creates. Task 10
  lists each new subclass with its labelled count per split set and says whether it gets its own
  band or borrows its class's. If #61, #67 and #68 have not merged when Task 10 starts, it records
  the list and the registry entries follow in the threshold plan's next task.
- **The held-out replication test.** On `main` since #29 (`heldout_set: heldout` in
  `derivation-rules.yaml`); the owner's 2026-12-04 ruling makes it the one sanctioned held-out use,
  and #69 (open) writes that into `.claude/rules/label-work.md`. #69 also records the pooled
  held-out evidence counts (which Tasks 7 and 10 read through the evidence report) as an open owner
  question, not an exception. Task 10 does not merge until the owner answers it; if the answer
  removes held-out from the pooled counts, Task 7's report step is re-run without them first.
- **Specialist prompts and draft field contracts (#32, open; ADR-0018 and ADR-0019 proposed).** #32
  carries draft field contracts for this plan's merger and contract fields and generates the
  specialist prompts from the schemas and contracts. Task 9 starts from those drafts when #32 is on
  `main` (or reconciles with them field by field, recording each difference in its pull request
  when it is not). Once #32 is on `main`, every task that moves a lineage or `contracts.yaml` (the
  report step of Tasks 1, 3, 7 and 9, and Task 10) regenerates the prompts and shows the drift check
  clean (`make prompts`, after PR #32 merges).
- **Before each task starts,** its thread re-reads `docs/plans/README.md`, tracker #21's live-work
  table and the open pull requests (`.claude/rules/parallel-work.md`), and records in its pull
  request any merged work that changed an input this plan names. A change that moves a family add,
  a core field or a threshold stops the task and goes to the owner.

### B. A clean, reproducible transform

Tasks 4 to 6 already make the transform deterministic (versioned rule files, a pinned Hub snapshot,
`TRANSFORM_VERSION` with a golden test, a content-addressed snapshot id, byte-identical rebuilds).
On top of that:

- **Inputs are pinned and listed.** The snapshot manifest names the Hub snapshot id and manifest
  hash, the three transform file hashes, `TRANSFORM_VERSION` and the outcome counts (Task 6). The
  pull request also names the commit the snapshot was built on and the exact command.
- **Drift fails the test suite.** Task 6 adds `test_committed_transformed_snapshot_is_current` to
  `test_real_snapshots.py`: it rebuilds the snapshot into `tmp_path` and compares it file by file
  with the committed one. `make test`, and CircleCI's `test` job once CircleCI reports, run it in
  every pull request, so no later change can move the transform's bytes unnoticed.
  `mailroom-labels import-transformed --check` gives the same answer from the command line.
- **A second, independent rebuild.** Before Task 6 merges, its reviewer rebuilds the snapshot in a
  fresh clone at the pull request's head, with a new virtual environment, and compares two hashes
  with the committed ones: the git tree id of the snapshot folder
  (`git rev-parse HEAD:labels/<snapshot>` after staging the rebuild) and the sha256 of its
  `manifest.json`. The pull request quotes both, with the Python version and the installed versions
  of `pydantic`, `pyyaml` and `typer` (the workspace has no dependency lock).
- **Nothing outside the files.** The transform reads no clock, environment variable, network or
  model. Task 6 adds `test_transform_runs_isolated`: it runs `build_transformed` in a subprocess
  with an empty environment, no network (sockets made to raise in that process before the import)
  and the clock frozen through the transform's own injected `now` argument (the transform takes no
  time otherwise), and gets the committed bytes.
- **Every outcome is accounted for, independently.** The ledger (Task 8) reconciles the outcome
  counts against a count made without the transform: per class, the Hub rows times the spec fields
  that apply to the class, minus the documented exclusions (the Mixed Cash/Stock consideration
  fields). The two must match per class, field and split set; the pull request quotes both.

### C. The transformed labels are evaluated for alignment and reviewed

- **Schema alignment (Task 8, re-run in Tasks 9 and 10).** The ledger gains a schema section: every
  written row's field is in the profile, its value is in the field's closed vocabulary or passes its
  type, and its presence word is a known one. Any row that fails makes the script exit 1;
  `test_ledger_refuses_a_misaligned_row` feeds one bad row of each kind (field, value, presence)
  and expects exit 1, and a clean set exits 0. Task 9 adds the field-contract check (its contracts
  exist only from Task 9) and Task 10 the effective-schema listing (rows whose field the document's
  new lineage does not request are counted and listed); each re-runs the ledger and quotes its exit
  code.
- **Scoring alignment (Task 8 on synthetic lineages, Task 10 on the real ones).**
  `packages/dojo/tests/test_transformed_label_scoring.py` scores a synthetic run against the
  transformed labels of a few synthetic documents: identical predictions score 1.0, exact cells
  under `ground_truth` and heuristic cells under `silver`, kept apart in `overall_by_tier`; and
  near misses show which scorer ran (`"0.45123"` against `"0.4512"` scores 1.0 only under `ratio`;
  `4_business_days` against `5_business_days` scores 0.667 only under the ordinal scorer).
  Mutations: read a heuristic cell as ground truth, and switch `exchange_ratio` to an exact scorer;
  each turns a test red.
- **Agreement with existing labels (Task 8).** The rank evaluation (heuristic against silver) and
  the ledger's disagreement lists (transform against every silver layer, the 32 interim `parties`
  corrections, the consideration contradictions) are the measured alignment, reported per tier and
  per split set with sample sizes and Wilson intervals. Decisions use non-held-out cells only: the
  gate-candidate id lists and the rank evaluation's `known` cells and recommendation exclude
  `heldout` and `heldout-retired` documents, which appear as counts only (held-out in its own row,
  `heldout-retired` in its own bucket). `test_ledger_lists_no_heldout_ids` and
  `test_rank_evaluation_ignores_heldout_cells` pin this.
- **A signed audit round before anything is built on the labels.** After Task 8, a gate round
  (the gold gate plan's G6 tooling, `packages/dojo/scripts/gate_round.py`, after G6 merges) samples
  the `dev` split only: per transformed field, a stratified sample of `transformed_exact` cells, and
  every `transformed_heuristic` and `unresolved_*` cell up to the round's size; the packet script
  refuses a held-out document, with its test. The packet with values goes to the project's shared
  files, never into git; the repository keeps ids, counts and hashes. A person reviews and signs it
  (an agent never signs, fills in initials or marks its own output reviewed). The round passes when,
  for every field with at least `min_audited` exact cells audited, the 95% Wilson upper bound of the
  exact-cell error rate is at most `max_exact_error_upper`; both numbers are provisional and live in
  `rank-evaluation.yaml` (proposed: 30 and 0.05), set by the owner. A field below `min_audited`
  is reported, not counted. Until a signed round passes: no Task 10 selection, no
  `derive_schemas.py --calibrate` run and no fit reads the `transformed` set, and the headline and
  fit readers keep reading the `current` set. Task 6 adds
  `test_current_set_holds_no_unaudited_transformed_snapshot`: the `current` set (the set field
  evidence, headlines and fits read) holds no `transformed` snapshot, and a set may add one only
  with an `audit_round: <round id>` key naming a signed round (a positive control: a set with that
  key is accepted). Until the round passes, the report step of Tasks 7 and 9 writes the `transformed`-set
  report beside a `current`-set one, and `derive_schemas.py`'s `--report` default, its lineages and
  `--calibrate` stay on the `current`-set report; Task 10 moves them to the `transformed` set after
  the round passes. An exact-cell disagreement found by the audit stops the build and goes to the
  owner with the affected rule.
- **Review of the build.** Each task's pull request gets the one fresh Opus pre-PR review the PR
  flow requires. Tasks 5, 6 and 8 (the transform, the snapshot and the evaluation) get an
  adversarial Opus review instead, which re-runs the rebuild and the evaluation and tries to break
  the reproducibility and alignment claims above. Every task merges only with the owner's
  go-ahead, and its shipped evidence goes on tracker #21 and the evidence map #45.

## Deviations from the design (recorded)

- **The audit round (approval condition C).** Design section 7 samples transformed cells at the
  class's rate and lets confirmed exact cells stay ground truth like Hub cells. This plan samples
  per field (a stratified sample of exact cells plus every heuristic and unresolved cell, `dev`
  only), sets a pass bar, and lets nothing (selection, calibration, fit, headline) read the
  `transformed` set until a signed round passes. The owner's approval conditions of 2026-12-04 ask
  for it.

- The ordinal scorer's type is `matching_right_period_ordinal`, not `ordinal`: a plug-in type is
  registered by name, and its scale is a constant the Dojo pins to the vocabulary file (the Dojo
  does not import the dictionaries package).
- The family policy entries are in G2's `derivation-rules.yaml` (design 10.3 says
  `evidence-rules.yaml`; G2 introduced the derivation rules file since).
- The calibration sweep writes its own report (`schema-calibration-<date>`), not a section of the
  MAUD and CUAD evidence report, and a person copies the chosen values into `derivation-rules.yaml`
  (a script never rewrites that hand-written, commented file).
- The family layer and its calibration (design 10.3) were built by G2 (#29), not by this plan; Task
  10 is the merger and contract selection on it.
- The build is eleven pull requests, not the design's five steps: the design's step 1 is split into
  Tasks 1 and 4 to 8, its step 2 into Tasks 2 and 3, and the field contracts (Task 9) come before
  the selection (Task 10), which refuses an add without a contract.

## Not in this plan

- The master-design amendment: owner sign-off first, then the mirror into `docs/specs/`.
- Building the gate round tooling (the gold gate plan's G6); this plan uses it for condition C's
  audit round.
- Headline and silver Dojo rows for transformed labels (design 10.5): after the audit round passes,
  on G3's tier split (on `main` since #53).
- The design's follow-ups (section 9): the mixed MAUD sub-questions, the `per_share_cash_amount`
  gate round, the consideration labeling of the 57 `other` mergers. Each needs its own go-ahead.

## Review focus

1. An unannotated contract (`"{}"` with presence `unlabeled`, or 41 empty lists) yields no label at
all, not 41 `no` flags; a populated dict missing a category key is `unresolved_parse` for that
field. Task 5. 2. A MAUD answer outside the transform map (a bare `Yes`, a new string after a Hub
refresh) becomes `unresolved_ambiguous`, never a guess or a crash. Task 5. 3. A placeholder date
span (brackets, underscores, no digit) is `unresolved_parse`. Task 4. 4. Editing any transform file,
the gazetteer or `TRANSFORM_VERSION` changes the snapshot id; editing none rebuilds the same bytes;
a change to the written bytes without a version bump fails the golden test. Tasks 5 and 6. 5. A
status-word copy left behind (dictionary, glossary, Dojo constant, README list) fails a test. Task
1. 6. An exchange ratio given as a range or a collar never scores as either end, and no input makes
the parser slow. Task 2. 7. A heuristic cell can never reach a headline, and an exact cell is
reported under `ground_truth` (condition A, Task 1). 8. A fresh build in a fresh clone gives the
committed snapshot's bytes, and the test suite fails on drift (condition B, Task 6). 9. A written row
outside its field's vocabulary fails the ledger, no held-out id reaches a decision list, and nothing
reads the `transformed` set for selection, calibration, fit or headline before a signed `dev` audit
round passes (condition C, Tasks 6 and 8).

---

### Task 1: Status words, ranks and the `transformed` layer, everywhere

**Files:**
- Modify: `packages/labels/src/mailroom_labels/models.py` (`Layer`, `SnapshotKind`, `StatusWord`,
  `RANK_STATUS`), `layers.py` (`CURRENT_LAYER_SCHEMA["transformed"]`, which `SNAPSHOT_SCHEMA` is
  built from, and a `_read_transformed` branch in `read_layer`), `labelset.py`
  (`SINGLE_SNAPSHOT_KINDS` gains `transformed`)
- Modify: `packages/labels/scripts/build_profile.py` (`PRECEDENCE`, `SCORABLE_STATUSES`, `TIERS`,
  `PRECEDENCE_COMMENT`); regenerate `config/clients/mailroom-dataset/profile.yaml` with
  `--reuse-sources` (only the code tables change)
- Modify: `packages/dictionaries/src/mailroom_dictionaries/data/label_statuses.yaml` (version bump),
  `glossary.yaml` (label status entry), `dictionaries.lock.json` (through
  `packages/dictionaries/scripts/update_lock.py`); re-render `docs/glossary.md` with
  `packages/dictionaries/scripts/render_glossary.py`
- Modify: `packages/dojo/src/mailroom_dojo/measures/measure.py` (`LABEL_STATUS_WORDS` and
  `STATUS_TIER`, approval condition A),
  `labels_interface/__init__.py` (the `status` docstring), `packages/dojo/README.md` (layer kinds)
- Modify: `packages/labels/tests/labels_testkit.py` (`transformed_row(...)`)
- Create: `docs/adr/0017-transformed-labels-from-expert-label-sets.md`; modify `docs/adr/README.md`
- The report step (global constraints): the regenerated profile changes the report's header.
- Test: `test_profile.py`, `test_layers.py`, `test_labelset.py`, `test_status_copies.py` (labels);
  `packages/dictionaries/tests/test_shipped.py` (`test_label_status_words_are_exact` gains both
  words); `packages/dojo/tests/test_measure.py`

**Interfaces:**
- `STATUS_WORDS` gains `transformed_exact`, `transformed_heuristic`; `LAYERS` and `SNAPSHOT_KINDS`
  gain `transformed`; `RANK_STATUS["transformed:exact"] == "transformed_exact"`,
  `RANK_STATUS["transformed:heuristic"] == "transformed_heuristic"`.
- Profile: `scorable_statuses` gains both words (`resolve.py` scores only those);
  `tiers.ground_truth == [hub, transformed_exact]`;
  `tiers.silver == [interim, near_gold, staged, transformed_heuristic]`.
- `CURRENT_LAYER_SCHEMA["transformed"] == "mailroom-labels/transformed/v1"`; the reader yields one
  `LayerRecord` per row, rank `transformed:exact` or `transformed:heuristic` from the row's
  `status`, `presence` and `value` as written; a row of any other status is a `malformed_record`.
- `label_statuses.yaml` ranks: gold 1, transformed_exact 2, staged 3, hub 4, interim 5, near_gold 6,
  transformed_heuristic 7; the glossary lists the words in that order.

- [ ] **Step 1: Write the failing tests.** `test_precedence_places_transformed_ranks` asserts the
  generated precedence is `review:gold`, `interim:correction`, `transformed:exact`, `staged`, `hub`,
  `review:near_gold`, `interim:gap_fill`, `interim:derived`, `hub:absent`, `near_gold`,
  `transformed:heuristic`, in that order; `test_transformed_tiers` asserts the two tier lists and
  that both words are in `scorable_statuses`. In `test_layers.py`: `test_reader_ranks` (an exact row
  wins over a `staged` value and loses to `interim:correction`; a heuristic row loses to `near_gold`
  and fills a cell no other layer has); `test_exact_absence_outranks_populated_silver`;
  `test_transformed_kind_is_not_read_as_review`. In `test_labelset.py`: two `transformed` snapshots
  in one set are refused. In `test_measure.py`: a measure over one `transformed_exact` and one
  `transformed_heuristic` cell has `label_status == "mixed"`;
  `test_transformed_heuristic_never_reaches_a_headline` and
  `test_transformed_exact_reports_as_ground_truth` (approval condition A). The existing copy tests go red once
  `models.py` changes alone.
- [ ] **Step 2: Run** the labels and Dojo suites -> the new tests FAIL.
- [ ] **Step 3: Change `models.py`, then every copy** (dictionary ranks, glossary order and its
  render, lock, Dojo constant, docstring, README), the reader and `SINGLE_SNAPSHOT_KINDS`, then
  `build_profile.py`, then regenerate the profile with `--reuse-sources`, then the report step.
- [ ] **Step 4: Run** the labels, dictionaries and Dojo suites -> PASS; `render_glossary.py --check`
  and `build_profile.py --reuse-sources ... --check` exit 0. Mutation: drop `transformed_heuristic`
  from the dictionary only -> `test_status_copies.py` goes red; restore.
- [ ] **Step 5: Write ADR-0017** (context, decision, consequences: two status words, ranks, the
  absence rule, the trace) and its README row. Check `docs/adr/` on PR #16 for the number first.
- [ ] **Step 6: Commit** (`feat(labels): add the transformed status words, ranks and layer`).

### Task 2: The `ratio` and `matching_right_period_ordinal` scorers (Dojo)

**Files:**
- Create: `packages/dojo/src/mailroom_dojo/field_scoring/plugins/ratio.py`, `.../ordinal.py`
- Modify: `field_scoring/plugins/__init__.py` (`BUNDLED_PLUGINS` gains both),
  `profile/field_types.py` (a new `CLOSED_TYPES = ("label", "matching_right_period_ordinal")`),
  `profile/loading.py` (a vocabulary is allowed on a `CLOSED_TYPES` field, and required on one),
  `field_scoring/extraction.py` (fold a value onto its vocabulary when the field has one, not only
  for `label`; catch `UnscorableExpected`), `field_scoring/audits.py` (catch it too),
  `packages/dojo/README.md` (the `field_scoring/plugins/` row names both),
  `packages/dojo/docs/score-changelog.md`
- Test: `packages/dojo/tests/test_ratio_scorer.py`, `test_ordinal_scorer.py`,
  `test_scorer_registry.py`, `test_profile_loading.py`, `test_extraction_scoring.py`,
  `test_audits_presence_trace.py`

**Interfaces:**
- `ParsedRatio(value: Fraction, places: int | None)` (frozen; `places` is the decimal places
  written, `None` for a fraction); `parse_ratio(text: object) -> ParsedRatio | None`;
  `score_ratio(predicted, expected, rescue=None) -> float` (the scalar scorer shape: `object`,
  `object`, `EmbeddingRescue | None`): 1.0 when the prediction, rounded half-even to the label's
  `places`, equals the label; an expected fraction compares as an exact rational; else 0.0.
- `parse_ratio` never calls `Decimal()` on its input (`Fraction(Decimal("1e99999999"))` does not
  return). It accepts only a whole string matching `\d+(\.\d+)?` or `\d+/\d+`, at most 30 digits in
  all, with surrounding space and an optional trailing unit word (`share`, `shares`, `x`, any case),
  and builds the `Fraction` from the digits. A float is read through `repr` and the same pattern (an
  exponent form gives `None`); a `bool` or any other type gives `None`.
- `class UnscorableExpected(ValueError)` in `field_scoring/scorer_registry.py`. `score_ratio` raises
  it when the expected value does not parse. `score_extraction` leaves that field out of
  `field_scores` and the mean and lists it in `unscored_fields` (serialised only when non-empty, so
  no golden byte moves). `audit_scalar_field` (`scoring.yaml` has `audit: enabled: true`, and it
  calls the scorer for every typed field) treats it as unmatched: grounding in the document text
  still decides. Silver `exchange_ratio` labels are free text today and can hold a collar;
  transformed labels never do.
- `MATCHING_RIGHT_PERIOD_SCALE` is the tuple of the four scale keys in order (`le_2_business_days`,
  `3_business_days`, `4_business_days`, `5_business_days`);
  `MATCHING_RIGHT_PERIOD_EXACT_TERMS = ("continuous", "none")`;
  `MATCHING_RIGHT_PERIOD_CREDITS = (1.0, 0.667, 0.333, 0.0)` (the design's 1 - d/3, rounded to three
  places as urgency's contract credits are; Task 9's contract holds the same list and a test ties
  them); `make_ordinal_scorer(scale: Sequence[str], exact_terms: Sequence[str], credits:
  Sequence[float]) -> ScalarScorer` (refuses `len(credits) != len(scale)`): two scale terms score
  `credits[distance]`; an exact term scores 1.0 against itself and 0.0 against anything else; any
  other term scores 0.0, even against itself. The registered scorer is
  `make_ordinal_scorer(MATCHING_RIGHT_PERIOD_SCALE, MATCHING_RIGHT_PERIOD_EXACT_TERMS,
  MATCHING_RIGHT_PERIOD_CREDITS)`.

- [ ] **Step 1: Write the failing tests.** Ratio parse: `"0.4512"`, `"0.45120"`, `"0.4512 shares"`
  -> value `Fraction("0.4512")`; `"3/4"` -> `Fraction(3, 4)`, places `None`; `"1.25x"` ->
  `Fraction("1.25")`; the float `0.4512` -> `Fraction("0.4512")`; `"between 0.40 and 0.45"`,
  `"0.40 to 0.45"`, `""`, `"NaN"`, `"sNaN"`, `"Infinity"`, `"1e999999999"`, a 10,000-digit string,
  `"-0.5"`, `"3/0"`, `True` and `None` -> `None`, never an exception; the whole `None` table parses
  in under one second (`time.perf_counter`). Ratio score: `score_ratio("0.45120", "0.4512") == 1.0`;
  `score_ratio("0.45123", "0.4512") == 1.0`; `score_ratio("0.4513", "0.4512") == 0.0`;
  `score_ratio("0.45", "0.4512") == 0.0`; `score_ratio("0.75", "3/4") == 1.0`;
  `score_ratio("0.3333", "1/3") == 0.0`; `score_ratio("0.40 to 0.45", "0.40") == 0.0`;
  `score_ratio("0.4", "0.40 to 0.45")` raises `UnscorableExpected`. Ordinal: equal scale keys ->
  1.0; `4_business_days` against `5_business_days` -> 0.667; `le_2_business_days`
  against `5_business_days` -> 0.0; `continuous` against `continuous` -> 1.0 and against any scale
  key -> 0.0; `none` likewise; an unknown term -> 0.0, even against itself. Registry: a profile
  naming either plug-in in `scorer_plugins` resolves it; neither shadows a built-in. Loading: a
  vocabulary on a `matching_right_period_ordinal` field loads, one on a `ratio` field is refused.
  Extraction: an unparsable expected ratio is in `unscored_fields`, not in `field_scores`.
  `test_audit_treats_unscorable_expected_as_unmatched`: audit on, `doc_text` set, expected
  `"0.40 to 0.45"` -> no exception, not matched, grounded as the text says.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest -q` on `packages/dojo/tests/test_ratio_scorer.py`
  and `packages/dojo/tests/test_ordinal_scorer.py` -> FAIL (modules missing).
- [ ] **Step 3: Implement** with a compiled pattern; no `Decimal` and no `float` on the input.
- [ ] **Step 4: Run** the Dojo suite -> PASS (golden parity unchanged). Mutation: let the ordinal
  scorer return 0.0 for every miss -> the 0.667 case goes red; restore. Add the score-changelog entry
  (two plug-ins, the vocabulary fold for closed plug-in types, the `unscored_fields` path and the
  audit's handling; no existing field changes type here).
- [ ] **Step 5: Commit** (`feat(dojo): add the ratio and ordinal scorer plug-ins`).

### Task 3: Vocabularies, field types and profile fields

**Files:**
- Create in `packages/dictionaries/src/mailroom_dictionaries/data/`: `clause_presence.yaml`,
  `matching_right_period.yaml` (ordered: the four scale keys in scale order, then `continuous`,
  `none`), `no_shop_standard.yaml`, `fiduciary_out_standard.yaml`, and the candidates'
  (`superior_offer_threshold`, `antitrust_efforts_standard`, `knowledge_standard`,
  `ordinary_course_efforts`); modify `field_types.yaml` (`ratio`, `matching_right_period_ordinal` as
  plug-in entries, like `cms_doc_ref`), `glossary.yaml` (the "Field type" entry lists both); refresh
  the lock; re-render `docs/glossary.md`
- Modify: `packages/labels/src/mailroom_labels/profile.py` (`SCALAR_TYPES` gains both; a vocabulary
  is allowed on `label` and `matching_right_period_ordinal`), `quality.py` (`_STRING_TYPES` gains
  both)
- Modify: `packages/labels/scripts/build_profile.py` and `profile-extensions.yaml` (schema
  `mailroom-labels/profile-extensions/v2`: a `vocabularies` block, an optional `vocabulary` per
  field, and a `type_changes` block of `{class, field, from, to, reason}`); regenerate
  `profile.yaml` with a **full** build (an edited extension file needs one: the EDA checkout at the
  recorded commit and the Hub download from `fetch_hub.py`, read-only; if either is not at hand,
  stop and ask)
- Modify: `config/clients/mailroom-dataset/scoring.yaml` (`scorer_plugins` gains both; the new
  fields with types and inline vocabularies; `exchange_ratio: ratio`;
  `type_bands: {matching_right_period_ordinal: never}`, since a 0.667 near miss is a fixed partial
  credit a judge cannot improve and would otherwise fall in `ambiguous_band` [0.5, 0.85))
- Modify: `config/clients/mailroom-dataset/extraction-schema/evidence-rules.yaml`
  (`rules.free_text.simple_types` gains `ratio` and `matching_right_period_ordinal`; version bump);
  the report step
- Create: `packages/dojo/tests/fixtures/intended_type_changes.json`; modify
  `intended_field_additions.json` (the new fields), `packages/dojo/docs/score-changelog.md` (a
  section for the additions and one for the type change)
- Test: `packages/dictionaries/tests/test_shipped.py` (`test_field_type_words_are_exact` gains
  both), `test_field_types.py`; `packages/labels/tests/test_profile.py`, `test_quality.py`,
  `test_build_profile_extensions.py`, `test_evidence_rules.py`;
  `packages/dojo/tests/test_profile_loading.py`, `test_ordinal_scorer.py`

**Interfaces:**
- New fields. `merger_agreement`: `matching_right_period` (`matching_right_period_ordinal`),
  `no_shop_standard`, `fiduciary_out_standard` and the four candidates (`label`). `contract`: the 21
  `has_*` fields design section 4 names (`label`, vocabulary `clause_presence: [yes, no]`).
  `exchange_ratio` changes `free_text` -> `ratio`.
- `registry_drift(expected, actual, additions, type_changes, *, ordered)`: a listed type change
  explains exactly that field's old and new type; an unlisted one, or a listed one that no longer
  occurs, is a problem. Each entry names its changelog section.

- [ ] **Step 1: Write the failing tests:** the dictionaries ship the new vocabularies;
  `test_matching_right_period_ordinal_accepts_a_vocabulary` and `test_ratio_refuses_a_vocabulary`
  (labels profile); `test_ratio_is_a_string_type` (quality);
  `test_extension_v2_adds_vocabularies_and_type_changes` and
  `test_type_change_from_must_match_the_registry` (build profile);
  `test_new_vocabulary_copies_agree` (labels, by path: each new vocabulary's keys, in order, are the
  same in the dictionary file, the extension's `vocabularies` block and `scoring.yaml`'s inline
  vocabulary); `test_new_types_are_simple` (a `ratio` and a `matching_right_period_ordinal` field do
  not fail `free_text`); `test_the_listed_type_changes_explain_exchange_ratio` and
  `test_an_unlisted_type_change_is_drift` (Dojo); `test_the_scale_equals_the_vocabulary_order`
  (`MATCHING_RIGHT_PERIOD_SCALE` equals the first four keys of `matching_right_period.yaml`, read by
  path, and `MATCHING_RIGHT_PERIOD_EXACT_TERMS` the remaining keys);
  `test_ordinal_near_miss_is_not_judged` (`field_is_ambiguous` on the committed scoring profile is
  False for the ordinal type at 0.667); the profile-loading test lists the new fields with their
  types.
- [ ] **Step 2: Run** -> FAIL.
- [ ] **Step 3: Implement**; regenerate the profile (full build); the report step.
- [ ] **Step 4: Run** the three suites -> PASS. `exchange_ratio` scores move (it was token F1); the
  type-change changelog section says so. Mutation: drop `ratio` from `simple_types` ->
  `test_new_types_are_simple` red; restore.
- [ ] **Step 5: Commit** (`feat(labels): add the MAUD and CUAD fields, vocabularies and types`).

### Task 4: Transform rules and parsers

**Files:**
- Create: `config/clients/mailroom-dataset/label-transforms/maud.v1.yaml`, `cuad.v1.yaml`,
  `jurisdictions.v1.yaml` (the gazetteer); add the folder to the README layout map and to
  `test_layout_map_names_the_label_folders` (`test_real_snapshots.py`)
- Create: `packages/labels/src/mailroom_labels/transforms/__init__.py`, `rules.py`, `parsers.py`;
  add the `transforms/` subpackage to the module list in `packages/labels/README.md`
- Test: `packages/labels/tests/test_transform_rules.py`, `test_transform_parsers.py`

**Interfaces:**
- `load_transform(path: Path, profile: ClientProfile) -> TransformSpec`, a frozen dataclass:
  `transform_schema` (the file's `schema` key), `source_field`, `fields: Mapping[str, FieldRule]` (a
  `MappingProxyType`), `sha256`. `FieldRule` (frozen): `source_key`, `rule` (a `Literal`: `map`,
  `presence`, `absence_by_answer`, `parse_date`, `parse_jurisdiction`, `single_span_name` or
  `span_candidates`), `map: Mapping[str, str] | None`, `absent_on: tuple[str, ...] | None`,
  `name_suffixes: tuple[str, ...] | None`. The profile only validates (a refusal, never a different
  value).
- `map`, `presence` and `absence_by_answer` are always grade exact. `absence_by_answer`: an answer
  in `absent_on` gives a documented absence of the target field; any other answer leaves the field
  unconsidered; no answer is `unlabelled_source`. The MAUD file uses it for `exchange_ratio`
  (`absent_on: ["All Cash"]`) and `per_share_cash_amount` (`absent_on: ["All Stock"]`).
- `load_gazetteer(path: Path) -> Gazetteer` (names in canonical spelling, matched case-insensitively
  on word boundaries).
- `ParseResult = tuple[Literal["exact", "heuristic", "unresolved"], str | list[str] | None]`;
  `parse_date_span(texts: Sequence[str]) -> ParseResult`;
  `parse_jurisdiction_span(texts, gazetteer) -> ParseResult`;
  `single_span_name(texts) -> ParseResult`; `span_candidates(texts, name_suffixes) -> ParseResult`,
  which gives `("heuristic", list[str])` or `("unresolved", None)`, never exact; and, for Task 8,
  `heuristic_value(rule: str, texts: Sequence[str], gazetteer: Gazetteer) -> str | None`, the value
  the heuristic path gives with the exact conditions skipped.

- [ ] **Step 1: Write the failing tests.** Rules: a `map` target not in the profile vocabulary the
  field names is refused (`ConfigError`); an unknown rule kind is refused; a target field not in the
  profile is refused; `sha256` equals the file bytes' hash; assigning into `fields` or `map` raises
  `TypeError`. Parsers, synthetic strings only: `"January 1, 2010"` -> `("exact", "2010-01-01")`;
  `"dated as of January 1, 2010 by and between"` -> `("heuristic", "2010-01-01")`; `"[●], 20__"`,
  `"________"` and `""` -> `("unresolved", None)`; two different dates -> `"heuristic"` with the
  first; February 30 -> `"unresolved"`. `"laws of the State of New York"` ->
  `("exact", "New York")`; `"the laws of the State of New York and the courts of Delaware"` ->
  `("heuristic", "New York")` (the name after "laws of" wins, else the first in text order);
  `"courts located in Delaware"` -> `("heuristic", "Delaware")`; no gazetteer name ->
  `"unresolved"`; `["laws of new york", "laws of NEW YORK"]` -> `("exact", "New York")` (the
  gazetteer's spelling). `single_span_name(["Supply Agreement", "SUPPLY  AGREEMENT"])` ->
  `("exact", "Supply Agreement")` (distinct after whitespace collapse and casefold; the first span's
  text wins); two distinct names -> `("heuristic", <first>)`.
  `span_candidates(["Acme Corp", "the Company", "Beta Holdings LLC", "ACME CORP"], ("Corp", "LLC"))`
  -> `("heuristic", ["Acme Corp", "Beta Holdings LLC"])`;
  `span_candidates(["the Distributor", "Supplier"], ...)` -> `("unresolved", None)`.
- [ ] **Step 2: Run** -> FAIL (module missing).
- [ ] **Step 3: Implement.** The MAUD file maps the three core deal points and the four candidates'
  (the COR deal points; the four breach and violation wordings in the Hub, the design's "five", fold
  into `breach_or_violation`) and the two `absence_by_answer` rules; the CUAD file maps the four
  core fields (`parties` with `span_candidates` and its suffix list) and the 21 `has_*` fields. The
  exact-date rule is the whole span apart from punctuation; a jurisdiction is exact only when
  exactly one gazetteer name occurs and it follows "laws of".
- [ ] **Step 4: Run** -> PASS. Mutation: let `parse_date_span` return `exact` for any parsed date ->
  the clause case goes red; restore.
- [ ] **Step 5: Commit** (`feat(labels): add the MAUD and CUAD transform rules and parsers`).

### Task 5: The transform

**Files:**
- Create: `packages/labels/src/mailroom_labels/transforms/apply.py`
- Test: `packages/labels/tests/test_transform_apply.py`

**Interfaces:**
- Consumes: Task 4's specs, gazetteer and parsers; the Hub snapshot's rows via
  `load_snapshot(...).rows()` (a CUAD span is `{start, text}`; a MAUD entry has `answer`,
  `category`, `label_idx`).
- `TRANSFORM_VERSION = "1"` (a string; bump it with any change to the written bytes).
- `Outcome` (frozen: `doc_id`, `field`, `outcome`, `row: Mapping | None`);
  `transform_hub(hub, specs, gazetteer) -> list[Outcome]` (a `LabelSnapshot`, a
  `Sequence[TransformSpec]` and a `Gazetteer`), sorted by `(doc_id, field)`. A written row has
  `doc_id`, `doc_class`, `field`, `value`, `presence`, `status`, `trace` (`hub_snapshot`,
  `hub_manifest_hash`, `content_sha256` (the Hub row's `content_sha256`, the document's content
  hash), `source_field`, `source_key`, `spans: [{start, chars, sha256}]` or `label_idx` and
  `answer_sha256`, `rule`, `grade`, `transform_hash`).

- [ ] **Step 1: Write the failing tests** on synthetic Hub rows built with `labels_testkit`, each
  span text a distinctive marker (`"ZQX-SPAN-<n> …"`): `test_unannotated_contract_yields_no_rows`
  (parametrized: the string `"{}"` with presence `unlabeled`, and a dict of 41 empty lists -> every
  outcome `unlabelled_source`, zero rows); `test_missing_category_key_is_unresolved_parse` (a
  populated dict without the governing-law key -> that field `unresolved_parse`, the others
  transformed); `test_annotated_contract_absent_category_is_exact_no`;
  `test_annotated_contract_missing_date_is_documented_absence`;
  `test_annotated_contract_without_parties_is_documented_absence`;
  `test_parties_spans_give_a_heuristic_list`; `test_bare_yes_is_unresolved_ambiguous`;
  `test_unknown_answer_is_unresolved_ambiguous`; `test_unanswered_deal_point_is_unlabelled`;
  `test_consideration_presence_rules` (All Cash -> `exchange_ratio` documented absence, All Stock ->
  `per_share_cash_amount` documented absence, Mixed Cash/Stock -> neither field considered, no
  answer -> `unlabelled_source`); `test_trace_has_no_text` (no trace string contains a marker) with
  its positive control (a marker planted in a trace makes the scan fail);
  `test_trace_hashes_match_span_and_row`; `test_malformed_source_is_unresolved_parse`;
  `test_order_is_stable`; `test_transform_version_golden` (a fixed synthetic Hub and fixed transform
  files give rows whose canonical JSON has a pinned sha256 under the pinned `TRANSFORM_VERSION`; its
  failure message says to bump the version and re-pin). A hypothesis test over random CUAD dicts
  asserts every considered (document, field) gets exactly one outcome.
- [ ] **Step 2: Run** -> FAIL.
- [ ] **Step 3: Implement `transform_hub`.** It reads `maud_clause_labels` and `cuad_clause_labels`
  as the Hub stores them (a JSON string) and never raises on a malformed one: a value that does not
  parse is `unresolved_parse` for every field of that document.
- [ ] **Step 4: Run** -> PASS. Mutation: treat an all-empty CUAD dict as annotated ->
  `test_unannotated_contract_yields_no_rows` goes red; restore.
- [ ] **Step 5: Commit** (`feat(labels): transform MAUD answers and CUAD annotations into labels`).

### Task 6: `import-transformed`, the snapshot and `trace`

**Files:**
- Create: `packages/labels/src/mailroom_labels/importers/transformed.py`
- Modify: `importers/__init__.py`, `cli.py` (`import-transformed` with `--check` through
  `_run_import`, and `trace`), `config/clients/mailroom-dataset/label-sets.yaml` (a `transformed`
  set: the `current` members plus the new snapshot), `labels/README.md`, `packages/labels/README.md`
  (both commands)
- Create (by the command, never by hand): `labels/transformed-hub-ccd040f6-t<8 hex>/`
- Test: `packages/labels/tests/test_import_transformed.py` (with `test_transform_runs_isolated` and
  `test_current_set_holds_no_unaudited_transformed_snapshot`, conditions B and C), `test_cli.py`,
  `test_real_snapshots.py` (with `test_committed_transformed_snapshot_is_current`, condition B)
  (`SNAPSHOTS` gains the snapshot), `test_label_sets.py` (`test_the_committed_sets` gains the set)

**Interfaces:**
- `build_transformed(hub_dir, transform_dir, profile_path, out_dir) -> SnapshotManifest` (each a
  `Path`) (manifest `source`: the Hub manifest hash, the three file hashes in id order,
  `TRANSFORM_VERSION`, the outcome counts). The profile's hash is neither in the id nor in the
  manifest: the profile only validates the transform files, so a regenerated profile (Tasks 1 and 3
  do it) neither changes a written byte nor makes the committed snapshot stale.
  `snapshot_id_for(hub_id: str, file_hashes: Sequence[str], transform_version: str) -> str`. The id
  hashes only the MAUD file, the CUAD file and the gazetteer of `transform_dir`.
- `mailroom-labels trace <doc_id> <field> --label-set <name>` prints the winning label's rank and
  trace (hashes and offsets only).

- [ ] **Step 1: Write the failing tests:** `test_rebuild_is_byte_identical` (two `tmp_path` builds,
  compare trees); `test_id_changes_with_each_input` (the MAUD file, the CUAD file, the gazetteer and
  `TRANSFORM_VERSION`, one at a time, the last through `monkeypatch`);
  `test_id_is_the_documented_hash` (pins the four-line join rule);
  `test_profile_change_keeps_the_bytes` (a profile copy with an unrelated field added builds
  identical bytes); `test_check_mode_detects_drift`; `test_trace_prints_no_text`; in
  `test_real_snapshots.py`, the committed snapshot verifies against its manifest and every trace
  resolves to a Hub row, its `content_sha256` and its span hashes.
- [ ] **Step 2: Run** -> FAIL.
- [ ] **Step 3: Implement**, build the real snapshot with
  `.venv/bin/mailroom-labels import-transformed` and commit it with the label-set entry.
- [ ] **Step 4: Run** the labels suite -> PASS; `import-transformed --check` exits 0. Mutation:
  leave `TRANSFORM_VERSION` out of the id hash -> `test_id_changes_with_each_input` red; restore.
- [ ] **Step 5: Commit** (`feat(labels): import the transformed MAUD and CUAD snapshot`).

### Task 7: Presence counting in the field evidence

**Files:**
- Modify: `config/clients/mailroom-dataset/extraction-schema/evidence-rules.yaml` (a top-level
  `valued_values: {clause_presence: [yes]}`; version bump),
  `packages/labels/src/mailroom_labels/evidence.py`, `evidence_rules.py`; the report step, with
  `--label-set transformed` (the script already takes it), and `test_evidence.py`
  `committed_inputs_report` (`label_set="transformed"`)
- Test: `packages/labels/tests/test_evidence.py`, `test_evidence_rules.py`

**Interfaces:**
- A field whose vocabulary has `valued_values` counts `valued` only for those values; a `no` is
  still labelled and counts in the dominant share. A vocabulary the profile lacks, or a listed value
  outside it, is a `ConfigError` when the evidence is computed. Family numbers are not computed
  here: G2's `family_numbers` reads the report's `by_subclass` rows.
- Each `by_subclass` row gains `labelled_by_set` (split set -> labelled document count), as the
  class rows carry on the family-layer review branch (`claude/project-thread-tujkjj`). The subclass
  held-out check uses it when present, which makes that check exact instead of spreading the
  class's labelled count over the subclass's sets by document share.

- [ ] **Step 1: Write the failing tests:** `test_presence_field_counts_yes_only` (10 yes, 30 no ->
  valued 10, labelled 40, dominant share 0.75); `test_valued_values_unknown_vocabulary_refused`;
  `test_unannotated_contracts_are_not_labelled` (a subclass row with 10 annotated contracts, 8
  `yes`, and 10 unannotated ones -> documents 20, labelled 10, valued 8);
  `test_subclass_rows_count_labelled_by_set` (a subclass with 6 labelled documents in `dev` and 4 in
  `calibration`, and 5 unlabelled in `dev` -> `labelled_by_set` `{dev: 6, calibration: 4}`, other
  sets 0; the held-out set is counted, never sampled).
- [ ] **Step 2: Run** -> FAIL.
- [ ] **Step 3: Implement**; the report step (the report now counts the `transformed` set).
- [ ] **Step 4: Run** the labels suite -> PASS. Mutation: drop the `valued_values` read ->
  `test_presence_field_counts_yes_only` red; restore.
- [ ] **Step 5: Commit** (`feat(labels): count presence fields by yes`).

### Task 8: The transform ledger, the evidence report and the rank evaluation

**Files:**
- Create: `config/clients/mailroom-dataset/label-transforms/rank-evaluation.yaml` (`min_known: 30`,
  `interval: wilson_95`; not part of the snapshot id)
- Create: `packages/labels/src/mailroom_labels/transforms/ledger.py`, `evaluate.py`;
  `packages/labels/scripts/transform_ledger.py`, `maud_cuad_evidence.py`
- Create (by the scripts): `docs/reports/labels/transform-ledger-<date>.{json,md}`,
  `docs/reports/labels/maud-cuad-evidence-<date>.{json,md}`
- Test: `packages/labels/tests/test_transform_ledger.py` (with the schema section, the independent
  reconciliation and `test_ledger_lists_no_heldout_ids`, conditions B and C),
  `test_rank_evaluation.py` (with `test_rank_evaluation_ignores_heldout_cells`);
  `packages/dojo/tests/test_transformed_label_scoring.py` (the scoring
  alignment test, condition C)

**Interfaces:**
- `build_ledger(outcomes: Sequence[Outcome], documents: Mapping[str, DocumentLabels]) -> dict`:
  outcome counts per class, field and set; the heuristic and unresolved cells (document ids and
  counts, as gate candidates); every cell where a transform value (either grade) differs from a
  silver layer's value; where the 32 interim `parties` corrections differ from the transform; the
  consideration contradictions. Counts and ids only.
- `evaluate_heuristic_rank(outcomes, hub, specs, gazetteer, documents, settings) -> dict` (a
  `LabelSnapshot`, Task 4's specs and `Gazetteer`, a `Mapping[str, DocumentLabels]` and a
  `RankEvaluationSettings`). It re-reads span texts from the Hub snapshot (outcomes carry hashes
  only). The silver value of a cell is its highest-ranked silver `LayerFact` (from `DocumentLabels`)
  other than a transformed one. Per field, `known` counts the exact cells that have a silver value;
  `heuristic_agree` and `silver_agree` are both over those `known` cells (one denominator), with 95%
  Wilson intervals; an exact cell with no silver value enters neither. On heuristic-only cells:
  agree and differ counts and the differing ids. `recommendation`: `move_up` only when every field
  with at least `min_known` known cells has heuristic agreement at least the silver agreement, and
  the pooled agreement over those fields is higher for the heuristic; else `stay` with a `reason`.
  `RankEvaluationSettings` is read from `rank-evaluation.yaml`.

- [ ] **Step 1: Write the failing tests** (synthetic outcomes, marker span texts): the counts add up
  to the considered cells; a silver value equal to the transform value is not listed; an interim
  correction differing from the transform is listed; the markdown holds no marker; two runs give
  identical bytes. Evaluation: `test_wilson_interval` (8 of 10 -> 0.490 to 0.943, three decimals);
  `test_stay_when_any_field_worse` (40 known cells each; field A heuristic 40/40 vs silver 34/40,
  field B 32/40 vs 34/40: pooled 0.90 vs 0.85 favours the heuristic, but B is worse -> `stay`);
  `test_stay_when_not_higher_overall` (both fields 34/40 vs 34/40); `test_move_up` (both 36/40 vs
  34/40); `test_stay_when_no_field_reaches_min_known` (reason `no_field_reaches_min_known`);
  `test_small_field_reported_not_counted` (29 known cells, worse, listed, does not block `move_up`);
  `test_no_silver_cell_not_counted` (it changes neither agreement nor `known`).
- [ ] **Step 2: Run** -> FAIL.
- [ ] **Step 3: Implement.** The evidence report gives, per family and subclass (schema names),
  every clause category's yes-count, share (yes / labelled), rest share, lift, member coverage and
  dev count, and per MAUD deal point the answered, transformed, ambiguous and dominant-share
  numbers.
- [ ] **Step 4: Run** -> PASS (mutation: compare pooled agreement only ->
  `test_stay_when_any_field_worse` red; restore). Run both scripts on the committed snapshots and
  check the design's numbers (509 and 91 contracts; 347, 11 and 111 agreement dates; 139, 89 and 99
  deal-point cells; every family add's share and lift). Where a number differs, the report wins:
  record it in the PR body, and if a family add or core field no longer passes, stop and tell the
  owner. Put the rank evaluation to the owner with the PR; a move is its own small change (the rank
  list, Task 1's precedence test, an ADR-0017 entry).
- [ ] **Step 5: Commit**
  (`feat(labels): report the transform ledger and the MAUD and CUAD evidence`).

### Task 9: Field contracts for the new fields

**Files:** `config/clients/mailroom-dataset/extraction-schema/contracts.yaml` (G5's format, on
`main` since #24, read by `mailroom_labels.contracts.load_contracts`): a contract for each of the
three deal terms, `exchange_ratio` (a plain decimal; a range or collar is left empty), and every
`has_*` field a family or subclass may add (`per_share_cash_amount` has one already).
`matching_right_period` carries a `scale` (the four business-day keys, lowest first), `exact_terms:
[continuous, none]` and an ordinal `scoring` whose `credit_by_steps` is `[1.0, 0.667, 0.333, 0.0]`,
as urgency's does. G5's loader requires a scale to be the field's whole vocabulary, so this task
also modifies `packages/labels/src/mailroom_labels/contracts.py`: `_scale` reads an optional
`exact_terms` list, and the scale plus the exact terms, in that order, must equal the vocabulary
(without `exact_terms` the old rule holds unchanged); `Scale` gains `exact_terms: tuple[str, ...] =
()`; `Scale.credit` gives an expected exact term 1.0 against itself and 0.0 against anything else,
and an exact term predicted against a scale level 0.0. The report step.

- [ ] **Step 1:** Write each contract: what the field is, where the value comes from in a document
  (never the CUAD or MAUD wording as the question), what `no` or empty means, the normalisation. Add
  `test_matching_right_period_scale_is_the_vocabulary_order` to `test_contracts.py` (the contract's
  `scale` equals the first four keys of the profile vocabulary and `exact_terms` the last two);
  `test_scale_with_exact_terms_must_cover_the_vocabulary` (a `tmp_path` contract whose scale plus
  exact terms miss `none` is refused; one without `exact_terms` that omits a key is still refused);
  `test_credit_on_an_exact_term` (`continuous` against itself 1.0, against `3_business_days` 0.0,
  and `3_business_days` against `continuous` 0.0, no `ValueError`); and, in
  `packages/dojo/tests/test_ordinal_scorer.py`, `test_ordinal_credits_equal_the_field_contract`
  (the Dojo's `MATCHING_RIGHT_PERIOD_CREDITS`, scale and exact terms equal the committed contract's,
  read through `mailroom_labels.contracts.load_contracts`; the Dojo already depends on labels).
- [ ] **Step 2:** Run `test_contracts.py`, `test_ordinal_scorer.py` and the labels suite -> PASS;
  the report step. Mutations: swap two scale keys in a `tmp_path` copy -> the scale-order test red;
  set the contract's second credit to 0.6667 in a `tmp_path` copy -> the tie test red; restore.
- [ ] **Step 3: Commit** (`docs(labels): field contracts for the MAUD and CUAD fields`).

### Task 10: The merger and contract selections (after Task 9)

G2 (#29) delivers the family layer: `families` in `schema-selection.yaml` (per class
`{<family>: {members, reason, rulings: [{field, date, ruling}]}}`); `schema_families`
(`family_numbers`, `uniting_failing`, `choose_family_adds`, `family_excludes`, `heldout_failing`,
`subclass_add_failing`, `resample_row`, which draws each subclass's documents with replacement,
multinomially over cells, one generator per (class, field, subclass) from `calibration.seed`; rows
are never resampled whole); a family add rendered with `owner_ruling {date, text}`;
`family_ruling_rules` in `derivation-rules.yaml`; the subclass-add blockers (`unites_family`,
`heldout_share_gap`, `heldout_lift`, `heldout_too_few`, `unstable`, `no_rationale`,
`not_signed_off`, `no_contract`);
`rationale` and `signed_off` (a date) on a subclass add; `derive_schemas.py --calibrate` writing
`schema-calibration-<date>.{json,md}`; and
`test_the_committed_policy_matches_the_committed_calibration`. The family layer's review fixes
(branch `claude/project-thread-tujkjj`; this task starts after they reach `main`) add three rules:
a family needs at least two members (the parser refuses one), a family add must reach the member
share in at least `family_min_members_reaching: 2` members, and it must be chosen in at least
`calibration.min_stability: 0.80` of the resamples or it is blocked as `unstable`. This task adds
only the merger and contract selection, the files the scripts write from it, and the tests that
pin them.

**Files:**
- Modify: `config/clients/mailroom-dataset/extraction-schema/schema-selection.yaml` (version bump).
  `merger_agreement`: core `parties`, `agreement_date`, `target_termination_fee`, `outside_date`,
  `matching_right_period`, `no_shop_standard`, `fiduciary_out_standard` (`per_share_cash_amount`
  leaves the core); one family, `cash_paying` [all_cash, mixed_cash_stock,
  mixed_cash_stock_election], carrying the `per_share_cash_amount` ruling (2026-12-04; the owner
  ruled it for the cash and mixed families, and a one-member `cash` family is refused, so the two
  join: the same three subclasses ask it; a ruling must name a non-core field, which is why it
  leaves the core); `all_stock` and `other` belong to no family: each takes the core less its own
  excludes (a core field the profile does not offer it, or one valued under the exclude share) plus
  its own subclass adds, which stay proposed until signed off; `exchange_ratio` a candidate (for `all_stock` it can come only as a signed subclass
  add). `contract`: core `document_name`, `parties`, `agreement_date`, `governing_law`
  (`signatories` a candidate); six of the seven families of design 4b by schema name (`partnership`
  is collaboration, strategic_alliance, joint_venture, development); `restrictive_covenant` is
  dropped because its one member is refused, so `non_compete_no_solicit` takes the core less its
  own excludes (it had no add in the design either); the six proposed subclass adds of design 4c, each with a
  `rationale` and no `signed_off`. Both classes
  lose `status: placeholder` and its note.
- Modify by hand only if the sweep's choice moves: `derivation-rules.yaml` (version bump)
- Create (by the scripts): `docs/reports/labels/schema-calibration-<date>.{json,md}`;
  `extraction-schema/<class>/core.v<N>.yaml`, `<class>/families/<family>.v1.yaml`, the subclass
  files and their admission-log entries
- Test: `packages/labels/tests/test_extraction_schema.py` (replace
  `test_the_committed_merger_and_contract_selections_are_placeholders` with
  `test_the_committed_merger_and_contract_selections_are_derived`)

`derivation-rules.yaml` does not name the calibration report or its hash (the policy test compares
values), so copying values in does not loop: after a copy, re-run `--calibrate` with the same date
so the report records the new rules hash and `current_matches_chosen` is true.

- [ ] **Step 1: Write the failing tests** in `test_extraction_schema.py`, on the committed lineages:
  `test_the_committed_merger_and_contract_selections_are_derived` (no merger or contract lineage has
  `selection_status == "placeholder"`; every subclass of `subclass-names.yaml`'s 25 contract names
  is in at most one family, and only `non_compete_no_solicit` is in none);
  `test_cash_and_mixed_ask_the_provisional_cash_price`
  (`per_share_cash_amount` with `owner_ruling` in `all_cash`, `mixed_cash_stock` and
  `mixed_cash_stock_election` only; `all_stock` and `other` have no family key and the core as
  their base);
  `test_profile_spellings_resolve_to_schema_names` (`License_Agreements` and `license` give the same
  schema, the core plus the licensing_ip adds; `Joint Venture` and `Joint Venture _ Filing` both
  give `joint_venture`'s); `test_unsigned_subclass_adds_stay_candidates` (each of the six is a
  candidate with `not_signed_off` among its `blocked_by`);
  `test_a_ruled_field_that_misses_is_a_candidate` (a `tmp_path` selection ruling `exchange_ratio`
  into `cash_paying` derives without error and lists it with `blocked_by`); `test_schema_counts` (below).
- [ ] **Step 2: Run** -> FAIL (the selection is still the placeholder).
- [ ] **Step 3: Edit the selection**; run `derive_schemas.py --calibrate --date <today>`; if the
  chosen values moved, copy them into `derivation-rules.yaml` by hand and re-run `--calibrate`; run
  `derive_schemas.py --date <today>`, then `--check` -> exit 0.
- [ ] **Step 4: Run** the labels suite -> PASS. `test_schema_counts` pins, before any sign-off, 6
  distinct contract schemas (the core alone for the partnership members and
  non_compete_no_solicit, and five family schemas), 25 of 25 schema subclasses (26 of 26 profile subclasses) with no add of
  their own, and 2 distinct merger schemas (the core; the core plus `per_share_cash_amount`); once
  all six proposed adds are signed off, 12 distinct contract schemas and 19 of 25 (20 of 26) with no
  add. If the calibration moves these counts, the test pins the new ones and the admission log and
  the calibration report say why. Mutation: move `joint_venture` out of `partnership` in the
  selection -> the derived test goes red; restore.
- [ ] **Step 5: Commit** (`feat(labels): select the MAUD and CUAD merger and contract schemas`).

### Task 11: The parties support measure (Dojo)

**Files:** `packages/dojo/src/mailroom_dojo/measures/metrics.yaml` (a `parties_supported_by_cuad`
row, reported apart from headline rows; `version` bump),
`tests/fixtures/measures/table_identity.json` (refreshed), `metric_directions.json` (the row,
`higher`), `packages/dojo/docs/score-changelog.md`, its computation beside the existing per-field
measures, `packages/dojo/tests/test_boundaries.py`, and a test for the measure.

A predicted name is supported when, for some CUAD Parties span of the document,
`score_containment_field(span_text, name)` (prediction side the span, expected side the name: the
scorer gives the share of the expected side's tokens found in the other, and a span holds the name
plus surrounding words) reaches `thresholds.list_match_threshold` (0.6 in `scoring.yaml`). The
measure is supported names over predicted names.

- [ ] **Step 1: Write the failing tests:** on synthetic rows, predicted party names
  `["Acme Corp", "Beta LLC"]` against one span `"Acme Corp, a Delaware corporation"` give 0.5; a
  document with no CUAD Parties spans is left out, not scored 0; the row is never in the headline
  table; the boundary test refuses any import of `mailroom_labels.transforms` from the Dojo.
- [ ] **Step 2: Run** -> FAIL. **Step 3: Implement**, reading span texts through the labels
  interface from the Hub snapshot. **Step 4: Run** -> PASS; mutation: swap the scorer's arguments ->
  the 0.5 case goes red; restore. **Step 5: Commit**
  (`feat(dojo): measure predicted parties against the CUAD party spans`).

The old schema's CUAD category-presence measure (`field_scoring/category_presence.py`) stays as it
is; runs on the new schemas score their `has_*` fields as ordinary label fields.

### Dependencies and order

Tasks run in number order; each consumes only what earlier tasks or `main` provide. G2 (#29) and G5
(#24) are on `main`, so every task builds on it and the report step applies from Task 1. Task 10
also needs the family layer's review fixes (branch `claude/project-thread-tujkjj`) on `main`. Task 2
needs only the Dojo; Task 3 needs Task 2's plug-ins (the scoring profile names them) and a full
profile build; Tasks 4 to 6 need Task 3's vocabularies and fields (the transform refuses a target
the profile lacks, and the quality gate refuses rows for unknown fields); Task 7 needs Task 6's
label set; Task 8 needs Tasks 5 to 7. Task 9 needs Task 2's ordinal constants, Task 3's fields and
Task 7's report (the evidence rules read a contract's scale). Task 10 needs Tasks 7 and 9: G2
refuses an add without a contract, and the `has_*` evidence comes from the `transformed` set. Task
10, and any calibration run on the `transformed` set, also need condition C's signed audit round to
pass (which needs the gold gate plan's G6 on `main`) and the owner's answer on #69's pooled held-out
counts (condition A). Task 11 reads only the Hub snapshot and needs nothing from the other tasks.
