---
title: Run record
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

# Run record

Glossary term from `docs/glossary.md`.

The contract between the parts of the workspace: an append-only, hash-chained log of every step of a run, plus the blobs it references. It holds the run (id, kind, backend, policy name and hash, prompt set, agent-to-model map, label snapshot ids, draw, caps, who signed it), its events, its blobs and each document's version chain. The engine and launcher write it; the Dojo reads only it. The event log is the only source of truth; every index is derived from it.

Source line: docs/specs/2026-11-18-lean-rewrite-design.md ("The run record and store"); docs/adr/0001-event-log-is-the-only-truth.md

## Links (evidence in the repository)

- [[src-adr-0001-event-log-is-the-only-truth]] (glossary Source line)
- [[src-specs-2026-11-18-lean-rewrite-design]] (glossary Source line)
- [[term-blob]] (glossary see-also)
- [[term-event]] (glossary see-also)
- [[term-hash-chain]] (glossary see-also)
- [[term-seal]] (glossary see-also)
