# Plan: merger and contract schemas built from MAUD and CUAD

**Decision records:** [ADR-0010](../adr/0010-core-schema-per-class-and-derived-schema-per-subclass.md) (this plan's family layer extends it for contract and merger), [ADR-0011](../adr/0011-label-tiers-gold-ground-truth-silver.md), [ADR-0017](../adr/0017-transformed-labels-from-expert-label-sets.md) (the transform layer, written with Task 1).

> **Amended 2026-12-05.** [ADR-0026](../adr/0026-label-tier-is-a-key-of-each-result.md) makes the label tier a key of each result: `MetricTable.check` files a silver measure under its metric's silver slice, and `MetricTable.check_for_view` is what raises `SilverInHeadlineError` for a headline, a default view or the archive gate. Task 1's headline test calls `check_for_view`. See `docs/plans/README.md` for what is current.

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
  dated file beside the old ones (`field-evidence-<date>` for `current`, and from Task 7
  `field-evidence-<set>-<date>` for any other set); (2) points the three readers at the new date:
  `test_evidence.py` `REPORT_DATE`, `test_evidence_rules.py` `REPORT_JSON` and `test_contracts.py`
  `REPORT_JSON`; (3) sets `derive_schemas.py`'s `--report` default to the new file (G2's
  `test_committed_lineages_are_current` runs `main(["--check"])` with that default); (4) runs
  `derive_schemas.py --date <today>` (it writes only the lineages whose derivation moved, each
  logged) and checks `derive_schemas.py --check` exits 0; (5) runs
  `derive_schemas.py --calibrate --date <today>` (its report records the evidence report's hash) and
  checks that `test_the_committed_policy_matches_the_committed_calibration` passes; if the chosen
  values moved, stop and tell the owner (a person copies them). Tasks 0, 1, 3, 6, 7 and 9 carry this
  step, on pooled counts that leave held-out out (Task 0, which lands first).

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
  holds it equal to the profile's `tiers:`. The labels interface keeps a third copy of the status
  words, `LABEL_STATUSES` in `labels_interface/__init__.py`, and `expected_values` refuses any other
  status. Task 1 therefore changes all three (the profile, `STATUS_TIER` and `LABEL_STATUSES`) and
  adds two Dojo tests: `test_transformed_heuristic_never_reaches_a_headline` in `test_measure.py` (a
  measure over a `transformed_heuristic` cell raises `SilverInHeadlineError` from
  `MetricTable.check_for_view` as a headline, ADR-0026) and
  `test_transformed_exact_reports_as_ground_truth` in `test_extraction_scoring.py` (a document with a
  `transformed_exact` label goes through `expected_values` on the regenerated committed profile and
  `score_extraction`, and the field lands in `overall_by_tier["ground_truth"]`).
- **Effective schemas (G3).** Scoring reads each document's effective extraction schema (its
  subclass lineage, else the class core with a `schema_warnings` entry); a placeholder lineage is
  refused (`PlaceholderSchemaError`). The merger and contract lineages on `main` are placeholders
  until Task 10, so the scoring alignment of condition C runs twice: on synthetic lineages in Task 8,
  and on the real lineages in Task 10.
- **Review cause families (#60, `44336b3`) and stage contracts (#65, `90651bc`).** No change: this
  plan adds no review cause and no pipeline stage. If a task adds a review cause, it adds it to the
  `review_causes` dictionary with its family, because the `legacy` stage contract scores 0 for any
  cause outside that dictionary.
- **Threshold registry, fit and judge band (PRs #61, #67 and #68, on `main` since 2026-12-05).** #61 adds
  `config/thresholds.yaml`, the one registry for every decision number, with the gold gate's
  `gold_gate.*` policy entries; condition C's audit bar is read from there (on `main` since #61).
  The owner's rulings on #68 (judge band fitted per class and per subclass, a 10% miss-rate bar per
  subclass, a small subclass pooled within its own class when `policy.judge_band_class_pool` is 1,
  never with another class, a subclass with no signal goes to human review while keeping that queue
  small) apply to the merger and contract subclasses Task 10 creates. Task 10 lists each new
  subclass with its labelled count per split set and says whether it is fitted on its own rows or
  pooled within its class. If #61, #67 and #68 have not merged when Task 10 starts, it records the
  list and the registry entries follow in the threshold plan's next task.
- **The held-out replication test.** On `main` since #29 (`heldout_set: heldout` in
  `derivation-rules.yaml`); the owner's 2026-12-04 ruling makes it the one sanctioned held-out use,
  and #69 writes that into `.claude/rules/label-work.md`. #69 first recorded the pooled held-out
  evidence counts (which Tasks 7 and 10 read through the evidence report) as an open owner
  question; it now records the answer. The owner answered it on 2026-12-04, in line with Q9 of the
  design integration notes (2026-12-03): held-out and `heldout-retired` documents leave the pooled
  counts. `evidence.py` counted every set into the pooled numbers when this plan was written
  (`208f8b1`), so Task 0 changed that first, in its own pull request (#78, `463aea1`);
  every later task's report step then reads pooled counts over `pool`, `calibration` and `dev`
  only, and held-out stays in its own per-set columns, deciding nothing apart from the
  replication test.
- **Specialist prompts and draft field contracts (#32; ADR-0018 and ADR-0019 accepted 2026-12-05).** #32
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
  fresh clone at the pull request's head, with a new virtual environment: it deletes
  `labels/<snapshot>/`, rebuilds it with the command, runs `git add -A labels/<snapshot>` and
  compares `git write-tree --prefix=labels/<snapshot>/` (the tree id of the index, which now holds
  the rebuild) with `git rev-parse HEAD:labels/<snapshot>` (the committed tree id), and the sha256
  of the rebuilt `manifest.json` with the committed one; `git status --short` must print nothing.
  The pull request quotes both pairs, with the Python version and the installed versions of
  `pydantic`, `pyyaml` and `typer` (the workspace has no dependency lock).
- **Nothing outside the files.** The transform reads no clock, environment variable, network or
  model. Task 6 adds `test_transform_runs_isolated`: it builds a synthetic Hub snapshot with
  `labels_testkit` in `tmp_path`, then runs `build_transformed` on it in a subprocess whose
  bootstrap, after the imports and before the call, replaces `os.environ` with a mapping whose every
  read (`[]`, `get` with or without a default, `in`, iteration) raises, and makes
  `socket.socket`, `socket.create_connection`, `socket.getaddrinfo`, `time.time` and
  `time.time_ns` raise; the subprocess's bytes must equal an in-process build of the same fixture
  (the committed snapshot's bytes are the drift test's job). Two positive controls run the same
  bootstrap around `os.environ.get("X", "d")` and around a socket connect, and each must fail.
- **Every outcome is accounted for, independently.** The ledger (Task 8) reconciles the outcome
  counts against a count made without the transform's code, from the raw Hub rows and the rule
  files' `absent_on` lists. Per class, field and split set: for a field whose rule is `map`,
  `presence`, a parser or `span_candidates`, expected = the Hub rows of the class in that set (each
  row gets exactly one outcome for the field, `unlabelled_source` included); for an
  `absence_by_answer` field, expected = the rows whose source answer is in its `absent_on` list plus
  the rows with no answer for its `source_key` (every other answer leaves the field unconsidered:
  All Stock, Mixed Cash/Stock, the mixed election answer and any other one for `exchange_ratio`;
  All Cash, the mixed answers and any other one for `per_share_cash_amount`); a row whose stored
  label JSON does not parse counts once for every field of its class (it is `unresolved_parse`
  for each, Task 5). The outcome counts must equal the expected counts per class, field and set;
  the pull request quotes both tables.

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
  per non-held-out split set (`pool`, `calibration`, `dev`) with sample sizes and Wilson intervals.
  No agreement, disagreement or contradiction is computed on `heldout` or `heldout-retired` cells:
  they appear only as outcome counts (held-out in its own row, `heldout-retired` in its own bucket),
  and the gate-candidate id lists and the rank evaluation's `known` cells and recommendation leave
  them out. `test_ledger_lists_no_heldout_ids` (no held-out or retired id, and no agreement or
  disagreement figure, for either bucket) and `test_rank_evaluation_ignores_heldout_cells` pin this.
- **A signed audit round before anything decides on the labels.** After Task 8 and Task 8a, a
  gate round on the gold gate plan's G6 tooling (`packages/dojo/scripts/gate_round.py`; G6 reads its
  policy from `config/thresholds.yaml`, so the round waits on G6 and on PR #61) audits the
  `transformed` snapshot on the `dev` split only. The packet script refuses a `heldout` or
  `heldout-retired` document, with its test.
  - *What the packet holds.* G6 builds cells from label-set rows (`build_cells(label_set, split)`),
    so a packet holds written rows only: the rule census's triples (each with the ids of its `dev`
    cells), the parsed `transformed_exact` cells drawn below and every `transformed_heuristic` cell
    on `dev`. An `unresolved_*` or `unlabelled_source` outcome writes
    no row and is not in the packet; the ledger (Task 8) lists their `dev` ids and counts as
    candidates for a later gold gate round on those fields, which needs its own go-ahead.
  - *Two kinds of exact cell, two kinds of review* (the owner chose it on 2026-12-04, after
    asking for a more efficient option than sampling every exact cell). An exact cell from a `map`, `presence` or
    `absence_by_answer` rule is a pure function of one source answer, so a cell-level sample only
    re-checks the same mapping many times. These cells are reviewed as a **rule census**: the
    packet lists every distinct (field, source answer, written value) triple the rule files
    produce on `dev`, with its cell count, and the reviewer confirms or corrects each triple.
    That covers 100% of those cells with no sampling error, and a correction is a rule change
    (a new transform file, so a new snapshot). An exact cell from a parser (`parse_date`,
    `parse_jurisdiction`, `single_span_name`, the ratio and money parsers) depends on the
    document's text, so it is **sampled**: per class, all of the class's `dev` parsed exact cells
    when there are no more than `gold_gate.audit_min_per_class` (59), a census again; otherwise a
    draw of 59, stratified per field, extended only on an error (to 93 cells after one error and to
    124 after two, the smallest sizes that can still pass). `transform_audit.min_audited_per_field`
    (5) applies to parsed fields. These are `policy` entries in `config/thresholds.yaml`; none is in
    code or in `rank-evaluation.yaml`.
  - *The pass rule, per class.* A class passes when every triple of its rule census is confirmed,
    and when the one-sided Clopper-Pearson upper 95% bound of the error rate over its sampled
    parsed cells is at most `gold_gate.gate_wrong_accept_upper_95` (0.05), G6's own bound and bar;
    a census of every parsed cell passes with no error. With no error the bound is 0.0495 at 59
    cells (0.0503 at 58; 0.095 at 30). Alternatives weighed: the Jeffreys bound needs about 38 clean
    cells instead of 59, but it would judge this audit by a different rule than every gold gate
    round; a per-field Wilson bar needs 73 clean cells per field, which no merger field has on `dev`
    (59 merger and 247 contract documents in `splits/runbook-v2/assignments.jsonl`); sampling the
    mapped cells re-checks a mapping the census reviews once.
  - *Coverage, not a second bar.* Per field the round records `audited` and `errors` and the bound
    for information. A parsed field with fewer audited cells than its floor (possible only when it
    has fewer `dev` parsed exact cells than that) is recorded `not_audited` for its class, and no deciding
    reader reads that class's cells of it until the owner decides on it.
  - *Errors are findings.* Each corrected triple, and each parsed cell the reviewer marks wrong
    (it counts in the bound), goes to the owner as a finding naming its field, rule and
    `transform_hash`; no other stop rule
    applies. A class that fails is read by no deciding reader; the owner decides whether the rule
    changes (a new transform file, so a new snapshot id, snapshot and round) or the field drops.
  - *Tiers.* A confirmed exact cell keeps tier ground truth (the round writes no row for it); a
    corrected one becomes gold through the round's signed gate row (design section 7, ADR-0011),
    like any cell a signed round corrects. Heuristic cells are reviewed as their own stratum and
    never count in the bound; a confirmed one stays silver, and `transformed:heuristic` moves up the
    precedence only by the owner's decision after Task 8's rank evaluation.
  - *Who computes the verdict.* Task 8a extends G6's `gold_gate/outcome.py` and round file with the
    per-class verdict (bound, audited cells, errors, `pass` or `fail`) and the per-field record,
    with its tests.
  - *Signing.* The packet with values goes to the project's shared files, never into git; the
    repository keeps ids, counts and hashes. A person reviews and signs (`gate_round.py sign
    --initials`); an agent never signs, fills in initials or marks its own output reviewed.
  - *What waits for it.* Until a signed round passes for a class, no deciding reader reads that
    class's transformed rows: Task 10's selection, `derive_schemas.py` (its lineages, `--check` and
    `--calibrate`), the threshold fit and any headline. The guard is Task 6's
    `labelset.require_audited`: a deciding reader given a set that holds a `transformed` snapshot
    refuses it unless the set's `audit_round` names a round folder under
    `config/clients/mailroom-dataset/gate-rounds/<round_id>/` that is signed, names that snapshot
    and records a passing class; it then keeps only the passing classes' rows, less the fields
    recorded `not_audited`. Until then the report step of Tasks 7 and 9 writes the
    `transformed`-set report beside the `current`-set one, and `derive_schemas.py`'s `--report`
    default, its lineages and `--calibrate` stay on the `current`-set report; Task 10 moves them
    after the round passes.
  - *Scope of the gate.* The owner decided on 2026-12-04 that the audit gates selection (Task 10
    and `derive_schemas.py`) as well as fits and headlines.
- **Review of the build.** Each task's pull request gets the one fresh Opus pre-PR review the PR
  flow requires. Tasks 5, 6, 8 and 8a (the transform, the snapshot, the evaluation and the audit
  verdict) get an adversarial Opus review instead, which re-runs the rebuild and the evaluation
  and tries to break the reproducibility and alignment claims above. Every task merges only with the owner's
  go-ahead, and its shipped evidence goes on tracker #21 and the evidence map #45.

### Owner answers (2026-12-04)

1. Held-out leaves the pooled evidence counts: Task 0, before Task 1.
2. The four merger candidate fields are kept (transformed, with contracts in Task 9, not in v1
   until the selection and a sign-off). No consideration field is in the merger core:
   `per_share_cash_amount` reaches only the cash-paying subclasses and `exchange_ratio` only the
   stock-paying ones (Task 10).
3. The audit round gates selection as well as fits and headlines.
4. G6's Clopper-Pearson bar stays the pass test; the rule census for mapped cells and the extended
   sample for parsed cells (condition C) are the more efficient option, chosen by the owner on
   2026-12-04.
5. `transform_audit.min_audited_per_field` is 5.
6. This build writes Task 8a, after G6 merges.
7. The ordinal credits stay `[1.0, 0.667, 0.333, 0.0]`: exact thirds differ by at most 0.0003 and
   a day-distance credit is not possible on bucketed keys.

## Deviations from the design (recorded)

- **The audit round (approval condition C).** Design section 7 samples transformed cells at the
  class's rate inside the ordinary gold gate rounds; confirmed exact cells stay ground truth and
  corrected ones become gold. This plan keeps the per-class rate, bound and bar of G6 and the
  tiers, and adds: a dedicated `dev`-only round over the transformed snapshot before anything
  decides on it, a rule census of the mapped exact cells in place of sampling them, a per-field
  floor of audited parsed cells, every heuristic cell in the packet (not counted in the bound), and
  a guard that keeps selection, calibration, fits and headlines off a
  class's transformed rows until its round passes. The owner's approval conditions of 2026-12-04
  ask for it.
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
- The build is thirteen pull requests, not the design's five steps: Task 0 takes held-out out of the
  pooled evidence counts (owner, 2026-12-04), the design's step 1 is split into
  Tasks 1 and 4 to 8, its step 2 into Tasks 2 and 3, Task 8a extends G6 for condition C's audit
  round, and the field contracts (Task 9) come before the selection (Task 10), which refuses an add
  without a contract.

## Not in this plan

- The master-design amendment: owner sign-off first, then the mirror into `docs/specs/`.
- Building the gate round tooling (the gold gate plan's G6); this plan uses it for condition C's
  audit round, and Task 8a only extends its outcome and round file.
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
outside its field's vocabulary fails the ledger, no held-out id or agreement figure reaches a
decision list, and no deciding reader reads a class's transformed rows before a signed `dev` audit
round passes for that class under G6's bound (condition C, Tasks 6, 8 and 8a).

---

### Task 0: Leave held-out out of the pooled evidence counts

The owner's answer of 2026-12-04, in line with Q9 of the design integration notes (2026-12-03):
the evidence rules count only `pool`, `calibration` and `dev`. (Done in #78, `463aea1`; the steps
below are kept as the plan was written.) When this plan was written, `_Tally.add` in
`packages/labels/src/mailroom_labels/evidence.py` adds every set, held-out and `heldout-retired`
included, into the pooled `labelled`, `valued` and value counts that `evidence_rules.py`,
`schema_families.py` and `derive_schemas.py` read. Before Task 1, check the open PRs: if #69 or
another thread owns this change, build on it instead.

**Files:**
- Modify: `packages/labels/src/mailroom_labels/evidence.py` (a document in a set named by the new
  `pooled_exclude_sets` key adds to its per-set and per-tier columns only, never to the pooled
  numbers), `config/clients/mailroom-dataset/extraction-schema/evidence-rules.yaml`
  (`pooled_exclude_sets: [heldout, heldout-retired]`, version bump), `labels/README.md` and the
  report header (the excluded sets are listed)
- Test: `packages/labels/tests/test_evidence.py`
  (`test_heldout_documents_never_enter_the_pooled_counts`: a synthetic set whose only valued
  documents are held-out reports pooled `valued` 0 and its held-out column 1;
  `test_the_replication_test_still_reads_heldout`: `schema_families` still sees the held-out
  set's per-set counts)
- The report step; quote every lineage and calibrated value that moves, with the reason.

- [ ] **Step 1:** Write the two tests -> FAIL on `main`.
- [ ] **Step 2:** Implement; the report step; the labels suite -> PASS. Mutation: drop the
  `pooled_exclude_sets` check -> the first test red; restore.
- [ ] **Step 3: Commit** (`fix(labels): keep held-out out of the pooled evidence counts`).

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
  `labels_interface/__init__.py` (`LABEL_STATUSES` and the `status` docstring),
  `packages/dojo/README.md` (layer kinds)
- Modify: `packages/labels/tests/labels_testkit.py` (`transformed_row(...)`)
- Create: `docs/adr/0017-transformed-labels-from-expert-label-sets.md`; modify `docs/adr/README.md`
- The report step (global constraints): the regenerated profile changes the report's header.
- Test: `test_profile.py`, `test_layers.py`, `test_labelset.py`, `test_status_copies.py` (labels);
  `packages/dictionaries/tests/test_shipped.py` (`test_label_status_words_are_exact` gains both
  words); `packages/dojo/tests/test_measure.py`, `test_extraction_scoring.py`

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
  `test_transformed_heuristic_never_reaches_a_headline`. In `test_extraction_scoring.py`:
  `test_transformed_exact_reports_as_ground_truth`, driven through `expected_values` on the
  regenerated committed profile (approval condition A). The existing copy tests go red once
  `models.py` changes alone.
- [ ] **Step 2: Run** the labels and Dojo suites -> the new tests FAIL.
- [ ] **Step 3: Change `models.py`, then every copy** (dictionary ranks, glossary order and its
  render, lock, the two Dojo constants, docstring, README), the reader and `SINGLE_SNAPSHOT_KINDS`, then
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
  `MATCHING_RIGHT_PERIOD_EXACT_TERMS = ("continuous", "no_matching_right")` (written `none` until
  the owner ruling of 2026-12-08 renamed it: `none` is a null word, so its label would be skipped
  as empty);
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
  key -> 0.0; `no_matching_right` likewise; an unknown term -> 0.0, even against itself. Registry: a profile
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
  `no_matching_right`), `no_shop_standard.yaml`, `fiduciary_out_standard.yaml`, and the candidates'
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
  `_run_import`, and `trace`), `config/clients/mailroom-dataset/label-sets.yaml` (schema
  `mailroom-labels/label-sets/v2`; a `transformed` set: the `current` members plus the new
  snapshot, with no `audit_round` yet), `labels/README.md`, `packages/labels/README.md` (both
  commands, the guard)
- Modify (condition C's guard): `packages/labels/src/mailroom_labels/labelset.py`
  (`LABEL_SETS_SCHEMA` becomes `mailroom-labels/label-sets/v2`; `load_label_set_names`, which today
  allows only `description` and `snapshots` in a set, also accepts an optional `audit_round`;
  `require_audited`, below), `packages/labels/scripts/field_evidence_report.py` (calls it; a
  `transformed` set without a passed round is counted only with `--unaudited`, and the report's
  header records `audit` as the round id or `none`), `packages/labels/scripts/derive_schemas.py`
  (refuses a `--report` whose header records a counted `transformed` snapshot with `audit: none`,
  for the lineages, `--check` and `--calibrate`); the report step (the report's header gains
  `audit`)
- Create (by the command, never by hand): `labels/transformed-hub-ccd040f6-t<8 hex>/`
- Test: `packages/labels/tests/test_import_transformed.py` (with `test_transform_runs_isolated`,
  condition B), `test_labelset.py` (the guard's tests, condition C), `test_evidence.py` and
  `test_extraction_schema.py` (the two readers refuse an unaudited set), `test_cli.py`,
  `test_real_snapshots.py` (with `test_committed_transformed_snapshot_is_current`, condition B)
  (`SNAPSHOTS` gains the snapshot), `test_label_sets.py` (`test_the_committed_sets` gains the set
  and reads v2)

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
- `require_audited(label_set: LabelSet, audit_round: str | None, rounds_root: Path) ->
  AuditedScope`: a set with no `transformed` snapshot passes unchanged. Otherwise it raises
  `UnauditedTransformedError` when `audit_round` is missing, or the folder
  `<rounds_root>/<audit_round>/` is missing, unsigned, names another snapshot id or records no
  passing class; else it returns the passing classes and, per class, the fields not recorded
  `not_audited`, and the caller drops every other transformed row. The keys it reads in the round
  file (`snapshot`, the signature, the per-class verdict and the per-field record) are the ones
  Task 8a writes; Task 6's tests build that file in `tmp_path`. Every deciding reader calls it:
  the two scripts above, and any Dojo reader that loads a label set for a fit or a headline (none
  on `main` today; whichever task first makes the threshold fit of PR #67, or a headline report,
  load a label set adds the call and its test).

- [ ] **Step 1: Write the failing tests:** `test_rebuild_is_byte_identical` (two `tmp_path` builds,
  compare trees); `test_id_changes_with_each_input` (the MAUD file, the CUAD file, the gazetteer and
  `TRANSFORM_VERSION`, one at a time, the last through `monkeypatch`);
  `test_id_is_the_documented_hash` (pins the four-line join rule);
  `test_profile_change_keeps_the_bytes` (a profile copy with an unrelated field added builds
  identical bytes); `test_check_mode_detects_drift`; `test_trace_prints_no_text`; in
  `test_real_snapshots.py`, the committed snapshot verifies against its manifest and every trace
  resolves to a Hub row, its `content_sha256` and its span hashes. Condition tests, each with its
  mutation in Step 4: `test_transform_runs_isolated` with its two positive controls (condition B);
  `test_committed_transformed_snapshot_is_current` (condition B); in `test_labelset.py`, refusals
  of a `transformed` set with no `audit_round`, with a round folder that is missing, unsigned,
  names another snapshot or records only failing classes, and acceptance of a signed round that
  passes one class (only that class's rows are kept, less a field recorded `not_audited`), plus
  `test_a_set_with_an_unknown_key_is_still_refused` (v2 adds only `audit_round`);
  `test_an_unaudited_transformed_report_needs_the_flag` (`test_evidence.py`) and
  `test_derive_schemas_refuses_an_unaudited_transformed_report` (`test_extraction_schema.py`).
- [ ] **Step 2: Run** -> FAIL.
- [ ] **Step 3: Implement**, build the real snapshot with
  `.venv/bin/mailroom-labels import-transformed` and commit it with the label-set entry.
- [ ] **Step 4: Run** the labels suite -> PASS; `import-transformed --check` exits 0. Mutations,
  each restored: leave `TRANSFORM_VERSION` out of the id hash -> `test_id_changes_with_each_input`
  red; let `build_transformed` read `os.environ.get("TZ", "")` -> `test_transform_runs_isolated` red;
  point the drift test at a `tmp_path` copy of the committed snapshot with one byte flipped -> red;
  skip the signature check in `require_audited` -> the unsigned-round refusal red.
- [ ] **Step 5: Commit** (`feat(labels): import the transformed MAUD and CUAD snapshot`).

### Task 7: Presence counting in the field evidence

**Files:**
- Modify: `config/clients/mailroom-dataset/extraction-schema/evidence-rules.yaml` (a top-level
  `valued_values: {clause_presence: [yes]}`; version bump),
  `packages/labels/src/mailroom_labels/evidence.py`, `evidence_rules.py`,
  `packages/labels/scripts/field_evidence_report.py` (a set other than `current` writes
  `field-evidence-<set>-<date>.{json,md}`, so two sets counted on one date never overwrite each
  other; `current` keeps `field-evidence-<date>`, so no committed file moves); the report step for
  both sets (`--label-set transformed --unaudited` for the second; the script already takes
  `--label-set`). `test_evidence.py`'s `committed_inputs_report` stays on `current`, which the
  readers keep reading until condition C's round passes.
- Test: `packages/labels/tests/test_evidence.py` (with
  `test_the_committed_transformed_report_matches_a_fresh_build`, a separate rebuild of the
  `transformed`-set report, and `test_a_non_current_set_report_names_its_set`),
  `test_evidence_rules.py`

**Interfaces:**
- A field whose vocabulary has `valued_values` counts `valued` only for those values; a `no` is
  still labelled and counts in the dominant share. A vocabulary the profile lacks, or a listed value
  outside it, is a `ConfigError` when the evidence is computed. Family numbers are not computed
  here: G2's `family_numbers` reads the report's `by_subclass` rows.
- `by_subclass` rows already carry `labelled_by_set` (on `main` since #29, `5b481c0`: `evidence.py`
  writes it and `test_subclass_names.py`'s
  `test_a_subclass_row_counts_its_labelled_documents_per_set` pins it); this task adds nothing
  there. With presence counting, `labelled_by_set` counts a `no` as labelled and an unannotated
  contract as not.

- [ ] **Step 1: Write the failing tests:** `test_presence_field_counts_yes_only` (10 yes, 30 no ->
  valued 10, labelled 40, dominant share 0.75); `test_valued_values_unknown_vocabulary_refused`;
  `test_unannotated_contracts_are_not_labelled` (a subclass row with 10 annotated contracts, 8
  `yes`, and 10 unannotated ones -> documents 20, labelled 10, valued 8, and the row's
  `labelled_by_set` counts the 10); `test_a_non_current_set_report_names_its_set` (a run with
  `--label-set transformed` in `tmp_path` writes `field-evidence-transformed-<date>.json` and
  leaves a `field-evidence-<date>.json` already there untouched);
  `test_the_committed_transformed_report_matches_a_fresh_build`.
- [ ] **Step 2: Run** -> FAIL.
- [ ] **Step 3: Implement**; the report step: a new `current`-set report, which the readers read,
  and the first `transformed`-set report beside it, which no reader reads until the round passes.
- [ ] **Step 4: Run** the labels suite -> PASS. Mutations, each restored: drop the `valued_values`
  read -> `test_presence_field_counts_yes_only` red; drop the set from the file name ->
  `test_a_non_current_set_report_names_its_set` red.
- [ ] **Step 5: Commit** (`feat(labels): count presence fields by yes`).

### Task 8: The transform ledger, the evidence report and the rank evaluation

**Files:**
- Create: `config/clients/mailroom-dataset/label-transforms/rank-evaluation.yaml` (`min_known: 30`,
  `interval: wilson_95`; not part of the snapshot id); register `min_known` in
  `config/thresholds.yaml` with `source` and `key`, as the registry does for a number another
  config file holds (on `main` since #61)
- Create: `packages/labels/src/mailroom_labels/transforms/ledger.py`, `evaluate.py`;
  `packages/labels/scripts/transform_ledger.py`, `maud_cuad_evidence.py`
- Create (by the scripts): `docs/reports/labels/transform-ledger-<date>.{json,md}`,
  `docs/reports/labels/maud-cuad-evidence-<date>.{json,md}`
- Test: `packages/labels/tests/test_transform_ledger.py` (with `test_ledger_refuses_a_misaligned_row`,
  `test_reconciliation_matches_an_independent_count`, `test_reconciliation_flags_a_missing_outcome`
  and `test_ledger_lists_no_heldout_ids`, conditions B and C),
  `test_rank_evaluation.py` (with `test_rank_evaluation_ignores_heldout_cells`);
  `packages/dojo/tests/test_transformed_label_scoring.py` (the scoring
  alignment test, condition C)

**Interfaces:**
- `build_ledger(outcomes: Sequence[Outcome], documents: Mapping[str, DocumentLabels], hub:
  LabelSnapshot, specs: Sequence[TransformSpec], splits: SplitAssignments, profile: ClientProfile)
  -> dict` (`splits` from `mailroom_labels.splits.load_splits` on
  `config/clients/mailroom-dataset/splits/runbook-v2/`; its `set_of` and `is_retired` place every
  document in a set or in the `heldout-retired` bucket): outcome counts per class, field and set,
  with the independent count of condition B beside them; the schema section of condition C; the
  heuristic and unresolved cells of `pool`, `calibration` and `dev` (document ids and counts, as
  gate candidates); every non-held-out cell where a transform value (either grade) differs from a
  silver layer's value; where the 32 interim `parties` corrections differ from the transform; the
  consideration contradictions. Held-out and retired documents enter the outcome counts only.
  Counts and ids only. `transform_ledger.py` exits 1 on a schema failure or a reconciliation
  mismatch.
- `evaluate_heuristic_rank(outcomes, hub, specs, gazetteer, documents, settings, splits) -> dict`
  (a `LabelSnapshot`, Task 4's specs and `Gazetteer`, a `Mapping[str, DocumentLabels]`, a
  `RankEvaluationSettings` and the `SplitAssignments`; a `heldout` or retired document's cells are
  skipped before anything is counted). It re-reads span texts from the Hub snapshot (outcomes carry hashes
  only). The silver value of a cell is its highest-ranked silver `LayerFact` (from `DocumentLabels`)
  other than a transformed one. Per field, `known` counts the exact cells that have a silver value;
  `heuristic_agree` and `silver_agree` are both over those `known` cells (one denominator), with 95%
  Wilson intervals; an exact cell with no silver value enters neither. On heuristic-only cells:
  agree and differ counts and the differing ids. `recommendation`: `move_up` only when every field
  with at least `min_known` known cells has heuristic agreement at least the silver agreement, and
  the pooled agreement over those fields is higher for the heuristic; else `stay` with a `reason`.
  `RankEvaluationSettings` is read from `rank-evaluation.yaml`.

- [ ] **Step 1: Write the failing tests** (synthetic outcomes, marker span texts, a synthetic
  `SplitAssignments` with documents in every set and one retired): the counts add up to the
  considered cells; a silver value equal to the transform value is not listed; an interim
  correction differing from the transform is listed; the markdown holds no marker; two runs give
  identical bytes. Condition tests: `test_ledger_refuses_a_misaligned_row` (one row each with a
  field outside the profile, a value outside its vocabulary or type, and an unknown presence word
  -> exit 1; a clean set -> exit 0); `test_reconciliation_matches_an_independent_count` (All Cash,
  All Stock, Mixed Cash/Stock, the election answer, an unanswered deal point and an unparsable
  row: the expected counts of condition B's formula equal the outcome counts);
  `test_reconciliation_flags_a_missing_outcome` (one outcome dropped -> exit 1, naming its class,
  field and set); `test_ledger_lists_no_heldout_ids`; `test_rank_evaluation_ignores_heldout_cells`
  (a held-out heuristic cell that disagrees changes no count); in
  `packages/dojo/tests/test_transformed_label_scoring.py`, condition C's scoring alignment.
  Evaluation: `test_wilson_interval` (8 of 10 -> 0.490 to 0.943, three decimals);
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
- [ ] **Step 4: Run** -> PASS. Mutations, each restored: compare pooled agreement only ->
  `test_stay_when_any_field_worse` red; skip the vocabulary check ->
  `test_ledger_refuses_a_misaligned_row` red; count every consideration answer as considered in the
  independent count -> `test_reconciliation_matches_an_independent_count` red; drop the
  `is_retired` check -> `test_ledger_lists_no_heldout_ids` red; condition C's two scoring
  mutations. Run both scripts on the committed snapshots and
  check the design's numbers (509 and 91 contracts; 347, 11 and 111 agreement dates; 139, 89 and 99
  deal-point cells; every family add's share and lift). Where a number differs, the report wins:
  record it in the PR body, and if a family add or core field no longer passes, stop and tell the
  owner. Put the rank evaluation to the owner with the PR; a move is its own small change (the rank
  list, Task 1's precedence test, an ADR-0017 entry).
- [ ] **Step 5: Commit**
  (`feat(labels): report the transform ledger and the MAUD and CUAD evidence`).

### Task 8a: The transform audit outcome (Dojo, after G6 and PR #61)

Condition C's verdict, computed and recorded by G6's own tooling. This task starts only once the
gold gate plan's G6 and PR #61 are on `main`; if G6's round file or `class_outcome` differ from
what the gold gate plan names today, this task follows `main` and Task 6's reader moves with it.

**Files:**
- Modify: `packages/dojo/src/mailroom_dojo/gold_gate/outcome.py` (`transform_audit_outcome`),
  `round.py` (writes it into the round file), `packages/dojo/scripts/gate_round.py` (`outcome
  --transform-audit`), `config/thresholds.yaml` (the `policy` entry
  `transform_audit.min_audited_per_field`, 5, `provisional: true`, with its reason)
- Test: `packages/dojo/tests/test_gold_gate_transform_audit.py`; Task 6's guard tests in
  `packages/labels/tests/test_labelset.py` re-run on a round file this task writes

**Interfaces:**
- `transform_audit_outcome(audited: Sequence[AuditedCell], triples: Sequence[ReviewedTriple],
  registry: Registry) -> TransformAuditOutcome` (the registry from
  `mailroom_common.thresholds.load_registry`): per class, the rule census (every reviewed
  (field, source answer, written value) triple, with its cell count and verdict; a corrected triple
  fails the class), and over the audited parsed exact cells pooled across fields, the one-sided
  Clopper-Pearson upper 95% bound of the error rate, the cell and error counts, and whether they
  are a census of every `dev` parsed cell; `pass` when every triple is confirmed and the bound is
  at most `gold_gate.gate_wrong_accept_upper_95` (a clean census passes); per field, `audited`, `errors`,
  the bound for information, and `not_audited` below `transform_audit.min_audited_per_field`;
  the list of wrong exact cells as findings (document id, field, rule, `transform_hash`).
  Heuristic cells are recorded with their review result and never enter the bound. The round file
  gains `snapshot` and this outcome; the signature covers both.

- [ ] **Step 1: Write the failing tests:** `test_59_clean_cells_pass` (bound 0.0495) and
  `test_58_clean_cells_fail` (bound 0.0503); `test_one_error_needs_93_cells` (92 fail, 93 pass);
  `test_a_corrected_triple_fails_the_class`; `test_a_clean_census_of_parsed_cells_passes` (30
  parsed cells, all of the class's `dev` parsed cells, no error -> pass);
  `test_a_field_below_its_floor_is_not_audited`; `test_heuristic_cells_never_enter_the_bound`;
  `test_a_wrong_exact_cell_is_a_finding`; `test_the_bar_is_read_from_the_registry` (a `tmp_path`
  registry with a 0.10 bar turns the 30-cell fail into a pass); `test_an_unsigned_round_passes_no_class`
  (Task 6's guard refuses it); `test_a_heldout_cell_is_refused` (the packet script, `heldout` and
  `heldout-retired`).
- [ ] **Step 2: Run** -> FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the Dojo and labels suites -> PASS. Mutations, each restored: use the 95%
  Wilson bound or the point estimate -> `test_59_clean_cells_pass` or `test_58_clean_cells_fail`
  red; count heuristic cells in the bound -> `test_heuristic_cells_never_enter_the_bound` red;
  ignore a triple's verdict -> `test_a_corrected_triple_fails_the_class` red.
- [ ] **Step 5: Commit** (`feat(dojo): record the transform audit outcome in a gate round`).

### Task 9: Field contracts for the new fields

**Files:** `config/clients/mailroom-dataset/extraction-schema/contracts.yaml` (G5's format, on
`main` since #24, read by `mailroom_labels.contracts.load_contracts`): a contract for every field
the transform rule files write that has none on `main`, since the ledger's contract check below
refuses a written row without one. That is the three deal terms, `exchange_ratio` (a plain
decimal; a range or collar is left empty), the four merger candidates (`superior_offer_threshold`,
`antitrust_efforts_standard`, `knowledge_standard`, `ordinary_course_efforts`; a contract does not
put a field in a schema, Task 10's selection and the owner do), `contract.governing_law`, and the
21 `has_*` fields (`per_share_cash_amount` and the other fields with a contract on `main` keep
theirs). `test_every_transformed_field_has_a_contract` in `test_contracts.py` reads both rule
files by path and fails on any field without a contract.
`matching_right_period` carries a `scale` (the four business-day keys, lowest first), `exact_terms:
[continuous, no_matching_right]` and an ordinal `scoring` whose `credit_by_steps` is `[1.0, 0.667, 0.333, 0.0]`,
as urgency's does. G5's loader requires a scale to be the field's whole vocabulary, so this task
also modifies `packages/labels/src/mailroom_labels/contracts.py`: `_scale` reads an optional
`exact_terms` list, and the scale plus the exact terms, in that order, must equal the vocabulary
(without `exact_terms` the old rule holds unchanged); `Scale` gains `exact_terms: tuple[str, ...] =
()`; `Scale.credit` gives an expected exact term 1.0 against itself and 0.0 against anything else,
and an exact term predicted against a scale level 0.0. The report step.

Condition C's field-contract check also lands here, since the contracts exist only from this
task: modify `packages/labels/src/mailroom_labels/transforms/ledger.py` (the schema section gains a
contract check: every written row's field has a contract, and its value is one the contract allows,
a scale or exact term for `matching_right_period`, a plain decimal for `exchange_ratio`, `yes` or
`no` for a `has_*` field) and `packages/labels/tests/test_transform_ledger.py`
(`test_ledger_refuses_a_row_outside_its_field_contract`: a `tmp_path` contract set missing one
field's contract, and a row whose `exchange_ratio` is a range, each -> exit 1; the committed set
-> exit 0). Then re-run `transform_ledger.py` on the committed snapshots and quote its exit code.

- [ ] **Step 1:** Write each contract: what the field is, where the value comes from in a document
  (never the CUAD or MAUD wording as the question), what `no` or empty means, the normalisation. Add
  `test_matching_right_period_scale_is_the_vocabulary_order` to `test_contracts.py` (the contract's
  `scale` equals the first four keys of the profile vocabulary and `exact_terms` the last two);
  `test_scale_with_exact_terms_must_cover_the_vocabulary` (a `tmp_path` contract whose scale plus
  exact terms miss `no_matching_right` is refused; one without `exact_terms` that omits a key is still refused);
  `test_credit_on_an_exact_term` (`continuous` against itself 1.0, against `3_business_days` 0.0,
  and `3_business_days` against `continuous` 0.0, no `ValueError`); and, in
  `packages/dojo/tests/test_ordinal_scorer.py`, `test_ordinal_credits_equal_the_field_contract`
  (the Dojo's `MATCHING_RIGHT_PERIOD_CREDITS`, scale and exact terms equal the committed contract's,
  read through `mailroom_labels.contracts.load_contracts`; the Dojo already depends on labels).
- [ ] **Step 2:** Run `test_contracts.py`, `test_ordinal_scorer.py`, `test_transform_ledger.py`
  and the labels suite -> PASS; the report step; `transform_ledger.py` -> exit 0. Mutations: swap
  two scale keys in a `tmp_path` copy -> the scale-order test red; set the contract's second credit
  to 0.6667 in a `tmp_path` copy -> the tie test red; skip the contract check in the ledger ->
  `test_ledger_refuses_a_row_outside_its_field_contract` red; drop one candidate's contract in a
  `tmp_path` copy -> `test_every_transformed_field_has_a_contract` red; restore each.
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
`test_the_committed_policy_matches_the_committed_calibration`; `calibration.min_stability` 0.80
and the `unstable` blocker are on `main` too (`derivation-rules.yaml`, `extraction_schema.py`). The
family layer's review fixes (branch `claude/project-thread-tujkjj`, head `c02c6bf`, not on `main`;
this task starts after they reach it) add two rules: a family needs at least two members (the
selection parser refuses one), and a family add must reach the member share in at least
`family_min_members_reaching: 2` members. This task adds the merger and contract selection, the
files the scripts write from it, condition C's last alignment checks, the reader move to the
audited `transformed` set, and the tests that pin them. It starts only after condition C's round
has passed for both classes.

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
  its own subclass adds, which stay proposed until signed off. `exchange_ratio` is never a core or
  `cash_paying` field: it can enter only as a signed subclass add of `all_stock`,
  `mixed_cash_stock` or `mixed_cash_stock_election`, the subclasses whose consideration includes
  stock (owner, 2026-12-04: a consideration field is collected only from the mergers it applies
  to, and the subclass schemas carry those differences, not the core). `main`'s placeholder
  merger core (`core.v1`) still carries `per_share_cash_amount`; this task replaces it. `contract`: core `document_name`, `parties`, `agreement_date`, `governing_law`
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
- Modify (condition C, the move to the audited set): `config/clients/mailroom-dataset/label-sets.yaml`
  (the `transformed` set gains `audit_round: <round id>`); `packages/labels/scripts/derive_schemas.py`
  (`--report` default: the `transformed`-set report counted under the passed round); the three
  report readers (`test_evidence.py` `REPORT_DATE` and `committed_inputs_report`, which now counts
  the `transformed` set, `test_evidence_rules.py` `REPORT_JSON`, `test_contracts.py`
  `REPORT_JSON`); the report step on the audited set, without `--unaudited`
- Modify (condition C, alignment): `packages/labels/src/mailroom_labels/transforms/ledger.py` (the
  effective-schema listing: rows whose field the document's new effective schema does not request,
  counted per class, subclass and field, ids for non-held-out documents only)
- Test: `packages/labels/tests/test_extraction_schema.py` (replace
  `test_the_committed_merger_and_contract_selections_are_placeholders` with
  `test_the_committed_merger_and_contract_selections_are_derived`;
  `test_the_readers_read_the_audited_transformed_report`: the `--report` default is a
  `transformed`-set report whose header records the passed round's id);
  `test_transform_ledger.py` (`test_ledger_lists_rows_outside_the_effective_schema`);
  `packages/dojo/tests/test_transformed_label_scoring.py`
  (`test_transformed_labels_score_on_the_committed_lineages`: condition C's scoring alignment, now
  on the committed merger and contract lineages, each document scored under its effective schema
  as G3's scoring reads it, with no `PlaceholderSchemaError`)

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
  `test_merger_core_carries_no_consideration_field` (the derived merger core has neither
  `per_share_cash_amount` nor `exchange_ratio`; `per_share_cash_amount` reaches only the
  `cash_paying` members, and `exchange_ratio`, once signed, only the three stock-paying
  subclasses);
  `test_a_ruled_field_that_misses_is_a_candidate` (a `tmp_path` selection ruling `exchange_ratio`
  into `cash_paying` derives without error and lists it with `blocked_by`); `test_schema_counts` (below).
- [ ] **Step 2: Run** -> FAIL (the selection is still the placeholder).
- [ ] **Step 3: Move the readers to the audited set** (the files above; `require_audited` accepts
  the set), **edit the selection**; run `derive_schemas.py --calibrate --date <today>`; if the
  chosen values moved, copy them into `derivation-rules.yaml` by hand and re-run `--calibrate`; run
  `derive_schemas.py --date <today>`, then `--check` -> exit 0. Re-run `transform_ledger.py` -> exit
  0, with the effective-schema listing; quote it. List each new merger and contract subclass in the
  pull request with its labelled count per split set from the audited report's `by_subclass`
  `labelled_by_set` (`heldout` as a count only, `heldout-retired` in its own bucket) and whether its
  judge band is fitted on its own rows or pooled within its class (condition A); the registry
  entries follow as condition A says.
- [ ] **Step 4: Run** the labels suite -> PASS. `test_schema_counts` pins, before any sign-off, 6
  distinct contract schemas (the core alone for the partnership members and
  non_compete_no_solicit, and five family schemas), 25 of 25 schema subclasses (26 of 26 profile subclasses) with no add of
  their own, and 2 distinct merger schemas (the core; the core plus `per_share_cash_amount`); once
  all six proposed adds are signed off, 12 distinct contract schemas and 19 of 25 (20 of 26) with no
  add. If the calibration moves these counts, the test pins the new ones and the admission log and
  the calibration report say why. Mutations, each restored: move `joint_venture` out of
  `partnership` in the selection -> the derived test goes red; let the ledger skip the
  effective-schema lookup -> `test_ledger_lists_rows_outside_the_effective_schema` red; switch
  `exchange_ratio` to an exact scorer -> `test_transformed_labels_score_on_the_committed_lineages`
  red.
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
label set; Task 8 needs Tasks 5 to 7. Task 8a needs Task 8, the gold gate plan's G6 and PR #61
(the registry G6 reads) on `main`; condition C's audit round runs after it. Task 9 needs Task 2's
ordinal constants, Task 3's fields and Task 7's report (the evidence rules read a contract's
scale), and Task 8's ledger. Task 10 needs Tasks 7, 8 and 9: G2 refuses an add without a contract,
and the `has_*` evidence comes from the `transformed` set. Task 10, and any calibration, fit or
headline on the `transformed` set, also need condition C's signed audit round to pass for the class
(after Task 8a) and the owner's answer on #69's pooled held-out counts (condition A; answered
2026-12-04, built in #78). Task 11 reads only the Hub snapshot and needs nothing from the other
tasks.
