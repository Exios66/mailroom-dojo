---
title: mailroom_common (packages/common)
type: entity
created: '2026-11-18'
updated: '2026-11-18'
status: draft
author: llm
generated: true
tags:
- package
- built
repo_path: packages/common
lifecycle: built
relations:
- target: cfg-contracts
  type: references
  confidence: extracted
  because: path string in mailroom_common/contracts.py
---

# mailroom_common (packages/common)

Built package at `packages/common/` (`408949e9`). Distribution `mailroom-common`, import name `mailroom_common`.

Description (pyproject): Shared foundation for the Mailroom packages: errors, hashing, JSONL IO, config loading, logging, model-client interface, plugin registry.
