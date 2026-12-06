# Mailroom MCP gateway: pipeline, scoring and archive integration, and stage contracts

Date: 2026-12-04. Status: **draft**; the owner settled scope, checker placement, the first lineage and the read-time policy on 2026-12-04 (below). Nothing here is built. Tracking issue:
#37 (the Mailroom MCP roadmap tracker; phases M1 to M6 are #38 to #43).

**Decision records:** [ADR-0026](../adr/0026-label-tier-is-a-key-of-each-result.md) (accepted; its decision 6,
evidence checks on request, is owner decision 5 below). ADR-0020 (stage contracts are configuration, checked at every
stage boundary) is proposed in section 3 and written only once the owner accepts that section.

Serves R1 (every decision auditable, less human review), R2 (extraction quality is checked at
the stage that produced it), R4 (a new document type is configuration: its stage contracts
included), R5 (one gateway in front of every launch path), R9 (no new truth, one-way imports)
and R10 (decision experiments are read and compared through one surface).

## Owner decisions (2026-12-04)

The owner answered section 7's first four questions on 2026-12-04, paraphrased:

1. **One server, in layers.** One gateway serves review, pipeline, scoring, archive, labels and
   contracts, organised in layers (transport, auth, tool families, one adapter per package) so
   each part stays simple to find and to swap (section 5a).
2. **The checker lives in `common`.** `mailroom_common.contracts` (section 3.3).
3. **`legacy` first, and backward compatible.** The first contract lineage covers runs from the
   old stack in `local-mailroom-sandbox`, imported through the record's sandbox importer. The
   Dojo here scores with its enhanced, refactored scoring; the gateway also stays backward
   compatible with old-stack runs, and their run data is used to validate and test the gateway
   and the contracts on real outputs (section 6, "Testing on old-stack runs").
4. **Leave failing documents out.** A document that fails an `error` rule is left out of the
   headline rows and counted in its own `contract_failures` rows; this is the default policy of
   `score_run` (issue #48). This design reads that as applying to **integrity** rules only
   (broken record data); a model's own output defect still counts against the model (section
   3.1). The owner confirmed this reading on 2026-12-04, and asked that every failure be
   classified by kind so errors can be diagnosed, managed and corrected: each report groups
   its failures by class (`integrity` or `output`), stage and reason token (section 3.3).

5. **Evidence checks run on request** (2026-12-05, design consult on #47; [ADR-0026](../adr/0026-label-tier-is-a-key-of-each-result.md), decision 6).
   The evidence-span rule, which reads blob content, runs in `score_run` only when the caller
   asks for it; a scorecard built without it says so.

One question remains open (section 7).

## What this design adds to the review gateway draft

PR #17 (draft, not for merge) designs an MCP server in front of the review desk and records the
owner's decisions of 2026-12-03: the gateway is its own project serving pipeline agents,
reviewers and maintainers; one shared server over Streamable HTTP on Docker Compose or Modal;
teams with permission levels and a written credential cycle; document content by team. This
design keeps every one of those decisions and every review tool in that draft as written, and
widens the gateway from the desk to the whole pipeline:

| Area | PR #17 (review gateway) | This design |
|:--|:--|:--|
| Review desk | Tools, safeguards, data flow for corrections | Unchanged; referenced, not repeated |
| Pipeline (engine, launcher) | `classify_document` only | Run status, preflight, timeline, resume and a document's path through the graph (section 4.2) |
| Scoring (Dojo) | `compare_models`, `threshold_lookup` | Run scorecards, per-field and per-tier rows, measure catalogue, gate reports, calibration (section 4.3) |
| Archive (replica and client hand-off) | not covered | Replica status, verify against the anchor, delivery state, read-back checks (section 4.4) |
| Labels | not covered | Snapshot and tier lookups, coverage, the field contracts (section 4.5) |
| Data validity | Corrected values checked against the profile schema | A versioned **stage contract** at every stage boundary, checked where data is written, where it is read and on demand through the gateway (section 3) |
| Rollout | "Order" left open | Seven phases, each with an entry and exit check (section 6) |

Where the two documents differ, the owner decides; until then PR #17 wins on the review tools
and this design wins on everything else listed above.

## Goals

1. One MCP server through which a permitted caller can see, for any run on any launch path
   (OpenRouter, Docker Compose, Modal with vLLM, local, or another configured provider), where
   each document is in the pipeline, what each stage produced, how it scored and where it was
   archived.
2. Every stage boundary has a written, versioned contract for the shape and validity of what
   crosses it, and every contract is checked: by the writer before it writes, by the reader
   before it trusts, and by the gateway on request. A run whose data breaks a contract is never
   scored silently.
3. Every gateway tool is a thin call into a package's public Python API. The gateway holds no
   durable state, names no provider or model, and keeps document text out of its logs.
4. A rollout in small, separately useful phases, starting read-only and offline, so the gateway
   is valuable before the engine and launcher exist.

## Non-goals

- Changing scoring internals. The Dojo refactor runs in its own thread and pull requests; this
  design asks the Dojo for a small read API (section 5) and calls it.
- Changing the record schema. Stage contracts read events as they are (event kinds and blob
  roles stay closed sets); they validate `payload` and `decision` contents, which the record
  stores as opaque JSON by design (R4, ADR-0001).
- Rebuilding the review tools of PR #17, or the replica and delivery of the archive integration
  design (PR #16). The gateway reads what those build.
- Patching `local-mailroom-sandbox`, `llm-mailroom` or `llm-dojo-scoring`. They are reference
  only. The one sandbox-side change (a `sandbox` command that reaches the gateway, owner
  decision 7 in PR #17) is made in that repository, in its own pull request.

## Anti-goals (a failure even if it works)

- A score, a threshold fit or a gate report built on data that failed its stage contract,
  without that failure in the report.
- A second copy of the truth: a gateway cache, a contract result table or a delivery table that
  can disagree with the record.
- A contract or a tool that names a provider, a model, or (in code) a document class or field.
  Classes and fields live in the client profile and the schemas; contracts reference them.
- Document text, extracted values or model free text in a gateway log line or a contract
  report. Reports name the field path, the rule and the event; never the value.

## 1. The pipeline as stages

The engine plan (`docs/plans/2026-12-02-engine-plan.md`, on `main` since #16) and the
importer (`packages/record/src/mailroom_record/importer/sandbox_run.py`) give the stages a
document passes through. Each arrow is a boundary with a contract (section 3).

```
S0 intake ──▶ S1 sort ──▶ S2 hand-off ──▶ S3 extract ──▶ S4 verify ──▶ S5 decide ──┬─▶ S7 archive ──▶ S8 deliver
 (original)   (class,      (requested      (fields,       (judge,        (route,     │   (archived     (client
              subclass,    fields,         evidence,      verdict per    cause,      │   record,        archive,
              confidence)  schema id)      confidence)    field)         threshold)  │   version)       receipt)
                                                                                     └─▶ S6 review ──▶ (S7)
                                                                                         (desk case,
                                                                                          correction)
S9 score (Dojo, read only): reads S1 to S8 for a run, with a label snapshot, and writes a report.
```

| Stage | Written by | Record event (kind, node) | What crosses the boundary |
|:--|:--|:--|:--|
| S0 intake | engine queue; importer (`node="dataset"`) | `handoff` | the `original` blob, the content hash as `doc_id`, the draw (split, source id) |
| S1 sort | sorter node | `model_call`, then `decision` | class, subclass, routing confidence, the threshold id it was compared with |
| S2 hand-off | sorter to specialist | `handoff` | the specialist chosen, the requested-field list, the schema id and version (core schema design) |
| S3 extract | specialist | `model_call`, then `output` with an `extraction` blob | one value per requested field, its evidence quote and section, per-field confidence |
| S4 verify | judge (and arbiter) | `model_call`, `decision`, `verdict` blob | a verdict per requested field, never a field that was not requested (HF-042) |
| S5 decide | policy edge | `decision` | the route (archive, review, retry), the cause token, the threshold id and value (threshold method design) |
| S6 review | desk | `review` events, `human_correction` blob | claim, resolve, the confirmed or corrected fields (desk plan) |
| S7 archive | engine | `output` with an `archived_record` blob | the archived record and its version in the chain |
| S8 deliver | launcher (planned, archive integration design) | on node `client_archive`: `handoff` (attempt), `output` (receipt), `decision` (read-back, superseded version), `error` (failed or in-doubt attempt), per that design's section 5.2 (planned) | delivery attempt, receipt, read-back result |
| S9 score | Dojo | none (reads only); report as a file | measure rows per tier, per class, per field |

Imported sandbox runs (ADR-0006) carry fewer stages: the importer writes S0, node events and
one `output` per item with `doc_type`, `stage`, both confidences and review causes. Their
contracts are the `legacy` set (section 3.3), so an imported run is checked too. They have no
S2 event and so name no schema version: `score_run` takes the schema version as an explicit
argument for them, and it must be the pinned `legacy` schema the old stack asked for (the
engine plan's D3a pin, on `main` since #16), never `core.v1`, which would score fields the old
stack was never asked for as 0. Engine runs name theirs in S2 (the `legacy` policy on the new
engine also runs schema version `legacy`, per the engine plan).

## 2. Validity problems this is meant to catch

From the older stack (the sandbox's hotfix inventory as summarised in the engine plan, and the
sandbox's `docs/critical-regressions.md`), the failures that produced silent wrong numbers were
mostly shape and validity problems at a boundary, found late, at scoring time or later:

| Problem in the old stack | Boundary | How a contract catches it |
|:--|:--|:--|
| The judge scored fields the specialist was never asked for (HF-042) | S3 to S4 | S4's verdict fields must be a subset of S2's requested fields |
| A parse failure became a verdict of "inaccurate, 0.0" (HF-013) | S4 | a verdict needs a parsed score in its declared range; a parse failure must be an `error` event |
| A confidence outside 0 to 1, or missing, still routed | S1, S3, S5 | confidences are finite and in range; a route names the threshold id it compared with |
| A document parked with no cause (HF-036) | S5 to S6 | every route into review names a cause token from the policy's closed list |
| An extraction value of the wrong type for its field scored as a miss rather than a defect | S3 | each value checks against the field's type in the run's schema version; a type failure is a contract failure, reported separately from a wrong value |
| Evidence quoted that is not in the document | S3 | the evidence span hash must be found in the `original` blob (a check on blob content, run by readers that may read content, never logged) |
| A score computed against the wrong schema version or label snapshot | S9 | the score report must name the schema version (from S2, or the explicit `legacy` pin for an imported run, section 1) and the snapshot id and hash it read, and refuse a mismatch |

## 3. Stage contracts

### 3.1 What a contract is

A stage contract is a versioned configuration file that says, for one boundary, which events
must exist and what their `payload`, `decision` and referenced blobs must hold. It is data, like
a client profile: it names node roles (`sorter`, `specialist`, `judge`) that the run's policy
maps to node names, and fields by reference to the run's schema version, never by literal.

Location (arrives with M1, issue #38): `config/contracts/stages/<lineage>/v<N>.yaml`, one lineage per pipeline
generation: `legacy` for runs imported from the old stack and `engine` for the new engine. The
lineage is chosen by the run header's `origin` (`imported_sandbox` selects `legacy`), never by
`policy_name`: the engine plan's `legacy` policy runs natively on the new engine and is checked
against the `engine` lineage, while the importer also stamps `policy_name="legacy"` on imports.

Each rule has an id (`S3.value_type`), a severity, a class and a scope:

- **`error`**: the data is wrong. What a reader does depends on the rule's class (below); the
  writer refuses to write it either way.
- **`warning`**: the data is usable but degraded (a missing optional timing, an absent field
  the importer named in `absent_fields`). Reported, counted, never blocking.
- **class `integrity`**: the record itself is broken (a document with no intake blob). Nothing
  built on it can be trusted, so a reader leaves the document out of headline rows and counts
  it in `contract_failures`. A failure that only fails to say why or where (an error with no
  cause token, an item with no stage, a review with no cause) is class `output` in `legacy`
  v1 (M1, #65): excluding it would drop the hardest documents from the headline.
- **class `output`**: the record is sound but a model's output is defective (a value of the
  wrong type, evidence not in the document, a confidence out of range, a judge reply that did
  not parse). Leaving it out would reward the failure (the headline would rise when a model
  fails on hard documents), so a reader **scores the affected fields as 0** and also counts
  them in `contract_failures`, in line with the Dojo's rule that an error is a zero, never an
  unscored row (PR #53, `field_scoring/applicability.py`).
- **scope**: `event` (one event alone), `document` (across a document's chain: S4 against S2),
  or `run` (the run header against its events and the run's own events: the run holds a
  document, every document is listed, the header keeps its provenance; `legacy` v2, #38).
  Every document reaching a terminal stage stays a `document` rule (`S9.document_terminal`).

### 3.2 Where contracts are checked

| Checkpoint | Who | When | On an `error` |
|:--|:--|:--|:--|
| Write | engine nodes (planned) | before appending the event | the node raises a typed `ContractViolation`; the policy routes it like any node error. Nothing invalid is written |
| Import | the gateway, the stage contract command (`scripts/check_stage_contracts.py`, M1, issue #38) or the launcher, on a finished import (the record package imports nothing of ours and does not run the checker) | after an import, as a report, never by changing the import | the report names the rules and events; the import is unchanged (the record stores what the source said) |
| Read | Dojo (section 5; planned: M2, #39, with `score_run`, #48) | before scoring a run | for an `integrity` rule, the document is excluded from every headline row and counted in a `contract_failures` row per rule; for an `output` rule, the affected fields score 0 and are counted there too; the excluded count and fraction are printed beside every headline, and above a configured fraction (a policy entry in the threshold registry) the run is refused rather than scored on a small remainder; a run-scope `error` on the run itself (`ContractReport.run_errors()`, such as an empty run) refuses the run outright |
| Read | desk | when a case is opened | the case view shows the failed rules as causes; the reviewer sees why |
| On demand | gateway `contracts_check_run` | when a caller asks | the full report for the run |

### 3.3 The checker

A small, domain-free checker: given a contract, a run header and an iterator of events (plain
dicts, as `mailroom_record` reads them), it returns a report of rule results with event
references (run id, document hash, sequence number) and no values. Every failure carries
its rule's class, its stage and a reason token from a closed list per check kind (for
example `missing`, `null`, `out_of_range`, `not_finite`, `not_a_number`, `empty`, `absent`,
`not_allowed`, `unknown_token`),
and the report counts failures by class, stage and reason, so a reader can tell a broken
import from a model that misreads dates. It reads blob content only
for rules that declare `reads_content: true`, and then only through a caller-supplied reader.
In the same way it reads no dictionary: a rule that checks values against a controlled
vocabulary (`in_vocabulary`, such as review causes against `review_causes`) names it, the
caller supplies its keys, a rule whose vocabulary is not supplied stops the check, and the
report carries each vocabulary's hash beside the contract hash.

Placement (owner decision 2, 2026-12-04): `mailroom_common.contracts` (M1, issue #38), because
`common` imports nothing of ours, so the engine, the desk, the Dojo, the launcher and the
the gateway may all use one checker. The desk, Dojo and engine rows in
`scripts/check_boundaries.py` already allow `common`; the launcher and the gateway have no row
yet, and each needs one when its package is created (the gateway's must allow `common`,
`record`, `labels`, `desk`, `dojo`, `engine` and `launcher`, or whichever subset the
placement in PR #17 settles on). The record package is the exception (it imports nothing of ours, and adopting
`common` there is a planned follow-up), so the record never runs the checker itself. The contracts themselves stay in
`config/`.

The first contract lineage to write is `legacy`, checked against imported sandbox runs, because
those runs exist now and the engine does not. The `engine` lineage follows the engine plan's
handoff and decision shapes, written with E2 (the policy compiler) so the engine is built to it.

### 3.4 Bound to the current schemas and scoring profile

Contracts never restate a field list, a type, an evidence rule or a scoring rule; they point at
the file that owns it, so a schema or scoring change reaches the contracts without editing them
(ADR-0009: this workspace is the source of truth for schemas and scoring). On `main` today:

| Contract rule family | Reads from (owner of the fact) |
|:--|:--|
| S2: the requested fields are exactly the document's effective schema (class core, then the family, then the subclass's `exclude` and `add`, ADR-0010) | `config/clients/mailroom-dataset/extraction-schema/schema-selection.yaml`, `derivation-rules.yaml` and the `<class>/core.v1.yaml`, family and subclass files beside them |
| S3: each value's type, allowed values and required evidence | `config/clients/mailroom-dataset/extraction-schema/contracts.yaml` (field contracts) and `evidence-rules.yaml` |
| S3: an `add` field only where its admission passed | `config/clients/mailroom-dataset/extraction-schema/admission-log.jsonl` |
| S9: what is scored, how labels fold, which keys are never scored | `config/clients/mailroom-dataset/scoring.yaml` (the Dojo's scoring profile) and `profile.yaml` |
| S9: tier per label (gold, ground truth, silver) and the snapshot read | the profile's `tiers` map applied to each label's status (`profile.yaml`, `labels/README.md`; ADR-0011), with the 8 pinned `legacy_gold_reviews` decisions as the one gold exception; the snapshot manifest gives only its id and hash |

The run header has no fields for these hashes today (`Run` carries `policy_hash`,
`prompt_hashes` and `label_snapshot_ids`; imported runs have `policy_hash` set to null), and
this design does not change the record schema. So the **contract report and the scorecard**
record the hash of every schema file, the scoring profile and the contract version they read
(the scorecard's provenance in #48). The engine, once built, also writes these hashes into the
run header's free-form `source` map so a later check can re-read the same files; until then,
and always for imported runs, the caller names the contract version and the files are read at
the checked-out commit, which the report records (3.5). Schema work tracked on #21, and the scoring refactor,
therefore change what contracts enforce without a contract edit; a contract version changes
only when a rule itself changes.

### 3.5 Versioning

A contract version is never edited in place once a report or a run has recorded its hash
(like a label snapshot). A stricter rule is a new version; a run is checked against the version
its header names (engine runs) or the caller names (imported runs), and may also be checked
against a newer one on request (the gateway's `against`
argument, section 4.5), which is how a tightened rule is tried on history before it is adopted.

## 4. Tools

Every tool returns structured content with an output schema, takes references (run id,
document hash, snapshot id, contract version) rather than content, caps list sizes, and is
refused with a typed error, never a stack trace. Which team may call which tool is the team
table of PR #17 section 4 (still open there, question 2). "Paid" tools go through the launcher's
spend gate and the human confirmation of PR #17 section 7; no tool here starts paid work
without both.

### 4.1 Review (PR #17, unchanged)

`review_queue_summary`, `review_list_below_threshold`, `review_next`, `review_case`,
`review_resolve`, `review_release`, `review_escalate`, `review_defer`. The case view gains the
failed contract rules for that document (section 3.2) once phase 2 lands.

### 4.2 Pipeline (engine and launcher)

| Tool | Input | Output | Package call | Writes or spends? |
|:--|:--|:--|:--|:--|
| `runs_list` | `kind?`, `origin?`, `since?`, `limit` | run ids with kind, origin, backend alias, policy name and hash, created and closed times | `mailroom_record` index | no |
| `run_status` | `run_id` | counts of documents by last stage (S0 to S8), errors by cause, spend so far against the cap, whether the run is closed and sealed | record index and seals | no |
| `document_trace` | `run_id`, `doc_id` | the document's path through the stages: one row per event with stage, node, kind, cause, confidence, threshold id, latency and blob references (never content) | `mailroom_record.replay` | no |
| `run_preflight` | a run spec reference | the launcher's preflight result: profile, policy, schema version, contract version, model map aliases, spend caps, `dojo fit --check` (planned in the threshold method design; no implementation PR yet) | launcher (planned) | no |
| `run_start` | a run spec reference | the new run id | launcher spend gate (planned) | **paid**: human confirmation and initials, PR #17 section 7 |
| `run_resume` | `run_id` | the resumed run's status | launcher (planned) | **paid**, same rule |
| `classify_document` | as PR #17 | as PR #17 | launcher (planned) | **paid**, as PR #17 |

`run_start` and `run_resume` take a spec reference, never an inline spec, so the provider and
model come from the run spec and client profile (R5) and the gateway names none. The same tools
cover every launch path: the run spec's backend alias says whether the launcher reaches
OpenRouter, a Compose service, a Modal vLLM app or a local server.

### 4.3 Scoring (the Dojo's read API, section 5)

| Tool | Input | Output | Writes or spends? |
|:--|:--|:--|:--|
| `score_run` | `run_id`, `snapshot_id?` (default: the profile's pinned snapshot), `measures?` | the scorecard: per-tier rows (gold, ground truth, silver, never pooled), per class and per field, with bounds and sample sizes; the snapshot id and hash, the schema version and the contract version it read; `contract_failures` rows | no (reads; a report file is written by the Dojo's own command, not by the gateway) |
| `score_compare` | `run_a`, `run_b`, `measures?` | the Dojo's paired comparison for two stored runs, over only the documents both runs kept (a document either run excluded by an `integrity` rule is left out of both), with each run's excluded count and rules reported beside it; replaces PR #17's `compare_models` for stored runs (a new batch stays a `run_start`) | no |
| `measures_list` | none | the measure catalogue (`packages/dojo/src/mailroom_dojo/measures/metrics.yaml`): `id`, `description`, `unit`, `ground_truth`, `inclusion`, `status` | no |
| `field_report` | `run_id`, `class`, `field` | that field's scores per tier, its contract failures and the documents behind each (as references) | no |
| `calibration_report` | `run_id`, `point` | reliability of the confidences at one decision point, from the threshold method's fit rows | no |
| `threshold_lookup` | as PR #17 | as PR #17 | no |

A new batch to score is a `run_start`; scoring itself never calls a model.

**Held-out split.** Every scoring and labels tool excludes `heldout` and `heldout-retired`
documents by default and states the split each row rests on (`.claude/rules/label-work.md`).
The split comes from the committed assignments
(`config/clients/mailroom-dataset/splits/runbook-v2/assignments.jsonl`, field `set`, and
`heldout-retired.ids`), joined on the document's dataset id (the S0 event's `source_id`),
never from the S0 `split` field, which holds the Hub's train or test value. A document with no
assignment is refused, not scored.
Including them needs a round or milestone token that the owner opened; without one the tool
refuses. An agent caller can never include them.

### 4.4 Archive (the archive integration design, PR #16)

| Tool | Input | Output | Writes? |
|:--|:--|:--|:--|
| `archive_status` | `run_id` | newest local seal, newest replicated seal (the anchor), last copy cycle time, delivery backlog count and age | no |
| `archive_verify` | `run_id` | `verify_run` with the replica's anchor: ok, or the failing kinds (`anchor_mismatch`, `rolled_back`, hash failures) | no |
| `delivery_status` | `run_id`, `doc_id?` | per document: archived version, delivery attempts, receipt, read-back result, superseded versions | no |
| `archive_restore_drill` | `run_id` | a restore into a scratch store and its verify result | writes only a scratch store; maintainer team only |

`erase` (archive integration design 4.5) is deliberately **not** a gateway tool: a lawful
deletion stays a launcher command run by the owner.

### 4.5 Labels and contracts

| Tool | Input | Output |
|:--|:--|:--|
| `labels_snapshot` | `snapshot_id?` | id, hash, tier counts, split counts (held-out shown as a count only, never sampled; `.claude/rules/label-work.md`) |
| `field_contract` | `class`, `field` | the field contract: type, allowed values, evidence rule, admission status |
| `contracts_check_run` | `run_id`, `against?` (a contract version) | the stage contract report (section 3.3) |
| `contracts_list` | none | the contract lineages and versions with their hashes |

### 4.6 Resources

`run://<run_id>/status`, `run://<run_id>/doc/<doc_id>/trace`, `score://<run_id>/scorecard` and
`contract://<lineage>/v<N>`, for clients that browse resources: the same data as the read tools.

## 5. What the gateway needs from each package

The gateway only composes; each package exposes a public read API that the gateway, the CLI and
the TUI all call. Requests to the package owners:

| Package | Needs | State | Who |
|:--|:--|:--|:--|
| `record` | run list from the index, a public "is this run closed" call, `replay` per document | index and replay exist; the closed-run call is follow-up RF1 in the archive integration design | record work |
| `dojo` | `score_run` as agreed with the scoring refactor (issue #48, tracker #52): it takes objects, not paths (a sealed-run reader from `mailroom_record`, a label source, the scoring profile, a schema provider with `effective_schema(class, subclass)`, which the labels package's lineages already are, and the metric table); the stage contract checker is an optional argument with a policy (exclude and count, or refuse the run), and without one the scorecard records "contracts not checked"; the scorecard carries the run id and hash, the snapshot id and manifest hash, every schema id and hash used, the scoring profile and metric table content hashes, the contract version, and the backend as a column. The gateway's adapter resolves a record root, run id and snapshot id into those objects | the Dojo does not read records yet (no `mailroom_record` import in `packages/dojo/src`); per-document scoring by schema and tier is G3 (#46) | scoring refactor |
| `labels` | snapshot metadata, field contracts as data | exist | labels work |
| `desk` | the D2 to D5 actions | D2 and D3 in PR #18 | desk work |
| `engine` | write-time contract checks; stage and node role names in events | planned (PR #16) | engine work |
| `launcher` | preflight, spend gate, run start and resume, delivery status, restore drill | planned | launcher work |
| `common` | the stage contract checker (section 3.3) | proposed here | this track |

The Dojo already may import `record` and `labels` (`AGENTS.md`, "Package boundaries"), so
`score_run` needs no new dependency edge. The gateway sits where PR #17 section 1 puts it
(`packages/gateway/` recommended, the launcher composition as fallback; still open there).

## 5a. Swappable by design

Every part of this design is meant to be replaced without touching the others (R4, R9):

- **Contracts are data.** A new document class, a new subclass schema or a new pipeline
  generation is a new file under `config/`, not checker code. Rule kinds the checker knows are
  a small registry (like the Dojo's scorer registry): a new kind is one registered function
  with its test, never an edit to the others.
- **The gateway owns no logic.** Each tool calls one public function of one package, through a
  thin adapter per package. Replacing the Dojo's scoring (the parallel refactor), the desk or
  the engine changes that adapter only; the tool names and output schemas stay the gateway's
  contract with its callers and are versioned.
- **Providers and models stay in the run spec and client profile.** Switching OpenRouter for a
  Compose service, Modal with vLLM or a local server changes a run spec, not the gateway.
- **Auth is an interface.** Hashed bearer keys and a hosted identity provider sit behind one
  "caller to team" function; changing provider changes that module and the team table only.
- **Transport is an interface.** Streamable HTTP for the server, stdio for tests; the tools do
  not know which one carried the call.

## 6. Rollout

Each phase is useful on its own, ships in its own pull request (or a few), and has an entry
check and an exit check with evidence. Hosting is the owner's decision of 2026-12-03 (one
shared server over Streamable HTTP, on Compose or Modal); a stdio transport exists only for
tests.

| Phase | Ships | Needs first | Exit evidence |
|:--|:--|:--|:--|
| M0 design | this design and the tracker issues | none | the owner's review of sections 3, 5 and 7 |
| M1 stage contracts, offline | the checker, the `legacy` contract lineage, a command, `scripts/check_stage_contracts.py` (all tracked on issue #38), checked against imported sandbox fixtures and, outside git, real old-stack runs | none (placement decided) | the checker's tests (each rule shown to fail on a mutated fixture), a report over the record's importer fixtures |
| M2 contracts at the readers | the Dojo refuses to score a document that fails an `error` rule and reports `contract_failures`; the desk case view shows failures | M1; the scoring refactor's `score_run` | a scored fixture run with one broken document: excluded from headline rows, counted in its own row |
| M3 gateway scaffold, read-only, local | the gateway package with `runs_list`, `run_status`, `document_trace`, `contracts_check_run`, `labels_snapshot`, `field_contract`, `measures_list` over a local record; stdio for tests, Streamable HTTP for the server; bearer keys mapped to a team table, all in development mode | owner answers to PR #17 questions 1 and 2 | in-process MCP client tests over a real record directory; the log-scrubbing test (PR #17 section 9) |
| M4 scoring and review tools | `score_run`, `score_compare`, `field_report`, `calibration_report`; PR #17's read-only review tools, then its write tools with the confirmation flow | M2, desk D2 to D5 | parity tests (gateway call equals the package call), a test that held-out documents are refused without an owner token, the human-confirmation tests of PR #17 |
| M5 deployment | a Compose service sharing the record volume, a Modal app definition, the credential cycle procedure, rate limits from the threshold registry as policy entries | owner answer to PR #17 question 3 (identity provider); the owner's go-ahead for any hosted deploy | Compose up and a smoke call in CI with no network; the Modal app built and smoke-tested only with the owner's go-ahead (a hosted write) |
| M6 pipeline and archive tools | `run_preflight`, `run_start`, `run_resume`, `classify_document`, `archive_*`, `delivery_status` | the launcher, the engine (E1 onward), the archive integration's replica | spend gate tests with a fake backend; restore drill on a fixture run; no real model call in any test |

**Testing on old-stack runs (owner decision 3).** Runs from `local-mailroom-sandbox` enter the
record through `mailroom_record.importer` and are checked against the `legacy` lineage and
served by the gateway like any other run, so the gateway is tested on real outputs before the
engine exists. This repository is public: only synthetic or scrubbed fixtures are committed
(the importer already stores free text as hashes); runs with real content are imported into a
local or shared record outside git, and only counts, rule ids and hashes from them go into a
pull request's evidence.

The sandbox side (a `sandbox` command that reaches the gateway) follows M5, as a pull request in
`local-mailroom-sandbox`.

## 7. Open questions for the owner

Questions 1 to 4 (scope, checker placement, first lineage, read-time policy) were answered on
2026-12-04, and the evidence-check question on 2026-12-05 ("Owner decisions (2026-12-04)" above,
item 5). Still open:

1. **Archive tools.** Whether `archive_restore_drill` is offered through the gateway at all, or
   stays a maintainer command.

## Not verified

- No gateway, checker or contract file exists; tool shapes and rule ids are proposals.
- The run header has no fields for schema, scoring-profile or contract hashes (section 3.4);
  where the engine records them is a proposal until the engine plan adopts it.
- The engine, the launcher and the replica do not exist; their APIs named here follow their
  draft designs on PR #16's branch and may change there.
- The Dojo's `score_run` shape is agreed in issue #48 but not built; its argument names may
  still change there.
- Which MCP features (structured output, elicitation, resources) each client supports today was
  not checked, as in PR #17.
