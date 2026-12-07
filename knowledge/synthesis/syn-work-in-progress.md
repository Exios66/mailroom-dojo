---
title: Work in progress
type: synthesis
created: '2026-12-04'
updated: '2026-12-07'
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

Heads as GitHub listed them on 2026-12-07 at about 05:45 UTC. The `staging` branch exists since
2026-12-07 (cut from `main` at `94be7f7` on the owner's go-ahead); "Merges cleanly" is
`git merge-tree` against `staging`. `make docs-sync DOCS_SYNC_ARGS=--github` compares this table
with GitHub's open list.

| PR | Branch (head) | What it holds | Waits on |
|:--|:--|:--|:--|
| #114 | `claude/vigilant-pascal-0ls6pq` (draft, base `staging`; this page's own edit, so no head) | Release: cut v0.1.0 in the changelog on `staging`, and the plan for the first production release (`docs/plans/2026-12-07-first-production-release-plan.md`) | The owner's merge go-ahead; then the plan's Tasks 2 to 5 (`main`'s linear-history rule blocks the promotion's merge commit until the owner turns it off) |
| #113 | `claude/project-thread-vw00az` (`dcff062`, draft, base `main`) | Dojo: ground entity names by phrase, not token coverage (owner ruling 2026-12-07) | Its owner thread. It targets `main`: merged there before the v0.1.0 promotion, `main` would no longer be an ancestor of `staging` |
| #101 | `claude/gold-gate-cells-sampler-packet` (`c0612e9`) | Dojo: prepare gold gate rounds (cells, the audit sample, the blind packet) | The owner's three sampler decisions and merge go-ahead |
| #82 | `cursor/review-feedback-nits-f3a6` (`9dd545b`) | Governance: refuse an exact repeat in the review-feedback log | Its own description recommends closing it: `main` already holds the newer text; conflicts in 7 files |
| #80 | `cursor/release-tag-fetch-f3a6` (`a65e185`) | CI: skip the release suggestion when the tag fetch fails | Carried into `staging` by #111 (GitHub would not retarget #80); close once the owner agrees |
| #17 | `claude/review-gateway-mcp-design` (`b49ded2`) | A draft design for an MCP review gateway in front of the desk | The owner settling its section 10; marked not for merge yet |

## On `staging`, not on `main` yet

Squash-merged into `staging` on 2026-12-07, each with `staging` merged into its branch first;
`make check` on `staging` at `3cbc0d0` exit 0 (6897 passed, 18 skipped). They reach `main` with the
next `staging` to `main` promotion, which needs the owner's go-ahead:
#107 (`0b1626f`), #86 (`36e10a5`), #103 (`1e60f9c`), #106 with #110 (`b9cc8ce`), #108 (`586d11b`),
#104 (`36e9a49`), #105 (`9ce9d14`), #109 (`14391aa`), #111, carrying #80 (`3cbc0d0`), and #112
(`e69dd93`, the earlier refresh of this page).

Merged into `main` before that (from `e58e301` to `94be7f7`): #100 (`6ba5e04`,
the README and wiki refresh, which carried #87's README), #73 (`159500e`, the review-feedback
loop), #99 (`b18f786`, the one-member family guard), #95 (`57ed5ab`, the rc.19 silver promotion
queue), #89 (`78f5dc7`), #98 (`80cbf1d`, the core-field review list) and #88 (`94be7f7`, the
offline intake classifier). Earlier: #96, #74, #69, #93, #92, #97, #71, #72, #76, #77, #78 (with
#84) and #90. Closed unmerged: #87 (its README carried by #100) and #94. ADR numbers: 0013 and
0014 (#16), 0018 and 0019 (#32), 0021 (#63), 0023 (#73), 0024 (#74), 0025 (#77) and 0026 (#89)
are on `main`; 0027 (#104) and 0028 (#109) are on `staging`.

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
