# Architecture decision records

Each record (ADR) explains one decision behind this workspace. It states the context, the options
weighed, the decision and its consequences. 0001 to 0006 cover the `mailroom_record` package,
0007 the shared leaf packages, 0008 the review desk, and 0009 to 0012 the design pivots of
2026-12-03 (source of truth, schema lineages, label tiers and the gold gate), and 0018 and 0019
the specialist prompts built from the core schemas (0013 to 0017 are reserved or taken by other work).

The decisions come from the master design, `docs/specs/2026-11-18-lean-rewrite-design.md`, and
the designs in `docs/plans/`. `docs/plans/README.md` says which design is current.

## Records

| ADR | Decision | Status |
|:---|:---|:---|
| [0001](0001-event-log-is-the-only-truth.md) | The append-only event log is the only source of truth; the index and column files are derived | Accepted |
| [0002](0002-per-document-hash-chains-and-chained-seals.md) | One hash chain per document, committed by chained seals | Accepted |
| [0003](0003-content-addressed-blobs-with-tombstones.md) | Content lives in compressed, content-addressed blobs; deletion leaves a tombstone | Accepted |
| [0004](0004-storage-formats.md) | JSONL segments per writer, Parquet at seal, SQLite (WAL) index, DuckDB for analysis | Accepted |
| [0005](0005-schema-versions-and-read-time-upgrades.md) | Every stored object carries `schema_version`; old data is upgraded on read, never rewritten | Accepted |
| [0006](0006-importing-sandbox-runs.md) | Sandbox run folders import as records; absent fields stay absent and labels stay out | Accepted |
| [0007](0007-shared-leaf-packages.md) | Shared plumbing lives in `common` and vocabularies in `dictionaries`, two leaf packages every package may use | Accepted |
| [0008](0008-review-desk-is-event-sourced-on-the-record.md) | The review desk is event-sourced on the run record; decisions export as label candidates | Accepted; amended by 0011 and 0012 (gold only inside a signed gate round) |
| [0009](0009-this-workspace-is-the-source-of-truth-for-schemas-and-scoring.md) | This workspace is the source of truth for extraction schemas and scoring alignment; the sandbox follows | Accepted |
| [0010](0010-core-schema-per-class-and-derived-schema-per-subclass.md) | A core schema per class and a derived schema per subclass, each in its own lineage | Accepted |
| [0011](0011-label-tiers-gold-ground-truth-silver.md) | Labels carry a tier (gold, ground truth, silver); rc.19 is a staged layer above the Hub | Accepted |
| [0012](0012-the-gold-gate-and-the-labeling-benchmark.md) | The gold gate: model review, a person on disagreements, a stratified blind audit, and a published benchmark | Accepted |
| [0018](0018-specialist-prompts-are-generated-from-the-core-schemas-and-field-contracts.md) | Specialist prompts are generated from the effective schema and the field contracts, ask for nothing else, and take nothing from the sandbox's prompts; `core_v1` is a candidate beside the default | Proposed |
| [0019](0019-one-specialist-prompt-per-subclass-with-the-core-prompt-as-fallback.md) | One specialist prompt per subclass with only its own source lines; the class core prompt when the subclass is unknown | Proposed |

## Status values

An ADR's status is one of Proposed, Accepted, Deprecated or Superseded. A superseding ADR
names the one it replaces. The old one is marked, not deleted.
