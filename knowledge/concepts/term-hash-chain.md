---
title: Hash chain
type: concept
created: '2026-11-18'
updated: '2026-12-04'
status: draft
author: llm
generated: true
tags:
- glossary-term
sources:
- '[[src-glossary]]'
---

# Hash chain

Glossary term from `docs/glossary.md`.

Each document has its own chain of events within a run: `seq` starts at 0, the first event's `prev_hash` is GENESIS (64 zeros), and each event's `hash` is the SHA-256 of the canonical JSON of every field except `hash`. Documents processed in parallel never wait on a shared chain lock.

Source line: docs/adr/0002-per-document-hash-chains-and-chained-seals.md

## Links (evidence in the repository)

- [[src-adr-0002-per-document-hash-chains-and-chained-seals]] (glossary Source line)
- [[term-event]] (glossary see-also)
- [[term-seal]] (glossary see-also)
