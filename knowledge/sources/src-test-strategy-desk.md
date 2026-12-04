---
title: 'Test strategy: `mailroom_desk` (project 7)'
type: source
created: '2026-11-19'
updated: '2026-12-04'
status: draft
author: llm
generated: true
tags:
- repo-doc
- docs
bibkey: mailroomdojo-2026-test-strategy-desk
repo_path: docs/test-strategy-desk.md
relations:
- target: pkg-desk
  type: documents
  confidence: extracted
  because: package named in the doc's title or first paragraph
- target: pkg-record
  type: documents
  confidence: inferred
  because: package named in the doc's first lines, not its title or first paragraph
- target: planned-engine
  type: mentions
  confidence: inferred
  because: phrase 'the engine' appears 3 time(s); no import name
---

# Test strategy: `mailroom_desk` (project 7)

Repository path: `docs/test-strategy-desk.md` (at `5a056bf`).

First paragraph: What the review desk must prove, how each claim is tested, and which plan task owns the test. The design is `docs/adr/0008-review-desk-is-event-sourced-on-the-record.md`; the tasks are in `docs/plans/2026-11-18-review-desk-plan.md`. The bar is the record's (`docs/test-strategy-record.md`, "JJB's bar"): real behaviour and failure states, not one-off unit tests.

## Links (evidence in the repository)

- [[cfg-review]] (backticked repo path)
- [[pkg-desk]] (backticked repo path, names the package)
- [[pkg-labels]] (names the package)
- [[pkg-record]] (names the package)
- [[src-adr-0004-storage-formats]] (mentions ADR-0004)
- [[src-adr-0008-review-desk-is-event-sourced-on-the-record]] (backticked repo path)
- [[src-adr-0011-label-tiers-gold-ground-truth-silver]] (mentions ADR-0011)
- [[src-plans-2026-11-18-review-desk-plan]] (backticked repo path)
- [[src-test-strategy-record]] (backticked repo path)
