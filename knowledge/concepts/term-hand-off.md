---
title: Hand-off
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

# Hand-off

Glossary term from `docs/glossary.md`.

A typed envelope passed along an edge of the engine's graph: what the sender did, its confidence, references to the blobs it produced, and what it asks of the receiver. Every hand-off is an event in the run record, which is what makes behavior scorable.

Source line: docs/specs/2026-11-18-lean-rewrite-design.md ("Agents and handoffs")

## Links (evidence in the repository)

- [[src-specs-2026-11-18-lean-rewrite-design]] (glossary Source line)
- [[term-event]] (glossary see-also)
- [[term-sorter]] (glossary see-also)
