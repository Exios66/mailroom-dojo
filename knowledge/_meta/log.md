---
title: Wiki log
type: synthesis
created: '2026-12-03'
updated: '2026-12-03'
status: draft
author: llm
summary: Append-only record of ingests, queries, lint passes and graph builds.
---

# Wiki log

Append-only. Newest entries at the bottom; never rewrite an entry. Format and workflows:
[[SCHEMA]].

## [2026-12-03] ingest | initial ingest of origin/main

- Ref `origin/main` at `bbe0d05` (`tools/wiki/build_wiki.py --ref origin/main`).
- 56 committed Markdown documents read; 118 pages written: 56 source, 14 entity, 48 concept.
- 499 wikilinks; 153 typed relations, 17 of them `mentions` edges marked `inferred`.
- No undeclared package imports; no unresolved relative links.
- Five source pages have no incoming edge: three hand-offs, `labels/README.md` and the
  labels coverage report.
- Safety scan (session links, machine paths): none.

## [2026-12-03] synthesis | first synthesis layer

- Six draft pages written by an agent from the generated pages and the docs they cite:
  [[syn-workspace-overview]], [[syn-package-architecture]], [[syn-run-record]],
  [[syn-review-desk]], [[syn-dojo]], [[syn-requirements-map]].

## [2026-12-03] lint | first lint pass

- `tools/wiki/wiki.py lint`: 127 pages found, `Total: 0 issue(s) found`.
- Every page is `status: draft`; inference rate 11% (17 of 153 relations).

## [2026-12-03] graph | first graph build

- `tools/wiki/wiki.py graph`: 124 nodes (48 concept, 14 entity, 56 source, 6 synthesis),
  854 edges, 0 dangling, 5 communities, 15 god nodes, 4 bridges.
- Wrote `graph.json`, `graph.graphml`, `GRAPH_REPORT.md` and `graph.html` under
  `knowledge/_meta/graph/`.
