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

## [2026-12-03] ingest | re-ingest of origin/main after the review fixes

- Ref `origin/main` at `bbe0d05` (`git fetch origin main`, then `make wiki`), with the
  generator fixed after the pre-PR review.
- 56 documents read; 118 pages written: 56 source, 14 entity, 48 concept. 499 wikilinks.
- 152 generated typed relations (was 153): `req-r8 -> pkg-record` (`involves`, read from a
  file name in the spec table's Where cell) is gone; five `documents` edges are now
  `inferred` (four hand-offs and `src-test-strategy-desk -> pkg-record`, where the package
  appears below the title and first paragraph). 22 inferred: 17 `mentions`, 5 `documents`.
- Synthesis: [[syn-run-record]] now carries its three inferred `serves` links
  (R4, R7, R8, through the record plan) as `relations`; [[syn-requirements-map]] agrees
  with it; [[syn-dojo]] no longer says the Dojo imports the record or labels today;
  [[syn-package-architecture]] checks the four `depends-on` edges against the table.
- `tools/wiki/wiki.py lint`: 127 pages, `Total: 0 issue(s) found`; inference rate 16%
  (25 of 155 relations, 3 of them from synthesis).
- `tools/wiki/wiki.py graph`: 124 nodes, 858 edges, 0 dangling, 5 communities.
- Safety scan: none.
