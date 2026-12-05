---
title: 'Desk D3: Case view (version chain by blob role, capped text, no server...'
type: concept
created: '2026-11-19'
updated: '2026-12-04'
status: draft
author: llm
generated: true
tags:
- plan-task
- desk
sources:
- '[[src-plans-2026-11-18-review-desk-plan]]'
relations:
- target: pkg-desk
  type: part-of
  confidence: extracted
  because: task of the review-desk plan, whose package is packages/desk
---

# Desk D3: Case view (version chain by blob role, capped text, no server...

Task D3 of `docs/plans/2026-11-18-review-desk-plan.md` (Tasks table).

**Scope:** Case view (version chain by blob role, capped text, no server path; `prefill_ref` resolved by name only, never as a path); `export-labels` through `build_review`; round trip through `mailroom_labels.resolve` shows the label with the reviewer (silver, `near_gold`, since ADR-0011)

**Status in the plan:** done (Python API `Desk.view` and `Desk.export_labels`; the `export-labels` CLI command is D4; the text cap is the policy's `view` section, which changed every policy hash once)
