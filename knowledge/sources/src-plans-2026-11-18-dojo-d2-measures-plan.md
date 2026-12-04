---
title: 'Plan: Dojo D2, `Measure` and the metric table'
type: source
created: '2026-11-19'
updated: '2026-12-04'
status: draft
author: llm
generated: true
tags:
- repo-doc
- docs
bibkey: mailroomdojo-2026-plans-2026-11-18-dojo-d2-measures-plan
repo_path: docs/plans/2026-11-18-dojo-d2-measures-plan.md
relations:
- target: pkg-dojo
  type: documents
  confidence: extracted
  because: package named in the doc's title or first paragraph
---

# Plan: Dojo D2, `Measure` and the metric table

Repository path: `docs/plans/2026-11-18-dojo-d2-measures-plan.md` (at `35e744a`).

First paragraph: Date: 2026-11-18. Package: `packages/dojo` (`mailroom_dojo.measures`). Branch: `port/d2-measures`. Chunk 2 of the workspace port design (`docs/plans/2026-11-18-workspace-port-design.md`, section 6): "D2 headline registry metrics in one flat table, and `Measure`". Gate: every old registry id and every metric the old `scores.json` emits is in the table with the same meaning (or an intended change), and every live agent has a `default_view` or a null with a reason.

## Links (evidence in the repository)

- [[pkg-dojo]] (backticked repo path, names the package)
- [[req-r2]] (requirement reference)
- [[src-adr-0011-label-tiers-gold-ground-truth-silver]] (mentions ADR-0011)
- [[src-adr-0012-the-gold-gate-and-the-labeling-benchmark]] (mentions ADR-0012)
- [[src-plans-2026-11-18-workspace-port-design]] (backticked repo path)
- [[src-plans-2026-12-03-core-extraction-schema-design]] (backticked repo path)
- [[src-plans-2026-12-03-core-extraction-schema-plan]] (backticked repo path)
- [[src-plans-2026-12-03-gold-gate-and-subclass-schemas-design]] (backticked repo path)
- [[src-plans-readme]] (backticked repo path)
- [[src-test-strategy-dojo-core]] (backticked repo path)
