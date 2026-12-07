---
title: Label snapshot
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

# Label snapshot

Glossary term from `docs/glossary.md`.

A committed, versioned file set of labels with a manifest hash. A run records the snapshot it was scored against, so a score is tied to the exact labels. A snapshot is checked against the dataset's content hashes and the closed label vocabularies before it is used; a document whose content hash does not match is flagged as unverified.

Source line: docs/specs/2026-11-18-lean-rewrite-design.md (R6, "Labels package")

## Links (evidence in the repository)

- [[req-r6]] (glossary Source line names requirement)
- [[src-specs-2026-11-18-lean-rewrite-design]] (glossary Source line)
- [[term-closed-label]] (glossary see-also)
- [[term-label-status]] (glossary see-also)
