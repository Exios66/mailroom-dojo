---
title: Scorable field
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

# Scorable field

Glossary term from `docs/glossary.md`.

A field with a ground-truth label the Dojo can score an extraction against. A document archived with fewer labelled fields than the gate's minimum is an unscorable archive: no score is trusted and it is left out of the wrong-archive rate. Coverage (scorable documents and fields per class, by label status) is a first-class report.

Source line: local-mailroom-sandbox src/mailroom_sandbox/job/gate.py; docs/specs/2026-11-18-lean-rewrite-design.md ("Labels package")

## Links (evidence in the repository)

- [[src-specs-2026-11-18-lean-rewrite-design]] (glossary Source line)
- [[term-label-status]] (glossary see-also)
- [[term-wrong-archive]] (glossary see-also)
