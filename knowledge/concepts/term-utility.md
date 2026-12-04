---
title: Utility
type: concept
created: '2026-11-18'
updated: '2026-11-18'
status: draft
author: llm
generated: true
tags:
- glossary-term
sources:
- '[[src-glossary]]'
---

# Utility

Glossary term from `docs/glossary.md`.

The per-document value a run is compared on. A correct archive is worth its extraction score; by default a review is worth -0.25, a wrong archive, a crash or a judge error -1.0, and an unscorable archive 0. The weights are set per study. A prompt or policy variant is kept on whole-pipeline utility and the wrong-archive rate at a fixed review rate.

Source line: local-mailroom-sandbox src/mailroom_sandbox/autoresearch/scoring.py; docs/specs/2026-11-18-lean-rewrite-design.md ("Prompt optimization")

## Links (evidence in the repository)

- [[src-specs-2026-11-18-lean-rewrite-design]] (glossary Source line)
- [[term-review-rate]] (glossary see-also)
- [[term-wrong-archive]] (glossary see-also)
