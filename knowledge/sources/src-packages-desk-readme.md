---
title: mailroom-desk
type: source
created: '2026-11-19'
updated: '2026-12-04'
status: draft
author: llm
generated: true
tags:
- repo-doc
- packages
bibkey: mailroomdojo-2026-packages-desk-readme
repo_path: packages/desk/README.md
relations:
- target: pkg-desk
  type: documents
  confidence: extracted
  because: doc lives in packages/desk/
- target: planned-engine
  type: mentions
  confidence: inferred
  because: phrase 'the engine' appears 1 time(s); no import name
---

# mailroom-desk

Repository path: `packages/desk/README.md` (at `90651bc`).

Status line: tasks D1 (models, review policy, reviewer registry, `enqueue`, the queue fold), D2

First paragraph: The human review desk of the Mailroom (`mailroom_desk`), event-sourced on the run record (ADR-0008, plan `docs/plans/2026-11-18-review-desk-plan.md`). Documents enter review by configured rules; the queue is a fold over each document's `review` events, so the desk stores nothing beside the record. It imports `mailroom_record` and `mailroom_labels` and nothing else of the workspace, and names no document class, field or pipeline node.

## Links (evidence in the repository)

- [[pkg-desk]] (names the package)
- [[pkg-labels]] (names the package)
- [[pkg-record]] (names the package)
- [[req-r1]] (requirement reference)
- [[src-adr-0008-review-desk-is-event-sourced-on-the-record]] (mentions ADR-0008)
- [[src-adr-0011-label-tiers-gold-ground-truth-silver]] (mentions ADR-0011)
- [[src-plans-2026-11-18-review-desk-plan]] (backticked repo path)
- [[src-test-strategy-desk]] (backticked repo path)
