---
title: Review bin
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

# Review bin

Glossary term from `docs/glossary.md`.

Where the pipeline parks a document for a person to review, with at least one review cause attached. Today the pipeline also parks a document whose provider errors outlast the transient retry budget (cause transient_exhausted). The new engine must not: no document is parked because of a provider outage (spec R1); documents wait in the queue instead.

Source line: llm-mailroom src/pipeline/bins.py (park_for_review) and src/pipeline/reconsideration.py; docs/specs/2026-11-18-lean-rewrite-design.md ("Failure handling")

## Links (evidence in the repository)

- [[src-specs-2026-11-18-lean-rewrite-design]] (glossary Source line)
- [[term-closed-label]] (glossary see-also)
- [[term-review-rate]] (glossary see-also)
