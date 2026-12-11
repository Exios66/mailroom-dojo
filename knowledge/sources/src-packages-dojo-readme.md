---
title: mailroom-dojo
type: source
created: '2026-11-18'
updated: '2026-12-11'
status: draft
author: llm
generated: true
tags:
- repo-doc
- packages
bibkey: mailroomdojo-2026-packages-dojo-readme
repo_path: packages/dojo/README.md
relations:
- target: pkg-dojo
  type: documents
  confidence: extracted
  because: doc lives in packages/dojo/
- target: planned-launcher
  type: mentions
  confidence: inferred
  because: phrase 'the launcher' appears 1 time(s); no import name
---

# mailroom-dojo

Repository path: `packages/dojo/README.md` (at `d52856f1`).

First paragraph: The `mailroom_dojo` package: the pure scoring layers of the Mailroom Dojo, driven by a per-client **scoring profile**. It decides what "correct" means for one extracted field, one label or one document class. It holds no global state, reads no environment variable or clock, and opens no network connection. It imports `mailroom_common` (the threshold registry, strict YAML and JSON Lines, hashing) and `mailroom_record` (read only, by `runs/record_reader.py` alone), may import `mailroom_labels`...

## Links (evidence in the repository)

- [[cfg-backends]] (backticked repo path)
- [[cfg-clients-mailroom-dataset]] (backticked repo path)
- [[cfg-prices]] (backticked repo path)
- [[pkg-common]] (names the package)
- [[pkg-dojo]] (backticked repo path, names the package)
- [[pkg-labels]] (names the package)
- [[pkg-record]] (names the package)
- [[src-adr-0011-label-tiers-gold-ground-truth-silver]] (mentions ADR-0011)
- [[src-adr-0026-label-tier-is-a-key-of-each-result]] (markdown link, mentions ADR-0026)
- [[src-packages-dojo-docs-score-changelog]] (backticked repo path)
- [[src-plans-2026-12-04-judge-band-per-class-design]] (backticked repo path)
- [[src-test-strategy-dojo-core]] (backticked repo path)
