---
title: Architecture decision records
type: source
created: '2026-11-18'
updated: '2026-11-19'
status: draft
author: llm
generated: true
tags:
- repo-doc
- docs
bibkey: mailroomdojo-2026-adr-readme
repo_path: docs/adr/README.md
relations:
- target: pkg-record
  type: documents
  confidence: extracted
  because: package named in the doc's title or first paragraph
---

# Architecture decision records

Repository path: `docs/adr/README.md` (at `03fd30d`).

First paragraph: Each record (ADR) explains one decision behind the `mailroom_record` package (project 1 of the lean rewrite) or, in 0007, the shared leaf packages. It states the context, the options weighed, the decision and its consequences.

## Links (evidence in the repository)

- [[pkg-record]] (names the package)
- [[src-adr-0001-event-log-is-the-only-truth]] (markdown link)
- [[src-adr-0002-per-document-hash-chains-and-chained-seals]] (markdown link)
- [[src-adr-0003-content-addressed-blobs-with-tombstones]] (markdown link)
- [[src-adr-0004-storage-formats]] (markdown link)
- [[src-adr-0005-schema-versions-and-read-time-upgrades]] (markdown link)
- [[src-adr-0006-importing-sandbox-runs]] (markdown link)
- [[src-adr-0007-shared-leaf-packages]] (markdown link)
- [[src-adr-0008-review-desk-is-event-sourced-on-the-record]] (markdown link)
- [[src-plans-2026-11-18-record-and-store-plan]] (backticked repo path)
- [[src-specs-2026-11-18-lean-rewrite-design]] (backticked repo path)
