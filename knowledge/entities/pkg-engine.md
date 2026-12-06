---
title: mailroom_engine (packages/engine)
type: entity
created: '2026-12-04'
updated: '2026-12-04'
status: draft
author: llm
generated: true
tags:
- package
- built
repo_path: packages/engine
lifecycle: built
relations:
- target: pkg-common
  type: depends-on
  confidence: extracted
  because: pyproject dependency 'mailroom-common' in packages/engine/pyproject.toml
- target: pkg-dictionaries
  type: depends-on
  confidence: extracted
  because: pyproject dependency 'mailroom-dictionaries' in packages/engine/pyproject.toml
- target: pkg-record
  type: depends-on
  confidence: extracted
  because: pyproject dependency 'mailroom-record' in packages/engine/pyproject.toml
---

# mailroom_engine (packages/engine)

Built package at `packages/engine/` (`408949e9`). Distribution `mailroom-engine`, import name `mailroom_engine`.

Description (pyproject): The Mailroom engine: a multi-agent graph compiled from one policy file, with the run record as its only state.
