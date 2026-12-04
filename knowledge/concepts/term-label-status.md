---
title: Label status
type: concept
created: '2026-11-18'
updated: '2026-12-04'
status: draft
author: llm
generated: true
tags:
- glossary-term
sources:
- '[[src-glossary]]'
---

# Label status

Glossary term from `docs/glossary.md`.

The status every ground-truth label keeps, with its source: gold, staged, hub, interim or near_gold. Gold gate decisions sit on top, the staged overlay cut just above the Hub, then Hub, interim and near_gold (ADR-0011). Each status belongs to one label tier: gold, ground truth (hub) or silver (staged, interim, near_gold). The label_statuses dictionary ranks them.

Source line: docs/specs/2026-11-18-lean-rewrite-design.md (R6, "Labels package"); docs/adr/0011-label-tiers-gold-ground-truth-silver.md

## Links (evidence in the repository)

- [[req-r6]] (glossary Source line names requirement)
- [[src-adr-0011-label-tiers-gold-ground-truth-silver]] (glossary Source line)
- [[src-specs-2026-11-18-lean-rewrite-design]] (glossary Source line)
- [[term-gold]] (glossary see-also)
- [[term-hub]] (glossary see-also)
- [[term-interim]] (glossary see-also)
- [[term-near-gold]] (glossary see-also)
