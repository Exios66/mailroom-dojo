---
title: 'Desk D2: assign, claim, release, lease expiry, escalate, defer, reopen...'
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

# Desk D2: assign, claim, release, lease expiry, escalate, defer, reopen...

Task D2 of `docs/plans/2026-11-18-review-desk-plan.md` (Tasks table).

**Scope:** assign, claim, release, lease expiry, escalate, defer, reopen; resolve (4 resolutions) with correction blob, validation against the client profile, optimistic concurrency; multi-process tests

**Status in the plan:** done (the caller passes the client's `ClientProfile` to `resolve`; the lease length is the policy's `lease` section)
