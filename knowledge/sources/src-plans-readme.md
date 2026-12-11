---
title: 'Designs and plans: what is current'
type: source
created: '2026-12-04'
updated: '2026-12-09'
status: draft
author: llm
generated: true
tags:
- repo-doc
- docs
bibkey: mailroomdojo-2026-plans-readme
repo_path: docs/plans/README.md
relations:
- target: planned-launcher
  type: mentions
  confidence: inferred
  because: phrase 'the launcher' appears 1 time(s); no import name
---

# Designs and plans: what is current

Repository path: `docs/plans/README.md` (at `d52856f1`).

First paragraph: Read this before any design or plan in this folder. A document amended by a later one carries a note at its top; where the two differ, the later one wins. Decision records are in `docs/adr/`; each design and plan names its records on a **Decision records** line under its title, and each record names its design on a **Design** line (`docs/adr/README.md`, "Links between records and designs"). Documents that no longer guide any work are in `archive/` (below).

## Links (evidence in the repository)

- [[cfg-prompts]] (backticked repo path)
- [[pkg-record]] (names the package)
- [[req-r1]] (requirement reference)
- [[req-r10]] (requirement reference)
- [[req-r2]] (requirement reference)
- [[req-r3]] (requirement reference)
- [[req-r4]] (requirement reference)
- [[req-r5]] (requirement reference)
- [[req-r6]] (requirement reference)
- [[req-r7]] (requirement reference)
- [[req-r8]] (requirement reference)
- [[req-r9]] (requirement reference)
- [[src-adr-0001-event-log-is-the-only-truth]] (mentions ADR-0001)
- [[src-adr-0006-importing-sandbox-runs]] (markdown link, mentions ADR-0006)
- [[src-adr-0007-shared-leaf-packages]] (markdown link, mentions ADR-0007)
- [[src-adr-0008-review-desk-is-event-sourced-on-the-record]] (markdown link, mentions ADR-0008)
- [[src-adr-0009-this-workspace-is-the-source-of-truth-for-schemas-and-scoring]] (markdown link, mentions ADR-0009)
- [[src-adr-0010-core-schema-per-class-and-derived-schema-per-subclass]] (markdown link, mentions ADR-0010)
- [[src-adr-0011-label-tiers-gold-ground-truth-silver]] (markdown link, mentions ADR-0011)
- [[src-adr-0012-the-gold-gate-and-the-labeling-benchmark]] (markdown link, mentions ADR-0012)
- [[src-adr-0013-the-policy-file-is-the-graph]] (markdown link, mentions ADR-0013)
- [[src-adr-0014-no-patch-layer]] (markdown link, mentions ADR-0014)
- [[src-adr-0017-transformed-labels-from-expert-label-sets]] (markdown link, mentions ADR-0017)
- [[src-adr-0018-specialist-prompts-are-generated-from-the-core-schemas-and-field-contracts]] (markdown link, mentions ADR-0018)
- [[src-adr-0019-one-specialist-prompt-per-subclass-with-the-core-prompt-as-fallback]] (markdown link, mentions ADR-0019)
- [[src-adr-0021-development-staging-main-promotion]] (markdown link, mentions ADR-0021)
- [[src-adr-0024-semantic-versioning-and-a-changelog]] (markdown link, mentions ADR-0024)
- [[src-adr-0025-one-command-surface-for-the-launcher-cli-tui-and-agents]] (markdown link, mentions ADR-0025)
- [[src-adr-0026-label-tier-is-a-key-of-each-result]] (markdown link, mentions ADR-0026)
- [[src-adr-0027-synthetic-claims-are-ground-truth-reported-by-source-corpus]] (markdown link, mentions ADR-0027)
- [[src-adr-0028-the-digital-forensics-expert-is-a-toggled-expert]] (markdown link, mentions ADR-0028)
- [[src-adr-readme]] (backticked repo path)
- [[src-packages-record-readme]] (backticked repo path)
- [[src-plans-2026-11-18-dojo-d2-measures-plan]] (backticked repo path)
- [[src-plans-2026-11-18-dojo-scoring-core-plan]] (backticked repo path)
- [[src-plans-2026-11-18-dojo-scoring-port-inventory]] (backticked repo path)
- [[src-plans-2026-11-18-labels-plan]] (backticked repo path)
- [[src-plans-2026-11-18-launcher-inventory]] (backticked repo path)
- [[src-plans-2026-11-18-review-desk-plan]] (backticked repo path)
- [[src-plans-2026-11-18-workspace-port-design]] (backticked repo path)
- [[src-plans-2026-11-18-workspace-port-inventory]] (backticked repo path)
- [[src-plans-2026-12-02-engine-plan]] (backticked repo path)
- [[src-plans-2026-12-02-launcher-operator-tools-plan]] (backticked repo path)
- [[src-plans-2026-12-03-archive-integration-design]] (backticked repo path)
- [[src-plans-2026-12-03-core-extraction-schema-design]] (backticked repo path)
- [[src-plans-2026-12-03-core-extraction-schema-plan]] (backticked repo path)
- [[src-plans-2026-12-03-design-integration]] (backticked repo path)
- [[src-plans-2026-12-03-gold-gate-and-subclass-schemas-design]] (backticked repo path)
- [[src-plans-2026-12-03-gold-gate-and-subclass-schemas-plan]] (backticked repo path)
- [[src-plans-2026-12-03-threshold-method-design]] (backticked repo path)
- [[src-plans-2026-12-03-threshold-method-plan]] (backticked repo path)
- [[src-plans-2026-12-04-agent-development-loop-design]] (backticked repo path)
- [[src-plans-2026-12-04-judge-band-per-class-design]] (backticked repo path)
- [[src-plans-2026-12-04-mailroom-mcp-gateway-design]] (backticked repo path)
- [[src-plans-2026-12-04-merger-and-contract-schemas-from-maud-cuad-design]] (backticked repo path)
- [[src-plans-2026-12-04-merger-and-contract-schemas-from-maud-cuad-plan]] (backticked repo path)
- [[src-plans-2026-12-04-predecessor-lessons-design]] (backticked repo path)
- [[src-plans-2026-12-05-field-risk-routing-design]] (backticked repo path)
- [[src-plans-2026-12-05-field-risk-routing-plan]] (backticked repo path)
- [[src-plans-2026-12-06-digital-forensics-expert-design]] (backticked repo path)
- [[src-plans-2026-12-06-synthetic-claims-source-design]] (backticked repo path)
- [[src-plans-2026-12-07-first-production-release-plan]] (backticked repo path)
- [[src-plans-archive-2026-11-18-record-and-store-plan]] (backticked repo path)
- [[src-specs-2026-11-18-lean-rewrite-design]] (backticked repo path)
- [[src-test-strategy-record]] (backticked repo path)
