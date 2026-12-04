---
title: 'Plan: core extraction schema and field admission'
type: source
created: '2026-12-04'
updated: '2026-12-04'
status: draft
author: llm
generated: true
tags:
- repo-doc
- docs
bibkey: mailroomdojo-2026-plans-2026-12-03-core-extraction-schema-plan
repo_path: docs/plans/2026-12-03-core-extraction-schema-plan.md
relations:
- target: pkg-dojo
  type: documents
  confidence: extracted
  because: package named in the doc's title or first paragraph
- target: pkg-labels
  type: documents
  confidence: extracted
  because: package named in the doc's title or first paragraph
- target: planned-engine
  type: mentions
  confidence: inferred
  because: phrase 'the engine' appears 9 time(s); no import name
- target: planned-launcher
  type: mentions
  confidence: inferred
  because: phrase 'the launcher' appears 2 time(s); no import name
- target: req-r2
  type: serves
  confidence: extracted
  because: '''Serves ...'' line at the top of the doc'
- target: req-r4
  type: serves
  confidence: extracted
  because: '''Serves ...'' line at the top of the doc'
- target: req-r6
  type: serves
  confidence: extracted
  because: '''Serves ...'' line at the top of the doc'
- target: req-r8
  type: serves
  confidence: extracted
  because: '''Serves ...'' line at the top of the doc'
- target: req-r9
  type: serves
  confidence: extracted
  because: '''Serves ...'' line at the top of the doc'
---

# Plan: core extraction schema and field admission

Repository path: `docs/plans/2026-12-03-core-extraction-schema-plan.md` (at `35e744a`).

First paragraph: Date: 2026-12-03. Design: `docs/plans/2026-12-03-core-extraction-schema-design.md` (approved by the owner on 2026-12-03, every threshold in it provisional). Serves R2, R4, R6, R8 and R9 of `docs/specs/2026-11-18-lean-rewrite-design.md`. Packages: `packages/labels/` (`mailroom_labels`) and `packages/dojo/` (`mailroom_dojo`), later the engine. Committed data: a new label snapshot under `labels/`, and new files under `config/clients/mailroom-dataset/`.

## Links (evidence in the repository)

- [[cfg-clients-mailroom-dataset]] (backticked repo path)
- [[labels-near-gold-2026-11-17]] (backticked repo path)
- [[pkg-dojo]] (backticked repo path, names the package)
- [[pkg-labels]] (backticked repo path, names the package)
- [[pkg-record]] (names the package)
- [[req-r2]] (requirement reference)
- [[req-r4]] (requirement reference)
- [[req-r6]] (requirement reference)
- [[req-r8]] (requirement reference)
- [[req-r9]] (requirement reference)
- [[src-claude-rules-evidence-contract]] (backticked repo path)
- [[src-claude-rules-orchestration]] (backticked repo path)
- [[src-packages-dojo-docs-score-changelog]] (backticked repo path)
- [[src-plans-2026-12-03-core-extraction-schema-design]] (backticked repo path)
- [[src-plans-2026-12-03-gold-gate-and-subclass-schemas-design]] (backticked repo path)
- [[src-plans-readme]] (backticked repo path)
- [[src-specs-2026-11-18-lean-rewrite-design]] (backticked repo path)
- [[src-test-strategy-dojo-core]] (backticked repo path)
- [[src-test-strategy-labels]] (backticked repo path)
