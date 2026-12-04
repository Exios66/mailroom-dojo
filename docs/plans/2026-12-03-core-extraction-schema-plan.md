# Plan: core extraction schema and field admission

**Decision records:** [ADR-0009](../adr/0009-this-workspace-is-the-source-of-truth-for-schemas-and-scoring.md), [ADR-0010](../adr/0010-core-schema-per-class-and-derived-schema-per-subclass.md), [ADR-0011](../adr/0011-label-tiers-gold-ground-truth-silver.md).

> **Amended 2026-12-03.** `2026-12-03-gold-gate-and-subclass-schemas-design.md` changes steps 0.1, 3 and 4: schema files become per-class and per-subclass lineages, the `staged` rc.19 snapshot is imported, and admission reads gold and ground truth. Do not build steps 3 and 4 from this plan alone; the gold gate build plan (to follow) restates them. See `docs/plans/README.md` for what is current.

> **Update 2026-12-04.** Every integration call is now decided by the owner, and the integration's section 11 lists the later scoring requirements: subclass-only fields stay out of every class core (owner, 2026-12-04); F15 (Q9) is decided but not built, since `main`'s evidence counts still pool every split until the code change the MAUD and CUAD plan schedules (its Task 0; the plan is on `main` since #35, `2b94334`); and a key field is a field of the document's effective schema (core plus subclass) with valued gold or ground truth (Q4's "gold" read under ADR-0011; a reading, not an owner call).

Date: 2026-12-03. Design: `docs/plans/2026-12-03-core-extraction-schema-design.md` (approved by
the owner on 2026-12-03, every threshold in it provisional). Serves R2, R4, R6, R8 and R9 of
`docs/specs/2026-11-18-lean-rewrite-design.md`. Packages: `packages/labels/` (`mailroom_labels`)
and `packages/dojo/` (`mailroom_dojo`), later the engine. Committed data: a new label snapshot
under `labels/`, and new files under `config/clients/mailroom-dataset/`.

The owner's request (2026-12-03), in summary: build the workspace from a small core extraction
schema chosen from its own label evidence, and grow it one field at a time through a measured,
recorded admission gate. Every number the design names (30 and 10 valued, 15 and 8, 0.90, 0.80,
-0.02) is a placeholder until the threshold-method design sets it ("Next design", below).

**Integration (2026-12-03, proposed, for the owner; F15 and F16 decided by the owner on 2026-12-03 as proposed, Q9 and Q10):** `docs/plans/2026-12-03-design-integration.md` ties this plan to the engine
plan and the threshold method: the specialist asks for exactly the run's schema version, a
"key field" for the threshold method's `missed_key_field` cost is a field of that version with
valued gold, and the first baseline run serves both the fit and the admissions (its section 6).
Its section 10 adds review findings for this plan: F15 (held-out labels in the evidence counts,
Q9), F16 (the core's admission bar, Q10), F17 (the admission log's tip and evictions, step 3) and
F18 (the coverage byte-identity check in step 0.1).

## Goal

A versioned core schema per class whose every field is backed by enough non-empty, varied truth
on the workspace's own snapshots, with a written contract per field; and a gate, built and tested
before the engine exists, that admits any further field only on a paired measurement of all its
effects, recorded in an append-only log.

## Who owns what

| Part | Project | Waits for |
|:--|:--|:--|
| 0.1 Newer near-gold labels, and the profile field they need | labels | nothing |
| 0.2 Split assignments | labels | nothing (in parallel with 0.1) |
| 0.3 Merger `agreement_date` in the scoring profile | Dojo | nothing (lands before or with 0.1; see decision 2) |
| 1 Field evidence report | labels | 0.1, 0.2 |
| 2 Evidence rules | labels | 1 |
| 3 Core schema v1 and field contracts | labels (schema files and re-check), with the owner signing the field list | 2, 0.3 |
| 4 Admission policy, admission log, Dojo admission report | Dojo | 3; the report also waits for Dojo D4 and the D5 run reader (port design, section 6, rows 5 and 6) |
| 5 Gaps list | labels | 3 |
| 6 Amendment to the master design | orchestrator, owner sign-off | the owner |
| 7 Paired admission runs | later engine, run through the launcher's spend gate | the engine (E2, E3) and launcher L6; **waiting for the engine** |

The engine, once it exists, asks a specialist for exactly the fields of the run's schema version
and records that version's id and hash on the run header (record follow-up R-H, port design
section 6, `engine_schema_version` and `engine_schema_hash`). Nothing in this plan writes engine
code.

## Decisions made in this plan (each changeable by config or data, none by code)

1. **One folder for the schema and its gate.** Everything this design adds to the client config
   lives in `config/clients/mailroom-dataset/extraction-schema/` (to be created): the evidence
   rules, each schema version (`v1.yaml`, then `v2.yaml` and on), the field contracts, the
   admission policy, the admission log and the hand-kept list of wanted fields. The split file
   lives in `config/clients/mailroom-dataset/splits/runbook-v2/` (to be created). Each folder gets
   its layout-map line in `README.md` in the PR that creates it.
2. **The profile change comes first.** The sandbox overlay labels merger `agreement_date`
   (read-only check at sandbox commit `df4dfd1`), and the workspace client profile has no such
   merger field, so the importer's quality gate would refuse the new snapshot ("field not in the
   client profile"). The client profile is generated (`packages/labels/scripts/build_profile.py`,
   never hand-edited), so the field is added through a new generator input,
   `config/clients/mailroom-dataset/profile-extensions.yaml` (to be created): workspace fields
   the EDA registry lacks, each with its type and a reason. The profile records the extension
   file's hash in its header. The Dojo half (step 0.3) lands in the same PR or before it.
3. **The new near-gold snapshot replaces the old one in the active set.** Two `near_gold`
   snapshots in one set would label the same (document, field) twice. The active snapshot set is
   named in `config/clients/mailroom-dataset/label-sets.yaml` (to be created; the profile has no
   snapshot list today), with `current` (the four snapshots the evidence report reads) and
   `2026-11-18` (the set behind the committed reports). `labels/near-gold-2026-11-17/` stays
   committed and unchanged.
4. **Splits are data with provenance, not a dependency.** The workspace copies
   `config/splits/runbook-v2/assignments.jsonl` from the sandbox once, with the sandbox commit, the
   source file's sha256, the dataset revision it was drawn on (`ff4ca546`, from the sandbox
   split manifest) and the seed, into a `manifest.json` beside it. Nothing reads the sandbox
   at run or test time. Only `assignments.jsonl` and the retired lists (`heldout-retired.ids`:
   10 exposed held-out documents the sandbox retired from its sealed set) are copied: the
   sandbox's other `.ids` files are views of them. A retired document keeps its set and is
   counted apart (`heldout-retired`) in the field evidence report.
5. **Evidence uses the runbook-v2 sets** (`pool`, `calibration`, `dev`, `heldout`), not the Hub's
   `train` and `test`. The Hub split stays in the snapshot rows and in the coverage report.
6. **The rules gate; a person picks.** The rules file holds every threshold, marked
   `status: provisional` with a pointer to the threshold-method design; the evidence report
   prints that status in its header. Which passing fields form v1 is written in `v1.yaml` with a
   reason per field. The owner's rulings of 2026-12-03 (rules schema v2) scale each truth bar to
   the scope's documents (`clamp(ceil(share x documents), floor, cap)`), weight silver at half,
   fail a field with too little gold or ground truth (`unconfirmed_by_truth`), and fail
   correspondence `urgency` until a field contract defines its ordered scale (`needs_contract`).
7. **The admission log is hash-chained.** Each JSONL entry carries the canonical hash
   (`mailroom_record.hashing`) of the entry before it, so an edit or a dropped line fails a
   test. The first entry records the v1 core itself (evidence report hash, rules hash, snapshot
   set hashes, the fields dropped by re-derivation). Every later schema version is written by a
   script from the log entry that creates it, never by hand.
8. **Admission and its report live in the Dojo** (`mailroom_dojo.admission`, to be created). The
   Dojo already imports `labels` and `record`; the labels package never imports the Dojo. The
   evidence report and rules stay in `labels`, which the Dojo's prerequisite check reads.
9. **Effects without a producer are absent, never zero.** Each row of the admission report is a
   `Measure` (D2). A row whose producing chunk has not landed (outcomes before the engine routes)
   is `Measure.missing` with that chunk named as the reason.

## Steps

Each step is its own PR unless noted, with an independent Opus review
(`.claude/rules/orchestration.md`), and its evidence per `.claude/rules/evidence-contract.md`:
commands with exit codes and summary lines on the final, clean commit, and one deliberate mutation
shown red for each new test. "Suite" below means the package's documented test command, for example
`.venv/bin/python -m pytest packages/labels/tests -q`.

### Step 0.1: import the sandbox's current near-gold labels (labels)

Files: `config/clients/mailroom-dataset/profile-extensions.yaml` (to be created),
`packages/labels/scripts/build_profile.py` (reads the extension file),
`config/clients/mailroom-dataset/profile.yaml` (regenerated),
`labels/near-gold-<overlay build date>/` (to be created; `near-gold-2026-11-30` for the overlay at
`df4dfd1`), `config/clients/mailroom-dataset/label-sets.yaml` (to be created),
`config/clients/mailroom-dataset/known-warnings.yaml` (if the import adds known warnings),
`packages/labels/tests/test_real_snapshots.py` (pinned counts for the new snapshot), the labels
handoff note.

Source: sandbox `data/labels/gold-overlay/` (`MANIFEST.json` plus one JSONL per class: contract
413, corporate_record 447, correspondence 1,000, merger_agreement 62 rows at `df4dfd1`), through
the existing importer:

```bash
mailroom-labels import-near-gold --out labels/near-gold-<overlay build date> \
    --source-dir <sandbox checkout>/data/labels/gold-overlay \
    --source-path data/labels/gold-overlay \
    --repository <sandbox repository> --commit <40-hex>
```

The importer checks every file against the overlay's `MANIFEST.json` and writes the source commit
and file hashes into the snapshot manifest. A new snapshot, never an edit to an existing one.

Known before import (read-only check when this plan was written; the importer's quality run gives
the binding numbers): every overlay document id is in the `hub-ccd040f6` index and every content
hash prefix matches, and 31 of the 1,922 rows name a class or subclass that differs from that
index, so those documents load as unverified (labels plan, decision 4).

Acceptance:

- `build_profile.py --check` passes on the regenerated profile, and the profile's only change
  is the merger `agreement_date` field (`date`) and the extension file's header line;
- `mailroom-labels verify --strict --profile config/clients/mailroom-dataset/profile.yaml` over the
  `current` set: 0 errors, every warning listed as known;
- the new snapshot verifies against its manifest, and the manifest's source block names the
  sandbox commit and each source file's sha256;
- `labels/near-gold-2026-11-17/` is byte-identical (a `git diff` of that folder against
  `origin/main` prints nothing), and the `2026-11-18` set still reproduces
  `docs/reports/labels/coverage-2026-11-18.json` byte for byte;
- the labels suite and the Dojo suite pass.

Evidence: the import command and its exit code; the `verify --strict` summary line; the
manifest's source block (commit and hashes only); per-class counts of imported, verified and
unverified documents; the byte-identity checks; suite summary lines.

### Step 0.2: commit the runbook-v2 split assignments (labels)

Files: `config/clients/mailroom-dataset/splits/runbook-v2/assignments.jsonl` and `manifest.json`
(to be created), `packages/labels/src/mailroom_labels/splits.py` (to be created; loader and
checks), `packages/labels/tests/test_splits.py` (to be created), the CLI (`mailroom-labels
import-splits`, to be created, which copies the file and writes the manifest),
`docs/test-strategy-labels.md` (new section).

Source: sandbox `config/splits/runbook-v2/assignments.jsonl` (3,302 rows: pool 402, calibration
1,000, dev 900, heldout 1,000; schema `mailroom.experiment_split/v1`, seed 20261118, drawn on
dataset revision `ff4ca546`). Read-only check when this plan was written: all 3,302 ids are in the
`hub-ccd040f6` index and every class agrees.

Acceptance:

- loading verifies the manifest (file sha256, row count) and refuses a missing, extra or changed
  file, as snapshots do;
- every document of the Hub index has exactly one set; an id outside the index, a duplicate id,
  an unknown set name or a class that disagrees with the index is an error with its document id;
- the manifest records both dataset revisions (the one the split was drawn on and the workspace's
  index revision) and the result of the id and class check;
- tests on synthetic files cover each refusal (fault tests), and a property test checks that the
  loaded mapping does not depend on row order; one mutation (skip the duplicate check) turns a
  test red.

Evidence: the import command and exit code; set counts from the loader; the refusal tests' names
and the mutation output; suite summary line.

### Step 0.3: merger `agreement_date` in the scoring profile (Dojo)

Files: `config/clients/mailroom-dataset/scoring.yaml` (merger class gains `agreement_date: date`),
`packages/dojo/docs/score-changelog.md` (new entry),
`packages/dojo/tests/fixtures/golden/intended_differences.json` or a sibling list of intended field
additions read by `packages/dojo/tests/test_profile_loading.py`.

`test_every_class_field_type_equals_the_frozen_old_registry` pins every class's fields to the
frozen old registry (`packages/dojo/tests/fixtures/old_registry_field_types.json`), so adding the
field turns it red. The fixture is never edited: the test learns a listed intended addition
(class, field, type, reason) and fails on an unlisted difference and on a listed addition that no
longer occurs, the same two-way rule as the parity tests.

Acceptance: the frozen-registry test passes with the addition listed; the golden and differential
parity tests pass unchanged (no ported golden score case moves); the changelog entry says what a
merger run can now score and why; the scoring profile's new content hash is named in the entry.

Evidence: the frozen-registry test red before the listed addition and green after; parity test
summary lines; the content hash before and after; suite summary line.

### Step 1: field evidence report (labels)

Files: `packages/labels/src/mailroom_labels/evidence.py` (to be created), CLI `mailroom-labels
evidence` (to be created), a report script under `packages/labels/scripts/` (to be created),
`packages/labels/tests/test_evidence.py` (to be created),
`docs/reports/labels/field-evidence-<date>.json` and `.md` (written by the script).

What it computes is the design's section 1: per field of the client profile, over verified
documents of the `current` set only, `type`, `labelled`, `valued`, each per runbook-v2 set;
`dominant_share` (no minimum count); `within_subclass_dominant_share`; `scope`; and per-subclass
numbers for subclass fields. Unverified documents are counted and listed by id, never used. The
type is the profile's; a test checks it equals the scoring profile's type for every reported
field. Values never appear in the report: a dominant value is printed as its token (the labels
reports' `_token` rule), never as text.

Acceptance:

- synthetic snapshots cover valued against labelled (many labels, few values), a field with fewer
  than 20 values, a field fixed by subclass, a subclass-only field, unverified documents, and a
  document missing from the split file (an error, not a skip);
- the JSON and markdown are byte-identical across two runs and under shuffled input rows
  (property test), with the snapshot manifest hashes and the split manifest hash in the header;
- on the committed data, the report names the `current` set and its numbers are pinned by a
  golden test.

Evidence: the script command and exit code; the header lines (hashes); the counts for the
design's worked cases (merger `effective_date` labelled against valued, a CMS claim field fixed by
subclass); the mutation output; suite summary line.

### Step 2: evidence rules (labels, config)

Files: `config/clients/mailroom-dataset/extraction-schema/evidence-rules.yaml` (to be created:
`version`, `status: provisional`, the design's section 2 table as data),
`packages/labels/src/mailroom_labels/evidence_rules.py` (to be created),
`packages/labels/tests/test_evidence_rules.py` (to be created).

Each field gets pass or fail with every failing rule named from a closed set (`free_text`,
`descriptive`, `too_little_truth`, `near_constant`, `fixed_by_subclass`, `no_truth`). No threshold
or field name appears in code.

Acceptance: synthetic cases at, just below and just above each bar; a test that changes one number
in a copy of the rules file (in `tmp_path`) and sees the verdict move; a test that the report
header carries `provisional` while the file says so; the design's mutation (disable the
near-constant rule) turns a test red.

Evidence: the rules file's hash; the boundary-case test names; the mutation output; suite summary.

### Step 3: core schema v1 and field contracts (labels, owner signs the list)

Files: `config/clients/mailroom-dataset/extraction-schema/v1.yaml` and `contracts.yaml` (to be
created), `config/clients/mailroom-dataset/extraction-schema/admission-log.jsonl` (to be created;
its first entry, decision 7), `packages/labels/src/mailroom_labels/extraction_schema.py` (to be
created; loader and the re-check), `packages/labels/tests/test_extraction_schema.py` (to be
created), `packages/dojo/tests/test_new_document_type.py` (the synthetic type gains a core schema
and a contract), README layout-map line for `extraction-schema/`.

The v1 field list is re-derived from step 1's report under step 2's rules, starting from the
design's proposed table (section 3). A proposed field that fails is dropped and listed with its
failing rules in the PR and in the log's first entry, never overridden. A class with no passing
field gets `core: none` with the reason. At most one add-on per corporate-record subclass. The
field list goes to the owner before the PR is marked ready.

Contracts: one per core field, with what the field is, where the value comes from, what empty
means and the normalisation, each lesson naming its source. Sources are read-only and summarised,
never copied: the sandbox's `docs/EXTRACTION_GATE_VETTING.md`, `docs/scoring-hotfixes.md` (SHF
rows), `docs/gold-labels/LABELING_GUIDE.md` and the field `guide` strings of its subclass registry.

Acceptance:

- the re-check test: every field of the current schema version passes the rules on the committed
  `current` set, or has a logged eviction; it fails when a synthetic refresh pushes a field below
  a rule and no eviction is logged;
- every schema field has a contract, and every contract names a schema field;
- every schema field's type equals the profile's and the scoring profile's;
- the log's chain verifies; editing or dropping a line in a `tmp_path` copy fails;
- the synthetic document type test passes with its core schema and contract.

Evidence: the derived field list per class with each dropped field and its rule; the schema
file's hash; the re-check test red on the planted refresh; suite summary lines (labels and Dojo).

### Step 4: admission policy, admission log and the Dojo admission report (Dojo)

Files: `config/clients/mailroom-dataset/extraction-schema/admission-policy.yaml` (to be created;
prerequisites, `split: dev`, the bars, the cost budget, `status: provisional`),
`packages/dojo/src/mailroom_dojo/admission/` (to be created: prerequisite check, report builder,
log writer), `packages/dojo/scripts/` (to be created: `admission_report.py`, which writes the
report, and `record_admission.py`, which a person runs to append a decision and write the next
schema version), `packages/dojo/tests/test_admission_*.py` (to be created),
`docs/reports/dojo/` (to be created, with its layout-map line), a section in
`docs/test-strategy-dojo-core.md`.

The report is the design's section 5 table, every row a `Measure`: the candidate's accuracy and
coverage with a bootstrap interval; each existing field's paired per-document delta
(`mailroom_dojo.statistics.paired.paired_bootstrap_delta`); the class headline delta over the
common fields; schema adherence flips (`outcome_flip_test`); tokens, cost and latency deltas (cost
from D5's price sheet); confidence against field scores in both arms (D1 calibration); outcomes
absent until the engine routes (decision 9). The report proposes admit, reject or defer from the
policy's bars and names every bar that failed; it decides nothing. A field the run's schema did
not request is "not requested", never a miss.

Refusals, each a named error: the two runs do not cover the same documents; arm B is not arm A
plus exactly one field; a document from `heldout`; run headers that differ in model map, policy or
prompt set beyond the candidate's overlay. An imported sandbox run lacks some of these header
facts; the report then marks the pairing unverified and "not admission evidence".

Testable now:

- **synthetic records** written with `mailroom_record` in `tmp_path`: planted candidate accuracy
  just under and just over the 0.80 lower bound; a candidate that passes while one existing field
  drops beyond -0.02 (rejected: the design's anti-goal); a schema-adherence drop; a cost rise over
  budget; two added fields (refused); a heldout document (refused);
- **positive control**: the same run as both arms gives zero deltas on every field;
- **property**: swapping the arms negates every paired delta;
- **mutation**: drop the existing-field check, and the planted-drop test goes red;
- **imported sandbox runs** (through `mailroom_record.importer`, stored in `tmp_path`): the report
  over core fields gives today's numbers and exercises the mechanics; marked not admission
  evidence.

Waits for: step 3; Dojo D4 (label layer) and the D5 run reader and price sheet (port design,
section 6, rows 5 and 6). The synthetic-record tests can start as soon as D4 lands, with the run
reader slice they need built in D5.

Evidence: the refusal and planted-case test names with exit codes; the positive control's zero
deltas; the mutation output; the imported-run report's command, its header (run ids, schema
versions, hashes) and the core-field numbers with sample sizes; suite summary line.

### Step 5: gaps list (labels)

Files: `docs/reports/labels/field-gaps-<date>.json` and `.md` (written by step 1's script),
`config/clients/mailroom-dataset/extraction-schema/wanted-fields.yaml` (to be created; the
hand-kept list of fields an insurer would plausibly want that the profile lacks).

Every profile field not in the current schema version appears once, with its reason (`free_text`,
`descriptive`, `too_little_truth`, `near_constant`, `no_truth`, `not_yet_admitted`) and its counts;
fields failing "fixed by subclass" (`claim_type`, `coverage_determination`,
`communication_type`, `record_type` on the design's numbers) carry that rule.

Acceptance: a test that every profile field is in the schema or the gaps list, exactly once; the
report is byte-identical across runs. Evidence: the script command and exit code; counts per
reason; suite summary line.

### Step 6: the amendment to the master design (owner)

The amendment's text is in the design ("Amendment to the master design": R2's success metric
measured on the run's schema fields; schemas grow only through admission; the merger specialist
starts from the core merger fields, with MAUD questions a separate track). Nothing is changed in
`docs/specs/` by this plan's steps. Once the owner signs it off, the orchestrator mirrors the
three changes into `docs/specs/2026-11-18-lean-rewrite-design.md` in a docs-only PR that names the
sign-off date, and the update notes in the other plans point at it.

### Step 7: paired admission runs (waiting for the engine)

The first runs measure one candidate each on `dev` against the current version (the design's
first candidates: insurance `insurer` and `date_filed`, contract `contract_value` and
`effective_date`). They need the engine (specialists that ask for exactly a schema version, E2 and
E3) and the launcher's spend gate (L6), and each is started by a person through that gate with
their own initials. Screening several single-field arms in one run is allowed; only the best is
admitted, and the others are re-measured against the new version. No agent starts these runs.

## Test strategy (R8)

New sections in `docs/test-strategy-labels.md` (splits, evidence, rules, schema re-check, gaps)
and `docs/test-strategy-dojo-core.md` (admission), in the existing claim-to-test, fault-matrix and
mutation shape.

## Not verified by this plan

The counts quoted from the sandbox were read at `df4dfd1` by a read-only script and may move
before import; the importer's numbers are binding. Whether the regeneration in step 0.1 runs
offline depends on a local EDA checkout at `aed84818` and the pinned Hub files
(`packages/labels/scripts/build_profile.py` regeneration was not verified in the labels project).
Whether the design's proposed v1 survives re-derivation is unknown until step 1 runs.

## Next design: the threshold method

**Update 2026-12-03:** that design now exists, approved by the owner with provisional costs:
`docs/plans/2026-12-03-threshold-method-design.md`, built by
`docs/plans/2026-12-03-threshold-method-plan.md`. The numbers below stay provisional until its
fit and the owner's choices set them.

Every number the system decides with (the evidence rules, the admission bars and cost budget,
and later the routing and confidence thresholds) is still a placeholder. The next design is the
workspace's threshold method: for each number, whether it is an owner-set target or a cutoff
fitted by a script, and for fitted cutoffs a reproducible fit (fixed inputs, seed and method,
written to a versioned config file with its report) that is refit each iteration. It follows the
sandbox's core-only measurements and sets the provisional numbers in the rules file and the
admission policy (`config/clients/mailroom-dataset/extraction-schema/evidence-rules.yaml` and
`admission-policy.yaml`, both to be created); until it lands, both files stay
`status: provisional`.
