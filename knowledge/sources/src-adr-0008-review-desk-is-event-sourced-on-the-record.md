---
title: 'ADR-0008: The review desk is event-sourced on the run record'
type: source
created: '2026-11-19'
updated: '2026-12-04'
status: draft
author: llm
generated: true
tags:
- repo-doc
- docs
bibkey: mailroomdojo-2026-adr-0008-review-desk-is-event-sourced-on-the-record
repo_path: docs/adr/0008-review-desk-is-event-sourced-on-the-record.md
relations:
- target: planned-engine
  type: mentions
  confidence: inferred
  because: phrase 'the engine' appears 3 time(s); no import name
---

# ADR-0008: The review desk is event-sourced on the run record

Repository path: `docs/adr/0008-review-desk-is-event-sourced-on-the-record.md` (at `551bcad`).

Status line: Accepted; amended 2026-12-03 by ADR-0011 and ADR-0012 (a desk decision is gold only

First paragraph: **Status:** Accepted; amended 2026-12-03 by ADR-0011 and ADR-0012 (a desk decision is gold only inside a signed gold gate round; any other desk decision exports as a silver label candidate) **Date:** 2026-11-18 **Deciders:** JJB (requirement: the human review tray is managed from this workspace alone, as its own node, enhanced beyond the previous pipeline) **Design:** [the master design](../specs/2026-11-18-lean-rewrite-design.md); plan...

## Links (evidence in the repository)

- [[cfg-review]] (backticked repo path)
- [[src-adr-0001-event-log-is-the-only-truth]] (mentions ADR-0001)
- [[src-adr-0011-label-tiers-gold-ground-truth-silver]] (mentions ADR-0011)
- [[src-adr-0012-the-gold-gate-and-the-labeling-benchmark]] (mentions ADR-0012)
- [[src-plans-2026-11-18-review-desk-plan]] (markdown link)
- [[src-specs-2026-11-18-lean-rewrite-design]] (markdown link)
