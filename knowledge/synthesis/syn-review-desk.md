---
title: The human review desk
type: synthesis
created: '2026-12-03'
updated: '2026-12-04'
status: draft
author: llm
summary: The review desk (mailroom_desk), event-sourced on the run record, and its build tasks D0 to D7.
tags:
- desk
- review
sources:
- "[[src-plans-2026-11-18-review-desk-plan]]"
- "[[src-adr-0008-review-desk-is-event-sourced-on-the-record]]"
- "[[src-packages-desk-readme]]"
- "[[src-test-strategy-desk]]"
---

# The human review desk

Drafted by an agent from the committed docs at `bbe0d05`, task statuses refreshed at `5a056bf`; not reviewed by a person.

**Goal** ([[src-plans-2026-11-18-review-desk-plan]], project 7). The whole review tray is
managed from this workspace: documents enter review by configured rules, are assigned and
claimed, reviewed through a CLI and an HTTP API (later a web desk and a TUI), and every
outcome is written to the run record and becomes a silver label candidate (gold only through a signed gold gate round, ADR-0011) carrying
the reviewer's identity. The desk has no LLM, names no provider and no document class.

**Design** ([[src-adr-0008-review-desk-is-event-sourced-on-the-record]]). The queue is a
fold over each document's `review` events, so the desk stores nothing beside the record
([[syn-run-record]]). Assignment, claim, release, escalation, deferral and reopening are
`review` events; a resolution is the next non-`review` event. Notes and corrected values
are a `human_correction` [[term-blob]], never a payload. Writes are serialised per run
under an exclusive file lock. Routing rules, causes, SLAs, sampling and the reviewer roster
are configuration ([[cfg-review]]), and the policy hash is recorded on each enqueue.

**Package** ([[pkg-desk]], [[src-packages-desk-readme]]). It imports the record and labels
packages only ([[syn-package-architecture]]).

**Tasks, as the plan's table states at `5a056bf`:**

| Task | Status in the plan |
|:---|:---|
| [[task-desk-d0]] plan, ADR, test strategy | done |
| [[task-desk-d1]] skeleton, policy, registry, enqueue, queue fold | done |
| [[task-desk-d2]] assign, claim, resolve and the rest of the lifecycle | done (#18, `5a056bf`) |
| [[task-desk-d3]] case view and label export | done (#18, `5a056bf`): exports are silver `near_gold` per ADR-0011; the export command waits on the held-out filter, a D4 task |
| [[task-desk-d4]] the `human_review` node and CLI | not started |
| [[task-desk-d5]] HTTP API | not started |
| [[task-desk-d6]] web desk UI | not started (a later chunk) |
| [[task-desk-d7]] terminal TUI and Compose example | not started (a later chunk) |

The plan states it serves R1, R4 to R10 ([[req-r1]], [[req-r4]], [[req-r5]], [[req-r6]],
[[req-r7]], [[req-r8]], [[req-r9]], [[req-r10]]). The hand-off for D0 and D1 is
[[src-handoff-2026-11-18-review-desk-d0-d1]]; the test matrix is [[src-test-strategy-desk]].
Related terms: [[term-review-bin]], [[term-review-rate]].
