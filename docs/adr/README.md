# Architecture decision records

Each record (ADR) explains one decision behind this workspace. It states the context, the options
weighed, the decision and its consequences. 0001 to 0006 cover the `mailroom_record` package,
0007 the shared leaf packages, 0008 the review desk, 0009 to 0012 the design pivots of
2026-12-03 (source of truth, schema lineages, label tiers and the gold gate), 0013 and 0014
the engine (project 5), 0017 the transformed labels derived from the MAUD and CUAD expert
label sets, 0018 and 0019 the specialist prompts built from the core schemas, 0021
the development, staging and main promotion pipeline, 0024 semantic versioning with a
changelog, 0025 the launcher's one command surface for its CLI, its TUI and agents, 0026 the
label tier as a key of each result, 0027 synthetic claims as a second source of ground
truth, 0028 (proposed) the Digital Forensics Expert as a toggled expert, and 0029 (proposed)
live runs through a temporary sandbox bridge before the engine runs documents.
0023 is a governance process with no design document: the review-feedback loop.

The decisions come from the master design, `docs/specs/2026-11-18-lean-rewrite-design.md`, and
the designs in `docs/plans/`. `docs/plans/README.md` says which design is current, and which
documents are archived in `docs/plans/archive/`.

## Links between records and designs

Every record names the design it comes from on a `**Design:**` line under its title (with the
plan that built it, where one exists), and the other designs and plans it changes or constrains on a `**Related:**` line. Every design and plan
in `docs/plans/` names its records on a `**Decision records:**` line under its title, and
`docs/plans/README.md` lists them in its Records column. A new record updates all three in the
same change: its own header, the design's line and the two README tables. A design change that
departs from an approved design, or from an accepted record, gets a record of its own.

## Records

| ADR | Decision | Status | Design (the record's Design line; its Related line lists the rest) |
|:---|:---|:---|:---|
| [0001](0001-event-log-is-the-only-truth.md) | The append-only event log is the only source of truth; the index and column files are derived | Accepted | [master](../specs/2026-11-18-lean-rewrite-design.md); [record plan (archived)](../plans/archive/2026-11-18-record-and-store-plan.md) |
| [0002](0002-per-document-hash-chains-and-chained-seals.md) | One hash chain per document, committed by chained seals | Accepted | [master](../specs/2026-11-18-lean-rewrite-design.md); [record plan (archived)](../plans/archive/2026-11-18-record-and-store-plan.md) |
| [0003](0003-content-addressed-blobs-with-tombstones.md) | Content lives in compressed, content-addressed blobs; deletion leaves a tombstone | Accepted | [master](../specs/2026-11-18-lean-rewrite-design.md); [record plan (archived)](../plans/archive/2026-11-18-record-and-store-plan.md) |
| [0004](0004-storage-formats.md) | JSONL segments per writer, Parquet at seal, SQLite (WAL) index, DuckDB for analysis | Accepted | [master](../specs/2026-11-18-lean-rewrite-design.md); [record plan (archived)](../plans/archive/2026-11-18-record-and-store-plan.md) |
| [0005](0005-schema-versions-and-read-time-upgrades.md) | Every stored object carries `schema_version`; old data is upgraded on read, never rewritten | Accepted | [master](../specs/2026-11-18-lean-rewrite-design.md); [record plan (archived)](../plans/archive/2026-11-18-record-and-store-plan.md) |
| [0006](0006-importing-sandbox-runs.md) | Sandbox run folders import as records; absent fields stay absent and labels stay out | Accepted | [master](../specs/2026-11-18-lean-rewrite-design.md); [record plan (archived)](../plans/archive/2026-11-18-record-and-store-plan.md); [workspace port](../plans/2026-11-18-workspace-port-design.md) |
| [0007](0007-shared-leaf-packages.md) | Shared plumbing lives in `common` and vocabularies in `dictionaries`, two leaf packages every package may use | Accepted | [master](../specs/2026-11-18-lean-rewrite-design.md); [workspace port](../plans/2026-11-18-workspace-port-design.md) |
| [0008](0008-review-desk-is-event-sourced-on-the-record.md) | The review desk is event-sourced on the run record; decisions export as label candidates | Accepted; amended by 0011 and 0012 (gold only inside a signed gate round) | [master](../specs/2026-11-18-lean-rewrite-design.md); [review desk plan](../plans/2026-11-18-review-desk-plan.md) |
| [0009](0009-this-workspace-is-the-source-of-truth-for-schemas-and-scoring.md) | This workspace is the source of truth for extraction schemas and scoring alignment; the sandbox follows | Accepted | [gold gate](../plans/2026-12-03-gold-gate-and-subclass-schemas-design.md) |
| [0010](0010-core-schema-per-class-and-derived-schema-per-subclass.md) | A core schema per class and a derived schema per subclass, each in its own lineage | Accepted | [gold gate](../plans/2026-12-03-gold-gate-and-subclass-schemas-design.md) |
| [0011](0011-label-tiers-gold-ground-truth-silver.md) | Labels carry a tier (gold, ground truth, silver); rc.19 is a staged layer above the Hub | Accepted; amended by 0017 (transformed status words and ranks), 0026 (silver kept apart per result) and 0027 (a second source of ground truth) | [gold gate](../plans/2026-12-03-gold-gate-and-subclass-schemas-design.md) |
| [0012](0012-the-gold-gate-and-the-labeling-benchmark.md) | The gold gate: model review, a person on disagreements, a stratified blind audit, and a published benchmark | Accepted | [gold gate](../plans/2026-12-03-gold-gate-and-subclass-schemas-design.md) |
| [0013](0013-the-policy-file-is-the-graph.md) | One closed, hashed policy file is the engine's whole graph: routes are data evaluated by one evaluator, with no Python router and no runtime rule registry | Proposed | [engine plan](../plans/2026-12-02-engine-plan.md) |
| [0014](0014-no-patch-layer.md) | No layer patches workspace code at run time; a fix goes in the node that owns it, an experiment is a policy toggle with an owner, a test and an expiry | Proposed | [engine plan](../plans/2026-12-02-engine-plan.md) |
| [0017](0017-transformed-labels-from-expert-label-sets.md) | Labels a versioned transform derives from the MAUD and CUAD expert label sets form a `transformed` layer with a per-cell trace; two status words, `transformed_exact` (ground truth, ranked just above `staged`, its absences included) and `transformed_heuristic` (silver, ranked last until evaluated) | Accepted | [MAUD and CUAD](../plans/2026-12-04-merger-and-contract-schemas-from-maud-cuad-design.md); [its plan](../plans/2026-12-04-merger-and-contract-schemas-from-maud-cuad-plan.md) |
| [0018](0018-specialist-prompts-are-generated-from-the-core-schemas-and-field-contracts.md) | Specialist prompts are generated from the effective schema and the field contracts, ask for nothing else, and take nothing from the sandbox's prompts; `core_v1` is a candidate beside the default | Accepted | [core extraction schema](../plans/2026-12-03-core-extraction-schema-design.md) |
| [0019](0019-one-specialist-prompt-per-subclass-with-the-core-prompt-as-fallback.md) | One specialist prompt per subclass with only its own source lines; the class core prompt when the subclass is unknown | Accepted | [gold gate](../plans/2026-12-03-gold-gate-and-subclass-schemas-design.md) |
| [0021](0021-development-staging-main-promotion.md) | Work lands on `develop`, is promoted to `staging`, then to `main` by merge-commit PRs; CI enforces the path; one exact PR-description footer line is exempt from the guard | Accepted; amended by 0024 (semantic version tags) | none (this record is the design); process in [`promotion-flow.md`](../../.claude/rules/promotion-flow.md) |
| [0023](0023-review-feedback-drives-bot-rules-and-project-memory.md) | Review feedback is logged, and a regular round refines the bot rules and project memory from it | Proposed | none (governance: `.claude/rules/review-feedback.md`) |
| [0024](0024-semantic-versioning-and-a-changelog.md) | Releases are semantic versions (`vMAJOR.MINOR.PATCH`) recorded in `CHANGELOG.md`; `scripts/suggest_release.py` counts the changes since the last tag and suggests the next version | Accepted | none (this record is the design); process in [`promotion-flow.md`](../../.claude/rules/promotion-flow.md) |
| [0025](0025-one-command-surface-for-the-launcher-cli-tui-and-agents.md) | One `mailroom` command, owned by the launcher, over a registry where every command declares its effect class; the CLI, the TUI shell and the MCP gateway share its gates; `--json` envelope for agents; no model flags outside the run spec | Accepted | [launcher operator tools](../plans/2026-12-02-launcher-operator-tools-plan.md) |
| [0026](0026-label-tier-is-a-key-of-each-result.md) | The label tier is a key of each result (a trusted and a silver slice, never pooled); headlines, default views and the archive gate read gold and ground truth; overridden labels are flagged; evidence checks run on request | Accepted | [gold gate](../plans/2026-12-03-gold-gate-and-subclass-schemas-design.md) |
| [0027](0027-synthetic-claims-are-ground-truth-reported-by-source-corpus.md) | Synthetic claims (ideal-claims-machine) are ground truth from a dataset of their own; they may feed calibration and schema evidence and are always reported by source corpus; claim files are read by document role, a document with no role is standalone, and packages are a separate revision | Accepted | [synthetic claims source](../plans/2026-12-06-synthetic-claims-source-design.md) |
| [0028](0028-the-digital-forensics-expert-is-a-toggled-expert.md) | A sixth agent, the Digital Forensics Expert, triages claim attachments by document role, builds archive packages and owns a client-declared `other` class; it is a toggle, off by default, that adds to ADR-0027's scoring and never changes it; out-of-scope documents are counted apart and the toggle state is a key of each result | Proposed | [digital forensics expert](../plans/2026-12-06-digital-forensics-expert-design.md) |
| [0029](0029-live-runs-start-through-a-sandbox-bridge-before-the-engine.md) | The launcher's run commands are built before the engine; live runs start through a temporary `sandbox-bridge` backend that drives a pinned sandbox checkout and imports its folder, replaced by the `native` backend once the engine passes router replay | Proposed | [live-run launcher](../plans/2026-12-10-live-run-launcher-design.md) |

## Numbers taken on open branches

Take the next number free across every branch, not only `main` (as of 2026-12-04): 0015 and
0016 are reserved for the archive integration design
(`docs/plans/2026-12-03-archive-integration-design.md`, its step AR0), 0017 is the MAUD and CUAD transform layer
(above; written with that plan's Task 1), and 0018 and
0019 are the specialist prompt records of pull request #32, 0020 is
proposed by `docs/plans/2026-12-04-mailroom-mcp-gateway-design.md`, 0021 is the promotion
pipeline (above), 0022 is reserved by `docs/plans/2026-12-04-agent-development-loop-design.md`,
0023 and 0024 are taken by pull requests #73 and #74, 0025 is the launcher's command
surface (above), 0026 is the label tier as a result key (pull request #89, above), 0027 is synthetic claims
as ground truth (the synthetic claims source design, above), 0028 is the Digital Forensics Expert (its design, above), and 0029 is the live-run launcher's sandbox bridge (its design, above). Check the open pull requests before you take a number.

## Status values

An ADR's status is one of Proposed, Accepted, Deprecated or Superseded. A superseding ADR
names the one it replaces. The old one is marked, not deleted.
