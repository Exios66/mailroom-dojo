---
title: Label status
type: concept
created: '2026-11-18'
updated: '2026-12-08'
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

The status every ground-truth label keeps, with its source: gold, transformed_exact, staged, hub, interim, near_gold or transformed_heuristic. Gold gate decisions sit on top, then exact transformed labels (derived with no judgement from the MAUD and CUAD expert labels, ADR-0017), the staged overlay cut just above the Hub, then Hub, interim and near_gold (ADR-0011), and heuristic transformed labels last. Each status belongs to one label tier: gold, ground truth (hub, transformed_exact) or...

Source line: docs/specs/2026-11-18-lean-rewrite-design.md (R6, "Labels package"); docs/adr/0011-label-tiers-gold-ground-truth-silver.md; docs/adr/0017-transformed-labels-from-expert-label-sets.md

## Links (evidence in the repository)

- [[req-r6]] (glossary Source line names requirement)
- [[src-adr-0011-label-tiers-gold-ground-truth-silver]] (glossary Source line)
- [[src-adr-0017-transformed-labels-from-expert-label-sets]] (glossary Source line)
- [[src-specs-2026-11-18-lean-rewrite-design]] (glossary Source line)
- [[term-gold]] (glossary see-also)
- [[term-hub]] (glossary see-also)
- [[term-interim]] (glossary see-also)
- [[term-near-gold]] (glossary see-also)
