---
title: Stage gate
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

# Stage gate

Glossary term from `docs/glossary.md`.

The proof gate that ends a build stage and must pass before the next stage is trusted; for stage 1, the stored runs import cleanly, every chain verifies and both trace commands work. It runs end to end on the stored runs, in a script rather than in pytest.

Source line: docs/specs/2026-11-18-lean-rewrite-design.md ("Build order and proof gates"); docs/test-strategy-record.md

## Links (evidence in the repository)

- [[src-specs-2026-11-18-lean-rewrite-design]] (glossary Source line)
- [[src-test-strategy-record]] (glossary Source line)
