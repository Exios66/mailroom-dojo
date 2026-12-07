---
title: mailroom_common
type: source
created: '2026-11-18'
updated: '2026-12-05'
status: draft
author: llm
generated: true
tags:
- repo-doc
- packages
bibkey: mailroomdojo-2026-packages-common-readme
repo_path: packages/common/README.md
relations:
- target: pkg-common
  type: documents
  confidence: extracted
  because: doc lives in packages/common/
---

# mailroom_common

Repository path: `packages/common/README.md` (at `94be7f7b`).

First paragraph: The shared foundation every other package may import: errors, strict YAML, config, hashing, JSONL IO, ids, logging and test helpers. It is domain-free (no document classes, node names or clients) and imports nothing else from this workspace, so any package can depend on it. Why it is a separate leaf package: `docs/adr/0007-shared-leaf-packages.md`.

## Links (evidence in the repository)

- [[cfg-contracts]] (backticked repo path)
- [[pkg-common]] (names the package)
- [[pkg-record]] (names the package)
- [[src-adr-0007-shared-leaf-packages]] (backticked repo path)
- [[src-plans-2026-12-03-threshold-method-design]] (backticked repo path)
