---
title: mailroom-dictionaries
type: source
created: '2026-11-18'
updated: '2026-12-04'
status: draft
author: llm
generated: true
tags:
- repo-doc
- packages
bibkey: mailroomdojo-2026-packages-dictionaries-readme
repo_path: packages/dictionaries/README.md
relations:
- target: pkg-dictionaries
  type: documents
  confidence: extracted
  because: doc lives in packages/dictionaries/
- target: planned-engine
  type: mentions
  confidence: inferred
  because: phrase 'the engine' appears 1 time(s); no import name
---

# mailroom-dictionaries

Repository path: `packages/dictionaries/README.md` (at `90651bc`).

First paragraph: The `mailroom_dictionaries` package holds the workspace's controlled vocabularies (document classes, field types, closed label values, label statuses, review causes and their families, outcomes, decision slots) as versioned YAML data files with a validating loader, plus the glossary. It imports only `mailroom_common`, so every other package can read its vocabularies from here.

## Links (evidence in the repository)

- [[pkg-common]] (names the package)
- [[pkg-dictionaries]] (backticked repo path, names the package)
- [[src-adr-0007-shared-leaf-packages]] (backticked repo path)
- [[src-glossary]] (backticked repo path)
