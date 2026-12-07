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

Heads as GitHub listed them on 2026-12-06 at about 23:05 UTC (none is a draft any more). "Merges cleanly" is
`git merge-tree` against `main` at `94be7f7`. `make docs-sync DOCS_SYNC_ARGS=--github` compares
this table with GitHub's open list (the docs-sync skill, once its PR merges).

| PR | Branch (head) | What it holds | Waits on |
|:--|:--|:--|:--|
| #108 (this refresh; no head: a commit cannot name its own) | `claude/docs-sync-179653165118483` | `make docs-sync` (`scripts/docs_sync.py`) and the `docs-sync` skill: the wiki, `CHANGELOG.md` and repeated facts checked together; carries this page's refresh and the ingest from `94be7f7` | Its review fixes verified, CircleCI, and the owner's merge go-ahead (#70's live-work row) |
| #107 | `claude/governance-fake-tool-python-17965410761901` (`17428b3`) | Governance tests: the session-link guard's fake `grep` and `curl` start on the test's Python, so CircleCI's `lint` job no longer hangs | CircleCI's `lint` job on its head and the owner's merge go-ahead; merges cleanly. Every other open PR's `lint` job fails until it merges and they take `main` |
| #106 | `claude/project-thread-sjjltr` (`3ed8ba3`) | Dojo: score a whole sealed run from the record | Its owner thread; merges cleanly |
| #109 | `claude/dfe-adr-design` (`f12f9ba`, stacked on #105) | Docs: ADR-0028 and the design for the Digital Forensics Expert, a toggled expert | #105 and #104; its reviews and the owner's merge go-ahead |
| #105 | `claude/zealous-euler-i86qh0-s2-document-roles` (`fa3b576`, stacked on #104) | Labels: route documents by role, keep packages apart (synthetic claims step S2) | #104; merges cleanly |
| #104 | `claude/zealous-euler-i86qh0` (`81bdd42`) | Labels: a synthetic claims source, step S1 (routing keys on the Hub corpus index) | Its reviews and the owner's merge go-ahead; merges cleanly |
| #103 | `claude/intake-balanced-weights-179653222123630` (`999d553`) | Dojo: class-balanced training weights for the intake subclass model (after #88) | Its reviews and the owner's merge go-ahead; merges cleanly |
| #101 | `claude/gold-gate-cells-sampler-packet` (`c0612e9`) | Dojo: prepare gold gate rounds (cells, the audit sample, the blind packet) | The owner's three sampler decisions and merge go-ahead; merges cleanly |
| #86 | `cursor/bundled-signatories-f3a6` (`86ca1a4`) | Prompts: read a signature on every record in a bundled filing (`config/prompts/core_v1/corporate_record/`) | Its reviews and the owner's merge go-ahead; merges cleanly |
| #82 | `cursor/review-feedback-nits-f3a6` (`9dd545b`) | Governance: refuse an exact repeat in the review-feedback log (its base #73 merged; now based on `main`) | Conflicts with `main` in 7 files (`Makefile`, `.claude/rules/pr-flow.md`, `.claude/rules/review-feedback.md`, `.cursor/BUGBOT.md` among them) |
| #80 | `cursor/release-tag-fetch-f3a6` (`a65e185`) | CI: skip the release suggestion when the tag fetch fails | Its reviews and the owner's merge go-ahead; merges cleanly |
| #17 | `claude/review-gateway-mcp-design` (`b49ded2`) | A draft design for an MCP review gateway in front of the desk | The owner fleshing it out; marked not for merge yet; the MCP gateway design on `main` (#44) widens it |

Merged since the last refresh (from `origin/main` at `e58e301` to `94be7f7`): #100 (`6ba5e04`,
the README and wiki refresh, which carried #87's README), #73 (`159500e`, the review-feedback
loop), #99 (`b18f786`, the one-member family guard), #95 (`57ed5ab`, the rc.19 silver promotion
queue), #89 (`78f5dc7`), #98 (`80cbf1d`, the core-field review list) and #88 (`94be7f7`, the
offline intake classifier). Earlier: #96, #74, #69, #93, #92, #97, #71, #72, #76, #77, #78 (with
#84) and #90. Closed unmerged: #87 (its README carried by #100) and #94. ADR numbers: 0013 and
0014 (#16), 0018 and 0019 (#32), 0021 (#63), 0023 (#73), 0024 (#74), 0025 (#77) and 0026 (#89)
are on `main`.

## Branches with no pull request yet

| Branch (head) | What it holds | State |
|:---|:---|:---|
| `claude/affectionate-noether-h53ah7-thresholds` (`8d52d05`) | The first cut of threshold method task 1 | Superseded by #61, merged as `b325bb7` (inferred: #61 says it took this work over) |
| `claude/project-thread-83eej0` (`0c8bcd2`) | The earlier core specialist prompts checkpoint, built on the superseded G2 branch | Conflicts widely with `main` (`git merge-tree` against `2b94334`: 72 conflicting files, mostly schema files); #32 (merged as `7b5cdef`, ADR-0018 accepted) says its generated set supersedes this branch, and the branch had commits at 05:18 UTC (its owner not asked) |
| `claude/project-thread-kv1jgg` (`8a2a146`) | #92's branch (merged as `13ae222`, tree equal); #54 says L6 Part B (#91, the offline field risk study) restarts from `main` on it | Claimed on #54; no new commits yet |
| `claude/project-thread-x3dsfb-plan` (`f234237`) | The first cut of the MAUD and CUAD build plan | Superseded by #35, merged as `2b94334` (inferred: same plan, same thread); conflicted with `main` at `2b94334` in 5 files |

## What changes in the wiki when each merges

The ingest from `main` at `94be7f7` carried every merged item this section listed (#73, #74,
#78, #88, #90 and #93): their source pages are written, and [[pkg-dojo]] lists the
`intake_classifier` subpackage. `config/intake-classifier.yaml` is a single file, so it gets no
config page of its own (the generator makes one per config folder).

- **#17:** one new source page for the gateway design.
- **#107:** none (a test-only change in `tools/governance/tests/`).
- **#108:** the next ingest adds a config page for `config/docs-sync/` (`cfg-docs-sync`) and a
  source page for the skill (`.claude/skills/docs-sync/SKILL.md`), and refreshes the pages of
  the docs it touches (`CLAUDE.md`, `AGENTS.md`, `README.md`, `CHANGELOG.md`, `pr-flow.md`,
  `wiki-upkeep.md`).
- **The others:** their new docs and package changes appear at the next ingest; no synthesis
  page names them yet.

After any of these merges: `git fetch origin`, `make wiki`, update the synthesis pages
named above, move the row out of this page, and append an `ingest` entry to
`knowledge/_meta/log.md`.
