---
title: 'Desk D4: `human_review` node, `Disposition`, entry-point registration, a...'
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

# Desk D4: `human_review` node, `Disposition`, entry-point registration, a...

Task D4 of `docs/plans/2026-11-18-review-desk-plan.md` (Tasks table).

**Scope:** `human_review` node, `Disposition`, entry-point registration, a fake engine loop test (park, wait, resume) over a real record; CLI; **before the `export-labels` CLI ships:** a split filter in the export that refuses documents in `heldout` and `heldout-retired` (runbook-v2 assignments through `mailroom_labels.splits`), listed as a `not_exported` reason, with a test that a held-out document is refused (`.claude/rules/label-work.md`)

**Status in the plan:** not started
