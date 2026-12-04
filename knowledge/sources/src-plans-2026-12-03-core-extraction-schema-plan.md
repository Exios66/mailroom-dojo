---
title: 'Plan: core extraction schema and field admission'
type: source
created: '2026-12-04'
updated: '2026-12-04'
status: draft
author: llm
generated: true
tags:
- repo-doc
- docs
bibkey: mailroomdojo-2026-plans-2026-12-03-core-extraction-schema-plan
repo_path: docs/plans/2026-12-03-core-extraction-schema-plan.md
relations:
- target: pkg-dojo
  type: documents
  confidence: inferred
  because: package named in the doc's first lines, not its title or first paragraph
- target: pkg-labels
  type: documents
  confidence: inferred
  because: package named in the doc's first lines, not its title or first paragraph
- target: planned-engine
  type: mentions
  confidence: inferred
  because: phrase 'the engine' appears 9 time(s); no import name
- target: planned-launcher
  type: mentions
  confidence: inferred
  because: phrase 'the launcher' appears 2 time(s); no import name
- target: req-r2
  type: serves
  confidence: extracted
  because: '''Serves ...'' line at the top of the doc'
- target: req-r4
  type: serves
  confidence: extracted
  because: '''Serves ...'' line at the top of the doc'
- target: req-r6
  type: serves
  confidence: extracted
  because: '''Serves ...'' line at the top of the doc'
- target: req-r8
  type: serves
  confidence: extracted
  because: '''Serves ...'' line at the top of the doc'
- target: req-r9
  type: serves
  confidence: extracted
  because: '''Serves ...'' line at the top of the doc'
---

# Plan: core extraction schema and field admission

Repository path: `docs/plans/2026-12-03-core-extraction-schema-plan.md` (at `551bcad`).

First paragraph: **Decision records:** [ADR-0009](../adr/0009-this-workspace-is-the-source-of-truth-for-schemas-and-scoring.md), [ADR-0010](../adr/0010-core-schema-per-class-and-derived-schema-per-subclass.md), [ADR-0011](../adr/0011-label-tiers-gold-ground-truth-silver.md).

## Links (evidence in the repository)

- [[cfg-clients-mailroom-dataset]] (backticked repo path)
- [[labels-near-gold-2026-11-17]] (backticked repo path)
- [[pkg-dojo]] (backticked repo path, names the package)
- [[pkg-labels]] (backticked repo path, names the package)
- [[pkg-record]] (names the package)
- [[req-r2]] (requirement reference)
- [[req-r4]] (requirement reference)
- [[req-r6]] (requirement reference)
- [[req-r8]] (requirement reference)
- [[req-r9]] (requirement reference)
- [[src-adr-0009-this-workspace-is-the-source-of-truth-for-schemas-and-scoring]] (markdown link, mentions ADR-0009)
- [[src-adr-0010-core-schema-per-class-and-derived-schema-per-subclass]] (markdown link, mentions ADR-0010)
- [[src-adr-0011-label-tiers-gold-ground-truth-silver]] (markdown link, mentions ADR-0011)
- [[src-claude-rules-evidence-contract]] (backticked repo path)
- [[src-claude-rules-orchestration]] (backticked repo path)
- [[src-packages-dojo-docs-score-changelog]] (backticked repo path)
- [[src-plans-2026-12-03-core-extraction-schema-design]] (backticked repo path)
- [[src-plans-2026-12-03-gold-gate-and-subclass-schemas-design]] (backticked repo path)
- [[src-plans-readme]] (backticked repo path)
- [[src-specs-2026-11-18-lean-rewrite-design]] (backticked repo path)
- [[src-test-strategy-dojo-core]] (backticked repo path)
- [[src-test-strategy-labels]] (backticked repo path)
