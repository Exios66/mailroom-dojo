---
title: Work in progress
type: synthesis
created: '2026-12-04'
updated: '2026-12-04'
status: draft
author: llm
summary: Every open pull request and unmerged branch, what it holds, what it waits on, and which wiki pages change when it merges.
tags:
- status
- roadmap
sources:
- "[[src-specs-2026-11-18-lean-rewrite-design]]"
- "[[src-plans-2026-11-18-review-desk-plan]]"
- "[[src-plans-2026-11-18-labels-plan]]"
- "[[src-adr-readme]]"
---

# Work in progress

Drafted by an agent on 2026-12-04 from the open pull requests and their branch heads; not
reviewed by a person. The generated pages describe `main` only (the last ingest is in
`knowledge/_meta/log.md`); this page, with [[syn-core-extraction-schemas]] for the schema
work, is where the wiki describes work that is not on `main` yet.
Paths below exist on the named branch, not on `main`, until that branch merges. The branch
and its pull request win over this page: check the head sha before you rely on a line.

How to keep this page true is in `knowledge/_meta/SCHEMA.md`, "Keeping the wiki current".

## Open pull requests

| PR | Branch (head) | What it holds | Waits on |
|:---|:---|:---|:---|
| #16 | `claude/sleepy-dijkstra-2psf0y` (`6f199c2`) | Engine plan and the `packages/engine` E1 scaffold, ADR-0013 and ADR-0014, the no-patch-layer check; the core schema and threshold method designs and plans; the design integration notes | The owner's answers to Q1 and Q4 to Q8; merge order with #20 |
| #17 | `claude/review-gateway-mcp-design` (`d8c1840`) | A draft design for an MCP review gateway in front of the desk | The owner fleshing it out; marked not for merge yet |
| #18 | `claude/keen-cray-d18qgx` (`59a298e`) | Desk tasks D2 (case actions and resolve) and D3 (case view and label export); the review policy gains `lease` and `view` | Five design calls the PR lists for the owner to confirm |
| #19 | `claude/knowledge-wiki-graph` (`9b58fdb`) | This wiki: the generator, the first ingest and the graph | The owner's merge go-ahead |
| #20 | `claude/project-thread-zvxzqr` (`9eaf336`) | Core extraction schema groundwork: core plan steps 0.1 to 2 and gold gate step G1 (label tiers, the r3 near-gold import, split sets, the field evidence report, provisional evidence rules), ADR-0009 to ADR-0012 | The r3 manifest pointer fix before merge; merge order with #16 |

## Branches with no pull request yet

| Branch (head) | What it holds | State |
|:---|:---|:---|
| `claude/project-thread-tujkjj` (`f806d8e`) | Gold gate step G2: the v1 schema lineages (5 class cores, 55 subclass schemas), `admission-log.jsonl` and `mailroom_labels.extraction_schema`. Built on #20's groundwork | Pushed, reviewed twice in its thread; no PR. Details: [[syn-core-extraction-schemas]] |
| Field contracts (gold gate step G5, part 1) | `contracts.yaml` with 46 provisional contracts and a loader | Committed on a branch that is not pushed; the owner asked to be asked first |
| Merger and contract schemas from MAUD and CUAD | A design that turns MAUD answers and CUAD annotations into a derived label snapshot, with a family layer between core and subclass | Approved by the owner on 2026-12-04; not pushed yet |

## What changes in the wiki when each merges

- **#16:** new source pages for the engine plan, ADR-0013, ADR-0014 and the 2026-12-03
  plans; [[planned-engine]] becomes a package page; [[syn-package-architecture]] and
  [[syn-requirements-map]] need a pass.
- **#18:** the desk tasks D2 and D3 move to done in [[syn-review-desk]] (today it reads
  them from the plan as not started); [[cfg-review]] gains the two policy sections.
- **#20 and the G2 branch:** new source pages for ADR-0009 to ADR-0012, the three
  2026-12-03 designs and plans and the hand-offs; new label snapshot pages; the
  extraction schema config appears under [[cfg-clients-mailroom-dataset]];
  [[syn-core-extraction-schemas]] moves its paths from branch to `main`.
- **#17:** one new source page for the gateway design.

After any of these merges: `git fetch origin main`, `make wiki`, update the synthesis pages
named above, move the row out of this page, and append an `ingest` entry to `knowledge/_meta/log.md`.
