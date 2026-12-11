---
title: Routing policy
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

# Routing policy

Glossary term from `docs/glossary.md`.

A named, versioned file holding the engine graph's nodes, edges and their conditions, the thresholds, the decision-slot settings with their caps, and the retry budgets. Its hash is stored on every run, and it cannot change schemas or prompts. The `legacy` policy reproduces today's routing; each experiment arm is a policy.

Source line: docs/specs/2026-11-18-lean-rewrite-design.md ("Policies")

## Links (evidence in the repository)

- [[src-specs-2026-11-18-lean-rewrite-design]] (glossary Source line)
- [[term-decision-slot]] (glossary see-also)
