---
title: Seal
type: concept
created: '2026-11-18'
updated: '2026-12-06'
status: draft
author: llm
generated: true
tags:
- glossary-term
sources:
- '[[src-glossary]]'
---

# Seal

Glossary term from `docs/glossary.md`.

A record that commits the head of every document chain in a run, the list of documents and the event count, chained to the previous seal. Experiment runs seal once at the end; service periods seal on a timer. Verification recomputes chains and seals, so an edited or deleted event, a deleted document or a cut tail fails.

Source line: docs/adr/0002-per-document-hash-chains-and-chained-seals.md

## Links (evidence in the repository)

- [[src-adr-0002-per-document-hash-chains-and-chained-seals]] (glossary Source line)
- [[term-hash-chain]] (glossary see-also)
