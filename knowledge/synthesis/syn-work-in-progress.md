---
title: Work in progress
type: synthesis
created: '2026-12-04'
updated: '2026-12-06'
status: draft
author: llm
summary: Every open pull request and unmerged branch, what it holds, what it waits on, and which wiki pages change when it merges.
tags:
- status
- roadmap
sources:
- "[[src-specs-2026-11-18-lean-rewrite-design]]"
- "[[src-plans-readme]]"
- "[[src-plans-2026-11-18-review-desk-plan]]"
- "[[src-plans-2026-12-03-gold-gate-and-subclass-schemas-plan]]"
- "[[src-plans-2026-12-03-threshold-method-plan]]"
- "[[src-adr-readme]]"
- "[[src-claude-rules-roadmap-trackers]]"
---

# Work in progress

Drafted by an agent on 2026-12-04 from the open pull requests and their branch heads as
GitHub listed them at about 05:50 UTC, refreshed at about 09:20 UTC, 17:30 UTC, 19:15 UTC and 21:30 UTC, and on 2026-12-05 at about 05:00 UTC after #61, #63, #62, #32, #67 and #68 merged; the open pull request rows were refreshed again at
about 09:40 UTC on 2026-12-05 from GitHub's open list (heads and draft states), after #71, #72, #76
and #77 merged; rows for pull requests first listed then (#80 to #89) are drawn from their titles
and bases only. On 2026-12-06 at about 01:30 UTC the whole page was refreshed from GitHub's open list
after #69, #74, #92, #93, #96 and #97 merged, with the wiki re-ingested from `main` at `e58e301`. Not reviewed by a person. The generated pages describe
`main` only (the last ingest is in `knowledge/_meta/log.md`); this page, with
[[syn-core-extraction-schemas]] for the schema work, is where the wiki describes work that is
not on `main` yet. Paths below exist on the named branch, not on `main`, until that branch
merges. The branch and its pull request win over this page: check the head sha before you
rely on a line about it.

How to keep this page true is in `knowledge/_meta/SCHEMA.md`, "Keeping the wiki current".
Which design is current is in [[src-plans-readme]]; the step names below (G2, G5, threshold
tasks) come from [[src-plans-2026-12-03-gold-gate-and-subclass-schemas-plan]] and
[[src-plans-2026-12-03-threshold-method-plan]].
The roadmap trackers #21 (core extraction schemas), #25 (label repair), #52 (scoring
refactor) and #37 (MCP gateway) each hold a live-work table, which says which work thread
owns which step and branch; #45 is the evidence map ([[src-claude-rules-roadmap-trackers]]).

## Open pull requests

Heads as GitHub listed them on 2026-12-06 at about 01:50 UTC (#99, then the only draft, has
merged since). "Merges cleanly"
is `git merge-tree` against `main` at `408949e`; #96 merged after that, as `e58e301`.

| PR | Branch (head) | What it holds | Waits on |
|:--|:--|:--|:--|
| #106 | `claude/project-thread-sjjltr` (draft; `main` at `94be7f7` merged in) | Dojo: `score_run`, a whole sealed run scored from the record into a scorecard (#48 on tracker #52) | The full gate on its final commit, then the owner's go-ahead |
| (stacked on #106) | `claude/project-thread-6apu0j`, based on #106's head `3ed8ba3` | Dojo: the fixes for #106's CodeAnt review threads (header and seal re-checks, selectors in provenance, the accuracy interval, the score changelog) | Merges into #106's branch, then #106 lands with it |
| #88 | `claude/project-thread-pr4xng` (`68322a1`; `main` at `80cbf1d` merged in after, in this row's commit) | Dojo: an offline intake classifier, its diagnostics and a sorter cross-check (step 6 of #79) | Its reviews and the owner's merge go-ahead (given); #100, #73, #99, #95, #89 and #98 merged in |
| #103 | `claude/intake-balanced-weights-179653222123630` (`4000376`) | Dojo: class-balanced training weights for the intake subclass model, a per-level `class_weight` setting (follow-up on #79); model file schema v2, config schema v2 | The owner's merge go-ahead; shares `CHANGELOG.md`, the Dojo test strategy and README and this page with #101 |
| #87 | `cursor/readme-overhaul-f3a6` (`7b96af9`) | `README.md`: what the workspace does today | Conflicts with `main` in `README.md`; carried by this refresh |
| #86 | `cursor/bundled-signatories-f3a6` (`6e01e29`) | Prompts: read a signature on every record in a bundled filing (`config/prompts/core_v1/corporate_record/`) | Its reviews and the owner's merge go-ahead; merges cleanly |
| #82 | `cursor/review-feedback-nits-f3a6` (`9dd545b`, stacked on #73) | Governance: refuse an exact repeat in the review-feedback log | #73; conflicts with `main` |
| #80 | `cursor/release-tag-fetch-f3a6` (`1ac9074`) | CI: skip the release suggestion when the tag fetch fails (its base #74 merged; now based on `main`) | Its reviews and the owner's merge go-ahead; merges cleanly |
| #17 | `claude/review-gateway-mcp-design` (`274f19d`) | A draft design for an MCP review gateway in front of the desk | The owner fleshing it out; marked not for merge yet; the MCP gateway design on `main` (#44) widens it |

Merged since the last refresh (from `origin/main` at `e58e301`; #100, this refresh, merged as `6ba5e04` after, then #73 as `159500e`, #99 as `b18f786`, #95 as `57ed5ab`, #89 as `78f5dc7`, #98 as `80cbf1d` and #88 as `94be7f7`): #96 (`e58e301`, MCP M1b), #74 (`6c1112b`, the changelog
and ADR-0024), #69 (`81ad5be`, the held-out replication exception), #93 (`fbabda0`, the evidence
bars), #92 (`13ae222`, routing AURC) and #97 (`408949e`, the resolver invariant test); earlier
#71, #72, #76, #77, #78 (with #84) and #90. #94 closed unmerged. ADR numbers: 0013 and 0014
(#16), 0018 and 0019 (#32), 0021 (#63), 0024 (#74) and 0025 (#77) are on `main`, and 0023 since #73
and 0026 since #89.

## Branches with no pull request yet

| Branch (head) | What it holds | State |
|:---|:---|:---|
| `claude/affectionate-noether-h53ah7-thresholds` (`8d52d05`) | The first cut of threshold method task 1 | Superseded by #61, merged as `b325bb7` (inferred: #61 says it took this work over) |
| `claude/project-thread-83eej0` (`0c8bcd2`) | The earlier core specialist prompts checkpoint, built on the superseded G2 branch | Conflicts widely with `main` (`git merge-tree` against `2b94334`: 72 conflicting files, mostly schema files); #32 (merged as `7b5cdef`, ADR-0018 accepted) says its generated set supersedes this branch, and the branch had commits at 05:18 UTC (its owner not asked) |
| `claude/project-thread-kv1jgg` (`8a2a146`) | #92's branch (merged as `13ae222`, tree equal); #54 says L6 Part B (#91, the offline field risk study) restarts from `main` on it | Claimed on #54; no new commits yet |
| `claude/project-thread-x3dsfb-plan` (`f234237`) | The first cut of the MAUD and CUAD build plan | Superseded by #35, merged as `2b94334` (inferred: same plan, same thread); conflicted with `main` at `2b94334` in 5 files |

## What changes in the wiki when each merges

- **#73** and **#74 (merged, `6c1112b`):** source pages for ADR-0023 and ADR-0024 (ADR-0024's waits for the next ingest);
  [[syn-workspace-overview]] names the changelog and the release check.
- **#88:** the next ingest adds a config page for `config/intake-classifier.yaml` and lists the
  `intake_classifier` subpackage on [[pkg-dojo]].
- **#17:** one new source page for the gateway design.
- **#78 (merged, `463aea1`):** [[syn-core-extraction-schemas]] moved the Task 0 rules,
  reports and lineages to `main` by hand; the source pages for `field-evidence-2026-12-05` and
  `schema-calibration-2026-12-05` wait for the next ingest (`make wiki`).
- **#90 (merged, `6393a42`, the label EDA):** source pages for the EDA digest and the notebooks
  README wait for the next ingest (`make wiki`).
- **#93 (merged, `fbabda0`, the evidence bars):** [[syn-core-extraction-schemas]] reads its bars
  and contracts lines as on `main` at the next refresh.

After any of these merges: `git fetch origin`, `make wiki`, update the synthesis pages
named above, move the row out of this page, and append an `ingest` entry to
`knowledge/_meta/log.md`.
