---
title: labels
type: source
created: '2026-11-18'
updated: '2026-12-08'
status: draft
author: llm
generated: true
tags:
- repo-doc
- labels
bibkey: mailroomdojo-2026-labels-readme
repo_path: labels/README.md
---

# labels

Repository path: `labels/README.md` (at `d52856f1`).

First paragraph: Committed label snapshots for the `mailroom-dataset` client. Each subdirectory is one snapshot: `.jsonl` data files plus `manifest.json` (sha256, row count and size of every file, the source, the builder, accepted warnings and `manifest_hash`). Loading verifies the manifest before reading a row, so an edited file is refused. Never edit a snapshot by hand; rebuild it with its importer (`packages/labels/README.md`, "Rebuild the committed snapshots") and check it with `--check`.

## Links (evidence in the repository)

- [[cfg-clients-mailroom-dataset]] (backticked repo path)
- [[labels-gold-review-2026-11-18-r2]] (backticked repo path)
- [[labels-hub-ccd040f6]] (backticked repo path)
- [[labels-interim-2026-11-01]] (backticked repo path)
- [[labels-near-gold-2026-11-17]] (backticked repo path)
- [[labels-near-gold-2026-11-30-r4]] (backticked repo path)
- [[labels-subclass-corrections-df4dfd1]] (backticked repo path)
- [[pkg-labels]] (backticked repo path, names the package)
- [[src-adr-0011-label-tiers-gold-ground-truth-silver]] (mentions ADR-0011)
- [[src-adr-0017-transformed-labels-from-expert-label-sets]] (mentions ADR-0017)
- [[src-packages-labels-readme]] (backticked repo path)
- [[src-reports-labels-data-quality-2026-11-18]] (backticked repo path)
