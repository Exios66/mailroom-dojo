---
title: Label slice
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

# Label slice

Glossary term from `docs/glossary.md`.

The part of a metric's results that rests on one group of label tiers. A result is keyed by its metric id and its slice: trusted (gold, ground truth or both) or silver. A measure that pools silver with gold or ground truth is refused. Headlines, default views and the archive gate show the trusted slice only; the silver slice is reported beside it under its tier, never in its place.

Source line: docs/adr/0026-label-tier-is-a-key-of-each-result.md

## Links (evidence in the repository)

- [[src-adr-0026-label-tier-is-a-key-of-each-result]] (glossary Source line)
- [[term-gold]] (glossary see-also)
- [[term-label-status]] (glossary see-also)
