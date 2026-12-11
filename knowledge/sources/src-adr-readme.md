---
title: Architecture decision records
type: source
created: '2026-11-18'
updated: '2026-12-08'
status: draft
author: llm
generated: true
tags:
- repo-doc
- docs
bibkey: mailroomdojo-2026-adr-readme
repo_path: docs/adr/README.md
relations:
- target: pkg-record
  type: documents
  confidence: extracted
  because: package named in the doc's title or first paragraph
- target: planned-launcher
  type: mentions
  confidence: inferred
  because: phrase 'the launcher' appears 3 time(s); no import name
---

# Architecture decision records

Repository path: `docs/adr/README.md` (at `d52856f1`).

First paragraph: Each record (ADR) explains one decision behind this workspace. It states the context, the options weighed, the decision and its consequences. 0001 to 0006 cover the `mailroom_record` package, 0007 the shared leaf packages, 0008 the review desk, 0009 to 0012 the design pivots of 2026-12-03 (source of truth, schema lineages, label tiers and the gold gate), 0013 and 0014 the engine (project 5), 0017 the transformed labels derived from the MAUD and CUAD expert label sets, 0018 and 0019 the...

## Links (evidence in the repository)

- [[pkg-record]] (names the package)
- [[src-adr-0001-event-log-is-the-only-truth]] (markdown link)
- [[src-adr-0002-per-document-hash-chains-and-chained-seals]] (markdown link)
- [[src-adr-0003-content-addressed-blobs-with-tombstones]] (markdown link)
- [[src-adr-0004-storage-formats]] (markdown link)
- [[src-adr-0005-schema-versions-and-read-time-upgrades]] (markdown link)
- [[src-adr-0006-importing-sandbox-runs]] (markdown link)
- [[src-adr-0007-shared-leaf-packages]] (markdown link)
- [[src-adr-0008-review-desk-is-event-sourced-on-the-record]] (markdown link)
- [[src-adr-0009-this-workspace-is-the-source-of-truth-for-schemas-and-scoring]] (markdown link)
- [[src-adr-0010-core-schema-per-class-and-derived-schema-per-subclass]] (markdown link)
- [[src-adr-0011-label-tiers-gold-ground-truth-silver]] (markdown link)
- [[src-adr-0012-the-gold-gate-and-the-labeling-benchmark]] (markdown link)
- [[src-adr-0013-the-policy-file-is-the-graph]] (markdown link)
- [[src-adr-0014-no-patch-layer]] (markdown link)
- [[src-adr-0017-transformed-labels-from-expert-label-sets]] (markdown link)
- [[src-adr-0018-specialist-prompts-are-generated-from-the-core-schemas-and-field-contracts]] (markdown link)
- [[src-adr-0019-one-specialist-prompt-per-subclass-with-the-core-prompt-as-fallback]] (markdown link)
- [[src-adr-0021-development-staging-main-promotion]] (markdown link)
- [[src-adr-0023-review-feedback-drives-bot-rules-and-project-memory]] (markdown link)
- [[src-adr-0024-semantic-versioning-and-a-changelog]] (markdown link)
- [[src-adr-0025-one-command-surface-for-the-launcher-cli-tui-and-agents]] (markdown link)
- [[src-adr-0026-label-tier-is-a-key-of-each-result]] (markdown link)
- [[src-adr-0027-synthetic-claims-are-ground-truth-reported-by-source-corpus]] (markdown link, mentions ADR-0027)
- [[src-adr-0028-the-digital-forensics-expert-is-a-toggled-expert]] (markdown link)
- [[src-changelog]] (backticked repo path)
- [[src-claude-rules-promotion-flow]] (markdown link)
- [[src-claude-rules-review-feedback]] (backticked repo path)
- [[src-plans-2026-11-18-review-desk-plan]] (markdown link)
- [[src-plans-2026-11-18-workspace-port-design]] (markdown link)
- [[src-plans-2026-12-02-engine-plan]] (markdown link)
- [[src-plans-2026-12-02-launcher-operator-tools-plan]] (markdown link)
- [[src-plans-2026-12-03-archive-integration-design]] (backticked repo path)
- [[src-plans-2026-12-03-core-extraction-schema-design]] (markdown link)
- [[src-plans-2026-12-03-gold-gate-and-subclass-schemas-design]] (markdown link)
- [[src-plans-2026-12-04-agent-development-loop-design]] (backticked repo path)
- [[src-plans-2026-12-04-mailroom-mcp-gateway-design]] (backticked repo path)
- [[src-plans-2026-12-04-merger-and-contract-schemas-from-maud-cuad-design]] (markdown link)
- [[src-plans-2026-12-04-merger-and-contract-schemas-from-maud-cuad-plan]] (markdown link)
- [[src-plans-2026-12-06-digital-forensics-expert-design]] (markdown link)
- [[src-plans-2026-12-06-synthetic-claims-source-design]] (markdown link)
- [[src-plans-archive-2026-11-18-record-and-store-plan]] (markdown link)
- [[src-plans-readme]] (backticked repo path)
- [[src-specs-2026-11-18-lean-rewrite-design]] (backticked repo path, markdown link)
