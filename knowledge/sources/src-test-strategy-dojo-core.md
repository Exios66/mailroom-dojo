---
title: 'Test strategy: `mailroom_dojo` scoring core'
type: source
created: '2026-11-18'
updated: '2026-12-11'
status: draft
author: llm
generated: true
tags:
- repo-doc
- docs
bibkey: mailroomdojo-2026-test-strategy-dojo-core
repo_path: docs/test-strategy-dojo-core.md
relations:
- target: pkg-dojo
  type: documents
  confidence: extracted
  because: package named in the doc's title or first paragraph
- target: planned-launcher
  type: mentions
  confidence: inferred
  because: phrase 'the launcher' appears 1 time(s); no import name
---

# Test strategy: `mailroom_dojo` scoring core

Repository path: `docs/test-strategy-dojo-core.md` (at `d52856f1`).

First paragraph: What the Dojo core must prove, how each claim is tested and where the test lives. The plan is `docs/plans/2026-11-18-dojo-scoring-core-plan.md`; the port inventory is `docs/plans/2026-11-18-dojo-scoring-port-inventory.md`. This file covers task A (profile, values, normalization, scalar scorers, scorer registry, similarity backend, CMS plug-in); tasks B and C and chunk D1 (statistics) add their sections.

## Links (evidence in the repository)

- [[cfg-backends]] (backticked repo path)
- [[cfg-prices]] (backticked repo path)
- [[pkg-dojo]] (backticked repo path, names the package)
- [[pkg-labels]] (names the package)
- [[pkg-record]] (names the package)
- [[req-r4]] (requirement reference)
- [[req-r9]] (requirement reference)
- [[src-adr-0010-core-schema-per-class-and-derived-schema-per-subclass]] (mentions ADR-0010)
- [[src-adr-0011-label-tiers-gold-ground-truth-silver]] (mentions ADR-0011)
- [[src-adr-0026-label-tier-is-a-key-of-each-result]] (mentions ADR-0026)
- [[src-packages-dojo-docs-golden-parity]] (backticked repo path)
- [[src-packages-dojo-docs-score-changelog]] (backticked repo path)
- [[src-plans-2026-11-18-dojo-d2-measures-plan]] (backticked repo path)
- [[src-plans-2026-11-18-dojo-scoring-core-plan]] (backticked repo path)
- [[src-plans-2026-11-18-dojo-scoring-port-inventory]] (backticked repo path)
- [[src-plans-2026-11-18-workspace-port-design]] (backticked repo path)
- [[src-plans-2026-12-03-gold-gate-and-subclass-schemas-plan]] (backticked repo path)
- [[src-plans-2026-12-04-merger-and-contract-schemas-from-maud-cuad-plan]] (backticked repo path)
