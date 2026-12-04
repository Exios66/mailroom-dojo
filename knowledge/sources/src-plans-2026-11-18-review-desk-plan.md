---
title: 'Project 7: the human review desk'
type: source
created: '2026-11-19'
updated: '2026-12-04'
status: draft
author: llm
generated: true
tags:
- repo-doc
- docs
bibkey: mailroomdojo-2026-plans-2026-11-18-review-desk-plan
repo_path: docs/plans/2026-11-18-review-desk-plan.md
relations:
- target: pkg-desk
  type: documents
  confidence: extracted
  because: package named in the doc's title or first paragraph
- target: planned-engine
  type: mentions
  confidence: inferred
  because: phrase 'the engine' appears 6 time(s); no import name
- target: planned-launcher
  type: mentions
  confidence: inferred
  because: phrase 'the launcher' appears 2 time(s); no import name
- target: req-r1
  type: serves
  confidence: extracted
  because: '''Serves ...'' line at the top of the doc'
- target: req-r10
  type: serves
  confidence: extracted
  because: '''Serves ...'' line at the top of the doc'
- target: req-r4
  type: serves
  confidence: extracted
  because: '''Serves ...'' line at the top of the doc'
- target: req-r5
  type: serves
  confidence: extracted
  because: '''Serves ...'' line at the top of the doc'
- target: req-r6
  type: serves
  confidence: extracted
  because: '''Serves ...'' line at the top of the doc'
- target: req-r7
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
- target: task-desk-d0
  type: defines
  confidence: extracted
  because: row in the plan's Tasks table
- target: task-desk-d1
  type: defines
  confidence: extracted
  because: row in the plan's Tasks table
- target: task-desk-d2
  type: defines
  confidence: extracted
  because: row in the plan's Tasks table
- target: task-desk-d3
  type: defines
  confidence: extracted
  because: row in the plan's Tasks table
- target: task-desk-d4
  type: defines
  confidence: extracted
  because: row in the plan's Tasks table
- target: task-desk-d5
  type: defines
  confidence: extracted
  because: row in the plan's Tasks table
- target: task-desk-d6
  type: defines
  confidence: extracted
  because: row in the plan's Tasks table
- target: task-desk-d7
  type: defines
  confidence: extracted
  because: row in the plan's Tasks table
---

# Project 7: the human review desk

Repository path: `docs/plans/2026-11-18-review-desk-plan.md` (at `8a54d80`).

First paragraph: Serves R1 (auditability, less human review), R4, R5, R6, R7, R8, R9 and R10 of `docs/specs/2026-11-18-lean-rewrite-design.md`. Package: `packages/desk/` (`mailroom_desk`). Decision record: `docs/adr/0008-review-desk-is-event-sourced-on-the-record.md`.

## Links (evidence in the repository)

- [[cfg-review]] (backticked repo path)
- [[pkg-desk]] (backticked repo path, names the package)
- [[pkg-labels]] (names the package)
- [[pkg-record]] (names the package)
- [[req-r1]] (requirement reference)
- [[req-r10]] (requirement reference)
- [[req-r4]] (requirement reference)
- [[req-r5]] (requirement reference)
- [[req-r6]] (requirement reference)
- [[req-r7]] (requirement reference)
- [[req-r8]] (requirement reference)
- [[req-r9]] (requirement reference)
- [[src-adr-0008-review-desk-is-event-sourced-on-the-record]] (backticked repo path, mentions ADR-0008)
- [[src-adr-0012-the-gold-gate-and-the-labeling-benchmark]] (mentions ADR-0012)
- [[src-plans-2026-12-03-gold-gate-and-subclass-schemas-design]] (backticked repo path)
- [[src-plans-readme]] (backticked repo path)
- [[src-specs-2026-11-18-lean-rewrite-design]] (backticked repo path)
- [[src-test-strategy-desk]] (backticked repo path)
