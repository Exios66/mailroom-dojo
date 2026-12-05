---
title: Work in progress
type: synthesis
created: '2026-12-04'
updated: '2026-12-05'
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
GitHub listed them at about 05:50 UTC, refreshed at about 09:20 UTC, 17:30 UTC, 19:15 UTC and 21:30 UTC, and on 2026-12-05 at about 05:00 UTC after #61, #63, #62, #32, #67 and #68 merged and at about 07:50 UTC after #71, #72, #76 and #77 merged; not reviewed by a person. The generated pages describe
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

| PR | Branch (head) | What it holds | Waits on |
|:--|:--|:--|:--|
| #89 | `claude/wonderful-ride-uvy58x` | #47 G3b (tracker #52), reworked to ADR-0026 (owner, 2026-12-05): metric table version 4; each labelled row names the tiers it may be computed on, and each result is keyed by its tier slice (trusted: gold and ground truth; silver), never pooled; headlines, default views and the archive gate read the trusted slice (`MetricTable.check_for_view`), calibration never reads silver, every labelled measure states its tier under every row; nine planned `labeling_*` rows; ADR-0026 also records that overridden labels will be flagged (a follow-up) and that `score_run` checks evidence spans only on request | The owner's merge go-ahead (its two reviews are done) |
| #88 | `claude/project-thread-pr4xng` (`bba4366`) | Dojo: an offline intake classifier, its diagnostics and a sorter cross-check | Its reviews and the owner's merge go-ahead; conflicts with #89 only in `docs/test-strategy-dojo-core.md` and this page, where each adds its own section or row |
| #87 | `cursor/readme-overhaul-f3a6` (`7b96af9`) | `README.md`: what the workspace does today | Its reviews |
| #86 | `cursor/bundled-signatories-f3a6` (`78bfe40`) | Prompts: read a signature on every record in a bundled filing (`config/prompts/core_v1/corporate_record/`) | Its reviews and the owner's merge go-ahead |
| #84 | `cursor/pooled-exclude-guard-f3a6` (`de08dc6`, stacked on #78) | Labels: refuse a schema report whose pooled sets disagree with the rules | Its reviews and the owner's merge go-ahead |
| #82 | `cursor/review-feedback-nits-f3a6` (`2f6e2cb`, stacked on #73) | Governance: refuse an exact repeat in the review-feedback log | Its reviews and the owner's merge go-ahead |
| #80 | `cursor/release-tag-fetch-f3a6` (`2e37d0a`, draft, stacked on #74) | CI: skip the release suggestion when the tag fetch fails | Draft; its reviews |
| #78 | `claude/project-thread-zdwhvx` (`420b0cd`) | Labels: keep held-out out of the pooled evidence counts | Its reviews and the owner's merge go-ahead |
| #74 | `claude/project-thread-628upx` (`6eaaf8e`) | `CHANGELOG.md` (every merged PR under 0.0.1), ADR-0024 (semantic version tags, amending ADR-0021's date tags) and a release suggestion check | Its reviews and the owner's merge go-ahead |
| #73 | `claude/project-thread-ct08gq` (`27e7354`) | ADR-0023: a self-improvement loop for review-bot rules and project memory (`docs/review-feedback/`) | Its reviews and the owner's merge go-ahead |
| #69 | `claude/heldout-replication-exception-1796408809` (`8266358`) | Rules: the held-out replication test of subclass schema derivation documented as the one sanctioned held-out use (`.claude/rules/label-work.md`) | Its review and the owner's merge go-ahead |
| #17 | `claude/review-gateway-mcp-design` (`274f19d`) | A draft design for an MCP review gateway in front of the desk | The owner fleshing it out; marked not for merge yet; the MCP gateway design on `main` (#44) widens it |

`git merge-tree` at about 07:50 UTC on 2026-12-05: against `main` at `79135bc`, #87, #86, #73, #69, #17 and #89 merge cleanly; #74 conflicts in `docs/adr/README.md` (ADR-0025 from #77). Re-checked at about 09:20 UTC against the same `main`: #78 (now `420b0cd`), #88 and #69 (now `8266358`) merge cleanly; #88 and #89 conflict with each other only in `docs/test-strategy-dojo-core.md` and this page. The stacked #84, #82 and #80 each merge cleanly into their base branch. ADR numbers: 0013 and 0014 (#16), 0018 and 0019 (#32), 0021 (#63) and 0025 (#77) are
on `main`; #73 uses 0023, #74 uses 0024 and #89 uses 0026.

## Branches with no pull request yet

| Branch (head) | What it holds | State |
|:---|:---|:---|
| `claude/affectionate-noether-h53ah7-thresholds` (`8d52d05`) | The first cut of threshold method task 1 | Superseded by #61, merged as `b325bb7` (inferred: #61 says it took this work over) |
| `claude/project-thread-83eej0` (`0c8bcd2`) | The earlier core specialist prompts checkpoint, built on the superseded G2 branch | Conflicts widely with `main` (`git merge-tree` against `2b94334`: 72 conflicting files, mostly schema files); #32 (merged as `7b5cdef`, ADR-0018 accepted) says its generated set supersedes this branch, and the branch had commits at 05:18 UTC (its owner not asked) |
| `claude/project-thread-x3dsfb-plan` (`f234237`) | The first cut of the MAUD and CUAD build plan | Superseded by #35, merged as `2b94334` (inferred: same plan, same thread); conflicted with `main` at `2b94334` in 5 files |

## What changes in the wiki when each merges

- **#72**, **#73** and **#74:** source pages for the agent development loop design, ADR-0023 and
  ADR-0024; [[syn-workspace-overview]] names the changelog and the release check if #74 merges.
- **#17:** one new source page for the gateway design.

After any of these merges: `git fetch origin`, `make wiki`, update the synthesis pages
named above, move the row out of this page, and append an `ingest` entry to
`knowledge/_meta/log.md`.
