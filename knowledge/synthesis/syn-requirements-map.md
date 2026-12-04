---
title: "Requirements map: which plans and ADRs serve R1 to R10"
type: synthesis
created: '2026-12-03'
updated: '2026-12-03'
status: draft
author: llm
summary: The serves edges the generator extracted for R1 to R10, the docs that state none, and the gaps the graph shows.
tags:
- requirements
- traceability
sources:
- "[[src-specs-2026-11-18-lean-rewrite-design]]"
- "[[src-plans-2026-11-18-workspace-port-design]]"
- "[[src-plans-2026-11-18-review-desk-plan]]"
- "[[src-plans-2026-11-18-dojo-scoring-core-plan]]"
- "[[src-plans-2026-11-18-labels-plan]]"
---

# Requirements map: which plans and ADRs serve R1 to R10

Drafted by an agent from the generated pages at `bbe0d05`; not reviewed by a person. A
`serves` edge exists only where a doc says "Serves ..." near its top, or has a table whose
rows start with `R<N>` under a heading that contains the whole words "requirement served",
"requirements served", "traceability" or "serves".

| Requirement | Plans with a `serves` edge |
|:---|:---|
| [[req-r1]] | [[src-plans-2026-11-18-workspace-port-design]], [[src-plans-2026-11-18-review-desk-plan]] |
| [[req-r2]] | workspace port design, [[src-plans-2026-11-18-dojo-scoring-core-plan]]; [[src-plans-2026-11-18-labels-plan]] inferred (see note) |
| [[req-r3]] | workspace port design, Dojo scoring core; labels plan inferred (see note) |
| [[req-r4]] | workspace port design, Dojo scoring core, labels plan, review desk |
| [[req-r5]] | workspace port design, review desk |
| [[req-r6]] | workspace port design, Dojo scoring core, labels plan, review desk |
| [[req-r7]] | workspace port design, review desk |
| [[req-r8]] | workspace port design, Dojo scoring core, labels plan, review desk |
| [[req-r9]] | workspace port design, Dojo scoring core, labels plan, review desk |
| [[req-r10]] | workspace port design, review desk |

Every requirement has at least one plan. The workspace port design states "R1 to R10" as
a whole; the others name requirements one by one.

**Note on R2 and R3.** The labels plan serves them only "indirectly", in its own words, in a
parenthetical of its "Serves" line. The generator marks requirements named only in such a
parenthetical `serves` with confidence `inferred`, so these two edges are inferred.

**Docs that state no requirement in a form the generator reads:**

- All eight ADRs ([[src-adr-0001-event-log-is-the-only-truth]] to
  [[src-adr-0008-review-desk-is-event-sourced-on-the-record]]) have no "Serves" line.
  [[src-adr-0007-shared-leaf-packages]] cites R4 and R9 in its context; the others name no
  requirement. The record ADRs (0001 to 0006) are inferred to serve R4, R7 and R8 on
  [[syn-run-record]], through the record plan; ADR-0008 is the review desk's design, and the
  desk plan's own Serves line is in the table above ([[syn-review-desk]]).
- [[src-plans-archive-2026-11-18-record-and-store-plan]] says R1 to R8 "bind this plan" rather than
  "Serves".
- [[src-plans-2026-11-18-dojo-d2-measures-plan]] names no requirement.
- The three inventories ([[src-plans-2026-11-18-dojo-scoring-port-inventory]],
  [[src-plans-2026-11-18-workspace-port-inventory]], [[src-plans-2026-11-18-launcher-inventory]])
  cite requirements per row, not as a whole.
- [[src-packages-labels-readme]] says "Requirements served: R4, R6, R8, R9", a form the
  generator does not read.

**Docs that no other doc links to** (no incoming edge before this synthesis layer):
[[src-handoff-2026-11-18-dojo-scoring-core]], [[src-handoff-2026-11-18-review-desk-d0-d1]],
[[src-handoff-2026-11-18-shared-libs-and-dictionaries]], [[src-labels-readme]] and
[[src-reports-labels-coverage-2026-11-18]].

**Possible follow-ups** (suggestions, not decided): a "Serves" line in each ADR and in
the record and D2 plans; links to the hand-offs from their plans.
