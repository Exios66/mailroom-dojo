---
title: mailroom_engine (packages/engine)
type: entity
created: '2026-12-04'
updated: '2026-12-09'
status: draft
author: llm
generated: true
tags:
- package
- built
repo_path: packages/engine
lifecycle: built
relations:
- target: cfg-policies
  type: references
  confidence: extracted
  because: path string in mailroom_engine/cli.py, mailroom_engine/policy/__init__.py, mailroom_engine/policy/compiler.py (+2 more files)
- target: pkg-common
  type: depends-on
  confidence: extracted
  because: pyproject dependency 'mailroom-common' in packages/engine/pyproject.toml; imports mailroom_common in mailroom_engine/cli.py, mailroom_engine/policy/compiler.py, mailroom_engine/policy/conditions.py (+2 more files)
- target: pkg-dictionaries
  type: depends-on
  confidence: extracted
  because: pyproject dependency 'mailroom-dictionaries' in packages/engine/pyproject.toml; imports mailroom_dictionaries in mailroom_engine/policy/compiler.py
- target: pkg-record
  type: depends-on
  confidence: extracted
  because: pyproject dependency 'mailroom-record' in packages/engine/pyproject.toml
---

# mailroom_engine (packages/engine)

Built package at `packages/engine/` (`d52856f1`). Distribution `mailroom-engine`, import name `mailroom_engine`.

Description (pyproject): The Mailroom engine: a multi-agent graph compiled from one policy file, with the run record as its only state.
