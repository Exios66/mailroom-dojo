---
title: mailroom_labels (packages/labels)
type: entity
created: '2026-11-18'
updated: '2026-11-18'
status: draft
author: llm
generated: true
tags:
- package
- built
repo_path: packages/labels
lifecycle: built
relations:
- target: cfg-prompts
  type: references
  confidence: extracted
  because: path string in mailroom_labels/specialist_prompts.py
- target: pkg-record
  type: depends-on
  confidence: extracted
  because: pyproject dependency 'mailroom-record' in packages/labels/pyproject.toml; imports mailroom_record in mailroom_labels/evidence.py, mailroom_labels/importers/review.py, mailroom_labels/labelset.py (+4 more files)
---

# mailroom_labels (packages/labels)

Built package at `packages/labels/` (`fcb8a0e`). Distribution `mailroom-labels`, import name `mailroom_labels`.

Description (pyproject): Versioned, hash-checked label snapshots, their precedence and their quality gate for the Mailroom.
