---
title: Decision slot
type: concept
created: '2026-11-18'
updated: '2026-12-07'
status: draft
author: llm
generated: true
tags:
- glossary-term
sources:
- '[[src-glossary]]'
---

# Decision slot

Glossary term from `docs/glossary.md`.

A place in the graph where a decision model may be consulted. The eight slots of mailroom #309 are sorter reviewer, archive gate, judge replacement, judge check, boss check, arbiter veto, closed-field resolver and field review. Each is off by default, has its own caps, and is switched on in a policy or run spec. Every slot call is recorded as a decision event.

Source line: docs/specs/2026-11-18-lean-rewrite-design.md (R10)

## Links (evidence in the repository)

- [[req-r10]] (glossary Source line names requirement)
- [[src-specs-2026-11-18-lean-rewrite-design]] (glossary Source line)
- [[term-event]] (glossary see-also)
- [[term-routing-policy]] (glossary see-also)
